# SPDX-License-Identifier: GPL-2.0-only
"""Run real K8 battery callbacks with a host-side scalar transport."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from display_thermal import extract


def callbacks(root):
    supply = root / "drivers/power/supply"
    qti = (supply / "qti_battery_charger.c").read_text()
    ui = (root / "drivers/zijin/k8_capacity.c").read_text()
    sysfs = (supply / "power_supply_sysfs.c").read_text()
    for text, pattern in (
        (qti, r"^static const struct power_supply_desc batt_psy_desc = \{[^}]*"
              r"\.get_capacity_hundredths = k8_capacity_hundredths,"),
        (sysfs, r"^\s+ret = k8_supply_property\(psy, psp, &value\);"),
        (sysfs, r"^\s+ret = power_supply_show_property\(dev, dev_attr, prop_buf\);"),
        (ui, r"__ATTR\(power_mode, 0664, power_mode_show, power_mode_store\);"),
        (ui, r'\.name = "power_debug",'),
    ):
        extract(text, pattern)
    hdr = (supply / "qti_battery_charger.h").read_text()
    yield extract(hdr, r"^#define BATTERY_DIGEST_LEN 32$")
    yield extract(hdr, r"^#define BATTERY_SS_AUTH_DATA_LEN 4$")
    for name in ("xm_verify_digest_resp_msg", "xm_ss_auth_resp_msg"):
        yield extract(hdr, rf"^struct {name} \{{.*?^\}};")
    yield extract(qti, r"^static bool validate_message\(.*?^\}")
    yield extract(qti, r"^static int battery_chg_write_locked\(.*?^\}")
    yield extract(qti, r"^static void k8_abort\(.*?^\}")
    yield extract(qti, r"^static void k8_note_capacity\(.*?^\}")
    yield extract(qti, r"^static int battery_psy_get_prop\(.*?^\}")
    yield extract(qti, r"^static int k8_capacity_hundredths\(.*?^\}")
    yield extract((supply / "power_supply_core.c").read_text(),
                  r"^int power_supply_get_property\(.*?^\}")
    yield extract(ui, r"^static unsigned int k8_mode = \d+;")
    for name in ("power_mode_show", "power_mode_store"):
        yield extract(ui, rf"^static ssize_t {name}\(.*?^\}}")
    yield extract(ui, r"^int k8_supply_property\(.*?^\}")
    yield UEVENT
    yield extract(sysfs, r"^static int add_prop_uevent\(.*?^\}")


MOCK = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>

#ifndef ENODATA
#define ENODATA 61
#endif
#define CONFIG_BQ_FUEL_GAUGE 1
#define IS_ENABLED(x) 0
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define min(x, y) ((x) < (y) ? (x) : (y))
#define DIV_ROUND_UP(x, y) (((x) + (y) - 1) / (y))
#define DIV_ROUND_CLOSEST(x, y) (((x) + (y) / 2) / (y))
#define atomic_read(p) (*(p))
#define sysfs_emit sprintf
#define power_supply_get_drvdata(psy) ((psy)->priv)
#define PSY_TYPE_BATTERY 0
#define BATT_CAPACITY 4
typedef uint8_t u8;
typedef uint32_t u32;
enum power_supply_property {
    POWER_SUPPLY_PROP_CAPACITY, POWER_SUPPLY_PROP_MODEL_NAME,
    POWER_SUPPLY_PROP_TIME_TO_FULL_NOW, POWER_SUPPLY_PROP_TIME_TO_FULL_AVG,
    POWER_SUPPLY_PROP_TEMP, POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT,
    POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT_MAX
};
union power_supply_propval { int intval; const char *strval; };
struct class;
struct class_attribute;
struct psy_state { u32 prop[8], opcode_get, prop_count; const char *model; };
#define MSG_OWNER_BC 32778
#define MSG_TYPE_REQ_RESP 1
#define BC_BATTERY_STATUS_GET 0x30
#define U32_MAX UINT32_MAX
#define PMIC_GLINK_STATE_UP 1
#ifndef ESHUTDOWN
#define ESHUTDOWN 108
#endif
#define lockdep_assert_held(p) assert(*(p))
#define mutex_lock(p) take_mutex(p)
#define mutex_unlock(p) do { assert(*(p)); *(p) = 0; } while (0)
#define complete(p) (*(p) = 1)
#define reinit_completion(p) reset_ack(p)
#define wait_for_completion_timeout(p, t) (*(p))
#define pr_err(...) ((void)0)
#define spin_lock_irqsave(l, f) do { assert(!*(l)); (f) = 1; ++*(l); } while (0)
#define spin_unlock_irqrestore(l, f) do { assert((f) && *(l)); --*(l); } while (0)
struct k8_pending_reply {
    int lock, done, status;
    bool level_valid, sending, capacity_armed;
    u32 opcode, interrupted_opcode, capacity_seq, capacity_raw;
};
struct pmic_glink_hdr { u32 owner, type, opcode; };
struct battery_charger_req_msg {
    struct pmic_glink_hdr hdr;
    u32 battery_id, property_id, value;
};
struct battery_charger_resp_msg {
    struct pmic_glink_hdr hdr;
    u32 property_id, value, ret_code;
};
struct battery_chg_dev {
    struct k8_pending_reply k8;
    struct psy_state psy_list[1];
    struct battery_chg_dev *client;
    int rw_lock, state, last_temp_time, ack;
    bool initialized, debug_battery_detected, block_tx;
    int fake_soc, curr_thermal_level, num_thermal_levels;
};
struct power_supply;
struct power_supply_desc {
    int (*get_property)(struct power_supply *, enum power_supply_property,
                        union power_supply_propval *);
    int (*get_capacity_hundredths)(struct power_supply *);
};
struct power_supply {
    const struct power_supply_desc *desc;
    struct battery_chg_dev *priv;
    int use_cnt;
    bool initialized;
};
static int get_property_id(struct psy_state *pst, enum power_supply_property p)
{
    return p == POWER_SUPPLY_PROP_CAPACITY ? BATT_CAPACITY : 3;
}
static void k8_note_capacity(struct battery_chg_dev *, const struct battery_charger_resp_msg *, size_t);
static void k8_abort(struct battery_chg_dev *, int);
static bool validate_message(struct battery_charger_resp_msg *, size_t);
static int fault, calls;
enum sample {
    RECEIVE, SILENT, WRONG_ID, WRONG_OWNER, WRONG_TYPE, WRONG_OPCODE, DENIED,
    SHORT_REPLY, LONG_REPLY, PREVIOUS_READER, RESET_BEFORE_REPLY, RESET_AFTER_REPLY,
    DUPLICATE, TIMEOUT, SHUTDOWN, OLD_AT_REINIT
};
static enum sample outcome;
static bool unrelated_ack;
static void reset_ack(int *ack)
{
    struct battery_chg_dev *dev =
        (struct battery_chg_dev *)((char *)ack - offsetof(struct battery_chg_dev, ack));
    assert(dev->rw_lock && !dev->k8.lock);
    if (outcome == OLD_AT_REINIT) {
        /* A previous timeout's response must not claim the new sample. */
        struct battery_charger_resp_msg late = {
            .hdr = {MSG_OWNER_BC, MSG_TYPE_REQ_RESP, BC_BATTERY_STATUS_GET},
            .property_id = BATT_CAPACITY, .value = 1450
        };
        k8_note_capacity(dev, &late, sizeof(late));
        complete(ack);
    }
    *ack = 0;
}
static void take_mutex(int *lock)
{
    struct battery_chg_dev *dev =
        (struct battery_chg_dev *)((char *)lock - offsetof(struct battery_chg_dev, rw_lock));
    assert(!*lock && !dev->k8.lock);
    if (outcome == PREVIOUS_READER) {
        /* A kernel reader is finishing as the display path acquires rw_lock. */
        struct battery_charger_resp_msg reply = {
            .hdr = {MSG_OWNER_BC, MSG_TYPE_REQ_RESP, BC_BATTERY_STATUS_GET},
            .property_id = BATT_CAPACITY, .value = 1450
        };
        assert(!dev->k8.capacity_armed);
        k8_note_capacity(dev, &reply, sizeof(reply));
    }
    *lock = 1;
}
static int read_property_id(struct battery_chg_dev *dev, struct psy_state *pst, int id)
{
    assert(pst == &dev->psy_list[0] && (id == BATT_CAPACITY || id == 3));
    assert(!dev->rw_lock && !dev->k8.lock && !dev->k8.capacity_armed);
    ++calls;
    return fault;
}
static int pmic_glink_write(struct battery_chg_dev *dev, void *data, int len)
{
    struct battery_charger_req_msg *req = data;
    assert(len == sizeof(*req) && req->hdr.owner == MSG_OWNER_BC);
    assert(req->hdr.type == MSG_TYPE_REQ_RESP && req->hdr.opcode == BC_BATTERY_STATUS_GET);
    assert(req->property_id == BATT_CAPACITY && !req->battery_id && !req->value);
    assert(dev->rw_lock && !dev->k8.lock && dev->k8.capacity_armed && !dev->ack);
    ++calls;
    if (fault || outcome == TIMEOUT) return fault;
    if (unrelated_ack) complete(&dev->ack);
    if (outcome == SILENT || outcome == PREVIOUS_READER) return 0;
    struct battery_charger_resp_msg msg = {
        .hdr = req->hdr, .property_id = req->property_id,
        .value = dev->psy_list[0].prop[BATT_CAPACITY]
    };
    if (outcome == WRONG_ID) ++msg.property_id;
    if (outcome == WRONG_OWNER) ++msg.hdr.owner;
    if (outcome == WRONG_TYPE) ++msg.hdr.type;
    if (outcome == WRONG_OPCODE) ++msg.hdr.opcode;
    if (outcome == DENIED) ++msg.ret_code;
    if (outcome == RESET_BEFORE_REPLY) k8_abort(dev, -ENOTCONN);
    size_t len_rx = sizeof(msg) + (outcome == LONG_REPLY) - (outcome == SHORT_REPLY);
    if (msg.hdr.opcode == BC_BATTERY_STATUS_GET && validate_message(&msg, len_rx) &&
        msg.property_id < dev->psy_list[0].prop_count) {
        k8_note_capacity(dev, &msg, len_rx);
        complete(&dev->ack);
    }
    if (outcome == RESET_AFTER_REPLY) k8_abort(dev, -ENOTCONN);
    if (outcome == DUPLICATE) {
        msg.value = 100;
        k8_note_capacity(dev, &msg, len_rx);
    }
    if (outcome == SHUTDOWN) dev->initialized = false;
    return 0;
}
static int kstrtouint(const char *s, unsigned int base, unsigned int *dest)
{
    char *tail;
    if (*s == '-') return -EINVAL;
    errno = 0;
    unsigned long long v = strtoull(s, &tail, base);
    if (errno || v > UINT32_MAX) return -ERANGE;
    if (tail == s || (*tail && strcmp(tail, "\n"))) return -EINVAL;
    *dest = v;
    return 0;
}
"""

UEVENT = r"""
#define CONFIG_ZIJIN_K8_CHARGER 1
#define dev_get_drvdata(dev) ((dev)->psy)
struct device { struct power_supply *psy; };
struct kobj_uevent_env { int count; };
struct device_attribute { enum power_supply_property prop; };
struct power_supply_attr { struct device_attribute dev_attr; const char *prop_name; };
static struct power_supply_attr power_supply_attrs[] = {
    [POWER_SUPPLY_PROP_CAPACITY] = {{POWER_SUPPLY_PROP_CAPACITY}, "CAPACITY"},
    [POWER_SUPPLY_PROP_TEMP] = {{POWER_SUPPLY_PROP_TEMP}, "TEMP"}
};
static int power_supply_show_property(struct device *dev, struct device_attribute *attr,
                                      char *buf)
{
    union power_supply_propval v;
    int ret = k8_supply_property(dev->psy, attr->prop, &v);
    return ret ? ret : sprintf(buf, "%d\n", v.intval);
}
static int add_uevent_var(struct kobj_uevent_env *env, const char *fmt,
                          const char *name, const char *value)
{
    assert(!strcmp(fmt, "POWER_SUPPLY_%s=%s"));
    assert(!strcmp(name, "TEMP") && !strcmp(value, "26"));
    ++env->count;
    return 0;
}
"""

TEST = r"""
/* Positive-domain multiply-high sequences in K8 .text+0x24f8 and the
 * matching 5.4.274 Image at 0x2f1c6c. Independent of the division formulas. */
static unsigned int reference(unsigned int raw, unsigned int mode)
{
    uint64_t p = ((uint64_t)raw * 0x51eb851f) >> 37;
    if (mode < 2) return p;
    if (p < 21)
        p = ((__uint128_t)(100 * p + 0x4f) * 0x6666666666666667ULL) >> 69;
    else
        p = 25 + (((__uint128_t)(100 * p - 0x766) * 0x1323e34a2b10bf67ULL) >> 67);
    return p < 100 ? p : 100;
}

int main(void)
{
    struct battery_chg_dev dev = { .initialized = true, .state = PMIC_GLINK_STATE_UP };
    dev.client = &dev;
    dev.psy_list[0].opcode_get = BC_BATTERY_STATUS_GET;
    dev.psy_list[0].prop_count = 8;
    struct power_supply_desc desc = {battery_psy_get_prop, k8_capacity_hundredths};
    struct power_supply psy = {&desc, &dev, 1, true};
    union power_supply_propval v;
    u32 *raw = &dev.psy_list[0].prop[BATT_CAPACITY];
    enum power_supply_property cap = POWER_SUPPLY_PROP_CAPACITY;
    char buf[16], input[] = "0\n";

    assert(power_mode_show(NULL, NULL, buf) == 2 && !strcmp(buf, "1\n"));
    const char *bad[] = {"", "-1", "5", "256", "4294967296", "2x"};
    for (size_t i = 0; i < sizeof(bad) / sizeof(*bad); i++) {
        assert(power_mode_store(NULL, NULL, bad[i], strlen(bad[i])) < 0);
        assert(k8_mode == 1);
    }
    for (int mode = 0; mode <= 4; ++mode) {
        input[0] = '0' + mode;
        assert(power_mode_store(NULL, NULL, input, 2) == 2);
        assert(power_mode_show(NULL, NULL, buf) == 2 && !strcmp(input, buf));
        for (int i = 0; i <= 10000; ++i) {
            *raw = i;
            calls = 0;
            assert(!k8_supply_property(&psy, cap, &v));
            assert(calls == 1 && v.intval == (int)reference(i, mode));
            assert(!power_supply_get_property(&psy, cap, &v));
            assert(calls == 2 && v.intval == (i + 50) / 100);
            assert(*raw == (u32)i);
        }
    }
    *raw = 10001;
    v.intval = -1;
    assert(k8_supply_property(&psy, cap, &v) == -ENODATA && v.intval == -1);
    *raw = UINT32_MAX;
    assert(k8_supply_property(&psy, cap, &v) == -ENODATA && v.intval == -1);
    struct device battery = {&psy};
    struct kobj_uevent_env env = {0};
    dev.psy_list[0].prop[3] = 259;
    assert(!add_prop_uevent(&battery, &env, cap, buf) && !env.count);
    assert(!add_prop_uevent(&battery, &env, POWER_SUPPLY_PROP_TEMP, buf) && env.count == 1);
    /* Leave a plausible old value to catch readers that skip freshness. */
    *raw = 1450;
    assert(!k8_supply_property(&psy, cap, &v) && v.intval == 18);
    v.intval = -1;
    *raw = 1951;
    /* A generic ACK alone must not produce a capacity sample. */
    unrelated_ack = true;
    for (outcome = SILENT; outcome <= RESET_AFTER_REPLY; ++outcome) {
        assert(k8_supply_property(&psy, cap, &v) == -ENODATA && v.intval == -1);
        assert(!add_prop_uevent(&battery, &env, cap, buf) && env.count == 1);
    }
    unrelated_ack = false;
    for (outcome = DENIED; outcome <= LONG_REPLY; ++outcome) {
        assert(k8_supply_property(&psy, cap, &v) == -ETIMEDOUT && v.intval == -1);
        assert(!dev.ack && !dev.rw_lock && !dev.k8.lock && !dev.k8.capacity_armed);
    }
    int before = calls;
    dev.psy_list[0].opcode_get++;
    assert(k8_supply_property(&psy, cap, &v) == -EINVAL && calls == before);
    dev.psy_list[0].opcode_get--;
    dev.psy_list[0].prop_count = BATT_CAPACITY;
    assert(k8_supply_property(&psy, cap, &v) == -EINVAL && calls == before);
    dev.psy_list[0].prop_count = 8;
    fault = 100;
    assert(k8_supply_property(&psy, cap, &v) == -EIO && v.intval == -1);
    fault = 0;
    outcome = TIMEOUT;
    assert(k8_supply_property(&psy, cap, &v) == -ETIMEDOUT && v.intval == -1);
    assert(!dev.rw_lock && !dev.k8.lock && !dev.k8.capacity_armed);
    outcome = SHUTDOWN;
    assert(k8_supply_property(&psy, cap, &v) == -ESHUTDOWN && v.intval == -1);
    int sent = calls;
    assert(k8_supply_property(&psy, cap, &v) == -ESHUTDOWN && calls == sent);
    dev.initialized = true;
    dev.state = 0;
    assert(k8_supply_property(&psy, cap, &v) == -ENODATA && calls == sent);
    dev.state = PMIC_GLINK_STATE_UP;
    dev.debug_battery_detected = dev.block_tx = true;
    assert(k8_supply_property(&psy, cap, &v) == -ENODATA && calls == sent);
    dev.debug_battery_detected = dev.block_tx = false;
    outcome = OLD_AT_REINIT;
    assert(!k8_supply_property(&psy, cap, &v) && v.intval == 24);
    outcome = DUPLICATE;
    assert(!k8_supply_property(&psy, cap, &v) && v.intval == 24);
    outcome = RECEIVE;
    int failures[] = {-ETIMEDOUT, -EAGAIN, -ENOTCONN, -EIO};
    for (size_t i = 0; i < sizeof(failures) / sizeof(*failures); ++i) {
        env.count = 0;
        fault = failures[i];
        v.intval = -1;
        assert(k8_supply_property(&psy, cap, &v) == fault && v.intval == -1);
        assert(!dev.rw_lock && !dev.k8.lock && !dev.k8.capacity_armed);
        assert(!add_prop_uevent(&battery, &env, cap, buf) && !env.count);
        fault = 0;
        assert(!add_prop_uevent(&battery, &env, POWER_SUPPLY_PROP_TEMP, buf));
        assert(env.count == 1);
        assert(!k8_supply_property(&psy, cap, &v) && v.intval == 24);
    }
    dev.k8.capacity_seq = UINT32_MAX;
    assert(!k8_supply_property(&psy, cap, &v) && !dev.k8.capacity_seq);
    calls = 0;
    psy.use_cnt = 0;
    assert(k8_supply_property(&psy, cap, &v) == -ENODEV && !calls);
    psy.initialized = false;
    assert(k8_supply_property(&psy, cap, &v) == -EAGAIN && !calls);
    psy.initialized = true;
    psy.use_cnt = 1;
    dev.psy_list[0].prop[3] = 259;
    assert(!k8_supply_property(&psy, POWER_SUPPLY_PROP_TEMP, &v) && v.intval == 26);
    desc.get_capacity_hundredths = NULL;
    fault = -ETIMEDOUT;
    assert(add_prop_uevent(&battery, &env, cap, buf) == -ETIMEDOUT);
    fault = 0;
    assert(!k8_supply_property(&psy, cap, &v) && v.intval == 20);
    puts("K8 display and kernel capacity: 50005 pairs, modes, errors and fallback passed");
    return 0;
}
"""


def main(root):
    with tempfile.TemporaryDirectory() as folder:
        exe = Path(folder) / ("capacity.exe" if os.name == "nt" else "capacity")
        subprocess.run([os.environ.get("CC", "gcc"), "-std=gnu11", "-Wall", "-Wextra",
                        "-Werror", "-Wno-unused-parameter", "-x", "c", "-", "-o", exe],
                       input="\n".join([MOCK, *callbacks(root), TEST]), text=True, check=True)
        subprocess.run([exe], check=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
