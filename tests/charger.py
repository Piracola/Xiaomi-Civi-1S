# SPDX-License-Identifier: GPL-2.0-only
"""Offline K9E charger tests. No module is loaded or hardware accessed."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from elftools.elf.elffile import ELFFile


CONFIG = {"BQ_CLOUD_AUTHENTICATION", "BQ_FG_1S", "BQ_FUEL_GAUGE", "BQ2597X", "ZIJIN_K8_CHARGER"}
OTHER_LAYOUTS = {"AI_RSOC_M20", "DUAL_FUEL_GAUGE", "MI_WIRELESS",
                 "RENOIR_FOR_BUILD", "VENUS_FOR_BUILD", "REDWOOD_FOR_BUILD"}
EXPORT = "qti_battery_charger_get_prop"
CRC = 0x47653D56
CHARGER_SHA = "9ce33c69b9d72f270537b1de42746920ae1ba6ba47284c54db76a16540e02be6"
FLASH_SHA = "718af6a02f5f662da9e39ca2b3423ff54fd242fc45a62cb6c070dcede898451c"
READ_ONLY = ("shipmode_count_reset", "sport_mode", "cell1_volt",
             "cell2_volt", "fg_vendor", "last_node")
# Protocol IDs observed independently in the K8 release's scalar requests.
NAMES = """FASTCHGMODE APDO_MAX THERMAL_REMOVE VOTER_DEBUG FG_RM
WLSCHARGE_CONTROL_LIMIT MTBF_CURRENT FAKE_TEMP QBG_VBAT QBG_VPH_PWR QBG_TEMP
FB_BLANK_STATE THERMAL_TEMP TYPEC_MODE NIGHT_CHARGING SMART_BATT FG1_QMAX FG1_RM
FG1_FCC FG1_SOH FG1_FCC_SOH FG1_CYCLE FG1_FAST_CHARGE FG1_CURRENT_MAX FG1_VOL_MAX
FG1_TSIM FG1_TAMBIENT FG1_TREMQ FG1_TFULLQ""".split()
IDS = {name: i for i, name in enumerate(NAMES, 62)}
IDS.update(dict(SERVER_SN=91, SERVER_RESULT=92, ADSP_RESULT=93,
                SHIPMODE_COUNT_RESET=94, SPORT_MODE=95, CELL1_VOLT=96,
                CELL2_VOLT=97, FG_VENDOR_ID=98, LAST_NODE=99))


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def get_struct(source, name):
    return re.search(r"^(?:enum|struct) " + name + r" \{.*?^\};", source,
                     re.MULTILINE | re.DOTALL)[0]


def host_check(kernel, opts):
    """Compile the actual helper bodies, with the transport replaced by a model."""
    path = kernel / "drivers/power/supply"
    hdr = (path / "qti_battery_charger.h").read_text()
    source = (path / "qti_battery_charger.c").read_text()
    lib = (kernel / "include/linux/soc/qcom/battery_charger.h").read_text()
    notifier = (kernel / "include/drm/mi_disp_notifier.h").read_text()
    enum = get_struct(hdr, "xm_property_id")
    require("INIT_WORK(&bcdev->fb_notifier_work, battery_chg_fb_notifier_work);" in source and
            "cancel_work_sync(&bcdev->fb_notifier_work);" in source and
            "battery_chg_publish(bcdev);" in source, "display worker lifetime")
    symbols = re.findall(r"defined\((CONFIG_[0-9A-Z_]+)\)", enum)
    definitions = [f"#define {k} 1" for k in sorted(set(symbols))
                   if k + "=y" in opts]
    definitions += re.findall(r"^#define\s+FB_(?:UN)?BLANK\s+\d+", source, re.MULTILINE)
    thermal = (kernel / "include/linux/thermal.h").read_text()
    definitions.append(re.search(r"^#define\s+THERMAL_TEMP_INVALID\s+-\d+",
                                 thermal, re.MULTILINE)[0])
    definitions += re.findall(r"^#define\s+MI_DISP_DPMS_(?:EARLY_)?EVENT\s+\w+",
                              notifier, re.MULTILINE)
    definitions.append(re.search(r"^enum \{[^}]*MI_DISP_DPMS_ON[^}]*\};",
                                 notifier, re.MULTILINE)[0])
    definitions += re.findall(
        r"^#define\s+(?:MSG_OWNER_BC|MSG_TYPE_REQ_RESP|BC_BATTERY_STATUS_GET|"
        r"BC_BATTERY_STATUS_SET|BC_XM_STATUS_[SG]ET|BC_SHIP_MODE_REQ_SET|BC_SHUTDOWN_REQ_SET|BC_WAIT_TIME_MS)\s+\w+",
        hdr, re.MULTILINE)
    values = {"XM_PROP_" + k: v for k, v in IDS.items()}
    values.update(XM_PROP_UVDM_STATE=60, XM_PROP_MAX=100,
                  BATTERY_RESISTANCE=0, BATT_RESISTANCE=22, BATT_CHG_CTRL_LIM=10,
                  BATT_CONSTANT_CURRENT=12, BATT_CAPACITY=4)
    checks = [f'_Static_assert({name} == {v}, "{name}");' for name, v in values.items()]
    body = source[source.index("static int battery_chg_write_locked("):
                  source.index("static int get_property_id(")]
    for name in ("battery_chg_state_cb", "fb_notifier_callback", "battery_chg_fb_notifier_work",
                 "battery_chg_publish", "battery_chg_quiesce",
                 "battery_chg_ship_mode", "battery_chg_shutdown",
                 "get_property_id", "battery_psy_set_fcc", "battery_psy_set_charge_current",
                 "battery_psy_set_prop", "power_supply_read_temp"):
        body += re.search(r"^static (?:int|void) " + name + r"\(.*?^\}",
                          source, re.MULTILINE | re.DOTALL)[0] + "\n"
    vendor = (path / "qti_battery_charger_xiaomi.c").read_text()
    require("int rc = k8_read_server_sn(bcdev, test);" in vendor, "serial reader disconnected")
    body += re.search(r"^static int k8_read_server_sn\(.*?^\}", vendor,
                      re.MULTILINE | re.DOTALL)[0]
    parts = [*definitions, PRELUDE, get_struct(notifier, "mi_disp_id"),
             get_struct(notifier, "mi_disp_notifier"), get_struct(hdr, "psy_type"),
             get_struct(hdr, "battery_property_id"), get_struct(lib, "battery_charger_prop"),
             enum, get_struct(hdr, "battery_charger_req_msg"), get_struct(hdr, "ship_mode_type"),
             get_struct(hdr, "battery_charger_ship_mode_req_msg"),
             get_struct(hdr, "battery_charger_shutdown_req_msg"),
             get_struct(hdr, "battery_charger_resp_msg"), get_struct(hdr, "k8_pending_reply"),
             *checks, TRANSPORT, body, SCENARIOS]
    with tempfile.TemporaryDirectory(prefix="zijin-k8-") as tmp:
        exe = Path(tmp) / ("reply.exe" if os.name == "nt" else "reply")
        subprocess.run(["gcc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-x", "c", "-", "-o", str(exe)], input="\n".join(parts),
                       text=True, check=True, cwd=tmp)
        subprocess.run([str(exe)], cwd=tmp, timeout=10, check=True)
    return len(values)


def module(path, digest=None):
    data = path.read_bytes()
    if digest:
        require(hashlib.sha256(data).hexdigest() == digest, path.name)
    elf = ELFFile(io.BytesIO(data))
    require(elf.header.e_machine == "EM_AARCH64" and elf.little_endian, path.name)
    return elf


def check_elf(charger, flash, stock):
    symbols = {s.name: s for s in charger.get_section_by_name(".symtab").iter_symbols()}
    crc = symbols["__crc_" + EXPORT]
    require(crc["st_shndx"] == "SHN_ABS" and crc["st_value"] == CRC, "charger export")
    require("__ksymtab_" + EXPORT in symbols, "missing charger export")
    imports = {name.split(b"\0", 1)[0].decode(): value for value, name in
               struct.iter_unpack("<Q56s", flash.get_section_by_name("__versions").data())}
    require(imports.get(EXPORT) == CRC, "flash dependency")
    for key in READ_ONLY:
        sym = symbols["class_attr_" + key]
        data = charger.get_section(sym["st_shndx"]).data()
        mode, = struct.unpack_from("<H", data, sym["st_value"] + 8)
        require(mode == (0o644 if stock and key in READ_ONLY[:2] else 0o444), key)
    for key, mode in (("server_sn", 0o444), ("server_result", 0o644), ("adsp_result", 0o444)):
        sym = symbols["class_attr_" + key]
        data = charger.get_section(sym["st_shndx"]).data()
        require(struct.unpack_from("<H", data, sym["st_value"] + 8)[0] == mode, key)
    if not stock:
        return
    # The pinned ARM64 ELF has MOVZ Xn, #property_id, LSL #32 before the call.
    # Check the property immediate and call relocation together, including stores.
    functions = {s.name.split("$")[0]: s for s in symbols.values()
                 if s["st_info"]["type"] == "STT_FUNC" and ".cfi_jt" not in s.name}
    text = charger.get_section_by_name(".text").data()
    syms = charger.get_section_by_name(".symtab")
    writer = symbols["battery_chg_write"]
    calls = set()
    queue_calls = set()
    for rel in charger.get_section_by_name(".rela.text").iter_relocations():
        target = syms.get_symbol(rel["r_info_sym"])
        if rel["r_info_type"] == 283 and target.name == "queue_work_on":
            queue_calls.add(rel["r_offset"])
        if (rel["r_info_type"] == 283 and
                target["st_shndx"] == writer["st_shndx"] and
                target["st_value"] + rel["r_addend"] == writer["st_value"]):
            calls.add(rel["r_offset"])
    callback = functions["fb_notifier_callback"]
    start = callback["st_value"]
    end = start + callback["st_size"]
    require(any(start <= pos < end for pos in queue_calls) and
            not any(start <= pos < end for pos in calls), "K8 deferred display callback")
    aliases = dict(FASTCHGMODE="fastchg_mode", QBG_VPH_PWR="vph_pwr",
                   FG1_FAST_CHARGE="fg1_fastcharge", FG_VENDOR_ID="fg_vendor")
    request = {"qti_battery_charger_get_prop": 22, "battery_psy_set_prop": 10}
    for name, value in IDS.items():
        if name == "FB_BLANK_STATE":
            request["battery_chg_fb_notifier_work"] = value
        elif name == "THERMAL_TEMP":
            request["power_supply_read_temp"] = value
        else:
            fn = aliases.get(name, name.lower())
            request[fn + "_show"] = value
            if value in (64, 65, 67, 68, 69, 76, 77, 92):
                request[fn + "_store"] = value
    for name, value in request.items():
        fn = functions[name]
        start = fn["st_value"]
        end = start + fn["st_size"]
        if name == "server_sn_show":
            require(sum(start <= pos < end for pos in calls) == 8, "K8 serial word count")
        immediates = set()
        for pos in range(start, end, 4):
            word, = struct.unpack_from("<I", text, pos)
            if word & 0xffe00000 == 0xd2c00000 and any(
                    pos < call < min(end, pos + 100) for call in calls):
                immediates.add((word >> 5) & 0xffff)
        require(value in immediates, (name, value, immediates))
    return len(request)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("kernel", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--source-only", action="store_true",
                   help="Use the board fragment alone and skip built ELF checks")
    p.add_argument("--stock", type=Path, help="Original public vendor_modules directory")
    args = p.parse_args()
    cfg = (args.kernel / "arch/arm64/configs/vendor/zijin_QGKI.config"
           if args.source_only else args.out / ".config")
    opts = set(cfg.read_text().splitlines())
    for key in CONFIG:
        require(f"CONFIG_{key}=y" in opts, key)
    for key in OTHER_LAYOUTS:
        require(f"CONFIG_{key}=y" not in opts, key)
    results = {"source_constants": host_check(args.kernel, opts)}
    if not args.source_only:
        require("CONFIG_QTI_BATTERY_CHARGER=m" in opts, "charger linkage")
        require("CONFIG_LEDS_QTI_FLASH=m" in opts, "flash linkage")
        check_elf(module(args.out / "drivers/power/supply/qti_battery_charger_main.ko"),
                  module(args.out / "drivers/leds/leds-qti-flash.ko"), False)
        results.update(read_only_nodes=len(READ_ONLY), auth_nodes=3, flash_crc=hex(CRC))
    if args.stock:
        results["stock_requests"] = check_elf(
            module(args.stock / "qti_battery_charger_main_k8.ko", CHARGER_SHA),
            module(args.stock / "leds-qti-flash.ko", FLASH_SHA), True)
    print(json.dumps(results))


# Host-only test doubles. The helper functions under test are taken from the
# patched kernel at test time. The checks never issue a real GLINK operation.
PRELUDE = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#ifndef EREMOTEIO
#define EREMOTEIO 121
#endif
#ifndef ESHUTDOWN
#define ESHUTDOWN 108
#endif
typedef uint32_t u32;
struct pmic_glink_hdr { u32 owner, type, opcode; };
typedef int spinlock_t;
struct completion { int done; };
#define DECLARE_BITMAP(k,n) bool k[n]
#define test_bit(k,b) ((b)[k])
#define __set_bit(k,b) ((b)[k] = true)
#define __clear_bit(k,b) ((b)[k] = false)
enum pmic_glink_state { PMIC_GLINK_STATE_DOWN, PMIC_GLINK_STATE_UP };
#define READ_ONCE(v) (v)
#define U32_MAX UINT32_MAX
#define lockdep_assert_held(p) assert(*(p))
#define WRITE_ONCE(v,x) ((v)=(x))
#define atomic_read(p) (*(p))
#define atomic_set(p,v) (*(p)=(v))
#define bitmap_zero(b,n) memset((b), 0, sizeof(b))
#define container_of(p,t,f) ((t *)((char *)(p)-offsetof(t, f)))
struct work_struct { bool pending; };
#define schedule_work(p) ((p)->pending = true)
#define WARN_ON(x) assert(!(x))
#define SYS_RESTART 1
#define SYS_HALT 2
#define SYS_POWER_OFF 3
#define NOTIFY_DONE 0
#define NOTIFY_OK 1
#define pr_emerg(...) ((void)0)
#define pr_err_ratelimited(...) ((void)0)
#define pr_debug(...) ((void)0)
#define pr_err(...) ((void)0)
#define mutex_lock(p) do { assert(!*(p)); *(p) = 1; } while (0)
#define mutex_unlock(p) do { assert(*(p)); *(p) = 0; } while (0)
#define spin_lock_irqsave(p,f) do { (f) = 1; mutex_lock(p); } while (0)
#define spin_unlock_irqrestore(p,f) do { assert(f); mutex_unlock(p); } while (0)
#define reinit_completion(p) ((p)->done = 0)
#define complete(p) ((p)->done = 1)
#define complete_all(p) complete(p)
static int finish_wait(struct completion *p);
#define wait_for_completion_timeout(p,t) finish_wait(p)
"""

TRANSPORT = r"""
#include <limits.h>
enum power_supply_property {
    POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT=1, POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT
};
union power_supply_propval { int intval; };
struct notifier_block { int dummy; };
struct power_supply { void *priv; };
struct thermal_zone_device { struct power_supply *devdata; };
typedef int64_t ktime_t, s64;
static ktime_t now_ms = 10;
static ktime_t sleep_ms;
#define ktime_get() now_ms
#define ktime_get_boottime() (now_ms + sleep_ms)
#define ktime_ms_delta(a,b) ((a) - (b))
#define power_supply_get_drvdata(p) ((p)->priv)
struct psy_state {
    u32 prop[XM_PROP_MAX], prop_count, opcode_get, opcode_set;
    enum power_supply_property map[BATT_PROP_MAX];
    void *psy;
};
struct battery_chg_dev {
    bool debug_battery_detected, block_tx, initialized;
    int state, rw_lock;
    bool published;
    int curr_thermal_level, num_thermal_levels, last_temp;
    struct work_struct subsys_up_work, fb_notifier_work;
    ktime_t last_temp_time;
    bool ship_mode_en;
    struct notifier_block fb_notifier, shutdown_notifier, reboot_notifier;
    int blank_state;
    struct completion ack;
    struct k8_pending_reply k8;
    struct battery_chg_dev *client;
    struct psy_state psy_list[PSY_TYPE_MAX];
};
static int pmic_glink_write(struct battery_chg_dev *, void *, int);
"""

SCENARIOS = r"""
enum { SUCCESS, SILENT, TRANSPORT_ERROR, DENIED, WRONG_ID, WRONG_OP, TRUNCATED,
       WRONG_OWNER, WRONG_TYPE, LINK_DROP, QUIESCE, SERIAL, PARTIAL, RESET_DURING_SN,
       RESET_BEFORE_TX, RESET_WITHOUT_REPLY, EDGE_ACK, EDGE_REJECT, EDGE_ABORT,
       EDGE_RESET, TX_TIMEOUT, RESET_TX_FAILED, UP_AFTER_RETURN, ACK_WHILE_DOWN,
       TEMP_ACK_RESET, TEMP_NEGATIVE, TEMP_OVERFLOW, TEMP_UNDERFLOW, TEMP_INVALID,
       BLANK_DURING_TX };
static unsigned int serial_words;
static unsigned int scenario, calls, sent_blank, stopping;
static struct battery_charger_resp_msg reply;
static struct battery_chg_dev *waiting;
static int finish_wait(struct completion *p)
{
    struct battery_chg_dev *d = waiting;
    if (!d)
        return p->done;
    waiting = NULL;
    assert(p == &d->k8.done && !p->done && !d->k8.lock && d->rw_lock);
    /* The timer expired, but the receiver acquires k8.lock before the caller. */
    if (scenario == EDGE_RESET) {
        battery_chg_state_cb(d, PMIC_GLINK_STATE_DOWN);
        battery_chg_state_cb(d, PMIC_GLINK_STATE_UP);
    } else if (scenario == EDGE_ABORT) {
        k8_abort(d, -ESHUTDOWN);
    } else {
        reply.ret_code = scenario == EDGE_REJECT;
        assert(k8_handle_reply(d, &reply, sizeof(reply)));
    }
    assert(p->done);
    return 0;
}
static int pmic_glink_write(struct battery_chg_dev *dev, void *data, int len)
{
    struct battery_charger_req_msg *req = data;
    const struct pmic_glink_hdr *hdr = data;
    if (hdr->opcode == BC_SHIP_MODE_REQ_SET || hdr->opcode == BC_SHUTDOWN_REQ_SET) {
        assert(dev->rw_lock && dev->k8.blank_stopped && !dev->k8.blank_pending);
        assert(hdr->owner == MSG_OWNER_BC && hdr->type == MSG_TYPE_REQ_RESP);
        if (hdr->opcode == BC_SHIP_MODE_REQ_SET) {
            const struct battery_charger_ship_mode_req_msg *ship = data;
            assert(len == sizeof(*ship) && ship->ship_mode_type == SHIP_MODE_PMIC);
        } else {
            assert(len == sizeof(struct battery_charger_shutdown_req_msg));
        }
        stopping = hdr->opcode;
        complete(&dev->ack);
        return 0;
    }
    assert(dev->rw_lock && len == sizeof(*req));
    if (req->hdr.opcode == BC_XM_STATUS_SET && req->property_id == XM_PROP_FB_BLANK_STATE) {
        assert(req->value == (u32)dev->blank_state && !dev->k8.blank_pending);
        sent_blank = req->value;
        if (scenario == BLANK_DURING_TX) {
            int on = MI_DISP_DPMS_ON;
            struct mi_disp_notifier event = { .disp_id = MI_DISPLAY_PRIMARY, .data = &on };
            assert(fb_notifier_callback(&dev->fb_notifier, MI_DISP_DPMS_EVENT, &event) == NOTIFY_OK);
            assert(dev->fb_notifier_work.pending && dev->k8.blank_pending);
        }
    }
    if (scenario == RESET_BEFORE_TX || scenario == RESET_WITHOUT_REPLY ||
        scenario == RESET_TX_FAILED) {
        /* The link can cycle after request setup and before the wire send. */
        battery_chg_state_cb(dev, PMIC_GLINK_STATE_DOWN);
        battery_chg_state_cb(dev, PMIC_GLINK_STATE_UP);
    }
    ++calls;
    reply = (struct battery_charger_resp_msg){
        .hdr = req->hdr, .property_id = req->property_id, .value = 459
    };
    switch (scenario) {
    case RESET_WITHOUT_REPLY:
    case SILENT: return 0;
    case TX_TIMEOUT: return -ETIMEDOUT;
    case TEMP_NEGATIVE: reply.value = (u32)-5; break;
    case TEMP_OVERFLOW: reply.value = INT_MAX / 1000 + 1; break;
    case TEMP_UNDERFLOW: reply.value = (u32)(INT_MIN / 1000 - 1); break;
    case TEMP_INVALID: reply.value = (u32)-274; break;
    case TEMP_ACK_RESET:
        assert(req->property_id == XM_PROP_THERMAL_TEMP);
        assert(k8_handle_reply(dev, &reply, sizeof(reply)));
        battery_chg_state_cb(dev, PMIC_GLINK_STATE_DOWN);
        battery_chg_state_cb(dev, PMIC_GLINK_STATE_UP);
        return 0;
    case RESET_TX_FAILED: return -EIO;
    case UP_AFTER_RETURN:
    case ACK_WHILE_DOWN:
        battery_chg_state_cb(dev, PMIC_GLINK_STATE_DOWN);
        if (scenario == ACK_WHILE_DOWN)
            assert(k8_handle_reply(dev, &reply, sizeof(reply)));
        return 0;
    case EDGE_ACK: case EDGE_REJECT: case EDGE_ABORT: case EDGE_RESET:
        assert(!waiting);
        waiting = dev;
        return 0;
    case TRANSPORT_ERROR: return -EIO;
    case DENIED: reply.ret_code = 1; break;
    case WRONG_ID: reply.property_id = XM_PROP_CELL2_VOLT; break;
    case WRONG_OP: reply.hdr.opcode = BC_XM_STATUS_SET; break;
    case TRUNCATED: --len; break;
    case WRONG_OWNER: ++reply.hdr.owner; break;
    case WRONG_TYPE: ++reply.hdr.type; break;
    case SERIAL:
    case PARTIAL:
    case RESET_DURING_SN: {
        int competing[8];
        assert(req->hdr.opcode == BC_XM_STATUS_GET && req->property_id == XM_PROP_SERVER_SN);
        assert(k8_read_server_sn(dev, competing) == -EBUSY);
        reply.value = ++serial_words;
        if (serial_words == 4) {
            if (scenario == PARTIAL)
                return -EIO;
            if (scenario == RESET_DURING_SN) {
                battery_chg_state_cb(dev, PMIC_GLINK_STATE_DOWN);
                battery_chg_state_cb(dev, PMIC_GLINK_STATE_UP);
            }
        }
        break;
    }
    case LINK_DROP: dev->state = PMIC_GLINK_STATE_DOWN; break;
    case QUIESCE: k8_abort(dev, -ESHUTDOWN); return 0;
    }
    k8_handle_reply(dev, &reply, len);
    return 0;
}
static void run_panel(struct battery_chg_dev *d)
{
    assert(d->fb_notifier_work.pending && !d->k8.lock && !d->rw_lock);
    d->fb_notifier_work.pending = false;
    battery_chg_fb_notifier_work(&d->fb_notifier_work);
    assert(!d->k8.lock && !d->rw_lock);
}

static void display_checks(void)
{
    struct battery_chg_dev d = { .initialized = true, .state = PMIC_GLINK_STATE_UP };
    struct psy_state *xm = &d.psy_list[PSY_TYPE_XM];
    int blank = MI_DISP_DPMS_POWERDOWN;
    struct mi_disp_notifier n = { .disp_id = MI_DISPLAY_PRIMARY, .data = &blank };
    const int sleep[] = {MI_DISP_DPMS_POWERDOWN, MI_DISP_DPMS_LP1, MI_DISP_DPMS_LP2};
    const int other[] = {MI_DISP_DPMS_STANDBY, MI_DISP_DPMS_SUSPEND, -1, 6};
    unsigned int base = calls;

    d.client = &d;
    xm->prop_count = XM_PROP_MAX;
    xm->opcode_set = BC_XM_STATUS_SET;
    scenario = SUCCESS;
#define PANEL() assert(fb_notifier_callback(&d.fb_notifier, MI_DISP_DPMS_EVENT, &n) == NOTIFY_OK)
    PANEL();
    assert(!d.fb_notifier_work.pending && d.k8.blank_pending && calls == base);
    battery_chg_publish(&d);
    run_panel(&d);
    assert(calls == ++base && sent_blank == FB_BLANK);

    blank = MI_DISP_DPMS_ON;
    assert(fb_notifier_callback(&d.fb_notifier, MI_DISP_DPMS_EARLY_EVENT, &n) == NOTIFY_OK);
    assert(fb_notifier_callback(&d.fb_notifier, MI_DISP_DPMS_EVENT, NULL) == NOTIFY_OK);
    n.data = NULL;
    PANEL();
    n.data = &blank;
    n.disp_id = MI_DISPLAY_SECONDARY;
    PANEL();
    n.disp_id = MI_DISPLAY_PRIMARY;
    for (unsigned int i = 0; i < sizeof(other) / sizeof(other[0]); i++) {
        blank = other[i];
        PANEL();
    }
    assert(d.blank_state == FB_BLANK && !d.fb_notifier_work.pending && calls == base);
    for (unsigned int i = 0; i < sizeof(sleep) / sizeof(sleep[0]); i++) {
        blank = MI_DISP_DPMS_ON;
        d.rw_lock = 1;
        PANEL();
        d.rw_lock = 0;
        assert(calls == base && d.blank_state == FB_UNBLANK);
        run_panel(&d);
        assert(calls == ++base && sent_blank == FB_UNBLANK);
        blank = sleep[i];
        PANEL();
        assert(calls == base && d.blank_state == FB_BLANK);
        run_panel(&d);
        assert(calls == ++base && sent_blank == FB_BLANK);
    }
    /* Coalesce the newest state, even if another request held rw_lock. */
    blank = MI_DISP_DPMS_ON;
    PANEL();
    blank = MI_DISP_DPMS_LP1;
    PANEL();
    assert(!write_property_id(&d, xm, XM_PROP_FB_BLANK_STATE, FB_UNBLANK));
    assert(calls == ++base && sent_blank == FB_BLANK);
    run_panel(&d);
    assert(calls == base && !d.fb_notifier_work.pending);
    scenario = BLANK_DURING_TX;
    PANEL();
    run_panel(&d);
    assert(calls == ++base && sent_blank == FB_BLANK);
    scenario = SUCCESS;
    run_panel(&d);
    assert(calls == ++base && sent_blank == FB_UNBLANK);

    /* Do not retry an unconfirmed write. Only a newer event may wait. */
    scenario = SILENT;
    PANEL();
    run_panel(&d);
    assert(calls == ++base && !d.fb_notifier_work.pending && !d.k8.blank_pending);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    assert(!d.fb_notifier_work.pending);
    blank = MI_DISP_DPMS_ON;
    PANEL();
    assert(!d.fb_notifier_work.pending && d.k8.blank_pending);
    assert(k8_handle_reply(&d, &reply, sizeof(reply) - 1));
    assert(!d.fb_notifier_work.pending);
    assert(k8_handle_reply(&d, &reply, sizeof(reply)));
    scenario = SUCCESS;
    run_panel(&d);
    assert(calls == ++base && sent_blank == FB_UNBLANK);

    blank = MI_DISP_DPMS_LP2;
    PANEL();
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_DOWN);
    run_panel(&d);
    assert(calls == base && d.k8.blank_pending);
    blank = MI_DISP_DPMS_ON;
    PANEL();
    assert(!d.fb_notifier_work.pending);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    run_panel(&d);
    assert(calls == ++base && sent_blank == FB_UNBLANK);
    scenario = RESET_WITHOUT_REPLY;
    PANEL();
    run_panel(&d);
    assert(calls == ++base && !d.k8.blank_pending && !d.fb_notifier_work.pending);
    blank = MI_DISP_DPMS_POWERDOWN;
    PANEL();
    assert(!d.fb_notifier_work.pending);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_DOWN);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    scenario = TRANSPORT_ERROR;
    run_panel(&d);
    assert(calls == ++base && sent_blank == FB_BLANK && !d.fb_notifier_work.pending);

    /* If ship mode is requested, it precedes ADSP shutdown at power-off. */
    PANEL();
    assert(battery_chg_ship_mode(&d.reboot_notifier, SYS_POWER_OFF, NULL) == NOTIFY_DONE);
    d.ship_mode_en = true;
    assert(battery_chg_ship_mode(&d.reboot_notifier, SYS_RESTART, NULL) == NOTIFY_DONE);
    assert(battery_chg_shutdown(&d.shutdown_notifier, SYS_HALT, NULL) == NOTIFY_DONE);
    assert(!stopping && d.k8.blank_pending && !d.k8.blank_stopped);
    assert(battery_chg_ship_mode(&d.reboot_notifier, SYS_POWER_OFF, NULL) == NOTIFY_DONE);
    assert(stopping == 0x36);
    run_panel(&d);
    PANEL();
    assert(!d.fb_notifier_work.pending && calls == base);
    assert(battery_chg_shutdown(&d.shutdown_notifier, SYS_POWER_OFF, NULL) == NOTIFY_DONE);
    assert(stopping == 0x37);

    /* A restart or teardown also cancels queued and future requests. */
    d.k8.blank_stopped = false;
    stopping = 0;
    PANEL();
    assert(battery_chg_shutdown(&d.shutdown_notifier, SYS_RESTART, NULL) == NOTIFY_DONE);
    assert(stopping == 0x37);
    run_panel(&d);
    PANEL();
    assert(!d.fb_notifier_work.pending && calls == base);
    d.k8.blank_stopped = false;
    PANEL();
    battery_chg_quiesce(&d);
    run_panel(&d);
    PANEL();
    assert(!d.published && !d.initialized && !d.k8.blank_pending &&
           !d.fb_notifier_work.pending && calls == base);
#undef PANEL
}

int main(void)
{
    struct battery_chg_dev d = { .initialized = true, .state = PMIC_GLINK_STATE_UP };
    struct psy_state *xm = &d.psy_list[PSY_TYPE_XM];
    struct psy_state *bat = &d.psy_list[PSY_TYPE_BATTERY];
    const u32 id = XM_PROP_CELL1_VOLT;
    d.client = &d;
    xm->prop_count = XM_PROP_MAX;
    xm->opcode_get = BC_XM_STATUS_GET;
    xm->opcode_set = BC_XM_STATUS_SET;
    bat->prop_count = BATT_PROP_MAX;
    bat->opcode_get = BC_BATTERY_STATUS_GET;
    bat->opcode_set = BC_BATTERY_STATUS_SET;
    assert(read_property_id(&d, xm, id) == 0 && xm->prop[id] == 459);
    assert(read_property_id(&d, bat, BATT_RESISTANCE) == 0);
    assert(bat->prop[BATT_RESISTANCE] == 459);
    for (u32 n = XM_PROP_SHIPMODE_COUNT_RESET; n < XM_PROP_MAX; ++n)
        assert(write_property_id(&d, xm, n, 0) == -EOPNOTSUPP);
    assert(read_property_id(&d, xm, XM_PROP_MAX) == -EINVAL);
    assert(calls == 2);
    assert(!k8_scalar_id(BC_BATTERY_STATUS_GET, BATT_CAPACITY));
    xm->prop[id] = 71;
    scenario = EDGE_ACK;
    assert(!read_property_id(&d, xm, id) && xm->prop[id] == 459 && !waiting);
    xm->prop[id] = 71;
    scenario = EDGE_REJECT;
    assert(read_property_id(&d, xm, id) == -EREMOTEIO && xm->prop[id] == 71);
    scenario = EDGE_ABORT;
    assert(read_property_id(&d, xm, id) == -ESHUTDOWN);
    scenario = EDGE_RESET;
    assert(read_property_id(&d, xm, id) == -ENOTCONN);
    scenario = SUCCESS;
    assert(!read_property_id(&d, xm, id));
    scenario = TX_TIMEOUT;
    assert(read_property_id(&d, xm, id) == -ETIMEDOUT);
    unsigned int sent = calls;
    scenario = SUCCESS;
    assert(!read_property_id(&d, xm, id) && calls == sent + 1);
    scenario = RESET_TX_FAILED;
    assert(read_property_id(&d, xm, id) == -EIO);
    scenario = SUCCESS;
    assert(!read_property_id(&d, xm, id));
    scenario = ACK_WHILE_DOWN;
    assert(read_property_id(&d, xm, id) == -ENOTCONN);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    scenario = SUCCESS;
    assert(!read_property_id(&d, xm, id));
    scenario = UP_AFTER_RETURN;
    assert(write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 100) == -ENOTCONN);
    sent = calls;
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    assert(write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 101) == -EAGAIN && calls == sent);
    assert(k8_handle_reply(&d, &reply, sizeof(reply)) && !d.k8.level_valid);
    scenario = RESET_WITHOUT_REPLY;
    assert(write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 100) == -ENOTCONN);
    sent = calls;
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    assert(write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 101) == -EAGAIN && calls == sent);
    assert(k8_handle_reply(&d, &reply, sizeof(reply)) && !d.k8.level_valid);
    scenario = RESET_BEFORE_TX;
    assert(write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 102) == -ENOTCONN);
    scenario = SUCCESS;
    assert(!write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 103));
    scenario = TRANSPORT_ERROR;
    assert(read_property_id(&d, xm, id) == -EIO);
    scenario = DENIED;
    assert(read_property_id(&d, xm, id) == -EREMOTEIO);
    scenario = QUIESCE;
    assert(read_property_id(&d, xm, id) == -ESHUTDOWN);
    scenario = LINK_DROP;
    assert(read_property_id(&d, xm, id) == -ENOTCONN);
    assert(read_property_id(&d, bat, BATT_RESISTANCE) == -ENOTCONN);
    d.state = PMIC_GLINK_STATE_UP;
    d.debug_battery_detected = d.block_tx = true;
    assert(read_property_id(&d, xm, id) == -EBUSY);
    d.block_tx = false;
    for (scenario = WRONG_ID; scenario <= WRONG_TYPE; ++scenario) {
        xm->prop[id] = 71;
        assert(read_property_id(&d, xm, id) == -ETIMEDOUT);
        unsigned int before = calls;
        assert(read_property_id(&d, xm, id) == -EAGAIN && calls == before);
        reply.hdr.owner = MSG_OWNER_BC;
        reply.hdr.type = MSG_TYPE_REQ_RESP;
        reply.hdr.opcode = BC_XM_STATUS_GET;
        reply.property_id = id;
        assert(k8_handle_reply(&d, &reply, sizeof(reply)));
        assert(xm->prop[id] == 71);
    }
    scenario = SUCCESS;
    assert(read_property_id(&d, xm, id) == 0 && xm->prop[id] == 459);
    scenario = SILENT;
    assert(write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 0) == -ETIMEDOUT);
    assert(write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 0) == -EAGAIN);
    assert(read_property_id(&d, xm, XM_PROP_CHIP_OK) == -ETIMEDOUT);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    assert(!d.subsys_up_work.pending);
    assert(write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 0) == -EAGAIN);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_DOWN);
    battery_chg_publish(&d);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    assert(d.subsys_up_work.pending);
    d.num_thermal_levels = 4;
    scenario = DENIED;
    assert(battery_psy_set_charge_current(&d, 1) == -EREMOTEIO);
    assert(!d.k8.level_valid && !d.curr_thermal_level);
    scenario = SUCCESS;
    assert(!battery_psy_set_charge_current(&d, 1));
    assert(d.k8.level_valid && d.curr_thermal_level == 1);
    unsigned int before = calls;
    assert(!battery_psy_set_charge_current(&d, 1) && calls == before);
    assert(!write_property_id(&d, bat, BATT_CHG_CTRL_LIM, 100));
    assert(!d.k8.level_valid && d.curr_thermal_level == 1);
    assert(!battery_psy_set_charge_current(&d, 1) && calls == before + 2);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_DOWN);
    assert(!d.k8.level_valid);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    assert(!battery_psy_set_charge_current(&d, 1) && calls == before + 3);
    assert(battery_psy_set_charge_current(&d, 4) == -EINVAL);
    assert(battery_psy_set_charge_current(&d, -1) == -EINVAL);
    scenario = UP_AFTER_RETURN;
    assert(battery_psy_set_charge_current(&d, 2) == -ENOTCONN);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    before = calls;
    assert(battery_psy_set_charge_current(&d, 2) == -EAGAIN && calls == before);
    assert(k8_handle_reply(&d, &reply, sizeof(reply)));
    assert(!d.k8.level_valid && d.curr_thermal_level == 1);
    scenario = EDGE_ACK;
    assert(!battery_psy_set_charge_current(&d, 2) && calls == before + 1);
    assert(d.k8.level_valid && d.curr_thermal_level == 2);
    before = calls;
    assert(!battery_psy_set_charge_current(&d, 2) && calls == before);
    scenario = SUCCESS;
    struct power_supply psy = { .priv = &d };
    const union power_supply_propval current = { .intval = 100000 };
    const enum power_supply_property fcc = POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT;
    bat->map[BATT_CONSTANT_CURRENT] = fcc;
    scenario = TRANSPORT_ERROR;
    assert(battery_psy_set_prop(&psy, fcc, &current) == -EIO);
    scenario = DENIED;
    assert(battery_psy_set_prop(&psy, fcc, &current) == -EREMOTEIO);
    assert(d.k8.level_valid && d.curr_thermal_level == 2);
    scenario = SUCCESS;
    assert(!battery_psy_set_prop(&psy, fcc, &current));
    assert(reply.property_id == BATT_CONSTANT_CURRENT && d.k8.level_valid &&
           d.curr_thermal_level == 2);
    struct thermal_zone_device tzd = { .devdata = &psy };
    int temp = 1;
    display_checks();
    scenario = TRANSPORT_ERROR;
    assert(power_supply_read_temp(&tzd, &temp) == -EIO && temp == 1);
    scenario = TEMP_ACK_RESET;
    int ret = power_supply_read_temp(&tzd, &temp);
    assert(ret == -ENODATA && temp == 1 && !d.last_temp_time);
    scenario = TEMP_OVERFLOW;
    assert(power_supply_read_temp(&tzd, &temp) == -ERANGE && temp == 1);
    scenario = TEMP_UNDERFLOW;
    assert(power_supply_read_temp(&tzd, &temp) == -ERANGE && temp == 1);
    scenario = TEMP_INVALID;
    assert(power_supply_read_temp(&tzd, &temp) == -ERANGE && temp == 1 && !d.last_temp_time);
    scenario = TEMP_NEGATIVE;
    assert(!power_supply_read_temp(&tzd, &temp) && temp == -5000);
    before = calls;
    now_ms += 4999;
    assert(!power_supply_read_temp(&tzd, &temp) && temp == -5000 && calls == before);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_DOWN);
    assert(power_supply_read_temp(&tzd, &temp) == -ENOTCONN && calls == before);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    scenario = SUCCESS;
    assert(!power_supply_read_temp(&tzd, &temp) && temp == 459000);
    assert(calls == before + 1);
    before = calls;
    sleep_ms += 3600000;
    scenario = TEMP_NEGATIVE;
    assert(!power_supply_read_temp(&tzd, &temp) && temp == -5000 && calls == before + 1);
    scenario = DENIED;
    now_ms += 5000;
    assert(power_supply_read_temp(&tzd, &temp) == -EREMOTEIO);
    assert(power_supply_read_temp(&tzd, &temp) == -EREMOTEIO);
    int words[8];
    unsigned int result = XM_PROP_SERVER_RESULT;
    assert(write_property_id(&d, xm, XM_PROP_SERVER_SN, 0) == -EOPNOTSUPP);
    assert(write_property_id(&d, xm, XM_PROP_ADSP_RESULT, 0) == -EOPNOTSUPP);
    assert(write_property_id(&d, xm, result, 0) == -EREMOTEIO);
    assert(read_property_id(&d, xm, XM_PROP_ADSP_RESULT) == -EREMOTEIO);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_DOWN);
    before = calls;
    assert(read_property_id(&d, xm, result) == -ENOTCONN);
    assert(write_property_id(&d, xm, result, 0) == -ENOTCONN);
    assert(k8_read_server_sn(&d, words) == -ENOTCONN && calls == before);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    scenario = WRONG_OP;
    assert(read_property_id(&d, xm, result) == -ETIMEDOUT);
    assert(read_property_id(&d, xm, result) == -EAGAIN);
    reply.hdr.opcode = BC_XM_STATUS_GET;
    assert(k8_handle_reply(&d, &reply, sizeof(reply)));
    assert(!xm->prop[result]);
    d.block_tx = true;
    assert(k8_read_server_sn(&d, words) == -EBUSY && !d.k8.sn_uncertain);
    d.block_tx = false;
    scenario = PARTIAL;
    assert(k8_read_server_sn(&d, words) == -EIO && serial_words == 4);
    assert(k8_read_server_sn(&d, words) == -EAGAIN && serial_words == 4);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_DOWN);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    scenario = RESET_DURING_SN;
    serial_words = 0;
    assert(k8_read_server_sn(&d, words) == -ENOTCONN && serial_words == 4);
    assert(k8_read_server_sn(&d, words) == -EAGAIN);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_DOWN);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    scenario = RESET_BEFORE_TX;
    before = calls;
    assert(k8_read_server_sn(&d, words) == -ENOTCONN && calls == before + 1);
    assert(k8_read_server_sn(&d, words) == -EAGAIN && calls == before + 1);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_DOWN);
    battery_chg_state_cb(&d, PMIC_GLINK_STATE_UP);
    scenario = SERIAL;
    serial_words = 0;
    assert(!k8_read_server_sn(&d, words) && serial_words == 8);
    for (int i = 0; i < 8; ++i)
        assert(words[i] == i + 1);
    assert(!d.k8.sn_busy && !d.k8.sn_uncertain);
    assert(!d.rw_lock && !d.k8.lock && !d.k8.opcode);
    return 0;
}
"""


if __name__ == "__main__":
    main()
