# SPDX-License-Identifier: GPL-2.0-only
"""Exercise QTI cooling writes through the K8 transport with mock GLINK."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from display_thermal import extract


def callbacks(root):
    supply = root / "drivers/power/supply"
    thermal = root / "drivers/thermal"
    charger = (supply / "qti_battery_charger.c").read_text()
    header = (supply / "qti_battery_charger.h").read_text()
    helpers = (thermal / "thermal_helpers.c").read_text()
    defs = (root / "include/linux/thermal.h").read_text()
    for name in ("THERMAL_TEMP_INVALID", "THERMAL_NO_LIMIT", "THERMAL_MAX_LIMIT"):
        yield extract(defs, rf"^#define\s+{name}\s+.*?$")
    yield extract(defs, r"^enum thermal_trend \{.*?^\};")
    dts = root / "arch/arm64/boot/dts/vendor/qcom"
    extract((dts / "zijin-sm7325.dtsi").read_text(), r'#include "xiaomi-sm7325-common.dtsi"')
    extract((dts / "xiaomi-sm7325-common.dtsi").read_text(), r'#include "yupik-thermal-overlay.dtsi"')
    extract((dts / "yupik.dtsi").read_text(),
            r'battery_charger: qcom,battery_charger \{\s+compatible = "qcom,battery-charger";')
    extract((dts / "yupik-thermal-overlay.dtsi").read_text(),
            r"battery_cdev \{\s+trip = <&pm7325b_trip0>;\s+cooling-device = <&battery_charger"
            r"\s+THERMAL_MAX_LIMIT\s+THERMAL_MAX_LIMIT>;")
    yield extract((thermal / "thermal_core.h").read_text(), r"^#define THERMAL_NO_TARGET .*?$")
    for name in ("MAX_THERMAL_LEVEL", "MSG_OWNER_BC", "MSG_TYPE_REQ_RESP", "BC_BATTERY_STATUS_GET",
                 "BC_BATTERY_STATUS_SET", "BC_XM_STATUS_GET", "BC_XM_STATUS_SET"):
        yield extract(header, rf"^#define\s+{name}\s+\w+")
    for name in ("psy_type", "battery_property_id", "xm_property_id", "battery_charger_req_msg",
                 "battery_charger_resp_msg", "k8_pending_reply"):
        yield extract(header, rf"^(?:enum|struct) {name} \{{.*?^\}};")
    yield MODEL
    yield extract((root / "include/linux/soc/qcom/battery_charger.h").read_text(),
                  r"^static inline bool qti_is_k8_battery_cdev\(.*?^\}")
    for name in ("k8_scalar_id", "k8_key", "k8_queue_blank_locked", "k8_drain_interrupted",
                 "k8_transfer", "k8_handle_reply", "send_property_id", "write_property_id",
                 "get_property_id", "battery_psy_set_fcc", "battery_psy_set_charge_current",
                 "battery_psy_get_prop", "battery_psy_set_prop"):
        yield extract(charger, rf"^(?:static )?(?:bool|int|unsigned int|void) {name}\(.*?^\}}")
    core = (supply / "power_supply_core.c").read_text()
    yield extract(core, r"^int power_supply_get_property\(.*?^\}")
    for name in ("ps_get_max", "ps_get_cur", "ps_set_cur"):
        yield extract(core, rf"^static int {name}_charge_cntl_limit\(.*?^\}}")
    # Run the real QTI binding arithmetic without the device registry or sysfs links.
    bind = extract((thermal / "thermal_core.c").read_text(),
                   r"^int thermal_zone_bind_cooling_device\(.*?^\}")
    yield """static int bind_limits(struct thermal_instance *zone,
                                 unsigned long upper, unsigned long lower) {
        struct thermal_cooling_device *cdev = zone->cdev;
        unsigned long max_state;
        int ret;"""
    yield extract(bind, r"^\s*ret = cdev->ops->get_max_state\(.*?"
                        r"if \(lower > upper \|\| upper > max_state\)\s+return -EINVAL;")
    yield "zone->upper = upper; zone->lower = lower; return 0; }"
    yield extract((thermal / "step_wise.c").read_text(),
                  r"^static unsigned long get_target_state\(.*?^\}")
    yield extract(helpers, r"^int thermal_cdev_update_result\(.*?^\}")
    yield extract(helpers, r"^void thermal_cdev_update\(.*?^\}")
    yield extract((thermal / "thermal_sysfs.c").read_text(),
                  r"^static ssize_t\s+cur_state_store\(.*?^\}")


PRELUDE = r"""
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#ifndef EREMOTEIO
#define EREMOTEIO 121
#endif
#define CONFIG_QTI_THERMAL 1
#define CONFIG_ZIJIN_K8_CHARGER 1
#define CONFIG_BQ2597X 1
#define CONFIG_BQ_FUEL_GAUGE 1
#define IS_ENABLED(x) 0
#define DIV_ROUND_CLOSEST(x,y) (((x)+(y)/2)/(y))
#define CONFIG_BQ_CLOUD_AUTHENTICATION 1
typedef uint32_t u32;
typedef int spinlock_t;
struct completion { int done; };
struct pmic_glink_hdr { u32 owner, type, opcode; };
#define DECLARE_BITMAP(n,b) bool n[b]
#define test_bit(i,b) ((b)[i])
#define __set_bit(i,b) ((b)[i] = true)
#define __clear_bit(i,b) ((b)[i] = false)
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v,x) ((v)=(x))
#define atomic_read(p) (*(p))
#define reinit_completion(p) ((p)->done = 0)
#define complete(p) ((p)->done = 1)
#define wait_for_completion_timeout(p,t) assert(!(p)->done)
#define spin_lock_irqsave(m,f) do { (f) = 1; mutex_lock(m); } while (0)
#define spin_unlock_irqrestore(m,f) do { assert(f); mutex_unlock(m); } while (0)
#define pr_err(...) ((void)0)
#define pr_debug(...) ((void)0)
#define dev_dbg(...) ((void)0)
#define schedule_work(w) assert(0)
#define ktime_get_boottime() 1
#define battery_chg_write(...) (assert(0), -EINVAL)
#define PMIC_GLINK_STATE_UP 1
"""


MODEL = r"""
enum power_supply_property {
    POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT=1, POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT,
    POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT_MAX, POWER_SUPPLY_PROP_TIME_TO_FULL_NOW,
    POWER_SUPPLY_PROP_TIME_TO_FULL_AVG, POWER_SUPPLY_PROP_MODEL_NAME,
    POWER_SUPPLY_PROP_CAPACITY, POWER_SUPPLY_PROP_TEMP
};
union power_supply_propval { int intval; const char *strval; };
struct power_supply;
struct power_supply_desc {
    int (*get_property)(struct power_supply *, enum power_supply_property,
                        union power_supply_propval *);
    int (*set_property)(struct power_supply *, enum power_supply_property,
                        const union power_supply_propval *);
};
struct power_supply {
    void *priv;
    struct power_supply_desc *desc;
    int use_cnt;
    bool initialized;
};
#define power_supply_get_drvdata(p) ((p)->priv)
struct psy_state {
    u32 prop[XM_PROP_MAX], prop_count, opcode_set;
    enum power_supply_property map[BATT_PROP_MAX];
    struct power_supply *psy;
    const char *model;
};
struct battery_chg_dev {
    struct k8_pending_reply k8;
    struct battery_chg_dev *client;
    struct psy_state psy_list[PSY_TYPE_MAX];
    bool initialized, debug_battery_detected, block_tx, published;
    int state, rw_lock, blank_state, last_temp, last_temp_time;
    int num_thermal_levels, curr_thermal_level, fake_soc;
};
static int pmic_glink_write(struct battery_chg_dev *, struct battery_charger_req_msg *, size_t);

static int read_error;
#define read_property_id(d,p,id) (read_error)
struct device { int unused; };
struct device_node { const char *compatible; };
#define of_device_is_compatible(np,s) (!strcmp((np)->compatible,(s)))
struct device_attribute;
struct thermal_cooling_device;
struct thermal_instance {
    unsigned long target;
    struct thermal_instance *next;
    struct thermal_cooling_device *cdev;
    unsigned long upper, lower;
    bool initialized;
};
struct cooling_ops {
    int (*get_cur_state)(struct thermal_cooling_device *, unsigned long *);
    int (*get_max_state)(struct thermal_cooling_device *, unsigned long *);
    int (*set_cur_state)(struct thermal_cooling_device *, unsigned long);
};
struct thermal_cooling_device {
    struct device device;
    struct thermal_instance thermal_instances;
    struct cooling_ops *ops;
    struct power_supply *devdata;
    const char *type;
    struct device_node *np;
    int lock;
    bool updated;
};
static struct thermal_cooling_device cdev;
static int locks, stats, traces;
static unsigned long last_stat;
#define to_cooling_device(d) ((struct thermal_cooling_device *)(d))
#define list_first_entry(h,t,m) (h)
#define list_for_each_entry(i,h,m) for ((i) = (h); (i); (i) = (i)->next)
#define list_is_first(node,h) (instance == (h))
#define thermal_cooling_device_stats_update(c,t) \
    do { assert((c)->lock); last_stat = (t); ++stats; } while (0)
#define trace_cdev_update(c,t) do { assert(!(c)->lock); ++traces; } while (0)
static void mutex_lock(int *m) {
    assert(!*m);
    *m = 1;
    if (m == &cdev.lock) ++locks;
}
static void mutex_unlock(int *m) { assert(*m); *m = 0; }
static int kstrtol(const char *s, int base, long *result) {
    char *end;
    errno = 0;
    *result = strtol(s, &end, base);
    if (errno) return -errno;
    if (end == s || (*end && strcmp(end, "\n"))) return -EINVAL;
    return 0;
}
static int kstrtoint(const char *s, int base, int *result) {
    long n;
    int rc = kstrtol(s, base, &n);
    if (rc) return rc;
    if (n < INT_MIN || n > INT_MAX) return -ERANGE;
    *result = n;
    return 0;
}
"""


TEST = r"""
static struct battery_chg_dev dev;
static struct battery_charger_resp_msg reply;
static enum { SUCCESS, ERROR, TIMEOUT, DENIED } scenario;
static unsigned int sends, sent_level;

static int pmic_glink_write(struct battery_chg_dev *d, struct battery_charger_req_msg *r, size_t n)
{
    assert(n == sizeof(*r) && d == &dev && d->rw_lock && !d->k8.lock && cdev.lock);
    assert(r->hdr.opcode == BC_BATTERY_STATUS_SET && r->property_id == BATT_CHG_CTRL_LIM);
    ++sends;
    sent_level = r->value;
    reply = (struct battery_charger_resp_msg){
        .hdr = r->hdr, .property_id = r->property_id, .ret_code = scenario == DENIED
    };
    if (scenario == ERROR) return -EIO;
    if (scenario != TIMEOUT) assert(k8_handle_reply(d, &reply, sizeof(reply)));
    return 0;
}

static void write_level(const char *input, int rc)
{
    int before = locks, events = stats;
    bool updated = cdev.updated;
    unsigned long vote = cdev.thermal_instances.target;
    ssize_t n = cur_state_store(&cdev.device, NULL, input, strlen(input));
    assert(n == (rc ? (ssize_t)rc : (ssize_t)strlen(input)));
    assert(!cdev.lock && !dev.rw_lock && !dev.k8.lock && locks - before <= 1);
    assert(stats == traces && stats == events + !rc);
    if (rc) {
        assert(cdev.updated == updated && cdev.thermal_instances.target == vote);
    } else {
        assert(cdev.updated && cdev.thermal_instances.target == strtoul(input, NULL, 10));
    }
}

int main(void)
{
    struct power_supply_desc desc = {
        .get_property = battery_psy_get_prop, .set_property = battery_psy_set_prop
    };
    struct power_supply psy = { .priv = &dev, .desc = &desc, .use_cnt = 1 };
    struct cooling_ops ops = {
        .get_max_state = ps_get_max_charge_cntl_limit,
        .get_cur_state = ps_get_cur_charge_cntl_limit,
        .set_cur_state = ps_set_cur_charge_cntl_limit
    };
    struct device_node node = { "qcom,battery-charger" }, other_node = { "other" };
    struct thermal_instance zone = { .target = THERMAL_NO_TARGET, .cdev = &cdev };
    struct thermal_instance other = { .target = THERMAL_NO_TARGET, .next = &zone };
    struct psy_state *bat = &dev.psy_list[PSY_TYPE_BATTERY];
    bat->opcode_set = BC_BATTERY_STATUS_SET;
    bat->prop_count = BATT_PROP_MAX;
    bat->map[BATT_CHG_CTRL_LIM] = POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT;
    bat->map[BATT_CHG_CTRL_LIM_MAX] = POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT_MAX;
    dev.client = &dev;
    dev.num_thermal_levels = MAX_THERMAL_LEVEL;
    dev.state = PMIC_GLINK_STATE_UP;
    cdev.type = "battery";
    cdev.ops = &ops;
    cdev.devdata = &psy;
    cdev.thermal_instances = (struct thermal_instance){ .target = THERMAL_NO_TARGET, .next = &other };

    unsigned long max = 100;
    union power_supply_propval prop;
    assert(!ops.get_max_state(&cdev, &max) && max == 16);
    cdev.np = &other_node;
    assert(!ops.get_max_state(&cdev, &max) && max == 16);
    cdev.np = &node;
    cdev.type = "usb";
    assert(!ops.get_max_state(&cdev, &max) && max == 16);
    cdev.type = "battery";
    read_error = -EIO;
    assert(ops.get_max_state(&cdev, &max) == -EIO && max == 16);
    read_error = 0;
    dev.num_thermal_levels = -1;
    assert(ops.get_max_state(&cdev, &max) == -EINVAL && max == 16);
    dev.num_thermal_levels = 0;
    assert(ops.get_max_state(&cdev, &max) == -EINVAL && max == 16);
    dev.num_thermal_levels = 1;
    assert(!ops.get_max_state(&cdev, &max) && max == 0);
    dev.num_thermal_levels = MAX_THERMAL_LEVEL;
    assert(!ops.get_max_state(&cdev, &max) && max == 15);
    assert(!power_supply_get_property(&psy, POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT_MAX, &prop));
    assert(prop.intval == 16);
    assert(bind_limits(&zone, 16, 15) == -EINVAL);
    assert(!bind_limits(&zone, THERMAL_MAX_LIMIT, THERMAL_MAX_LIMIT));
    assert(zone.lower == 15 && zone.upper == 15);

    write_level("7", -ENOTCONN);
    dev.initialized = true;
    write_level("16", -EINVAL);
    write_level("-1", -EINVAL);
    write_level("1x", -EINVAL);
    write_level("4294967296", -ERANGE);
    assert(!sends && !stats);
    write_level("0", 0);
    write_level("15\n", 0);
    write_level("15", 0);
    assert(sends == 2 && sent_level == 15 && last_stat == 15);
    scenario = ERROR;
    write_level("1", -EIO);
    scenario = DENIED;
    write_level("2", -EREMOTEIO);
    scenario = TIMEOUT;
    write_level("3", -ETIMEDOUT);
    unsigned int before = sends;
    scenario = SUCCESS;
    write_level("4", -EAGAIN);
    thermal_cdev_update(&cdev);
    assert(sends == before && k8_handle_reply(&dev, &reply, sizeof(reply)));
    assert(!dev.k8.level_valid && dev.curr_thermal_level == 15);
    thermal_cdev_update(&cdev);
    assert(sends == before && cdev.thermal_instances.target == 15);
    write_level("3", 0);
    assert(sends == before + 1 && sent_level == 3 && dev.k8.level_valid);

    /* A pending zone vote must survive a failed write and a late reply. */
    zone.target = 9;
    other.target = 12;
    cdev.updated = false;
    scenario = TIMEOUT;
    write_level("14", -ETIMEDOUT);
    assert(!cdev.updated && sent_level == 14);
    before = sends;
    int prior_events = traces;
    for (int i = 0; i < 10; ++i) {
        thermal_cdev_update(&cdev);
        assert(!cdev.updated && sends == before && !cdev.lock && !dev.rw_lock);
        assert(stats == prior_events && traces == prior_events);
    }
    assert(k8_handle_reply(&dev, &reply, sizeof(reply)));
    assert(!cdev.updated && sends == before);
    scenario = SUCCESS;
    thermal_cdev_update(&cdev);
    assert(sends == before + 1 && sent_level == 12 && last_stat == 12);
    write_level("5", 0);
    assert(last_stat == 12 && cdev.thermal_instances.target == 5);
    zone.target = other.target = THERMAL_NO_TARGET;
    cdev.updated = false;
    thermal_cdev_update(&cdev);
    assert(sent_level == 5 && last_stat == 5);
    /* Both MAX cells select the highest accepted K8 level in step_wise. */
    zone.target = get_target_state(&zone, THERMAL_TREND_RAISING, true);
    assert(zone.target == 15);
    cdev.updated = false;
    scenario = DENIED;
    prior_events = traces;
    thermal_cdev_update(&cdev);
    assert(!cdev.updated && sent_level == 15 && traces == prior_events && stats == prior_events);
    scenario = SUCCESS;
    thermal_cdev_update(&cdev);
    assert(cdev.updated && dev.curr_thermal_level == 15 && last_stat == 15);
    dev.state = 0;
    write_level("0", -ENOTCONN);
    /* Unrelated QTI cooling devices retain the original store contract. */
    int saved = stats;
    cdev.type = "other";
    assert(cur_state_store(&cdev.device, NULL, "2", 1) == 1 && stats == saved);
    assert(cdev.updated && cdev.thermal_instances.target == 2 && !cdev.lock);
    cdev.type = "battery";
    cdev.np = &other_node;
    assert(cur_state_store(&cdev.device, NULL, "7", 1) == 1 && stats == saved);
    assert(cdev.updated && cdev.thermal_instances.target == 7 && !cdev.lock);
    puts("K8 thermal writes passed: errors, quarantine, late reply, votes and QTI fallback");
    return 0;
}
"""


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="k8-thermal-") as folder:
        exe = Path(folder) / ("result.exe" if os.name == "nt" else "result")
        subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-O2", "-Wall",
                        "-Werror", "-x", "c", "-", "-o", exe],
                       input="\n".join([PRELUDE, *callbacks(Path(sys.argv[1])), TEST]),
                       text=True, check=True)
        subprocess.run([exe], timeout=10, check=True)
