# SPDX-License-Identifier: GPL-2.0-only
"""Check K9E ESD packets and exercise parsing, writes and failures on the host."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from display_thermal import extract
from infrared import read_fdt, require


def commands(out):
    nodes = read_fdt(out / "arch/arm64/boot/dts/vendor/qcom/zijin-sm7325-overlay.dtbo")
    panel, = [cfg for cfg in nodes.values()
              if cfg.get("mi,panel-id") == struct.pack(">Q", 0x4B394500420200)]
    prefix = "qcom,mdss-dsi-panel-status-"
    require(panel["qcom,esd-check-enabled"] == b"", "ESD disabled")
    # Public Civi 1S dtbo.img, dec45d95, entry 8.
    for key, expected in {
        "check-mode": b"reg_read\0",
        "offset-command": bytes.fromhex("39010000000005ffaa55a581150100000000026f0f"),
        "offset-command-state": b"dsi_lp_mode\0",
        "command": bytes.fromhex("06010000000001fa"),
        "command-state": b"dsi_lp_mode\0",
        "read-length": struct.pack(">I", 1),
        "value": struct.pack(">I", 0),
    }.items():
        require(panel[prefix + key] == expected, key)
    for name, key in (("offset", "offset-command"), ("status", "command")):
        data = ", ".join(map(str, panel[prefix + key]))
        yield f"static unsigned char {name}[] = {{ {data} }};\n"


MOCK = r"""
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
typedef unsigned char u8;
typedef uint32_t u32;
#define SZ_4K 4096
#define ENOTSUPP EOPNOTSUPP
#define IS_ERR_OR_NULL(p) (!(p))
#define DSI_DEBUG(...) ((void)0)
#define DSI_INFO(...) ((void)0)
#define DSI_ERR(...) ((void)0)
#define DSI_WARN(...) ((void)0)
#define SDE_EVT32(...) ((void)0)
#define print_hex_dump_debug(...) ((void)0)
#define usleep_range(low, high) assert(0)
#define atomic_read(p) (*(p))
#define atomic_set(p, n) (*(p) = (n))
#define BIT(x) (1U << (x))
#define MAX_TE_RECHECKS 5
enum dsi_cmd_set_type { DSI_CMD_SET_PANEL_STATUS, DSI_CMD_SET_VID_TO_CMD_SWITCH };
enum dsi_cmd_set_state { DSI_CMD_SET_STATE_LP, DSI_CMD_SET_STATE_HS };
enum { MIPI_DSI_MSG_USE_LPM = 1, MIPI_DSI_MSG_LASTCOMMAND = 2, MIPI_DSI_MSG_ASYNC_OVERRIDE = 4 };
enum { ESD_MODE_REG_READ, ESD_MODE_SW_BTA, ESD_MODE_PANEL_TE, ESD_MODE_SW_SIM_SUCCESS,
       ESD_MODE_SW_SIM_FAILURE, DSI_OP_VIDEO_MODE, DSI_FIFO_OVERFLOW, DSI_FIFO_UNDERFLOW };
enum { DSI_CLK_OFF, DSI_CLK_ON };
static const char *cmd_set_prop_map[] = {"qcom,mdss-dsi-panel-status-command"};
static const char *cmd_set_state_map[] = {"qcom,mdss-dsi-panel-status-command-state"};
static int allocs, live, fail_at, offset_len, bad_state, bad_read, skip_offset;
static void *new_block(size_t n) {
    if (++allocs == fail_at) return NULL;
    void *p = calloc(1, n);
    assert(p);
    ++live;
    return p;
}
#define kcalloc(n, size, flag) new_block((n) * (size))
#define kzalloc(n, flag) new_block(n)
static void kfree(void *p) { if (p) { --live; free(p); } }
struct msg { u8 *tx_buf; u32 tx_len, flags, type, channel, ctrl, wait_ms; };
struct dsi_cmd_desc { struct msg msg; u32 post_wait_ms; bool last_command; };
struct dsi_panel_cmd_set {
    struct dsi_cmd_desc *cmds;
    u32 count;
    enum dsi_cmd_set_state state;
};
struct drm_panel_esd_config {
    struct dsi_panel_cmd_set status_cmd, offset_cmd;
    u32 *status_cmds_rlen, *status_valid_params, *status_value, groups, status_mode;
    u8 *return_buf, *status_buf;
    bool esd_enabled;
};
struct property;
struct dsi_parser_utils {
    void *data;
    struct property *(*find_property)(void *, const char *, int *);
    const void *(*get_property)(void *, const char *, int *);
    int (*read_u32_array)(void *, const char *, u32 *, u32);
    int (*read_u32)(void *, const char *, void *);
};
static int off_len = 4;
static u32 off_index = 1;
static struct property *find_prop(void *data, const char *key, int *n) {
    if (!n) return NULL;
    if (strstr(key, "-valid-params")) return NULL;
    if (skip_offset && strstr(key, "-offset-")) return NULL;
    if (strstr(key, "-51-index")) {
        if (!off_len) return NULL;
        *n = off_len;
    } else *n = strstr(key, "-offset-") ? offset_len : (int)sizeof(u32);
    return (struct property *)status;
}
static const void *get_prop(void *data, const char *key, int *n) {
    if (strstr(key, "-state")) return bad_state ? "invalid" : "dsi_lp_mode";
    if (strstr(key, "-offset-")) {
        *n = offset_len;
        return offset;
    }
    *n = sizeof(status);
    return status;
}
static int get_index(void *data, const char *key, void *v) {
    if (strcmp(key, "mi,local-hbm-off-to-normal-51-index")) return -EINVAL;
    *(u32 *)v = off_index;
    return 0;
}
static int read_prop(void *data, const char *key, u32 *v, u32 size) {
    assert(size == 1);
    if (strstr(key, "-read-length")) *v = 1;
    else if (bad_read) return -EIO;
    else *v = 0;
    return 0;
}
struct host;
struct mipi_dsi_host_ops { ssize_t (*transfer)(struct host *, struct msg *); };
struct host { struct mipi_dsi_host_ops *ops; };
struct dsi_panel {
    struct dsi_parser_utils utils;
    struct drm_panel_esd_config esd_config;
    struct host *host;
    int cur_mode, panel_initialized, esd_recovery_pending, panel_mode, lock;
    int local_hbm_on_1000nit_51_index, local_hbm_off_to_normal_51_index;
};
struct dsi_display { struct dsi_panel *panel; bool trusted_vm_env, sw_te_using_wd; };
struct drm_connector;
static int writes, reads, fail_write, fail_clock, clocks, read_rc;
static ssize_t tx(struct host *h, struct msg *msg) {
    ++writes;
    assert(!clocks && msg->flags == (MIPI_DSI_MSG_USE_LPM | MIPI_DSI_MSG_LASTCOMMAND));
    if (writes == 1)
        assert(msg->type == 0x39 && msg->tx_len == 5 && !memcmp(msg->tx_buf, offset + 7, 5));
    else
        assert(writes == 2 && msg->type == 0x15 && msg->tx_len == 2 && !memcmp(msg->tx_buf, offset + 19, 2));
    return writes == fail_write ? -EIO : 0;
}
static int dsi_display_status_reg_read(struct dsi_display *d) {
    struct dsi_panel *p = d->panel;
    assert(clocks == 1 && p->lock && writes == (skip_offset ? 0 : 2));
    assert(p->esd_config.status_cmd.count == 1 && p->esd_config.status_cmd.cmds[0].msg.tx_buf[0] == 0xfa);
    assert(*p->esd_config.status_cmds_rlen == 1 && !*p->esd_config.status_value);
    ++reads;
    return read_rc;
}
#define dsi_panel_acquire_panel_lock(p) assert(++(p)->lock == 1)
#define dsi_panel_release_panel_lock(p) assert(--(p)->lock == 0)
#define dsi_display_clk_ctrl(handle, what, on) (fail_clock ? -EAGAIN : ((clocks += ((on) ? 1 : -1)), 0))
#define dsi_display_set_ctrl_esd_check_flag(d, enabled) ((void)0)
#define dsi_display_mask_ctrl_error_interrupts(d, mask, enable) assert(mask)
#define dsi_display_status_bta_request(d) (assert(0), 0)
#define dsi_display_status_check_te(d, n) (assert(0), (n))
"""


CASES = r"""
int main(void) {
    struct mipi_dsi_host_ops ops = {tx};
    struct host host = {&ops};
    struct dsi_panel p = {.host = &host, .cur_mode = 1, .panel_initialized = 1,
        .utils = {NULL, find_prop, get_prop, read_prop, get_index}};
    struct dsi_display d = {.panel = &p};
    struct drm_panel_esd_config *cfg = &p.esd_config;
    assert(!dsi_panel_parse_fod(&p) && p.local_hbm_off_to_normal_51_index == 1);
    assert(p.local_hbm_on_1000nit_51_index == -1);
    off_index = UINT_MAX;
    assert(dsi_panel_parse_fod(&p) == -EINVAL);
    off_len = 2;
    assert(dsi_panel_parse_fod(&p) == -EINVAL);
    off_len = 0;
    assert(!dsi_panel_parse_fod(&p) && p.local_hbm_off_to_normal_51_index == -1);
    offset_len = sizeof(offset);
    assert(!dsi_panel_parse_esd_reg_read_configs(&p));
    int total = allocs;
    assert(total && cfg->offset_cmd.count == 2);
    assert(!dsi_panel_parse_esd_reg_read_configs(&p) && allocs == total);
    dsi_panel_esd_config_deinit(cfg);
    for (fail_at = 1; fail_at <= total; ++fail_at) {
        allocs = 0;
        assert(dsi_panel_parse_esd_reg_read_configs(&p) < 0);
        assert(!live && !cfg->status_buf && !cfg->offset_cmd.cmds && !cfg->status_cmd.cmds);
        dsi_panel_esd_config_deinit(cfg);
    }
    fail_at = 0;
    bad_read = 1;
    assert(dsi_panel_parse_esd_reg_read_configs(&p) == -EIO && !live);
    bad_read = 0;
    bad_state = 1;
    assert(dsi_panel_parse_esd_reg_read_configs(&p) == -EINVAL && !live);
    bad_state = 0;
    offset_len--;
    assert(dsi_panel_parse_esd_reg_read_configs(&p) == -EINVAL && !live);
    offset_len++;
    assert(!dsi_panel_parse_esd_reg_read_configs(&p));
    read_rc = 1;
    for (fail_write = 1; fail_write <= 2; ++fail_write) {
        writes = 0;
        assert(dsi_display_check_status(NULL, &d, false) == -EIO);
        assert(p.esd_recovery_pending && writes == fail_write && !reads && !clocks && !p.lock);
        p.esd_recovery_pending = 0;
    }
    writes = fail_write = 0;
    fail_clock = 1;
    assert(dsi_display_check_status(NULL, &d, false) == -EAGAIN && !reads && !p.lock);
    assert(p.esd_recovery_pending);
    p.esd_recovery_pending = 0;
    writes = fail_clock = 0;
    assert(dsi_display_check_status(NULL, &d, false) == 1);
    assert(reads == 1 && !p.lock && !clocks);
    writes = 0;
    read_rc = -EINVAL;
    assert(dsi_display_check_status(NULL, &d, false) == -EINVAL);
    assert(reads == 2 && p.esd_recovery_pending && !p.lock && !clocks);
    dsi_panel_esd_config_deinit(cfg);
    read_rc = 1;
    p.esd_recovery_pending = writes = 0;
    skip_offset = 1;
    assert(!dsi_panel_parse_esd_reg_read_configs(&p));
    assert(dsi_display_check_status(NULL, &d, false) == 1 && reads == 3 && !writes);
    dsi_panel_esd_config_deinit(cfg);
    assert(!live && !p.lock && !clocks);
    return 0;
}
"""


def test(root, out):
    dsi = root / "techpack/display/msm/dsi"
    panel = (dsi / "dsi_panel.c").read_text()
    display = (dsi / "dsi_display.c").read_text()
    code = "".join(commands(out)) + MOCK
    for name in ("tx_cmds", "write_status_offset", "get_cmd_pkt_count", "create_cmd_packets",
                 "destroy_cmd_packets", "dealloc_cmd_packets", "alloc_cmd_packets",
                 "parse_named_cmd_set", "parse_cmd_sets_sub", "parse_esd_check_valid_params",
                 "parse_esd_status_len", "esd_config_deinit", "parse_esd_reg_read_configs", "parse_fod"):
        code += extract(panel, rf"^(?:static )?(?:bool|void|int)\s+dsi_panel_{name}\(.*?^\}}")
    code += extract(display, r"^int dsi_display_check_status\(.*?^\}")
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / ("test.exe" if os.name == "nt" else "test")
        subprocess.run([os.getenv("HOSTCC", "gcc"), "-std=gnu11", "-O2", "-Wall", "-Werror",
                        "-funsigned-char", "-x", "c", "-", "-o", str(exe)],
                       input=(code + CASES).encode(), cwd=work, check=True)
        subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    test(Path(sys.argv[1]), Path(sys.argv[2]))
    print("K9E ESD: DTBO, cleanup, two offset writes, error propagation and read ordering passed")
