# SPDX-License-Identifier: GPL-2.0-only
"""Check the compiled K9E panel overlay and exercise real callbacks without hardware."""
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from display_thermal import extract
from infrared import read_fdt, require
from panel_alpha import alpha_declarations


# Public Civi 1S dtbo.img at dec45d95, entry 8. No panel commands are executed.
COMMANDS = ("normal-white-1000nit", "hlpm-white-1000nit",
            "off-to-normal", "off-to-hlpm", "off-to-llpm")
DIGESTS = {
    60: (
        "c919b9e8b455553fa5a4dfd559590bb101656df50d7027f66e2ef4d25f9feffc",
        "ff585b868a8016a6cf317f0314d227d3146f6d09cd317fdf9a6086a0eedf7103",
        "cdfb4ba3adcab5534ac70031b1af6abf8bce146e96bfce3d41d79fa4496964f6",
        "c809b8282fa5b8597aa91724b08a8d5f0e4a64217cc828305e65a918ce0a7c50",
        "8693f76f174a054a1d3a7c13fcc9ffe19b58a999ae5c55dd22d807391143ed1d",
    ),
    120: (
        "09350b0c538ba118781c00243accc4d3d74527beffe0b1e20b9af66b6135bff1",
        "f8aa36859db52ecbacf036281ad283d1be2e141d85fb85d4d50e6645a6026786",
        "e049bf1fdb7c12c45b896b1c64f3919593dfcc77290f5699c63a6e2e71069f22",
        "b99bfdb64ddad476085af37f53dec67a2afc3cfe25de2c67c5eb815663ae8fdc",
        "8693f76f174a054a1d3a7c13fcc9ffe19b58a999ae5c55dd22d807391143ed1d",
    ),
}


def check_panel(nodes):
    require(nodes[""]["xiaomi,board-id"] == struct.pack(">II", 12, 0), "K9E board")
    panel, = [p for p, v in nodes.items() if v.get("mi,panel-id") == struct.pack(">Q", 0x4B394500420200)]
    config = nodes[panel]
    require(config["qcom,mdss-dsi-panel-name"] == b"xiaomi 42 02 0a cmd mode dsc dsi panel\0", panel)
    require(config["mi,local-hbm-enabled"] == b"", "local HBM disabled")
    require("mi,local-hbm-on-1000nit-51-index" not in config, "unexpected payload override")
    require(config["mi,local-hbm-off-to-normal-51-index"] == struct.pack(">I", 1), "OFF index")
    require("mi,aod-nolp-command-enabled" not in config, "unexpected AOD exit path")
    for prop, expected in (("dsi-bl-min-level", 3), ("dsi-bl-max-level", 4095),
                           ("brightness-max-level", 4095)):
        require(config["qcom,mdss-" + prop] == struct.pack(">I", expected), prop)
    for index, fps in enumerate((60, 120)):
        timing = nodes[f"{panel}/qcom,mdss-dsi-display-timings/timing@{index}"]
        for prop, value in (("framerate", fps), ("width", 1080), ("height", 2400)):
            require(timing["qcom,mdss-dsi-panel-" + prop] == struct.pack(">I", value), (fps, prop))
        for prop in ("qcom,mdss-dsi-nolp", "mi,mdss-dsi-doze-lbm", "mi,mdss-dsi-doze-hbm"):
            require(timing[prop + "-command"] and timing[prop + "-command-state"] == b"dsi_hs_mode\0",
                    (fps, prop))
        require(len(COMMANDS) == len(DIGESTS[fps]), "command digest count")
        for name, expected in zip(COMMANDS, DIGESTS[fps]):
            key = f"mi,mdss-dsi-local-hbm-{name}-command"
            require(hashlib.sha256(timing[key]).hexdigest() == expected, (fps, key))
            require(timing[key + "-state"] == b"dsi_hs_mode\0", (fps, key, "state"))
        data = timing["mi,mdss-dsi-local-hbm-off-to-normal-command"]
        second = 7 + int.from_bytes(data[5:7], "big")
        require(data[second + 5:second + 10] == b"\0\x03\x51\0\0", (fps, "0x51 placeholder"))


MOCK = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <sys/types.h>
#include <string.h>
#define PAGE_SIZE 4096
typedef unsigned char u8;
typedef uint32_t u32;
typedef uint64_t u64;
enum dsi_cmd_set_type {
    DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT,
    DSI_CMD_SET_MI_LOCAL_HBM_HLPM_WHITE_1000NIT,
    DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_HLPM,
    DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_NORMAL,
    DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_LLPM,
    DSI_CMD_SET_MI_DOZE_HBM,
    DSI_CMD_SET_MI_DOZE_LBM,
    DSI_CMD_SET_MI_DOZE_HBM_NOLP,
    DSI_CMD_SET_MI_DOZE_LBM_NOLP,
    DSI_CMD_SET_NOLP,
    DSI_CMD_SET_MAX
};
enum dsi_doze_mode_type { DSI_DOZE_MODE_NOLP, DSI_DOZE_MODE_LP_LBM, DSI_DOZE_MODE_LP_HBM };
enum { DSI_PRIMARY, DRM_MODE_CONNECTOR_DSI, MSM_ENC_TX_COMPLETE, MSM_ENC_VBLANK };
struct dsi_cmd_desc { struct { u8 *tx_buf; size_t tx_len; u8 type; } msg; };
struct dsi_panel_cmd_set { struct dsi_cmd_desc *cmds; u32 count; };
struct dsi_display_mode_priv_info {
    struct dsi_panel_cmd_set cmd_sets[DSI_CMD_SET_MAX];
    struct { struct { uint64_t dsc_panel_id; } config; } dsc;
    bool dsc_enabled;
};
struct dsi_display_mode {
    struct dsi_display_mode_priv_info *priv_info;
    struct { u32 refresh_rate; } timing;
};
struct ops { bool transfer; };
struct host { struct ops *ops; };
struct dsi_backlight_config { bool allow_bl_update; u32 real_bl_level, bl_max_level, unset_bl_level; };
struct dsi_panel {
    struct dsi_k9e_alpha k9e_alpha;
    struct { u32 normal, session; bool valid, selected, zero, uncertain, mode_uncertain; } k9e_aod;
    struct dsi_display_mode *cur_mode;
    struct host *host;
    int local_hbm_on_1000nit_51_index, local_hbm_off_to_normal_51_index;
    int panel_lock;
    enum dsi_doze_mode_type doze_mode_active, doze_mode_requested;
    bool aod_nolp_command_enabled;
    u64 k9e_fod_session, k9e_release_session;
    bool fod_hbm_enabled, fod_hbm_requested, fod_hbm_dirty, fod_ui, panel_initialized, k9e_icon_ready;
    int esd_recovery_pending;
    struct dsi_backlight_config bl_config;
};
struct device { struct dsi_display *data; };
struct device_attribute;
struct class { int id; };
struct boot_entry { struct dsi_display *disp; void *node; };
#define MAX_DSI_ACTIVE_DISPLAY 2
static struct boot_entry boot_displays[MAX_DSI_ACTIVE_DISPLAY];
static int dsi_boot_lock;
struct dsi_display {
    int display_selection_type;
    struct dsi_panel *panel;
    int display_lock;
    struct device *dev;
    struct class *class;
    const char *name;
    bool panel_node, fw;
    struct boot_entry *boot_disp;
};
struct sde_crtc_state {
    u64 k9e_fod_session;
    bool enable, active; unsigned int layers; bool k9e_frame_sent;
    int num_connectors; struct drm_connector *connectors[2];
};
struct drm_crtc { struct sde_crtc_state *state; bool num_mixers, needs_hw_reset; };
struct sde_connector_state { int property_state; struct drm_crtc *crtc; };
struct drm_atomic_state { struct drm_crtc *display; struct sde_crtc_state *next; struct drm_connector *included; };
#define for_each_new_crtc_in_state(st,c,next,i) \
    for ((i)=0,(c)=(st)->display,(next)=(st)->next; (i)<1; ++(i))
#define drm_atomic_get_new_connector_state(st,c) ((st)->included == (c))
#define drm_atomic_get_new_crtc_state(st,c) ((st)->display == (c) ? (st)->next : NULL)
#define drm_crtc_state sde_crtc_state
#define to_sde_crtc(x) (x)
#define to_sde_crtc_state(x) (x)
#define sde_crtc_get_property(s, prop) ((s)->layers)
#define BIT(n) (1U << (n))
struct drm_connector { struct sde_connector_state *state; int connector_type; };
enum { INTF_MODE_CMD, INTF_MODE_VIDEO, INTR_IDX_PINGPONG = 0, INTR_IDX_RDPTR = 1, SDE_ENC_ENABLED };
struct sde_encoder_phys {
    int pending_kickoff_cnt, vsync_cnt, intf_mode, enable_state;
    struct { int irq_idx; } irq[2];
    struct { bool wait_for_tx_complete; } ops;
};
struct sde_encoder_phys_cmd { struct sde_encoder_phys base; int pending_vblank_wq; };
struct sde_encoder_virt {
    int num_phys_encs;
    struct sde_encoder_phys *cur_master, *phys_cmd_encs[1], *phys_encs[1];
};
struct drm_encoder { struct sde_encoder_virt enc; struct dsi_panel *panel; };
#define to_sde_encoder_virt(d) (&(d)->enc)
#define container_of(p, type, field) ((type *)(p))
struct sde_connector {
    struct drm_connector base;
    struct drm_encoder *encoder;
    int connector_type, dpms_mode, lp_mode, last_panel_power_mode;
    int lock, colorspace_updated, bl_scale_dirty, unset_bl_level;
    struct { int property_lock; } property_info;
    struct { int (*set_power)(struct drm_connector *, int, void *); } ops;
    void *display;
};
enum { DRM_MODE_DPMS_ON, DRM_MODE_DPMS_STANDBY, DRM_MODE_DPMS_SUSPEND, DRM_MODE_DPMS_OFF };
enum { SDE_MODE_DPMS_ON, SDE_MODE_DPMS_STANDBY, SDE_MODE_DPMS_SUSPEND, SDE_MODE_DPMS_OFF, SDE_MODE_DPMS_LP1 };
enum { CONNECTOR_PROP_LP, CONNECTOR_PROP_HDR_METADATA };
static int pending_prop = -1, next_mode, calls, schedules, monitoring = 1;
static int pop_prop(void) { int idx = pending_prop; pending_prop = -1; return idx; }
#define msm_property_pop_dirty(info, props) pop_prop()
#define sde_connector_get_property(state, field) next_mode
#define to_sde_connector_state(s) (s)
#define _sde_connector_update_hdr_metadata(c, s) ((void)(s))
#define sde_connector_set_colorspace(c) assert(0)
#define _sde_connector_update_bl_scale(c) assert(0)
#define SDE_ERROR(...) ((void)0)
#define SDE_DEBUG(...) ((void)0)
#define SDE_EVT32(...) ((void)0)
#define sde_connector_schedule_status_work(connector, en) do { monitoring = (en); ++schedules; } while (0)
static int tx_result, transfers, notifications, wait_error, cancel, esd_on_transfer;
static enum dsi_cmd_set_type last, prev, fail_type = DSI_CMD_SET_MAX;
#define DSI_ERR(...) ((void)0)
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v, n) ((v) = (n))
#define atomic_read(p) (*(p))
#define mutex_lock(p) assert(++*(p) == 1)
#define mutex_unlock(p) assert(--*(p) == 0)
#define sysfs_notify(...) (++notifications)
#define to_sde_connector(c) ((struct sde_connector *)(c))
#define sde_encoder_wait_for_event(e, event) wait_frame((e)->panel, event)
#define KICKOFF_TIMEOUT_JIFFIES 84
#define wait_event_timeout(queue, condition, timeout) \
    (assert((timeout) == 84), (queue)++, wait_rdptr(drm_enc) == 0 && (condition))
#define dev_get_drvdata(d) ((d)->data)
#define sysfs_emit(buf, ...) snprintf(buf, 4096, __VA_ARGS__)
static struct class mock_class;
static struct device mock_dev;
static int fail, live, removed;
#define mi_get_disp_id(d) ((d)->display_selection_type)
#define IS_ERR(p) ((p) == (void *)-1)
#define class_create(owner, name) (fail == 1 ? (void *)-1 : (++live, &mock_class))
#define class_destroy(k) do { assert((k) == &mock_class); --live; } while (0)
#define device_create_with_groups(k, parent, n, data, groups, fmt, id) \
    ((id) != DSI_PRIMARY || fail == 2 ? (void *)-1 : &mock_dev)
static void device_unregister(struct device *dev) {
    assert(live && dev == &mock_dev && !dev->data->display_lock);
    removed++;
}
void dsi_panel_request_fod_hbm(struct dsi_panel *panel, bool status);
void dsi_panel_drop_released_fod(struct dsi_panel *panel);
void k9e_fod_contact(bool down);
static int repress, waits, release_on_event;
static struct drm_crtc *reset_while_waiting;
static int wait_frame(struct dsi_panel *p, int event) {
    assert(!p->panel_lock);
    waits++;
    if (release_on_event == event) k9e_fod_contact(false);
    if (cancel || event == repress)
        dsi_panel_request_fod_hbm(p, false);
    if (event == repress)
        dsi_panel_request_fod_hbm(p, true);
    if (reset_while_waiting)
        reset_while_waiting->needs_hw_reset = true;
    return event == wait_error ? -ETIMEDOUT : 0;
}
static int rdptr_missing, switch_encoder;
static int wait_rdptr(struct drm_encoder *e) {
    int rc = wait_frame(e->panel, MSM_ENC_VBLANK);
    if (!rc && !rdptr_missing)
        ++e->enc.cur_master->vsync_cnt;
    if (switch_encoder)
        e->enc.cur_master = NULL;
    return rc;
}
static int icon_changes, icon_value, events_lock, access_lock, up_in_tx, switch_on_icon_off;
static struct dsi_display *primary;
#define spin_lock_irqsave(m,f) do { (f) = 1; mutex_lock(m); } while (0)
#define spin_unlock_irqrestore(m,f) do { assert(f); mutex_unlock(m); \
    if (switch_on_icon_off && !icon_value) { \
        switch_on_icon_off = 0; k9e_fod_contact(false); k9e_fod_contact(true); \
    } } while (0)
#define MI_DISP_EVENT_FOD 2
#define IS_ERR_OR_NULL(p) (!(p) || IS_ERR(p))
#define pr_err(...) ((void)0)
struct work_struct { int queued; };
#define DECLARE_WORK(name,cb) struct work_struct name
#define schedule_work(w) do { assert(events_lock); (w)->queued=1; } while (0)
static void emit_locked(int event, int value) {
    assert(events_lock && primary && primary->panel->panel_lock);
    assert(event == MI_DISP_EVENT_FOD && (value == 0 || value == 3));
    assert(icon_value != value);
    icon_value = value;
    icon_changes++;
}
static int doze_events;
static void k9e_doze_event(struct dsi_panel *p) {
    assert(p->panel_lock && p->doze_mode_active == p->doze_mode_requested);
    doze_events++;
}
static int dsi_panel_tx_cmd_set(struct dsi_panel *p, enum dsi_cmd_set_type type) {
    assert(p->panel_lock);
    ++transfers;
    prev = last;
    last = type;
    if (up_in_tx) k9e_fod_contact(false);
    if (esd_on_transfer) p->esd_recovery_pending = 1;
    return type == fail_type ? -ETIMEDOUT : tx_result;
}
"""

CASES = r"""
static int dpms(struct drm_connector *c, int mode, void *disp) {
    struct dsi_panel *p = ((struct dsi_display *)disp)->panel;
    assert(!to_sde_connector(c)->lock);
    ++calls;
    mutex_lock(&p->panel_lock);
    int rc = dsi_panel_request_doze_power(p, mode == SDE_MODE_DPMS_LP1);
    mutex_unlock(&p->panel_lock);
    return rc;
}

static int request_doze(struct dsi_panel *p, bool status) {
    mutex_lock(&p->panel_lock);
    int rc = dsi_panel_set_doze_status(p, status);
    mutex_unlock(&p->panel_lock);
    return rc;
}

int main(void) {
    struct dsi_display_mode_priv_info info = {0};
    struct dsi_display_mode mode = { .priv_info = &info };
    struct ops ops = { true };
    struct host host = { &ops };
    struct dsi_panel p = { .host = &host, .cur_mode = &mode,
        .local_hbm_on_1000nit_51_index = -1, .local_hbm_off_to_normal_51_index = -1 };
    struct dsi_display display = { .display_selection_type = DSI_PRIMARY, .panel = &p };
    struct sde_encoder_phys_cmd cmd_phys = {
        .base = { .enable_state = SDE_ENC_ENABLED, .ops.wait_for_tx_complete = true }
    };
    struct drm_encoder encoder = { .enc = {
        .num_phys_encs = 1, .cur_master = &cmd_phys.base,
        .phys_cmd_encs = { &cmd_phys.base }, .phys_encs = { &cmd_phys.base }
    }, .panel = &p };
    struct sde_connector bridge = { .encoder=&encoder, .connector_type = DRM_MODE_CONNECTOR_DSI,
        .display = &display, .ops.set_power = dpms };
#define conn bridge.base
    char text[4096];
    primary = &display;
    mock_dev.data = &display;
    for (fail = 1; fail <= 2; ++fail) {
        dsi_mi_display_init(&display);
        dsi_mi_display_deinit(&display);
        assert(!display.dev && !display.class && !live && !removed);
    }
    fail = 0;
    dsi_mi_display_init(&display);
    assert(panel_info_show(display.dev, NULL, text) == -ENODATA);
    display.panel_node = true;
    display.name = "qcom,mdss_dsi_k9e_42_02_0a_dsc_cmd";
    assert(panel_info_show(display.dev, NULL, text) > 0);
    assert(!strcmp(text, "panel_name=mdss_dsi_k9e_42_02_0a_dsc_cmd\n"));
    display.name = "other_panel";
    assert(panel_info_show(display.dev, NULL, text) > 0 && !strcmp(text, "panel_name=other_panel\n"));
    mode.timing.refresh_rate = 0;
    assert(dynamic_fps_show(display.dev, NULL, text) == 5 && !strcmp(text, "null\n"));
    mode.timing.refresh_rate = 60;
    assert(dynamic_fps_show(display.dev, NULL, text) == 3 && !strcmp(text, "60\n"));
    mode.timing.refresh_rate = 120;
    assert(dynamic_fps_show(display.dev, NULL, text) == 4 && !strcmp(text, "120\n"));
    dsi_mi_display_deinit(&display);
    dsi_mi_display_init(&display);
    dsi_mi_display_deinit(&display);
    assert(!display.dev && !display.class && !live && removed == 2);
    struct dsi_display other = { .fw = true, .boot_disp = &boot_displays[1] };
    void *devices[2] = {0};
    display.boot_disp = &boot_displays[0];
    boot_displays[0] = (struct boot_entry){ &display, &display };
    boot_displays[1] = (struct boot_entry){ &other, &other };
    assert(dsi_display_get_num_of_displays() == 2);
    assert(dsi_display_get_active_displays(devices, 1) == 1);
    assert(devices[0] == &display && !devices[1]);
    dsi_display_unpublish(&display);
    assert(!boot_displays[0].node && dsi_display_get_num_of_displays() == 1);
    boot_displays[0].disp = &other;
    dsi_display_unpublish(&display);
    assert(boot_displays[0].disp == &other && !dsi_boot_lock);
    p.bl_config.allow_bl_update = p.panel_initialized = true;
    p.bl_config.real_bl_level = 20;
    u8 aod[] = {0x51, 0, 20};
    struct dsi_cmd_desc aod_cmd = { .msg = { aod, sizeof(aod) } };
    info.cmd_sets[DSI_CMD_SET_MI_DOZE_LBM] = (struct dsi_panel_cmd_set){ &aod_cmd, 1 };
    info.cmd_sets[DSI_CMD_SET_NOLP] = (struct dsi_panel_cmd_set){ &aod_cmd, 1 };
    next_mode = SDE_MODE_DPMS_LP1;
    pending_prop = CONNECTOR_PROP_LP;
    fail_type = DSI_CMD_SET_MI_DOZE_LBM;
    assert(_sde_connector_update_dirty_properties(&conn) == -ETIMEDOUT);
    assert(!schedules && monitoring && bridge.last_panel_power_mode == SDE_MODE_DPMS_ON);
    assert(p.doze_mode_requested == DSI_DOZE_MODE_NOLP && calls == 1);
    next_mode = SDE_MODE_DPMS_ON;
    pending_prop = CONNECTOR_PROP_LP;
    assert(!_sde_connector_update_dirty_properties(&conn) && calls == 1);
    assert(dsi_panel_is_fod_hbm_applied(&p) && monitoring);
    next_mode = SDE_MODE_DPMS_LP1;
    pending_prop = CONNECTOR_PROP_LP;
    assert(_sde_connector_update_dirty_properties(&conn) == -ETIMEDOUT);
    fail_type = DSI_CMD_SET_MAX;
    assert(!_sde_connector_update_dirty_properties(&conn) && calls == 3);
    assert(bridge.last_panel_power_mode == SDE_MODE_DPMS_LP1 && !monitoring);
    next_mode = SDE_MODE_DPMS_ON;
    pending_prop = CONNECTOR_PROP_LP;
    assert(!_sde_connector_update_dirty_properties(&conn) && calls == 4 && monitoring);
    assert(!bridge.lock && !bridge.property_info.property_lock && !p.panel_lock);
    transfers = p.bl_config.real_bl_level = 0;
    p.bl_config.allow_bl_update = p.panel_initialized = false;
    struct sde_crtc_state frame = { .enable=true, .active=true, .layers=1, .k9e_frame_sent=true };
    struct drm_crtc crtc = { .state=&frame, .num_mixers=true };
    struct sde_connector_state current = { .crtc=&crtc };
    conn.state = &current;
    conn.connector_type = DRM_MODE_CONNECTOR_DSI;
    frame.connectors[0] = &conn;
    frame.num_connectors = 1;
    struct drm_atomic_state atomic = { .display=&crtc, .next=&frame, .included=&conn };
    u8 bytes[] = { 0x51, 7, 0xff };
    struct dsi_cmd_desc cmd = { .msg = { bytes, sizeof(bytes) } };
    dsi_panel_request_fod_hbm(&p, true);
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EINVAL);
    p.bl_config.allow_bl_update = true;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EAGAIN && !transfers);
    p.panel_initialized = true;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EOPNOTSUPP);
    for (int i = 0; i < DSI_CMD_SET_MAX; i++)
        info.cmd_sets[i] = (struct dsi_panel_cmd_set){ &cmd, 1 };
    p.local_hbm_on_1000nit_51_index = 0;
    cmd.msg.tx_len = 2;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EINVAL && !transfers);
    cmd.msg.tx_len = 3;
    p.local_hbm_on_1000nit_51_index = -1;
    p.esd_recovery_pending = 1;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EAGAIN && !transfers);
    p.esd_recovery_pending = 0;
    esd_on_transfer = 1;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EAGAIN && !p.fod_hbm_enabled);
    p.esd_recovery_pending = esd_on_transfer = 0;
    tx_result = -EIO;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EIO && !p.fod_hbm_enabled);
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && !notifications && bytes[1] == 7 && bytes[2] == 0xff);
    /* A partial ON transfer followed by cancellation still requires OFF. */
    dsi_panel_request_fod_hbm(&p, false);
    assert(p.fod_hbm_dirty && !dsi_panel_is_fod_hbm_applied(&p));
    u8 restore[] = {0x51, 0, 0};
    struct dsi_cmd_desc off[2] = { cmd, { .msg = { restore, sizeof(restore) } } };
    info.cmd_sets[DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_NORMAL] = (struct dsi_panel_cmd_set){ off, 2 };
    p.local_hbm_off_to_normal_51_index = 2;
    p.bl_config.bl_max_level = 4095;
    p.bl_config.real_bl_level = 0xabc;
    int prior = transfers;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EINVAL && prior == transfers);
    p.local_hbm_off_to_normal_51_index = 1;
    restore[0] = 0x53;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EINVAL && prior == transfers);
    restore[0] = 0x51;
    off[1].msg.tx_len = 2;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -EINVAL && prior == transfers);
    off[1].msg.tx_len = 3;
    tx_result = 0;
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(last == DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_NORMAL && !p.fod_hbm_dirty);
    assert(restore[1] == 0x0a && restore[2] == 0xbc && bytes[1] == 7);
    /* A queue blocked on a fence must not arm a later press. */
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    dsi_panel_request_fod_hbm(&p, false);
    dsi_panel_request_fod_hbm(&p, true);
    prior = transfers;
    sde_connector_fod_pre_kickoff(&conn);
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_hbm_enabled && !p.fod_ui && prior == transfers);
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(p.fod_hbm_enabled && last == DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT);
    p.esd_recovery_pending = 1;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui);
    p.esd_recovery_pending = 0;
    cmd_phys.base.irq[INTR_IDX_RDPTR].irq_idx = -EINVAL;
    int old_waits = waits;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(waits == old_waits && !p.fod_ui);
    cmd_phys.base.irq[INTR_IDX_RDPTR].irq_idx = 8;
    cmd_phys.base.irq[INTR_IDX_PINGPONG].irq_idx = -EINVAL;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(waits == old_waits && !p.fod_ui);
    cmd_phys.base.irq[INTR_IDX_PINGPONG].irq_idx = 33;
    encoder.enc.phys_cmd_encs[0] = NULL;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(waits == old_waits && !p.fod_ui);
    encoder.enc.phys_cmd_encs[0] = &cmd_phys.base;
    cmd_phys.base.pending_kickoff_cnt = 1;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && !cmd_phys.pending_vblank_wq);
    cmd_phys.base.pending_kickoff_cnt = 0;
    rdptr_missing = 1;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && cmd_phys.pending_vblank_wq == 1);
    rdptr_missing = 0;
    switch_encoder = 1;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && !encoder.enc.cur_master && !notifications);
    switch_encoder = 0;
    encoder.enc.cur_master = &cmd_phys.base;
    wait_error = MSM_ENC_TX_COMPLETE;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui);
    wait_error = MSM_ENC_VBLANK;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui);
    wait_error = 0;
    cancel = true;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && !notifications);
    cancel = false;
    dsi_panel_request_fod_hbm(&p, true);
    frame.layers = 2;
    int completed = waits;
    /* The frame was prepared before a cancellation and another ON. */
    sde_connector_fod_pre_kickoff(&conn);
    assert(frame.k9e_fod_session != p.k9e_fod_session);
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(waits == completed && !p.fod_ui && !p.k9e_icon_ready);
    for (repress = MSM_ENC_TX_COMPLETE; repress <= MSM_ENC_VBLANK; ++repress) {
        sde_connector_fod_snapshot(&conn, &frame);
        sde_connector_fod_pre_kickoff(&conn);
        assert(frame.k9e_fod_session == p.k9e_fod_session);
        sde_connector_fod_post_kickoff(&conn, &atomic, true);
        assert(!p.fod_ui && !notifications && !icon_changes);
        assert(frame.k9e_fod_session != p.k9e_fod_session);
    }
    repress = 0;
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    struct drm_atomic_state unrelated = {0};
    sde_connector_fod_post_kickoff(&conn, &unrelated, true);
    assert(!p.fod_ui && !notifications && !icon_changes);
    struct sde_crtc_state replaced = frame;
    crtc.state = &replaced;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && !notifications && !icon_changes);
    crtc.state = &frame;
    reset_while_waiting = &crtc;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && !notifications && !icon_changes);
    reset_while_waiting = NULL;
    crtc.needs_hw_reset = false;
    frame.k9e_frame_sent = false;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && !notifications && !icon_changes);
    frame.k9e_frame_sent = true;
    frame.layers = 1;
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(p.fod_ui && notifications == 1 && !p.k9e_icon_ready && !icon_changes);
    frame.layers = 2;
    frame.enable = false;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    frame.enable = true;
    sde_connector_fod_post_kickoff(&conn, &atomic, false);
    frame.k9e_frame_sent = false;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!icon_changes);
    frame.k9e_frame_sent = true;
    crtc.needs_hw_reset = true;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    crtc.needs_hw_reset = false;
    wait_error = MSM_ENC_VBLANK;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!icon_changes);
    wait_error = 0;
    sde_kms_k9e_crtc_events(&atomic);
    assert(!icon_changes);
    atomic.included = NULL;
    frame.enable = false;
    sde_kms_k9e_crtc_events(&atomic);
    assert(!icon_changes);
    frame.enable = true;
    sde_kms_k9e_crtc_events(&atomic);
    sde_kms_k9e_crtc_events(&atomic);
    assert(p.k9e_icon_ready && icon_changes == 1 && notifications == 1);
    /* Failure after atomic check but before connector preparation. */
    frame.k9e_fod_session = 0;
    sde_connector_fod_snapshot(&conn, &frame);
    frame.k9e_frame_sent = false;
    sde_connector_fod_post_kickoff(&conn, &atomic, false);
    assert(!p.k9e_icon_ready && icon_changes == 2 && notifications == 1);
    frame.k9e_frame_sent = true;
    frame.layers = 4;
    sde_kms_k9e_crtc_events(&atomic);
    assert(!p.k9e_icon_ready && icon_changes == 2 && notifications == 1);
    frame.layers = 2;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(p.k9e_icon_ready && icon_changes == 3);
    dsi_panel_request_fod_hbm(&p, false);
    dsi_panel_request_fod_hbm(&p, false);
    assert(!p.fod_ui && !p.k9e_icon_ready && notifications == 2 && icon_changes == 4);
    assert(p.fod_hbm_enabled && !p.fod_hbm_requested);
    tx_result = -EIO;
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(p.fod_hbm_enabled && p.fod_hbm_dirty && !p.fod_ui && notifications == 2);
    assert(!p.k9e_icon_ready && icon_changes == 4);
    tx_result = 0;
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(!p.fod_hbm_dirty && last == DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT);
    wait_error = MSM_ENC_VBLANK;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && notifications == 2);
    wait_error = 0;
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(p.fod_ui && notifications == 3);
    dsi_panel_request_fod_hbm(&p, false);
    p.bl_config.bl_max_level = 2047;
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(!p.fod_ui && notifications == 4 && last == DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_NORMAL);
    assert(restore[1] == 7 && restore[2] == 0xff);
    p.bl_config.bl_max_level = 65535;
    assert(!dsi_panel_update_cmd_reg51(&p, last, 0x1000) && restore[1] == 0xf && restore[2] == 0xff);
    assert(!dsi_panel_update_cmd_reg51(&p, last, 0) && !restore[1] && !restore[2]);
    p.bl_config.real_bl_level = 20;
    int first_doze = doze_events;
    assert(!request_doze(&p, true) && p.doze_mode_active == DSI_DOZE_MODE_LP_LBM);
    assert(doze_events == first_doze + 1);
    p.k9e_aod.selected = true;
    p.bl_config.real_bl_level = 300;
    assert(!request_doze(&p, true) && p.doze_mode_active == DSI_DOZE_MODE_LP_LBM);
    p.bl_config.real_bl_level = 20;
    assert(last == DSI_CMD_SET_MI_DOZE_LBM);
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(last == DSI_CMD_SET_MI_LOCAL_HBM_HLPM_WHITE_1000NIT);
    prior = transfers;
    assert(!request_doze(&p, false) && transfers == prior);
    assert(p.doze_mode_requested == DSI_DOZE_MODE_NOLP && p.doze_mode_active == DSI_DOZE_MODE_LP_LBM);
    dsi_panel_request_fod_hbm(&p, false);
    p.k9e_aod.zero = true;
    p.k9e_alpha.valid = true;
    int events_before_exit = doze_events;
    u32 previous_session = p.k9e_aod.session;
    fail_type = DSI_CMD_SET_NOLP;
    assert(dsi_panel_apply_requested_fod_hbm(&p, p.k9e_fod_session) == -ETIMEDOUT);
    assert(prev == DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_LLPM && last == DSI_CMD_SET_NOLP);
    assert(p.k9e_aod.mode_uncertain && previous_session != p.k9e_aod.session);
    assert(events_before_exit == doze_events);
    assert(!p.fod_hbm_enabled && !p.fod_hbm_dirty && !dsi_panel_is_fod_hbm_applied(&p));
    assert(p.doze_mode_active == DSI_DOZE_MODE_LP_LBM);
    fail_type = DSI_CMD_SET_MAX;
    prior = transfers;
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(last == DSI_CMD_SET_NOLP && transfers == prior + 1);
    assert(!p.k9e_aod.mode_uncertain && !p.k9e_aod.selected && doze_events==events_before_exit+1);
    p.k9e_alpha.valid = false;
    assert(p.doze_mode_active == DSI_DOZE_MODE_NOLP && dsi_panel_is_fod_hbm_applied(&p));
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    p.bl_config.real_bl_level = 245;
    assert(!request_doze(&p, true) && p.doze_mode_active == DSI_DOZE_MODE_NOLP);
    dsi_panel_request_fod_hbm(&p, false);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(prev == DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_NORMAL && last == DSI_CMD_SET_MI_DOZE_HBM);
    assert(p.doze_mode_active == DSI_DOZE_MODE_LP_HBM);
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(last == DSI_CMD_SET_MI_LOCAL_HBM_HLPM_WHITE_1000NIT);
    dsi_panel_request_fod_hbm(&p, false);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(last == DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_HLPM && !p.panel_lock);
    info.cmd_sets[DSI_CMD_SET_NOLP].count = 0;
    assert(request_doze(&p, false) == -EOPNOTSUPP);
    assert(p.doze_mode_active == DSI_DOZE_MODE_LP_HBM);
    info.cmd_sets[DSI_CMD_SET_NOLP].count = 1;
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(prev == DSI_CMD_SET_NOLP && last == DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT);

    /* The touch IRQ may only expire an existing request. It never drives DSI. */
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(p.fod_ui && icon_value == 3);
    prior = transfers;
    k9e_fod_contact(false);
    assert(!contact_release.queued);
    k9e_fod_contact(true);
    k9e_fod_contact(true);
    k9e_fod_contact(false);
    k9e_fod_contact(false);
    assert(contact_release.queued && p.fod_hbm_enabled && k9e_fod_released(&p));
    assert(sysfs_fod_ui_read(&mock_dev, NULL, text)==2 && !strcmp(text,"0\n"));
    contact_release.queued = 0;
    contact_release_worker(&contact_release);
    assert(!p.fod_hbm_requested && !p.fod_ui && !icon_value && !access_lock && !events_lock);
    assert(p.fod_hbm_enabled && prior == transfers);
    sde_connector_fod_pre_kickoff(&conn);
    assert(!p.fod_hbm_enabled && !p.fod_hbm_dirty);
    prior = transfers;
    k9e_fod_contact(true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    assert(prior == transfers && !p.fod_hbm_requested && !p.fod_ui);
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    k9e_fod_contact(false);
    sde_connector_fod_pre_kickoff(&conn);
    assert(prior == transfers && !p.fod_hbm_requested && !p.fod_hbm_enabled);

    for (release_on_event = MSM_ENC_TX_COMPLETE; release_on_event <= MSM_ENC_VBLANK;
         release_on_event++) {
        k9e_fod_contact(true);
        dsi_panel_request_fod_hbm(&p, true);
        sde_connector_fod_snapshot(&conn, &frame);
        sde_connector_fod_pre_kickoff(&conn);
        assert(p.fod_hbm_enabled);
        sde_connector_fod_post_kickoff(&conn, &atomic, true);
        assert(!p.fod_ui && !icon_value && contact_release.queued && k9e_fod_released(&p));
    }
    release_on_event = 0;
    /* A late worker must not revoke a new request or re-use the old frame. */
    k9e_fod_contact(true);
    dsi_panel_request_fod_hbm(&p, true);
    contact_release.queued = 0;
    contact_release_worker(&contact_release);
    assert(p.fod_hbm_requested && !k9e_fod_released(&p));
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_ui && !icon_value);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(p.fod_ui && icon_value == 3);
    k9e_fod_contact(false);
    dsi_panel_request_fod_hbm(&p, true);
    assert(p.fod_hbm_requested && !p.fod_ui && !icon_value);
    contact_release.queued = 0;
    contact_release_worker(&contact_release);
    k9e_fod_contact(true);
    dsi_panel_request_fod_hbm(&p, false);
    dsi_panel_request_fod_hbm(&p, true);
    k9e_fod_contact(false);
    assert(!contact_release.queued && !k9e_fod_released(&p) && !contact_down);
    k9e_fod_contact(true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(icon_value == 3);
    switch_on_icon_off = 1;
    dsi_panel_request_fod_hbm(&p, false);
    assert(!switch_on_icon_off && !icon_value && contact_down);
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(p.fod_ui && icon_value == 3);
    k9e_fod_contact(false);
    contact_release.queued = 0;
    contact_release_worker(&contact_release);
    assert(!p.fod_hbm_requested && !p.fod_ui && !icon_value);
    sde_connector_fod_pre_kickoff(&conn);
    assert(!p.fod_hbm_enabled);

    /* An in-flight transfer cannot be recalled. OFF uses the next frame. */
    up_in_tx = 1;
    k9e_fod_contact(true);
    dsi_panel_request_fod_hbm(&p, true);
    sde_connector_fod_snapshot(&conn, &frame);
    sde_connector_fod_pre_kickoff(&conn);
    up_in_tx = 0;
    contact_release_worker(&contact_release);
    sde_connector_fod_post_kickoff(&conn, &atomic, true);
    assert(!p.fod_hbm_requested && p.fod_hbm_enabled && !p.fod_ui && !icon_value);
    sde_connector_fod_pre_kickoff(&conn);
    assert(!p.fod_hbm_enabled && !p.fod_hbm_dirty);
    k9e_fod_contact(true);
    k9e_forget_contact(&p, true);
    assert(!contact_down);
    primary = NULL;
    k9e_fod_contact(true);
    contact_release_worker(&contact_release);
    assert(!contact_down && !events_lock && !access_lock);
    return 0;
}
"""


def check_callbacks(root):
    panel = (root / "techpack/display/msm/dsi/dsi_panel.c").read_text()
    connector = (root / "techpack/display/msm/sde/sde_connector.c").read_text()
    display = (root / "techpack/display/msm/dsi/dsi_display.c").read_text()
    code = MOCK.replace("struct dsi_panel {", alpha_declarations(root) + "struct dsi_panel {")
    features = (root / "techpack/display/msm/mi_disp/k9e_display.c").read_text()
    panel_h = (root / "techpack/display/msm/dsi/dsi_panel.h").read_text()
    code += extract(panel_h, r"^static inline bool k9e_fod_released\(.*?^\}")
    code += extract(features, r"^void k9e_update_icon\(.*?^\}")
    code += features[features.index("static bool contact_down;"):features.index("EXPORT_SYMBOL_GPL(k9e_fod_contact)")]
    code += extract(panel, r"^static ssize_t sysfs_fod_ui_read\(.*?^\}")
    for name in ("dsi_display_get_fps", "panel_info_show", "dynamic_fps_show",
                 "dsi_mi_display_init", "dsi_mi_display_deinit", "dsi_display_unpublish",
                 "dsi_display_get_num_of_displays", "dsi_display_get_active_displays"):
        code += extract(display, rf"^(?:static )?(?:int|ssize_t|void) {name}\(.*?^\}}")
    for name in ("update_doze", "set_doze_status", "request_doze_power", "update_cmd_reg51",
                 "update_k9e_alpha", "set_fod_hbm", "expire_fod", "is_fod_hbm_applied",
                 "withdraw_fod_ui", "drop_released_fod",
                 "request_fod_hbm", "apply_requested_fod_hbm", "set_fod_ui"):
        code += extract(panel, rf"^(?:static )?(?:int|void|bool) dsi_panel_{name}\(.*?^\}}")
    encoder = (root / "techpack/display/msm/sde/sde_encoder.c").read_text()
    code += extract(encoder, r"^static bool sde_k9e_sync_active\(.*?^\}")
    code += extract(encoder, r"^bool sde_encoder_wait_for_k9e_frame\(.*?^\}")
    code += extract(connector, r"^static bool sde_k9e_frame_ready\(.*?^\}")
    crtc = (root / "techpack/display/msm/sde/sde_crtc.c").read_text()
    check = extract(crtc, r"^static int sde_crtc_atomic_check\(.*?^\}")
    assert "sde_connector_fod_snapshot(conn, state);" in check
    code += extract(connector, r"^void sde_connector_fod_snapshot\(.*?^\}")
    for when in ("pre", "post"):
        code += extract(connector, rf"^void sde_connector_fod_{when}_kickoff\(.*?^\}}")
    kms = (root / "techpack/display/msm/sde/sde_kms.c").read_text()
    code += extract(kms, r"^static void sde_kms_k9e_crtc_events\(.*?^\}")
    for name in ("power_locked", "dirty_properties"):
        code += extract(connector, rf"^static int _sde_connector_update_{name}\(.*?^\}}")
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / ("test.exe" if os.name == "nt" else "test")
        subprocess.run([os.getenv("HOSTCC", "gcc"), "-std=gnu11", "-O2", "-Wall",
                        "-Werror", "-x", "c", "-", "-o", str(exe)],
                       input=(code + CASES).encode(), cwd=work, check=True)
        subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    check_panel(read_fdt(Path(sys.argv[2]) / "arch/arm64/boot/dts/vendor/qcom/zijin-sm7325-overlay.dtbo"))
    check_callbacks(Path(sys.argv[1]))
    print("K9E panel: 60/120 Hz, ten local HBM sets, doze replay, FOD request/frame pairing and host callback checks passed")
