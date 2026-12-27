# SPDX-License-Identifier: GPL-2.0-only
"""Exercise K9E 0x87 and per-panel D0 slots using only offline data."""
import hashlib
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

from display_thermal import extract


DSI = Path("techpack/display/msm/dsi")
HEADER = DSI / "k9e_alpha_table.h"
SOURCE_SHA = "e7e74f207871af35812a7b8dbcd6358da34a7675f7d46dc92ad89d5deeba0f8d"
TABLE_SHA = "c716fc3b59a4c1c8fc47ae6d7f5d43cd49caeb12910fd8fa75ead99d927aed44"
HEADER_SHA = "f277aa5df046afc8d93b5bf28f1ce967e9f141e93f2747d0a5bac6809d7bf190"


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def import_table(root, source):
    raw = source.read_bytes()
    require(digest(raw) == SOURCE_SHA, "unexpected MiCode mi_disp_nvt_alpha_data.h")
    text = raw.decode()
    body, = re.findall(r"static int aa_alpha_set_4b39\[4096\] = \{(.*?)\};", text, re.S)
    values = [int(x, 16) for x in body.split(",")]
    require(len(values) == 4096 and min(values) == 0 and max(values) == 4095, "alpha range")
    require(digest(struct.pack(">4096H", *values)) == TABLE_SHA, "K9E alpha values")
    license_text = text[:text.index("#ifndef")]
    header = (license_text + "static const u16 k9e_alpha_table[4096] = {" + body + "};\n").encode()
    require(digest(header) == HEADER_SHA, "K9E generated header")
    (root / HEADER).write_bytes(header)
    print("Imported 4096 K9E values from MiCode 0091b8a", TABLE_SHA)


def alpha_declarations(root):
    table = (root / HEADER).read_bytes()
    require(digest(table) == HEADER_SHA, "missing or modified K9E table")
    header = (root / DSI / "dsi_panel.h").read_text()
    panel = (root / DSI / "dsi_panel.c").read_text()
    return (r"""
#include <stdlib.h>
typedef uint16_t u16;
#define MIPI_DSI_DCS_LONG_WRITE 0x39
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define GFP_NOWAIT 0
static int fail_copy, allocated;
static int *esd_in_copy;
static void *kmemdup(const void *src, size_t length, int flags) {
    if (fail_copy) return NULL;
    if (esd_in_copy) *esd_in_copy = 1;
    void *dest = malloc(length);
    assert(dest && !allocated++);
    return memcpy(dest, src, length);
}
static void kfree(void *p) { assert(p && allocated-- == 1); free(p); }
#ifndef min
#define min(a,b) ((a) < (b) ? (a) : (b))
#endif
""" + table.decode() + extract(header, r"^struct dsi_k9e_alpha \{.*?^\};") +
            extract(panel, r"^#define DSI_K9E_PANEL_ID [^\n]+"))


def build_modes(out):
    # Table import runs before the build job installs pyelftools.
    from infrared import read_fdt

    nodes = read_fdt(out / "arch/arm64/boot/dts/vendor/qcom/zijin-sm7325-overlay.dtbo")
    identity = struct.pack(">Q", 0x004B394500420200)
    path, = [p for p, cfg in nodes.items() if cfg.get("mi,panel-id") == identity]
    panel = nodes[path]
    require(panel["qcom,mdss-dsi-panel-name"] == b"xiaomi 42 02 0a cmd mode dsc dsi panel\0", path)
    require(panel["mi,local-hbm-enabled"] == b"", "local HBM disabled")
    require(panel["mi,lhbm-update-flag"] == b"", "missing panel calibration flag")
    require("mi,lhbm-fod-touch-mode-ctl-by-sf" not in panel, "unexpected SF control path")
    for key, value in (("doze-lbm-dbv-level", 20), ("doze-hbm-dbv-level", 245),
                       ("fod-low-brightness-clone-threshold", 38),
                       ("fod-low-brightness-lux-threshold", 1),
                       ("local-hbm-on-87-index", 5), ("local-hbm-hlpm-on-87-index", 10)):
        require(panel["mi," + key] == struct.pack(">I", value), key)
    for number, fps in enumerate((60, 120)):
        mode = nodes[f"{path}/qcom,mdss-dsi-display-timings/timing@{number}"]
        require(mode["qcom,compression-mode"] == b"dsc\0", (fps, "DSC off"))
        require(mode["mi,mdss-dsc-panel-id"] == identity, (fps, "DSC ID"))
        require(mode["qcom,mdss-dsi-panel-framerate"] == struct.pack(">I", fps), fps)
        for name, slot in (("normal", 5), ("hlpm", 10)):
            data = mode[f"mi,mdss-dsi-local-hbm-{name}-white-1000nit-command"]
            packets = []
            while data:
                require(len(data) >= 7, (fps, name, "truncated header"))
                n = int.from_bytes(data[5:7], "big")
                require(0 < n <= len(data) - 7, (fps, name, "truncated packet"))
                packets.append((data[0], data[7:7 + n]))
                data = data[7 + n:]
            require(len(packets) == slot + 4, (fps, name, "packet count"))
            kind, d0 = packets[slot - 3]
            require(kind == 0x39 and len(d0) == 7 and d0[0] == 0xd0 and
                    hashlib.sha256(d0).hexdigest() ==
                    "33008a0a37863f6ab925faef46cd4e751648031e54a563940e860a16be60bdbc",
                    (fps, name, "D0 template"))
            require(packets[slot] == (0x39, b"\x87\x0f\xff"), (fps, name, slot))
            require(packets[slot + 2][1] == b"\x6f\x02" and packets[slot + 3][1] == b"\x87\x05",
                    (fps, name, "adjacent registers"))
            yield "{\nstruct dsi_cmd_desc commands[] = {\n"
            for kind, payload in packets:
                values = ",".join(map(str, payload))
                yield f"{{.msg = {{(u8[]){{{values}}}, {len(payload)}, {kind}}}}},\n"
            yield "};\n"
            yield f"exercise(commands, ARRAY_SIZE(commands), {slot});\n}}\n"


MOCK = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef uint64_t u64;
typedef uint32_t u32;
typedef uint8_t u8;
#define DSI_DEBUG(...) ((void)0)
#define DSI_ERR(...) ((void)0)
#define ENOTSUPP EOPNOTSUPP
#define atomic_read(p) (*(p))
#define READ_ONCE(v) (v)
#define __iomem
#define ALIGN(n,a) (((n)+(a)-1)&~((a)-1))
#define QCOM_SMEM_HOST_ANY (-1)
#define EPROBE_DEFER 517
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((intptr_t)(p))
#define xchg(p,v) __atomic_exchange_n((p),(v),__ATOMIC_SEQ_CST)
#define smp_load_acquire(p) __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define smp_store_release(p,v) __atomic_store_n((p),(v),__ATOMIC_RELEASE)
enum dsi_cmd_set_type { DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT,
    DSI_CMD_SET_MI_LOCAL_HBM_HLPM_WHITE_1000NIT, DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_HLPM,
    DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_LLPM, DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_NORMAL };
enum { DSI_DOZE_MODE_NOLP, DSI_DOZE_MODE_LP_LBM, DSI_DOZE_MODE_LP_HBM };
enum { DSI_BACKLIGHT_DCS, DSI_BACKLIGHT_WLED, DSI_BACKLIGHT_EXTERNAL, DSI_BACKLIGHT_PWM };
struct dsi_parser_utils {
    void *data;
    int (*read_u64)(void *, const char *, u64 *);
    bool (*read_bool)(void *, const char *);
    int (*read_u32)(void *, const char *, u32 *);
};
struct dsi_cmd_desc { struct { u8 *tx_buf; u32 tx_len, type; } msg; };
struct dsi_panel_cmd_set { struct dsi_cmd_desc *cmds; u32 count; };
struct dsi_display_mode_priv_info {
    struct dsi_panel_cmd_set cmd_sets[5];
    bool dsc_enabled;
    struct { struct { u64 dsc_panel_id; } config; } dsc;
};
struct dsi_display_mode { struct dsi_display_mode_priv_info *priv_info; };
struct dsi_backlight_config { int type; u32 real_bl_level; };
struct ops { bool transfer; };
struct host { struct ops *ops; };
"""


PANEL = r"""
struct dsi_panel {
    struct dsi_parser_utils utils;
    struct dsi_k9e_alpha k9e_alpha;
    struct { u32 normal, session; bool valid, selected, zero, uncertain, mode_uncertain; } k9e_aod;
    struct dsi_display_mode *cur_mode;
    struct dsi_backlight_config bl_config;
    struct { bool ext_bridge_mode; } host_config;
    struct host *host;
    const char *name;
    bool panel_initialized, fod_hbm_requested, fod_hbm_enabled, fod_hbm_dirty;
    u64 k9e_fod_session, k9e_release_session;
    int esd_recovery_pending, doze_mode_active, doze_mode_requested;
    int local_hbm_on_1000nit_51_index, local_hbm_off_to_normal_51_index;
};
static int missing, bad_index, writes, bl_rc;
/* Distinct synthetic triplets. The second and green-only slots must stay out. */
static const u8 rgb[6] = { 0x01,0x23,0x04,0x56,0x07,0x89 };
static u8 smem[24] = { 0x01,0x23,0x04,0x56,0x07,0x89,
                       0x02,0x34,0x05,0x67,0x08,0x9a,0x09,0x40,
                       0,0,0,0,0,0,0xaa,0xbb,0xcc,0xdd };
static size_t item_size = 20;
static int smem_reads, lookups, tx_rc, item_error;
static u8 sent_aa[3];
static struct dsi_panel *retry_in_get;
static void dsi_panel_retry_k9e_rgb(struct dsi_panel *panel);
static void *qcom_smem_get(unsigned host, unsigned item, size_t *size) {
    assert(host == (unsigned)-1 && item == 499);
    ++lookups;
    if (retry_in_get) {
        assert(!retry_in_get->k9e_alpha.rgb_valid && !retry_in_get->k9e_alpha.rgb_retry);
        dsi_panel_retry_k9e_rgb(retry_in_get);
    }
    if (item_error) return item_error == 1 ? NULL : (void *)(intptr_t)item_error;
    *size = item_size;
    return smem;
}
static void memcpy_fromio(void *dst, const void *src, size_t length) {
    assert(src == smem && length == 20 && length <= item_size);
    ++smem_reads;
    memcpy(dst, src, length);
}
static int dsi_panel_tx_cmds(struct dsi_panel *p, enum dsi_cmd_set_type type,
                            const struct dsi_panel_cmd_set *tx) {
    struct dsi_panel_cmd_set *dt = &p->cur_mode->priv_info->cmd_sets[type];
    int slot = type == DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT ? 2 : 7;
    assert(p->fod_hbm_requested && p->fod_hbm_dirty && !p->esd_recovery_pending);
    assert(tx->cmds != dt->cmds && tx->count == dt->count && allocated == 1);
    for (int i=0; i<(int)tx->count; ++i) {
        assert(tx->cmds[i].msg.tx_len == dt->cmds[i].msg.tx_len &&
               tx->cmds[i].msg.type == dt->cmds[i].msg.type);
        if (i == slot) {
            const u8 *data = tx->cmds[i].msg.tx_buf;
            assert(data != dt->cmds[i].msg.tx_buf && data[0] == 0xd0);
            assert(!memcmp(data + 1, rgb, 6));
        } else if (i == slot + 3) {
            assert(tx->cmds[i].msg.tx_buf != dt->cmds[i].msg.tx_buf);
            memcpy(sent_aa, tx->cmds[i].msg.tx_buf, sizeof(sent_aa));
        } else {
            assert(tx->cmds[i].msg.tx_buf == dt->cmds[i].msg.tx_buf);
        }
    }
    ++writes;
    return tx_rc;
}
static void k9e_doze_event(struct dsi_panel *panel) {
    assert(!panel->k9e_aod.uncertain && !panel->k9e_aod.zero);
}
static int panel_id(void *data, const char *name, u64 *id) {
    assert(!strcmp(name, "mi,panel-id"));
    *id = 0x004b394500420200ULL;
    return missing == 1 ? -EINVAL : 0;
}
static bool enabled(void *data, const char *name) {
    if (!strcmp(name, "mi,lhbm-update-flag")) return missing != 7;
    assert(!strcmp(name, "mi,local-hbm-enabled"));
    return missing != 2;
}
static int parse(void *data, const char *name, u32 *value) {
    const char *keys[] = {"mi,local-hbm-on-87-index", "mi,local-hbm-hlpm-on-87-index",
                          "mi,doze-lbm-dbv-level", "mi,doze-hbm-dbv-level"};
    u32 values[] = {5, 10, 20, 245};
    for (u32 i = 0; i < 4; ++i) {
        if (!strcmp(name, keys[i])) {
            *value = values[i] + (i < 2 ? bad_index : 0);
            return missing == (int)i + 3 ? -EINVAL : 0;
        }
    }
    return -EINVAL;
}
#define dsi_panel_update_backlight(panel, level) bl_rc
#define dsi_panel_update_pwm_backlight(panel, level) (assert(0), -EINVAL)
#define backlight_device_set_brightness(dev, level) (assert(0), -EINVAL)
#define dsi_panel_set_doze_status(panel, status) 0
#define dsi_panel_update_cmd_reg51(panel, type, level) (assert(0), -EINVAL)
#define dsi_panel_tx_cmd_set(panel, type) (++writes, 0)
"""


CASES = r"""
static void exercise(struct dsi_cmd_desc *commands, u32 count, u32 slot) {
    struct dsi_display_mode_priv_info info = {.dsc_enabled = true,
        .dsc.config.dsc_panel_id = 0x004b394500420200ULL};
    struct dsi_display_mode mode = {&info};
    struct ops ops = {true};
    struct host host = {&ops};
    struct dsi_panel p = {.host = &host, .cur_mode = &mode, .panel_initialized = true,
        .utils = {NULL, panel_id, enabled, parse}, .local_hbm_on_1000nit_51_index = -1,
        .name = "xiaomi 42 02 0a cmd mode dsc dsi panel",
        .fod_hbm_requested = true, .k9e_fod_session = 1};
    enum dsi_cmd_set_type type = slot == 5 ? DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT :
                                            DSI_CMD_SET_MI_LOCAL_HBM_HLPM_WHITE_1000NIT;
    struct dsi_panel_cmd_set *set = &info.cmd_sets[type];
    *set = (struct dsi_panel_cmd_set){commands, count};
    u8 *bytes = commands[slot].msg.tx_buf;
    u8 saved_d0[7];
    memcpy(saved_d0, commands[slot - 3].msg.tx_buf, sizeof(saved_d0));
#define check_templates() do { \
    assert(!memcmp(commands[slot-3].msg.tx_buf, saved_d0, sizeof(saved_d0))); \
    assert(!memcmp(commands[slot].msg.tx_buf, "\x87\x0f\xff", 3)); \
    assert(!memcmp(commands[slot+1].msg.tx_buf, "\x51\x07\xff", 3)); \
} while (0)
    p.doze_mode_active = slot == 5 ? DSI_DOZE_MODE_NOLP : DSI_DOZE_MODE_LP_LBM;
    writes = 0;
    lookups = smem_reads = 0;
    for (missing = 1; missing <= 6; ++missing) {
        assert(dsi_panel_parse_k9e_alpha(&p) < 0);
        assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    }
    missing = 0;
    bad_index = 2;
    assert(dsi_panel_parse_k9e_alpha(&p) < 0);
    assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    bad_index = 0;
    missing = 7;
    assert(!dsi_panel_parse_k9e_alpha(&p) && p.k9e_alpha.valid && !p.k9e_alpha.rgb_valid);
    assert(dsi_panel_set_fod_hbm(&p, true) == -ENODATA && !lookups);
    missing = 0;
    int permanent[] = {1,-EINVAL,-ENOENT,-ENXIO,-EIO,-EAGAIN};
    for (u32 i = 0; i < ARRAY_SIZE(permanent); ++i) {
        item_error = permanent[i];
        int before = lookups;
        assert(!dsi_panel_parse_k9e_alpha(&p) && !p.k9e_alpha.rgb_valid);
        dsi_panel_retry_k9e_rgb(&p);
        assert(!p.k9e_alpha.rgb_retry && lookups==before+1);
        assert(dsi_panel_set_fod_hbm(&p, true) == -ENODATA && !smem_reads);
    }
    for (int k = 0; k < 8; ++k) {
        item_error = k & 1 ? -EPROBE_DEFER : -ETIMEDOUT;
        int before = lookups;
        assert(!dsi_panel_parse_k9e_alpha(&p) && !p.k9e_alpha.rgb_valid);
        assert(p.k9e_alpha.rgb_retry && lookups==before+1);
        assert(dsi_panel_set_fod_hbm(&p,true)==-ENODATA && lookups==before+1);
        if (k < 6) item_error = 0;
        item_size = k/2 == 1 ? 14 : 20;
        smem[14] = k/2 == 2;
        retry_in_get = &p;
        dsi_panel_retry_k9e_rgb(&p);
        retry_in_get = NULL;
        item_error = smem[14] = 0;
        item_size = 20;
        dsi_panel_retry_k9e_rgb(&p);
        assert(lookups==before+2 && !p.k9e_alpha.rgb_retry && p.k9e_alpha.rgb_valid==(k<2));
        if (k<2) assert(!memcmp(p.k9e_alpha.white_rgb, rgb, 6));
        else assert(dsi_panel_set_fod_hbm(&p, true)==-ENODATA);
    }
    for (item_size = 0; item_size <= 64; ++item_size) {
        bool valid = item_size == 20 || item_size == 24;
        int previous = smem_reads;
        assert(!dsi_panel_parse_k9e_alpha(&p) && p.k9e_alpha.valid);
        assert(p.k9e_alpha.rgb_valid == valid && smem_reads == previous + valid);
        assert(!p.k9e_alpha.rgb_retry);
        if (valid) assert(!memcmp(p.k9e_alpha.white_rgb, rgb, 6));
        else assert(dsi_panel_set_fod_hbm(&p, true) == -ENODATA);
    }
    item_size = (size_t)-1;
    assert(!dsi_panel_parse_k9e_alpha(&p) && !p.k9e_alpha.rgb_valid);
    item_size = slot == 5 ? 20 : 24;
    for (int i = 14; i < 20; ++i) {
        smem[i] = 1;
        assert(!dsi_panel_parse_k9e_alpha(&p) && !p.k9e_alpha.rgb_valid);
        smem[i] = 0;
    }
    for (int i = 0; i < 6; i += 2) {
        smem[i] = 0x10;
        assert(!dsi_panel_parse_k9e_alpha(&p) && !p.k9e_alpha.rgb_valid);
        smem[i] = smem[i+1] = 0;
        assert(!dsi_panel_parse_k9e_alpha(&p) && !p.k9e_alpha.rgb_valid);
        memcpy(smem, rgb, 6);
    }
    assert(!dsi_panel_parse_k9e_alpha(&p));
    info.dsc_enabled = false;
    assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    info.dsc_enabled = true;
    info.dsc.config.dsc_panel_id++;
    assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    info.dsc.config.dsc_panel_id--;
    set->count = slot;
    assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    set->count = count;
    commands[slot].msg.tx_buf = NULL;
    assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    commands[slot].msg.tx_buf = bytes;
    bytes[0] = 0x6f;
    assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    bytes[0] = 0x87;
    bytes[1] ^= 1;
    assert(dsi_panel_set_fod_hbm(&p, true) == -EINVAL);
    bytes[1] ^= 1;
    commands[slot].msg.tx_len = 2;
    assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    commands[slot].msg.tx_len = 3;
    commands[slot].msg.type = 0x15;
    assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    commands[slot].msg.type = 0x39;
    p.k9e_alpha.last_nonzero = 4096;
    assert(dsi_panel_set_fod_hbm(&p, true) == -ERANGE);
    assert(!writes && !p.fod_hbm_dirty && !p.fod_hbm_enabled && bytes[1] == 15 && bytes[2] == 255);
    p.k9e_alpha.last_nonzero = 0;
    set->count = count - 1;
    assert(dsi_panel_set_fod_hbm(&p, true) == -EINVAL);
    set->count = count;
    p.local_hbm_on_1000nit_51_index = -2;
    assert(dsi_panel_set_fod_hbm(&p, true) == -EINVAL);
    p.local_hbm_on_1000nit_51_index = slot + 1;
    assert(dsi_panel_set_fod_hbm(&p, true) == -EINVAL);
    p.local_hbm_on_1000nit_51_index = -1;
    check_templates();
    for (int i = slot-5; i <= (int)slot-3; ++i) {
        struct dsi_cmd_desc saved = commands[i];
        commands[i].msg.tx_len--;
        assert(dsi_panel_set_fod_hbm(&p, true) == -EINVAL);
        commands[i] = saved;
        commands[i].msg.type = 0x15;
        assert(dsi_panel_set_fod_hbm(&p, true) == -EINVAL);
        commands[i] = saved;
        commands[i].msg.tx_buf = NULL;
        assert(dsi_panel_set_fod_hbm(&p, true) == -EINVAL);
        commands[i] = saved;
        commands[i].msg.tx_buf[1] ^= 1;
        assert(dsi_panel_set_fod_hbm(&p, true) == -EINVAL);
        commands[i].msg.tx_buf[1] ^= 1;
        check_templates();
    }
    fail_copy = 1;
    assert(dsi_panel_set_fod_hbm(&p, true) == -ENOMEM && !allocated);
    check_templates();
    fail_copy = 0;
    esd_in_copy = &p.esd_recovery_pending;
    assert(dsi_panel_set_fod_hbm(&p, true) == -EAGAIN && !allocated);
    check_templates();
    esd_in_copy = NULL;
    p.esd_recovery_pending = 0;
    p.fod_hbm_requested = false;
    assert(dsi_panel_set_fod_hbm(&p, true) == -ECANCELED && !allocated);
    check_templates();
    p.fod_hbm_requested = true;
    p.k9e_release_session = 1;
    assert(dsi_panel_set_fod_hbm(&p, true) == -ECANCELED && !allocated);
    check_templates();
    p.k9e_release_session = 0;
    assert(!writes && !p.fod_hbm_dirty && !p.fod_hbm_enabled);
    tx_rc = -EIO;
    assert(dsi_panel_set_fod_hbm(&p, true) == -EIO && writes == 1);
    assert(!allocated && p.fod_hbm_dirty && !p.fod_hbm_enabled);
    check_templates();
    tx_rc = writes = 0;
    int init_reads = lookups;
    for (u32 level = 0; level < 4096; ++level) {
        assert(!dsi_panel_set_backlight(&p, level));
        assert(p.k9e_aod.valid && p.k9e_aod.normal == level);
        assert(!dsi_panel_set_backlight(&p, 0));
        assert(p.k9e_aod.valid && !p.k9e_aod.normal);
        assert(p.k9e_alpha.last_nonzero == level && p.bl_config.real_bl_level == 0);
        for (int high = 0; high <= (slot == 10); ++high) {
            if (slot == 10) p.doze_mode_active = high ? DSI_DOZE_MODE_LP_HBM : DSI_DOZE_MODE_LP_LBM;
            u32 cap = high ? 245 : 20;
            u32 expected = k9e_alpha_table[slot == 5 ? level : min(level, cap)];
            p.fod_hbm_enabled = false;
            assert(!dsi_panel_set_fod_hbm(&p, true) && p.fod_hbm_enabled);
            assert(sent_aa[0] == 0x87 && sent_aa[1] == expected >> 8 && sent_aa[2] == (expected & 0xff));
            check_templates();
            assert(!memcmp(commands[slot + 2].msg.tx_buf, "\x6f\x02", 2));
            assert(!memcmp(commands[slot + 3].msg.tx_buf, "\x87\x05", 2));
        }
    }
    assert(writes == (slot == 5 ? 4096 : 8192));
    assert(!allocated && init_reads == lookups);
    p.k9e_alpha.rgb_valid = p.fod_hbm_requested = false;
    p.local_hbm_off_to_normal_51_index = -1;
    struct dsi_cmd_desc off = {0};
    info.cmd_sets[slot == 5 ? DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_NORMAL :
                             DSI_CMD_SET_MI_LOCAL_HBM_OFF_TO_HLPM] =
        (struct dsi_panel_cmd_set){&off, 1};
    assert(!dsi_panel_set_fod_hbm(&p, false) && !p.fod_hbm_enabled);
    bl_rc = -EIO;
    assert(dsi_panel_set_backlight(&p, 12) == -EIO && p.k9e_alpha.last_nonzero == 4095);
    assert(!p.k9e_aod.valid);
    bl_rc = 0;
    p.esd_recovery_pending = 1;
    assert(dsi_panel_set_backlight(&p, 12) == -EAGAIN && p.k9e_alpha.last_nonzero == 4095);
}
int main(void) {
    assert(k9e_alpha_table[0] == 0 && k9e_alpha_table[20] == 487);
    assert(k9e_alpha_table[245] == 1552 && k9e_alpha_table[4095] == 4095);
"""


def check(root, out):
    panel = (root / DSI / "dsi_panel.c").read_text()
    code = MOCK + alpha_declarations(root) + PANEL
    code += extract((root / DSI / "dsi_panel.h").read_text(),
                    r"^static inline bool k9e_fod_released\(.*?^\}")
    code += extract(panel, r"^static bool dsi_panel_read_k9e_rgb\(.*?^\}")
    code += extract(panel, r"^static void dsi_panel_retry_k9e_rgb\(.*?^\}")
    init = extract(panel, r"^int dsi_panel_drv_init\(.*?^\}")
    assert init.index("dsi_panel_retry_k9e_rgb(panel)") < init.index("mutex_lock(&panel->panel_lock)")
    assert panel.count("dsi_panel_retry_k9e_rgb(") == 2
    for name in ("parse_k9e_alpha", "prepare_k9e_alpha", "tx_k9e_white", "set_fod_hbm", "set_backlight"):
        code += extract(panel, rf"^(?:static )?int dsi_panel_{name}\(.*?^\}}")
    code += CASES + "".join(build_modes(out)) + "return 0;\n}\n"
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / ("test.exe" if os.name == "nt" else "test")
        subprocess.run([os.getenv("HOSTCC", "gcc"), "-std=gnu11", "-O2", "-Wall",
                        "-Werror", "-x", "c", "-", "-o", str(exe)],
                       input=code.encode(), cwd=work, check=True)
        subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    if sys.argv[1] == "--import":
        import_table(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        check(Path(sys.argv[1]), Path(sys.argv[2]))
        print("K9E 0x87 and D0: 60/120 Hz, two SMEM layouts, normal and two AOD levels, invalid slots and 4096 values passed")
