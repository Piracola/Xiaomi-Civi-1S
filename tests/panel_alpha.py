# SPDX-License-Identifier: GPL-2.0-only
"""Import the pinned MiCode K9E table and exercise the compiled overlay's 0x87 slots."""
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
typedef uint16_t u16;
#define MIPI_DSI_DCS_LONG_WRITE 0x39
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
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
    bool panel_initialized, fod_hbm_enabled, fod_hbm_dirty;
    int esd_recovery_pending, doze_mode_active, doze_mode_requested;
    int local_hbm_on_1000nit_51_index, local_hbm_off_to_normal_51_index;
};
static int missing, bad_index, writes, bl_rc;
static void k9e_doze_event(struct dsi_panel *panel) {
    assert(!panel->k9e_aod.uncertain && !panel->k9e_aod.zero);
}
static int panel_id(void *data, const char *name, u64 *id) {
    assert(!strcmp(name, "mi,panel-id"));
    *id = 0x004b394500420200ULL;
    return missing == 1 ? -EINVAL : 0;
}
static bool enabled(void *data, const char *name) {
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
        .name = "xiaomi 42 02 0a cmd mode dsc dsi panel"};
    enum dsi_cmd_set_type type = slot == 5 ? DSI_CMD_SET_MI_LOCAL_HBM_NORMAL_WHITE_1000NIT :
                                            DSI_CMD_SET_MI_LOCAL_HBM_HLPM_WHITE_1000NIT;
    struct dsi_panel_cmd_set *set = &info.cmd_sets[type];
    *set = (struct dsi_panel_cmd_set){commands, count};
    u8 *bytes = commands[slot].msg.tx_buf;
    u8 saved_d0[7];
    memcpy(saved_d0, commands[slot - 3].msg.tx_buf, sizeof(saved_d0));
    p.doze_mode_active = slot == 5 ? DSI_DOZE_MODE_NOLP : DSI_DOZE_MODE_LP_LBM;
    writes = 0;
    for (missing = 1; missing <= 6; ++missing) {
        assert(dsi_panel_parse_k9e_alpha(&p) < 0);
        assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    }
    missing = 0;
    bad_index = 2;
    assert(dsi_panel_parse_k9e_alpha(&p) < 0);
    assert(dsi_panel_set_fod_hbm(&p, true) < 0);
    bad_index = 0;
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
            assert(bytes[0] == 0x87 && bytes[1] == (expected >> 8) && bytes[2] == (expected & 0xff));
            assert(!memcmp(commands[slot - 3].msg.tx_buf, saved_d0, sizeof(saved_d0)));
            assert(!memcmp(commands[slot + 1].msg.tx_buf, "\x51\x07\xff", 3));
            assert(!memcmp(commands[slot + 2].msg.tx_buf, "\x6f\x02", 2));
            assert(!memcmp(commands[slot + 3].msg.tx_buf, "\x87\x05", 2));
        }
    }
    assert(writes == (slot == 5 ? 4096 : 8192));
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
    for name in ("parse_k9e_alpha", "update_k9e_alpha", "set_fod_hbm", "set_backlight"):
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
        print("K9E 0x87: 60/120 Hz, normal and two AOD levels, invalid slots and 4096 values passed")
