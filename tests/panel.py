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


# Public Civi 1S dtbo.img at dec45d95, entry 8. No panel commands are executed.
COMMANDS = ("normal-white-1000nit", "hlpm-white-1000nit", "off-to-normal", "off-to-hlpm")
DIGESTS = {
    60: (
        "c919b9e8b455553fa5a4dfd559590bb101656df50d7027f66e2ef4d25f9feffc",
        "ff585b868a8016a6cf317f0314d227d3146f6d09cd317fdf9a6086a0eedf7103",
        "cdfb4ba3adcab5534ac70031b1af6abf8bce146e96bfce3d41d79fa4496964f6",
        "c809b8282fa5b8597aa91724b08a8d5f0e4a64217cc828305e65a918ce0a7c50",
    ),
    120: (
        "09350b0c538ba118781c00243accc4d3d74527beffe0b1e20b9af66b6135bff1",
        "f8aa36859db52ecbacf036281ad283d1be2e141d85fb85d4d50e6645a6026786",
        "e049bf1fdb7c12c45b896b1c64f3919593dfcc77290f5699c63a6e2e71069f22",
        "b99bfdb64ddad476085af37f53dec67a2afc3cfe25de2c67c5eb815663ae8fdc",
    ),
}


def check_panel(nodes):
    require(nodes[""]["xiaomi,board-id"] == struct.pack(">II", 12, 0), "K9E board")
    panel, = [p for p, v in nodes.items() if v.get("mi,panel-id") == struct.pack(">Q", 0x4B394500420200)]
    config = nodes[panel]
    require(config["qcom,mdss-dsi-panel-name"] == b"xiaomi 42 02 0a cmd mode dsc dsi panel\0", panel)
    require(config["mi,local-hbm-enabled"] == b"", "local HBM disabled")
    require("mi,local-hbm-on-1000nit-51-index" not in config, "unexpected payload override")
    for prop, expected in (("dsi-bl-min-level", 3), ("dsi-bl-max-level", 4095),
                           ("brightness-max-level", 4095)):
        require(config["qcom,mdss-" + prop] == struct.pack(">I", expected), prop)
    for index, fps in enumerate((60, 120)):
        timing = nodes[f"{panel}/qcom,mdss-dsi-display-timings/timing@{index}"]
        for prop, value in (("framerate", fps), ("width", 1080), ("height", 2400)):
            require(timing["qcom,mdss-dsi-panel-" + prop] == struct.pack(">I", value), (fps, prop))
        for name, expected in zip(COMMANDS, DIGESTS[fps]):
            key = f"mi,mdss-dsi-local-hbm-{name}-command"
            require(hashlib.sha256(timing[key]).hexdigest() == expected, (fps, key))
            require(timing[key + "-state"] == b"dsi_hs_mode\0", (fps, key, "state"))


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
enum dsi_cmd_set_type {
    DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT,
    DSI_CMD_SET_MI_LOCAL_HBM_HLPM_WHITE_1000NIT,
    DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_HLPM,
    DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_NORMAL
};
enum { DSI_DOZE_MODE_NOLP, DSI_PRIMARY, DRM_MODE_CONNECTOR_DSI, MSM_ENC_TX_COMPLETE, MSM_ENC_VBLANK };
struct dsi_cmd_desc { struct { u8 *tx_buf; size_t tx_len; } msg; };
struct dsi_panel_cmd_set { struct dsi_cmd_desc *cmds; u32 count; };
struct dsi_display_mode_priv_info { struct dsi_panel_cmd_set cmd_sets[4]; };
struct dsi_display_mode {
    struct dsi_display_mode_priv_info *priv_info;
    struct { u32 refresh_rate; } timing;
};
struct ops { bool transfer; };
struct host { struct ops *ops; };
struct dsi_panel {
    struct dsi_display_mode *cur_mode;
    struct host *host;
    int local_hbm_on_1000nit_51_index, panel_lock, doze_mode_active;
    bool fod_hbm_enabled, fod_hbm_requested, fod_ui, panel_initialized;
    int esd_recovery_pending;
    struct { bool allow_bl_update; int real_bl_level; } bl_config;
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
struct drm_connector { int connector_type; void *display; };
#define sde_connector drm_connector
static int tx_result, transfers, notifications, wait_error, cancel, esd_on_transfer;
static enum dsi_cmd_set_type last;
#define DSI_ERR(...) ((void)0)
#define atomic_read(p) (*(p))
#define mutex_lock(p) assert(++*(p) == 1)
#define mutex_unlock(p) assert(--*(p) == 0)
#define sysfs_notify(...) (++notifications)
#define to_sde_connector(c) (c)
#define sde_encoder_wait_for_event(enc, event) wait_frame(panel, event)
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
static int wait_frame(struct dsi_panel *p, int event) {
    assert(!p->panel_lock);
    if (cancel) p->fod_hbm_requested = false;
    return event == wait_error ? -ETIMEDOUT : 0;
}
static int dsi_panel_tx_cmd_set(struct dsi_panel *p, enum dsi_cmd_set_type type) {
    assert(p->panel_lock);
    ++transfers;
    last = type;
    if (esd_on_transfer) p->esd_recovery_pending = 1;
    return tx_result;
}
"""

CASES = r"""
int main(void) {
    struct dsi_display_mode_priv_info info = {0};
    struct dsi_display_mode mode = { .priv_info = &info };
    struct ops ops = { true };
    struct host host = { &ops };
    struct dsi_panel p = { .host = &host, .cur_mode = &mode, .local_hbm_on_1000nit_51_index = -1 };
    struct dsi_display display = { .display_selection_type = DSI_PRIMARY, .panel = &p };
    struct drm_connector conn = { DRM_MODE_CONNECTOR_DSI, &display };
    char text[4096];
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
    u8 bytes[] = { 0x51, 7, 0xff };
    struct dsi_cmd_desc cmd = { .msg = { bytes, sizeof(bytes) } };
    p.fod_hbm_requested = true;
    assert(dsi_panel_apply_requested_fod_hbm(&p) == -EINVAL);
    p.bl_config.allow_bl_update = true;
    assert(dsi_panel_apply_requested_fod_hbm(&p) == -EAGAIN && !transfers);
    p.panel_initialized = true;
    assert(dsi_panel_apply_requested_fod_hbm(&p) == -EOPNOTSUPP);
    for (int i = 0; i < 4; i++)
        info.cmd_sets[i] = (struct dsi_panel_cmd_set){ &cmd, 1 };
    p.local_hbm_on_1000nit_51_index = 0;
    cmd.msg.tx_len = 2;
    assert(dsi_panel_apply_requested_fod_hbm(&p) == -EINVAL && !transfers);
    cmd.msg.tx_len = 3;
    p.local_hbm_on_1000nit_51_index = -1;
    p.esd_recovery_pending = 1;
    assert(dsi_panel_apply_requested_fod_hbm(&p) == -EAGAIN && !transfers);
    p.esd_recovery_pending = 0;
    esd_on_transfer = 1;
    assert(dsi_panel_apply_requested_fod_hbm(&p) == -EAGAIN && !p.fod_hbm_enabled);
    p.esd_recovery_pending = esd_on_transfer = 0;
    tx_result = -EIO;
    assert(dsi_panel_apply_requested_fod_hbm(&p) == -EIO && !p.fod_hbm_enabled);
    sde_connector_fod_post_kickoff(&conn);
    assert(!p.fod_ui && !notifications && bytes[1] == 7 && bytes[2] == 0xff);
    tx_result = 0;
    sde_connector_fod_pre_kickoff(&conn);
    assert(p.fod_hbm_enabled && last == DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT);
    p.esd_recovery_pending = 1;
    sde_connector_fod_post_kickoff(&conn);
    assert(!p.fod_ui);
    p.esd_recovery_pending = 0;
    wait_error = MSM_ENC_TX_COMPLETE;
    sde_connector_fod_post_kickoff(&conn);
    assert(!p.fod_ui);
    wait_error = MSM_ENC_VBLANK;
    sde_connector_fod_post_kickoff(&conn);
    assert(!p.fod_ui);
    wait_error = 0;
    cancel = true;
    sde_connector_fod_post_kickoff(&conn);
    assert(!p.fod_ui && !notifications);
    cancel = false;
    p.fod_hbm_requested = true;
    sde_connector_fod_post_kickoff(&conn);
    sde_connector_fod_post_kickoff(&conn);
    assert(p.fod_ui && notifications == 1);
    p.fod_hbm_requested = false;
    tx_result = -EIO;
    sde_connector_fod_pre_kickoff(&conn);
    assert(p.fod_hbm_enabled && p.fod_ui);
    tx_result = 0;
    sde_connector_fod_pre_kickoff(&conn);
    assert(!p.fod_ui && notifications == 2 && last == DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_NORMAL);
    p.doze_mode_active = 1;
    p.fod_hbm_requested = true;
    sde_connector_fod_pre_kickoff(&conn);
    assert(last == DSI_CMD_SET_MI_LOCAL_HBM_HLPM_WHITE_1000NIT);
    p.fod_hbm_requested = false;
    sde_connector_fod_pre_kickoff(&conn);
    assert(last == DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_HLPM && !p.panel_lock);
    return 0;
}
"""


def check_callbacks(root):
    panel = (root / "techpack/display/msm/dsi/dsi_panel.c").read_text()
    connector = (root / "techpack/display/msm/sde/sde_connector.c").read_text()
    display = (root / "techpack/display/msm/dsi/dsi_display.c").read_text()
    code = MOCK
    for name in ("dsi_display_get_fps", "panel_info_show", "dynamic_fps_show",
                 "dsi_mi_display_init", "dsi_mi_display_deinit", "dsi_display_unpublish",
                 "dsi_display_get_num_of_displays", "dsi_display_get_active_displays"):
        code += extract(display, rf"^(?:static )?(?:int|ssize_t|void) {name}\(.*?^\}}")
    for name in ("update_cmd_reg51", "set_fod_hbm", "is_fod_hbm_applied",
                 "get_fod_hbm", "apply_requested_fod_hbm", "set_fod_ui"):
        code += extract(panel, rf"^(?:static )?(?:int|void) dsi_panel_{name}\(.*?^\}}")
    for when in ("pre", "post"):
        code += extract(connector, rf"^void sde_connector_fod_{when}_kickoff\(.*?^\}}")
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / ("test.exe" if os.name == "nt" else "test")
        subprocess.run([os.getenv("HOSTCC", "gcc"), "-std=gnu11", "-O2", "-Wall",
                        "-Werror", "-x", "c", "-", "-o", str(exe)],
                       input=(code + CASES).encode(), cwd=work, check=True)
        subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    check_panel(read_fdt(Path(sys.argv[2]) / "arch/arm64/boot/dts/vendor/qcom/zijin-sm7325-overlay.dtbo"))
    check_callbacks(Path(sys.argv[1]))
    print("K9E panel: 60/120 Hz, eight local HBM sets and host callback checks passed")
