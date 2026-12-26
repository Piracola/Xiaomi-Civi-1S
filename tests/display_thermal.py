# SPDX-License-Identifier: GPL-2.0-only
"""Compile the patched kernel callbacks on the host with mock hardware."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def extract(source, pattern):
    match = re.search(pattern, source, re.M | re.S)
    if not match:
        raise ValueError(f"kernel source did not match {pattern}")
    return match.group(0) + "\n"


def callbacks(root):
    sde = (root / "techpack/display/msm/sde/sde_connector.c").read_text()
    thermal = (root / "drivers/thermal/thermal_core.c").read_text()
    for name in ("boost_buf", "board_sensor_temp", "board_sensor_second_temp"):
        yield extract(thermal, rf"^static char {name}\[\d+\];")
    for name in ("message", "boost", "board_sensor_temp", "board_sensor_second_temp"):
        for op in ("show", "store"):
            yield extract(thermal, rf"^static ssize_t\s+thermal_{name}_{op}\(.*?^\}}")
    for name in ("static int sde_backlight_device_update_status",
                 "void sde_connector_helper_bridge_enable",
                 "void sde_connector_helper_bridge_disable"):
        yield extract(sde, rf"^{name}\(.*?^\}}")


MOCK = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
struct device;
struct device_attribute;
static int thermal_message_lock;
#define mutex_lock(p) assert(++*(p) == 1)
#define mutex_unlock(p) assert(--*(p) == 0)
#define sysfs_emit(p, ...) snprintf(p, 4096, __VA_ARGS__)

typedef uint32_t u32;
typedef unsigned char u8;
enum { DRM_MODE_CONNECTOR_DSI = 1, DRM_MODE_CONNECTOR_eDP };
enum { FB_BLANK_UNBLANK, FB_BLANK_POWERDOWN };
enum { BL_CORE_FBBLANK = 1, BL_CORE_SUSPENDED = 2 };
enum { BL_UPDATE_DELAY_UNTIL_FIRST_FRAME = 1, DRM_EVENT_SYS_BACKLIGHT };
struct backlight_device {
    struct { int brightness, power, state; } props;
    struct sde_connector *conn;
};
struct drm_connector { struct { int id; } base; void *dev; };
struct drm_event { int type, length; };
struct config {
    u32 bl_min_level, bl_max_level, brightness_max_level, unset_bl_level;
    bool allow_bl_update;
    int bl_update;
};
struct dsi_panel { struct config bl_config; };
struct dsi_display { struct dsi_panel *panel; bool poms_pending; };
struct dp_panel { struct config bl_config; };
struct sde_connector {
    struct drm_connector base;
    int connector_type;
    void *display, *drv_panel;
    unsigned long thermal_max_brightness;
    bool allow_bl_update, panel_dead;
    u32 unset_bl_level;
    struct { int (*set_backlight)(struct drm_connector *, void *, u32); } ops;
    struct backlight_device *bl_device;
};
struct sde_kms { int locked; };
struct sde_vm_ops { bool (*vm_owns_hw)(struct sde_kms *); };
static struct sde_kms kms;
static struct sde_vm_ops vm;
static int writes, level, frames, notify, feature_bl = -1;
static void k9e_backlight_event(void *display, u32 value) {
    assert(display && kms.locked && writes);
    feature_bl = value;
}
static int write_level(struct drm_connector *c, void *d, u32 val) {
    assert(kms.locked && c && d);
    writes++;
    level = val;
    return 0;
}
static bool no_access(struct sde_kms *k) { return false; }
#define SDE_ERROR(...) ((void)0)
#define SDE_DEBUG(...) ((void)0)
#define SDE_EVT32(...) ((void)0)
#define bl_get_data(b) ((b)->conn)
#define to_sde_connector(c) ((struct sde_connector *)(c))
#define _sde_connector_get_kms(c) (&kms)
#define sde_vm_lock(k) mutex_lock(&(k)->locked)
#define sde_vm_unlock(k) mutex_unlock(&(k)->locked)
#define sde_vm_get_ops(k) (&vm)
#define sde_in_trusted_vm(k) ((k) == NULL)
#define _sde_connector_update_dirty_properties(c) 0
#define sde_connector_schedule_status_work(...) ((void)0)
#define sde_encoder_wait_for_event(...) (++frames)
#define backlight_update_status(b) sde_backlight_device_update_status(b)
#define msm_mode_object_event_notify(a,b,e,p) ((void)(e), notify = *(int *)(p))
#define DIV_ROUND_CLOSEST(x,y) (((x) + (y)/2) / (y))
#define mult_frac(x,y,z) ((uint64_t)(x) * (y) / (z))
"""

CHECKS = r"""
static void check_text(
    ssize_t (*store)(struct device *, struct device_attribute *, const char *, size_t),
    ssize_t (*show)(struct device *, struct device_attribute *, char *)) {
    char out[4096], input[4096];
    memset(input, 'A', sizeof(input));
    memcpy(input, "50%\n", 4);
    assert(show(NULL, NULL, out) == 0);
    assert(store(NULL, NULL, input, 4) == 4);
    assert(show(NULL, NULL, out) == 4 && !strcmp(out, "50%\n"));
    assert(store(NULL, NULL, input, 127) == 127);
    assert(store(NULL, NULL, input, 128) == -E2BIG);
    assert(store(NULL, NULL, input, sizeof(input)) == -E2BIG);
    assert(show(NULL, NULL, out) == 127 && !memcmp(out, input, 127) && !out[127]);
    assert(store(NULL, NULL, input, 0) == 0 && !show(NULL, NULL, out));
    assert(!thermal_message_lock);
}

int main(void) {
    check_text(thermal_boost_store, thermal_boost_show);
    check_text(thermal_board_sensor_temp_store, thermal_board_sensor_temp_show);
    check_text(thermal_board_sensor_second_temp_store, thermal_board_sensor_second_temp_show);

    /* K9E DCS panel limits from display/yupik-sde-display-idp.dtsi. */
    struct dsi_panel panel = { .bl_config = { .bl_min_level = 3, .bl_max_level = 4095,
        .brightness_max_level = 4095, .bl_update = BL_UPDATE_DELAY_UNTIL_FIRST_FRAME } };
    struct dsi_display display = { .panel = &panel };
    struct sde_connector c = { .display = &display, .connector_type = DRM_MODE_CONNECTOR_DSI,
        .thermal_max_brightness = 4095, .ops.set_backlight = write_level };
    struct backlight_device b = { .conn = &c, .props.brightness = 4095 };
    c.bl_device = &b;
    assert(!sde_backlight_device_update_status(&b));
    assert(panel.bl_config.unset_bl_level == 4095 && !writes);
    sde_connector_helper_bridge_enable(&c.base);
    assert(frames == 1 && level == 4095 && writes == 1 && !panel.bl_config.unset_bl_level);
    for (int i = 0; i <= 4095; ++i) {
        b.props.brightness = i;
        assert(!sde_backlight_device_update_status(&b));
        assert(level == (i ? 3 + ((i - 1) * 4092 + 2047) / 4094 : 0));
    }
    c.thermal_max_brightness = 1;
    assert(!sde_backlight_device_update_status(&b) && level == 3 && notify == 1);
    assert(feature_bl == 1);
    sde_connector_helper_bridge_disable(&c.base);
    assert(!level && !panel.bl_config.allow_bl_update && !feature_bl);
    b.props.power = b.props.state = 0;
    panel.bl_config.brightness_max_level = 1;
    assert(sde_backlight_device_update_status(&b) == -EINVAL);
    display.panel = NULL;
    assert(sde_backlight_device_update_status(&b) == -EINVAL);

    struct dp_panel dp = { .bl_config = { .bl_max_level = 4096, .brightness_max_level = 256 } };
    c.connector_type = DRM_MODE_CONNECTOR_eDP;
    c.display = &dp;
    c.thermal_max_brightness = 128;
    assert(sde_backlight_device_update_status(&b) == -ENODEV);
    c.drv_panel = &dp;
    assert(!sde_backlight_device_update_status(&b) && c.unset_bl_level == 2048);
    sde_connector_helper_bridge_enable(&c.base);
    assert(frames == 1 && level == 2048 && notify == 128 && !c.unset_bl_level);
    assert(!feature_bl);
    vm.vm_owns_hw = no_access;
    int before = writes;
    assert(!sde_backlight_device_update_status(&b) && writes == before && !kms.locked);
    vm.vm_owns_hw = NULL;
    sde_connector_helper_bridge_disable(&c.base);
    assert(!level && !c.allow_bl_update && !kms.locked);
    dp.bl_config.brightness_max_level = 0;
    assert(sde_backlight_device_update_status(&b) == -EINVAL);
    c.connector_type = 0;
    assert(sde_backlight_device_update_status(&b) == -EINVAL);
    puts("Passed host checks for DSI/eDP backlight and three thermal sysfs buffers");
    return 0;
}
"""


if __name__ == "__main__":
    source = MOCK + "".join(callbacks(Path(sys.argv[1]))) + CHECKS
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / ("probe.exe" if os.name == "nt" else "probe")
        subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-O2",
                        "-Wall", "-Wformat=2", "-Werror", "-x", "c", "-",
                        "-o", str(exe)], input=source.encode(), check=True, cwd=work)
        subprocess.run([str(exe)], check=True)
