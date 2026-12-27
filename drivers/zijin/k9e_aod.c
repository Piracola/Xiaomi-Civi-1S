// SPDX-License-Identifier: GPL-2.0-only
/* K9E uses separate big-endian normal and AOD fields in DCS 0x51. */
#include <linux/of.h>
#include <linux/ktime.h>
#include <video/mipi_display.h>

#include "msm_drv.h"
#include "sde_kms.h"
#include "sde_connector.h"
#include "sde_encoder_phys.h"
#include "sde_vm.h"
#include "dsi_display.h"
#include "k9e_display.h"
#include "k9e_uapi.h"

struct k9e_panel_write {
	u64 session;
	u64 expires;
	u32 value;
};

static int k9e_aod_tx(struct dsi_display *display, const struct k9e_panel_write *req)
{
	struct dsi_panel *panel = display->panel;
	struct mipi_dsi_device *dsi = &panel->mipi_device;
	unsigned long flags = dsi->mode_flags;
	u32 normal = panel->k9e_aod.normal;
	u32 value = req->value;
	u32 levels[2], level;
	u8 bytes[4];
	ssize_t rc;

	if (value >= DOZE_BRIGHTNESS_MAX)
		return -EINVAL;
	if (req->session != panel->k9e_aod.session || panel->k9e_aod.mode_uncertain)
		return -ECANCELED;
	if (!panel->k9e_alpha.valid || panel->bl_config.type != DSI_BACKLIGHT_DCS ||
	    !of_property_read_bool(panel->panel_of_node, "mi,aod-bl-51ctl-flag") ||
	    !of_property_read_bool(panel->panel_of_node, "mi,bl-51ctl-32bit-flag") ||
	    of_property_count_u32_elems(panel->panel_of_node, "mi,aod-brightness") != 2 ||
	    of_property_read_u32_array(panel->panel_of_node, "mi,aod-brightness", levels, 2) ||
	    levels[0] != 341 || levels[1] != 4095)
		return -EOPNOTSUPP;
	if (!panel->panel_initialized || !panel->bl_config.allow_bl_update ||
	    !panel->k9e_aod.valid || normal > 4095 ||
	    normal != panel->bl_config.real_bl_level ||
	    panel->doze_mode_active != panel->doze_mode_requested ||
	    panel->doze_mode_active == DSI_DOZE_MODE_NOLP ||
	    (panel->power_mode != SDE_MODE_DPMS_LP1 &&
	     panel->power_mode != SDE_MODE_DPMS_LP2))
		return -EAGAIN;
	if (panel->fod_hbm_requested || panel->fod_hbm_enabled ||
	    panel->fod_hbm_dirty || atomic_read(&panel->esd_recovery_pending))
		return -EBUSY;

	level = value == DOZE_BRIGHTNESS_HBM ? levels[1] :
		value == DOZE_BRIGHTNESS_LBM ? levels[0] : 0;
	bytes[0] = normal >> 8;
	bytes[1] = normal & 0xff;
	bytes[2] = level >> 8;
	bytes[3] = level & 0xff;

	if (req->expires && ktime_get_boottime_ns() >= req->expires)
		return -ETIMEDOUT;
	if (panel->bl_config.lp_mode)
		dsi->mode_flags |= MIPI_DSI_MODE_LPM;
	rc = mipi_dsi_dcs_write(dsi, MIPI_DCS_SET_DISPLAY_BRIGHTNESS,
				bytes, sizeof(bytes));
	dsi->mode_flags = flags;
	/* This controller returns zero for an accepted transfer. */
	if (rc || atomic_read(&panel->esd_recovery_pending)) {
		panel->k9e_aod.uncertain = true;
		/* Do not retry a command that might have reached the panel. */
		if (rc == -EBUSY || rc == -EAGAIN)
			return -EIO;
		return rc < 0 ? rc : -EIO;
	}

	/* Clearing the AOD field is not a DRM power-mode transition. */
	if (value != DOZE_TO_NORMAL) {
		panel->doze_mode_active = value == DOZE_BRIGHTNESS_HBM ?
			DSI_DOZE_MODE_LP_HBM : DSI_DOZE_MODE_LP_LBM;
		panel->doze_mode_requested = panel->doze_mode_active;
	}
	panel->k9e_aod.zero = value == DOZE_TO_NORMAL;
	panel->k9e_aod.selected = true;
	panel->k9e_aod.uncertain = false;
	k9e_doze_event(panel);
	return 0;
}

/* access_lock pins the connector. Never wait for a modeset or an async
 * commit while holding it. Defer contention to the nonblocking worker.
 */
static int k9e_panel_apply(struct dsi_display *display, const struct k9e_panel_write *req,
		int (*tx)(struct dsi_display *, const struct k9e_panel_write *))
{
	struct drm_device *dev = display->drm_dev;
	struct msm_drm_private *priv = dev->dev_private;
	struct dsi_panel *panel = display->panel;
	struct sde_vm_ops *ops;
	struct sde_kms *kms;
	bool pending, initialized = false;
	int rc = -EBUSY;

	if (!priv || !smp_load_acquire(&priv->registered) ||
	    !priv->kms || display->trusted_vm_env)
		return -ENODEV;
	kms = to_sde_kms(priv->kms);
	if (!ww_mutex_trylock(&dev->mode_config.connection_mutex.mutex))
		return -EBUSY;
	spin_lock(&priv->pending_crtcs_event.lock);
	pending = priv->pending_crtcs || priv->pending_planes;
	spin_unlock(&priv->pending_crtcs_event.lock);
	if (pending || READ_ONCE(priv->shutdown_in_progress) ||
	    kms->suspend_state || kms->suspend_block || !kms->catalog ||
	    sde_kms_is_secure_session_inprogress(kms))
		goto unlock_drm;

	if (req->expires) {
		if (sde_vm_is_enabled(kms) && !mutex_trylock(&kms->vm->vm_res_lock))
			goto unlock_drm;
	} else {
		sde_vm_lock(kms);
	}
	ops = sde_vm_get_ops(kms);
	if (ops && ops->vm_owns_hw && !ops->vm_owns_hw(kms))
		goto unlock_vm;
	if (!k9e_aod_lock(&display->display_lock, req->expires != 0))
		goto unlock_vm;
	if (!k9e_aod_lock(&panel->panel_lock, req->expires != 0))
		goto unlock_display;
	if (!display->hw_ownership || display->is_cont_splash_enabled ||
	    display->ctrl_count != 1 || !display->ctrl[0].ctrl ||
	    panel->mipi_device.host != &display->host || !display->host.ops ||
	    !display->host.ops->transfer)
		goto unlock_panel;
	rc = dsi_ctrl_get_host_engine_init_state(display->ctrl[0].ctrl, &initialized);
	if (!rc)
		rc = initialized ? tx(display, req) : -EAGAIN;

unlock_panel:
	mutex_unlock(&panel->panel_lock);
unlock_display:
	mutex_unlock(&display->display_lock);
unlock_vm:
	sde_vm_unlock(kms);
unlock_drm:
	ww_mutex_unlock(&dev->mode_config.connection_mutex.mutex);
	return rc;
}

int k9e_aod_apply(struct dsi_display *display, u32 value, u32 session, u64 expires)
{
	const struct k9e_panel_write req = {
		.session = session, .expires = expires, .value = value,
	};

	return k9e_panel_apply(display, &req, k9e_aod_tx);
}

static bool k9e_dma_complete(struct dsi_display *display)
{
	struct dsi_ctrl *ctrl = display->ctrl[0].ctrl;

	/* A later IRQ resets the per-command indication, but must not mask
	 * a missing completion in an earlier batch of this power cycle.
	 */
	return !smp_load_acquire(&ctrl->dma_wait_queued) && !READ_ONCE(ctrl->cmd_len) &&
	       atomic_read(&ctrl->dma_irq_trig) &&
	       atomic_read(&ctrl->dma_wait_timeouts) == display->k9e_dma_timeouts;
}

/* A posted commit can finish before its last pixel transfer. Check the
 * command encoder without waiting for, or synthesizing, a new frame.
 */
static int k9e_fod_off_tx(struct dsi_display *display, const struct k9e_panel_write *req)
{
	struct dsi_ctrl *ctrl = display->ctrl[0].ctrl;
	struct dsi_panel *panel = display->panel;
	struct sde_connector *conn;
	struct sde_encoder_phys *master;
	int power, rc;

	if (!display->enabled || !display->drm_conn || display->poms_pending ||
	    display->queue_cmd_waits || panel->host != &display->host)
		return -ENODEV;
	switch (READ_ONCE(display->k9e_power)) {
	case K9E_POWER_FIRST_ON:
		/* Confirmed ON sequence with no explicit DPMS update yet. */
		if (panel->power_mode != SDE_MODE_DPMS_OFF)
			return -ENODEV;
		power = SDE_MODE_DPMS_ON;
		break;
	case K9E_POWER_ACTIVE:
		power = panel->power_mode;
		break;
	default:
		return -ENODEV;
	}
	conn = to_sde_connector(display->drm_conn);
	if (!conn->encoder || conn->display != display || READ_ONCE(conn->panel_dead) ||
	    conn->dpms_mode != DRM_MODE_DPMS_ON || conn->lp_mode != power ||
	    conn->last_panel_power_mode != power)
		return -ENODEV;
	master = READ_ONCE(to_sde_encoder_virt(conn->encoder)->cur_master);
	if (!master || master->connector != display->drm_conn ||
	    READ_ONCE(master->cont_splash_enabled) ||
	    READ_ONCE(master->enable_state) != SDE_ENC_ENABLED ||
	    READ_ONCE(master->intf_mode) != INTF_MODE_CMD)
		return -ENODEV;
	if (atomic_read(&display->clkrate_change_pending) ||
	    atomic_read(&master->pending_kickoff_cnt) ||
	    smp_load_acquire(&ctrl->dma_wait_queued))
		return -EBUSY;

	/* Never flush another writer's unfinished DMA batch with our first
	 * LASTCOMMAND. A detach can also invalidate the buffer mapping.
	 */
	if (!k9e_dma_complete(display) || ctrl->secure_mode || ctrl->esd_check_underway ||
	    !ctrl->tx_cmd_buf || ctrl->tx_cmd_buf != display->tx_cmd_buf ||
	    IS_ERR_OR_NULL(ctrl->vaddr) || !ctrl->cmd_buffer_iova)
		return -ENODEV;
	rc = dsi_panel_fod_off_locked(panel, power, req->session, req->expires);
	if (!rc && !k9e_dma_complete(display)) {
		panel->fod_hbm_enabled = true;
		panel->fod_hbm_dirty = true;
		return -EIO;
	}
	return rc;
}

int k9e_fod_off_apply(struct dsi_display *display, u64 session, u64 expires)
{
	const struct k9e_panel_write req = { .session = session, .expires = expires };

	return k9e_panel_apply(display, &req, k9e_fod_off_tx);
}
