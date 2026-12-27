/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef ZIJIN_K9E_DISPLAY_H
#define ZIJIN_K9E_DISPLAY_H

#include <linux/mutex.h>

struct dsi_display;
struct dsi_panel;
struct drm_device;

static inline bool k9e_aod_lock(struct mutex *lock, bool nonblock)
{
	if (nonblock)
		return mutex_trylock(lock);
	mutex_lock(lock);
	return true;
}

int k9e_aod_apply(struct dsi_display *display, u32 value, u32 session, u64 expires);
int k9e_fod_off_apply(struct dsi_display *display, u64 session, u64 expires);
void k9e_queue_fod_off(struct dsi_panel *panel);
void k9e_stop_fod_off(struct drm_device *dev);
void k9e_display_bind(struct dsi_display *display);
void k9e_display_unbind(struct dsi_display *display);
void k9e_backlight_event(struct dsi_display *display, u32 value);
void k9e_power_event(struct dsi_display *display, u32 value);
void k9e_fps_event(struct dsi_display *display, u32 value);
void k9e_doze_event(struct dsi_panel *panel);
void k9e_update_icon(struct dsi_panel *panel, bool visible);
void k9e_forget_contact(struct dsi_panel *panel, bool reset);
int dsi_display_get_fps(struct dsi_display *display, u32 *fps);

#endif
