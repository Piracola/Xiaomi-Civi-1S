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

# Exercise the real sysfs attributes and both notifier callbacks as one module.
NOTIFIERS = r"""
#define __init
#define __exit
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define pr_err_ratelimited(...) ((void)0)
struct device { int kobj; };
struct attribute { const char *name; int mode; };
struct attribute_group { struct attribute **attrs; };
struct device_attribute {
    struct attribute attr;
    ssize_t (*show)(struct device *, struct device_attribute *, char *);
    void *store;
};
#define DEVICE_ATTR(n,m,r,w) struct device_attribute dev_attr_##n = {{#n, m}, r, w}
struct notifier_block { int (*notifier_call)(struct notifier_block *, unsigned long, void *); };
struct mi_disp_notifier { int disp_id; void *data; };
struct power_supply_desc { const char *name; };
struct power_supply { const struct power_supply_desc *desc; int value, error; };
union power_supply_propval { int intval; };
enum { NOTIFY_DONE, NOTIFY_OK, NOTIFY_STOP_MASK = 0x8000 };
enum { MI_DISPLAY_PRIMARY, MI_DISPLAY_SECONDARY };
enum { MI_DISP_DPMS_ON, MI_DISP_DPMS_LP1, MI_DISP_DPMS_LP2, MI_DISP_DPMS_POWERDOWN = 5 };
enum { MI_DISP_DPMS_EVENT = 1, MI_DISP_DPMS_EARLY_EVENT, PSY_EVENT_PROP_CHANGED,
       POWER_SUPPLY_PROP_ONLINE };
static struct device thermal_message_dev;
static struct notifier_block *screen, *power;
static const struct attribute_group *published;
static int failure, reads, usb_events, screen_events;
static int sysfs_create_group(int *obj, const struct attribute_group *group) {
    assert(obj == &thermal_message_dev.kobj && !published && !screen && !power);
    if (failure == 1) return -ENOMEM;
    published = group;
    return 0;
}
static void sysfs_remove_group(int *obj, const struct attribute_group *group) {
    assert(obj == &thermal_message_dev.kobj && published == group && !screen && !power);
    published = NULL;
}
static int mi_disp_register_client(struct notifier_block *nb) {
    assert(published && !screen && !power);
    if (failure == 2) return -EBUSY;
    screen = nb;
    return 0;
}
static int mi_disp_unregister_client(struct notifier_block *nb) {
    assert(published && screen == nb && !power);
    screen = NULL;
    return 0;
}
static int power_supply_reg_notifier(struct notifier_block *nb) {
    assert(published && screen && !power);
    if (failure == 3) return -EIO;
    power = nb;
    return 0;
}
static void power_supply_unreg_notifier(struct notifier_block *nb) {
    assert(published && screen && power == nb);
    power = NULL;
}
static int power_supply_get_property(struct power_supply *psy, int prop,
                                     union power_supply_propval *value) {
    assert(prop == POWER_SUPPLY_PROP_ONLINE && !strcmp(psy->desc->name, "usb"));
    ++reads;
    value->intval = psy->value;
    return psy->error;
}
static void sysfs_notify(int *obj, const char *group, const char *name) {
    assert(published && obj == &thermal_message_dev.kobj && !group);
    if (!strcmp(name, "usb_online")) ++usb_events;
    else { assert(!strcmp(name, "screen_state")); ++screen_events; }
}
"""


NOTIFIER_CHECKS = r"""
static void value_is(struct device_attribute *attr, const char *expected) {
    char buf[4096];
    assert(!attr->store && attr->attr.mode == 0664);
    assert(attr->show(&thermal_message_dev, attr, buf) == 2 && !strcmp(buf, expected));
}
static void send_event(struct notifier_block *nb, int event, void *data, int expected) {
    int ret = nb->notifier_call(nb, event, data);
    assert(!(ret & NOTIFY_STOP_MASK) && ret == expected);
}
static void check_notifiers(void) {
    const int errors[] = {0, -ENOMEM, -EBUSY, -EIO};
    for (failure = 1; failure <= 3; ++failure) {
        assert(mi_thermal_interface_init() == errors[failure]);
        assert(!published && !power && !screen);
    }
    failure = 0;
    assert(!mi_thermal_interface_init() && published && screen && power);
    assert(published->attrs[0] == &dev_attr_screen_state.attr &&
           published->attrs[1] == &dev_attr_usb_online.attr && !published->attrs[2]);
    struct power_supply_desc usb = {"usb"}, batt = {"battery"};
    struct power_supply cable = {&usb, 1, 0}, replacement = {&usb, 0, 0};
    struct power_supply other = {&batt, 1, 0}, invalid = {0};
    int change = PSY_EVENT_PROP_CHANGED;
    send_event(power, change + 1, &cable, NOTIFY_DONE);
    send_event(power, change, NULL, NOTIFY_DONE);
    send_event(power, change, &invalid, NOTIFY_DONE);
    send_event(power, change, &other, NOTIFY_DONE);
    assert(!reads && !usb_events);
    send_event(power, change, &cable, NOTIFY_OK);
    send_event(power, change, &cable, NOTIFY_OK);
    assert(usb_events == 2 && reads == 2);
    const int read_errors[] = {-EAGAIN, -ENODEV, -EIO};
    for (int i = 0; i < 3; ++i) {
        replacement.error = read_errors[i];
        send_event(power, change, &replacement, NOTIFY_DONE);
        value_is(&dev_attr_usb_online, "1\n");
    }
    assert(usb_events == 2 && reads == 5);
    replacement.error = 0;
    send_event(power, change, &replacement, NOTIFY_OK);
    assert(usb_events == 3 && reads == 6);
    value_is(&dev_attr_usb_online, "0\n");
    int mode = MI_DISP_DPMS_ON;
    struct mi_disp_notifier view = {MI_DISPLAY_SECONDARY, &mode};
    send_event(screen, MI_DISP_DPMS_EVENT, &view, NOTIFY_DONE);
    view.disp_id = MI_DISPLAY_PRIMARY;
    send_event(screen, MI_DISP_DPMS_EARLY_EVENT, &view, NOTIFY_DONE);
    view.data = NULL;
    send_event(screen, MI_DISP_DPMS_EVENT, &view, NOTIFY_DONE);
    view.data = &mode;
    mode = 99;
    send_event(screen, MI_DISP_DPMS_EVENT, &view, NOTIFY_DONE);
    assert(!screen_events);
    int low[] = {MI_DISP_DPMS_LP1, MI_DISP_DPMS_LP2, MI_DISP_DPMS_POWERDOWN};
    for (int i = 0; i < 3; ++i) {
        mode = MI_DISP_DPMS_ON;
        send_event(screen, MI_DISP_DPMS_EVENT, &view, NOTIFY_OK);
        value_is(&dev_attr_screen_state, "1\n");
        mode = low[i];
        send_event(screen, MI_DISP_DPMS_EVENT, &view, NOTIFY_OK);
        value_is(&dev_attr_screen_state, "0\n");
    }
    assert(screen_events == 6);
    mi_thermal_interface_exit();
    assert(!published && !power && !screen);
    assert(!mi_thermal_interface_init() && published && screen && power);
    mi_thermal_interface_exit();
    assert(!published && !power && !screen);
    puts("Passed thermal notifier rollback, USB replacement, read failure and display checks");
}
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
    check_notifiers();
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
    root = Path(sys.argv[1])
    interface = (root / "drivers/thermal/mi_thermal_interface.c").read_text()
    module = extract(interface, r"^static int screen_state;.*?(?=^module_init\()")
    source = MOCK + "".join(callbacks(root)) + NOTIFIERS + module + NOTIFIER_CHECKS + CHECKS
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / ("probe.exe" if os.name == "nt" else "probe")
        subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-O2",
                        "-Wall", "-Wformat=2", "-Werror", "-x", "c", "-",
                        "-o", str(exe)], input=source.encode(), check=True, cwd=work)
        subprocess.run([str(exe)], check=True)
