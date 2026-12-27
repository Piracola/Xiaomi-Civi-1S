#!/usr/bin/env python3
"""Exercise K9E supply events through the real S3908P dynamic-config encoder."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from touch_lifecycle import function, ordered


def build_test(kernel):
    base = kernel / "drivers/input/touchscreen/synaptics_s3908p"
    src = (base / "synaptics_tcm_core.c").read_text(encoding="utf-8")
    hdr = (base / "synaptics_tcm_core.h").read_text(encoding="utf-8")
    rf = (base / "synaptics_tcm_reflash.c").read_text(encoding="utf-8")
    testing = (base / "synaptics_tcm_testing.c").read_text(encoding="utf-8")
    probe = function(src, "syna_tcm_probe")
    ordered(probe, "mutex_init(&tcm_hcd->supply_mutex)", "atomic_set(&tcm_hcd->supply_identify_pending, 0)",
            "INIT_DELAYED_WORK(&tcm_hcd->power_supply_work",
            "tcm_hcd->charging_status = -1", "power_supply_reg_notifier(",
            "mi_disp_register_client(", "tcm_hcd->supply_ready = true",
            "err_display_client:", "power_supply_unreg_notifier(",
            "cancel_delayed_work_sync(&tcm_hcd->power_supply_work)", "syna_tcm_stop_irq(")
    ordered(function(src, "syna_tcm_remove"), "mutex_lock(&tcm_hcd->supply_mutex)",
            "tcm_hcd->supply_ready = false", "mutex_unlock(&tcm_hcd->supply_mutex)",
            "power_supply_unreg_notifier(", "cancel_delayed_work_sync(&tcm_hcd->power_supply_work)",
            "syna_tcm_stop_irq(")
    helper = function(src, "syna_tcm_helper_work")
    ordered(helper, "case HELP_TOUCH_REINIT:", "touch_reinit(tcm_hcd)",
            "syna_tcm_refresh_supply(tcm_hcd, false)", "syna_tcm_reinit_mode()",
            "atomic_set(&helper->task, HELP_NONE)", "smp_mb()",
            "atomic_read(&tcm_hcd->supply_identify_pending)",
            "syna_tcm_refresh_supply(tcm_hcd, false)")
    dispatch = function(src, "syna_tcm_dispatch_report")
    identify = dispatch[dispatch.index("if ((tcm_hcd->report.id == REPORT_IDENTIFY)"):
                        dispatch.index("/* dispatch received report to the other modules */")]
    ordered(identify, "atomic_set(&tcm_hcd->supply_identify_pending, 1)", "smp_mb()",
            "atomic_read(&tcm_hcd->helper.task) == HELP_NONE", "queue_work(")
    ordered(function(rf, "reflash_do_reflash"), "atomic_set(&tcm_hcd->firmware_flashing, 1)",
            "reflash_update_app_config(true)", "atomic_set(&tcm_hcd->firmware_flashing, 0)")
    # Both sysfs signatures share this body. Stub out the firmware operations.
    body = rf.index("\n{", rf.index("static ssize_t reflash_sysfs_reflash_store("))
    manual = rf[body:rf.index("\n}", body) + 2]
    pause, resume = "syna_tcm_pause_supply(tcm_hcd)", "syna_tcm_resume_supply(tcm_hcd)"
    ordered(manual, pause, "mutex_lock(&tcm_hcd->extif_mutex)", "reflash_do_reflash()",
            "reflash_update_boot_config(false)", "mutex_unlock(&reflash_hcd->reflash_mutex)",
            "mutex_unlock(&tcm_hcd->extif_mutex)", resume)
    for name in ("early_suspend_work", "suspend_work", "resume_work"):
        ordered(function(src, f"syna_tcm_{name}"), pause, "mutex_lock(&syna_tcm_pm_mutex)",
                "mutex_unlock(&syna_tcm_pm_mutex)", resume)
    reset = function(src, "syna_tcm_reset_and_reinit")
    resume_reset = "syna_tcm_resume_supply_after_reset(tcm_hcd, retval)"
    ordered(reset, pause, "mutex_lock(&tcm_hcd->reset_mutex)",
            "gpio_set_value(", "if (tcm_hcd->in_hdl_mode)", "mutex_unlock(&tcm_hcd->reset_mutex)",
            "syna_tcm_wait_hdl(tcm_hcd)", resume_reset, "exit:",
            "mutex_unlock(&tcm_hcd->reset_mutex)", resume_reset)
    ordered(function(src, "syna_tcm_resume_supply_after_reset"), "!result", "IS_FW_MODE(mode)",
            "APP_STATUS_OK", "syna_tcm_refresh_supply(tcm_hcd, true)", resume)
    ordered(function(testing, "testing_reset_open"), pause, "mutex_lock(&tcm_hcd->reset_mutex)",
            "gpio_set_value(", "mutex_unlock(&tcm_hcd->reset_mutex)", resume)
    setup = probe.index("tcm_hcd->charging_status = -1")
    start = probe.rindex("mutex_lock(&tcm_hcd->supply_mutex)", 0, probe.index("supply_ready = true"))
    return "\n".join([
        hdr[hdr.index("enum charge_status {"):hdr.index("};", hdr.index("enum charge_status {")) + 2],
        hdr[hdr.index("enum boot_mode {"):hdr.index("enum fod_status {")],
        hdr[hdr.index("#define IS_NOT_FW_MODE"):hdr.index("#define SHOW_PROTOTYPE")],
        HOST,
        hdr[hdr.index("static inline void syna_tcm_pause_supply"):hdr.index("struct syna_tcm_module_cb {")],
        *(function(src, f"syna_tcm_{name}") for name in (
            "set_dynamic_config", "get_charging_status", "power_supply_work",
            "power_supply_event", "refresh_supply", "resume_supply_after_reset", "resume_work")),
        "static void start(struct syna_tcm_hcd *tcm_hcd) {",
        "    struct platform_device *pdev = tcm_hcd->pdev;",
        probe[setup:probe.index("tcm_hcd->power_supply_notifier.notifier_call", setup)],
        probe[start:probe.index("#endif", start)], "}",
        rf[rf.index("#define REFLASH\t"):rf.index("#define reflash_show_data()")],
        "static void report_id(struct syna_tcm_hcd *tcm_hcd) {",
        "    tcm_hcd->report.id = REPORT_IDENTIFY;", identify, "}",
        MANUAL, "static ssize_t manual_update(const char *buf, size_t count)", manual,
        function(src, "syna_tcm_switch_mode"), function(src, "syna_tcm_esd_recovery"),
        RESET, reset, helper,
        TESTS,
    ])


HOST = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
typedef unsigned char u8;
#define IS_ENABLED(opt) 0 /* ordinary 5.4.302 has no CONFIG_QGKI_SYSTEM */
#define LOGE(...) ((void)0)
#define LOGN(...) ((void)0)
#define LOGI(...) ((void)0)
#define kfree free
#define READ_ONCE(v) (v)
#define atomic_read(p) (*(p))
#define atomic_set(p,v) (*(p) = (v))
#define atomic_xchg(p,v) __atomic_exchange_n(p,v,__ATOMIC_SEQ_CST)
#define smp_mb() __atomic_thread_fence(__ATOMIC_SEQ_CST)
#define container_of(p,t,m) ((t *)((char *)(p) - offsetof(t,m)))
#define to_delayed_work(p) container_of(p, struct delayed_work, work)
#define msecs_to_jiffies(ms) (ms)
#define system_freezable_wq 1
#define of_device_is_compatible(node, name) (!strcmp(node, name))
struct work_struct { int unused; };
struct delayed_work { struct work_struct work; };
struct notifier_block { int unused; };
struct device { struct device *parent; const char *of_node; };
struct platform_device { struct device dev; };
struct syna_tcm_board_data { int reset_gpio, reset_on_state, reset_active_ms, reset_delay_ms; };
struct syna_tcm_hw_interface { const struct syna_tcm_board_data *bdata; };
struct syna_tcm_helper { struct work_struct work; int task; };
static const struct syna_tcm_board_data board = { .reset_gpio = 105 };
static const struct syna_tcm_hw_interface hw = { .bdata = &board };
static int helpers;
#define queue_work(q,w) (++helpers)
static struct device spi = { .of_node = "xiaomi,k9e-spi" };
static struct platform_device controller = { .dev.parent = &spi };
static struct syna_tcm_hcd {
    struct platform_device *pdev;
    struct delayed_work power_supply_work;
    struct work_struct resume_work;
    struct notifier_block power_supply_notifier;
    struct { u8 mode; } id_info;
    const struct syna_tcm_hw_interface *hw_if;
    struct syna_tcm_helper helper;
    struct { u8 id; } report;
    int supply_identify_pending;
    int (*identify)(struct syna_tcm_hcd *, bool);
    bool in_hdl_mode, supply_ready, in_sleep, in_suspending, in_suspend, irq_enabled, extif_mutex;
    bool supply_mutex, supply_deferred, supply_power_lost, supply_mode_unknown;
    bool esd_recovery_mutex, reset_mutex;
    unsigned supply_paused;
    int (*reset_n_reinit)(struct syna_tcm_hcd *, bool, bool);
    int app_status, charging_status, fb_ready, firmware_flashing, host_downloading;
    int (*set_dynamic_config)(struct syna_tcm_hcd *, enum dynamic_config_id, unsigned short);
    int (*write_message)(struct syna_tcm_hcd *, u8, u8 *, unsigned, u8 **, unsigned *,
                         unsigned *, u8 *, unsigned);
} panel = {
    .pdev = &controller, .id_info.mode = MODE_APPLICATION_FIRMWARE, .irq_enabled = true,
    .charging_status = -1, .hw_if = &hw,
};
static bool syna_tcm_pm_mutex;
static void mutex_lock(bool *held) { assert(!*held); *held = true; }
static void mutex_unlock(bool *held) { assert(*held); *held = false; }
static int pending = -1, supplied, samples, writes, write_ret, resume_ret, ic_bit = -1;
static enum { NORMAL, SUSPEND, DETACH } during_sample;

static int power_supply_is_system_supplied(void)
{
    assert(!syna_tcm_pm_mutex && !panel.supply_mutex);
    samples++;
    /* Simulate a PM transition or unbind while the power provider sleeps. */
    if (during_sample == SUSPEND) panel.in_suspending = true;
    if (during_sample == DETACH) panel.supply_ready = false;
    during_sample = NORMAL;
    return supplied;
}

static int syna_tcm_pm_resume(struct device *dev)
{
    assert(dev == &controller.dev && syna_tcm_pm_mutex && panel.supply_paused);
    if (!resume_ret) panel.in_suspend = panel.in_suspending = panel.in_sleep = false;
    return resume_ret;
}

static void queue_delayed_work(int q, struct delayed_work *work, int delay)
{
    assert(q == system_freezable_wq && work == &panel.power_supply_work && delay == 500);
    if (pending < 0) pending = delay;
}

static void mod_delayed_work(int q, struct delayed_work *work, int delay)
{
    assert(q == system_freezable_wq && work == &panel.power_supply_work && !delay);
    assert(panel.supply_mutex && panel.supply_ready && !panel.supply_paused);
    pending = delay;
}

static int transport(struct syna_tcm_hcd *h, u8 command, u8 *tx, unsigned size,
                     u8 **rx, unsigned *capacity, unsigned *count, u8 *resp, unsigned wait)
{
    if (command == CMD_GET_FEATURES || command == CMD_RUN_APPLICATION_FIRMWARE) {
        assert(h->supply_paused && h->reset_mutex && !h->supply_mutex);
        *rx = NULL;
        *capacity = *count = 0;
        return 0;
    }
    assert(h == &panel && h->supply_ready && h->supply_mutex && !h->supply_paused);
    assert(!syna_tcm_pm_mutex && !h->extif_mutex && !h->reset_mutex && !h->esd_recovery_mutex);
    assert(!h->firmware_flashing);
    assert(command == 0x24 && size == 3 && tx[0] == 0x07 && tx[1] <= 1 && !tx[2]);
    assert(!*rx && !*capacity && !resp && !wait);
    writes++;
    if (!write_ret || write_ret == -ETIME) ic_bit = tx[1];
    return write_ret;
}
"""

MANUAL = r"""
#define FORCE_REFLASH false
#define release_firmware(entry) abort()
#define pm_stay_awake(dev) assert(panel.extif_mutex)
#define pm_relax(dev) assert(panel.extif_mutex && pending < 0)
static struct {
    struct syna_tcm_hcd *tcm_hcd;
    bool reflash_mutex, force_update, reflash_by_manual;
    unsigned image_size;
    void *image, *image_buf, *fw_entry;
} update = { .tcm_hcd = &panel }, *reflash_hcd = &update;
static int update_ret, combined;
static int reflash_get_fw_image(void) { return 0; }
static int reflash_update_app_config(bool reset) { abort(); }
static int reflash_update_disp_config(bool reset) { abort(); }
static int reflash_update_boot_config(bool lock)
{
    assert(!lock && !panel.firmware_flashing && pending < 0);
    combined++;
    return 0;
}
static void run(int delay);
static void notify(void);
static void syna_tcm_helper_work(struct work_struct *work);
static int reflash_do_reflash(void)
{
    int before = writes;
    assert(panel.extif_mutex && update.reflash_mutex && update.reflash_by_manual);
    panel.firmware_flashing = 1;
    ic_bit = -1;
    report_id(&panel);
    syna_tcm_helper_work(&panel.helper.work); /* reinit runs before update completion */
    assert(panel.supply_deferred && panel.supply_paused == 1 && pending < 0);
    notify(); run(500);
    panel.firmware_flashing = 0;
    notify(); run(500); /* display timeout may clear the flag before the operation ends */
    assert(writes == before && panel.extif_mutex && panel.charging_status < 0);
    return update_ret;
}

static int power_err, mode_err;
static bool identify_in_mode;
static int syna_tcm_enable_regulator(struct syna_tcm_hcd *h, bool enable)
{
    assert(h->esd_recovery_mutex && h->supply_paused == 1 && !h->supply_mutex);
    notify(); run(500);
    if (!enable) ic_bit = -1;
    return enable ? power_err : 0;
}
static int syna_tcm_run_application_firmware(struct syna_tcm_hcd *h)
{
    assert(h->reset_mutex && h->supply_paused && !h->supply_mutex);
    if (identify_in_mode) {
        ic_bit = -1;
        h->id_info.mode = MODE_APPLICATION_FIRMWARE;
        report_id(h);
        return mode_err;
    }
    notify(); run(500);
    return mode_err;
}
#define syna_tcm_run_bootloader_firmware(h) (abort(), -EIO)
#define syna_tcm_run_production_test_firmware(h) (abort(), -EIO)
"""

RESET = r"""
static struct { bool mutex; } mod_pool;
struct syna_tcm_module_handler {
    bool insert, detach;
    struct { int (*reinit)(struct syna_tcm_hcd *); } *mod_cb;
};
#define list_empty(head) true
#define list_for_each_entry(m,head,link) for ((m) = NULL; (m); )
#define msleep(ms) ((void)0)
#define secure_memcpy(...) 0
#define MODE_SWITCH_DELAY_MS 50
#define touch_reinit(h) 0
#define syna_tcm_check_hdl(h,id) abort()
#define wake_up_interruptible(wq) abort()
static enum { NO_REPORT, EARLY_HELPER, LATE_HELPER } timing;
static int identify_ret, hdl_ret;
static enum { NO_EXTRA, RESET_AGAIN, IDENTIFY_AGAIN, SWITCH_AGAIN } during_reinit;

static int identify(struct syna_tcm_hcd *h, bool force)
{
    assert(!force && h->reset_mutex && h->supply_paused);
    return identify_ret;
}
static int syna_tcm_wait_hdl(struct syna_tcm_hcd *h)
{
    assert(!h->reset_mutex && h->supply_paused);
    return hdl_ret;
}
static void gpio_set_value(int pin, int value)
{
    assert(pin == board.reset_gpio && panel.reset_mutex && panel.supply_paused);
    if (value == board.reset_on_state) ic_bit = -1;
}
static int syna_tcm_reset(struct syna_tcm_hcd *h)
{
    assert(h->reset_mutex && h->supply_paused && !h->supply_mutex);
    ic_bit = -1;
    if (timing != NO_REPORT) report_id(h);
    if (timing == EARLY_HELPER) syna_tcm_helper_work(&h->helper.work);
    return 0;
}
static void syna_tcm_reinit_mode(void)
{
    if (during_reinit == NO_EXTRA) return;
    int queued = helpers;
    assert(panel.helper.task == HELP_TOUCH_REINIT);
    /* Inject a second reset after the first bit is acknowledged, while
     * HELP_TOUCH_REINIT is still busy and cannot be queued again. */
    if (during_reinit == RESET_AGAIN) {
        assert(ic_bit == 1 && pending < 0);
        assert(!panel.reset_n_reinit(&panel, false, false));
        assert(pending == 0);
    } else {
        run(0);
        assert(ic_bit == 1);
        if (during_reinit == IDENTIFY_AGAIN) {
            ic_bit = -1;
            report_id(&panel);
        } else {
            identify_in_mode = true;
            assert(!syna_tcm_switch_mode(&panel, FW_MODE_APPLICATION));
            identify_in_mode = false;
        }
        assert(panel.supply_identify_pending && pending < 0);
    }
    assert(helpers == queued && ic_bit == -1);
    during_reinit = NO_EXTRA;
}
"""

TESTS = r"""
static void notify(void)
{
    assert(!syna_tcm_power_supply_event(&panel.power_supply_notifier, 1, NULL));
}

static void run(int delay)
{
    bool external = panel.extif_mutex;
    assert(pending == delay && !syna_tcm_pm_mutex);
    pending = -1;
    syna_tcm_power_supply_work(&panel.power_supply_work.work);
    assert(!syna_tcm_pm_mutex && !panel.supply_mutex && pending < 0 && panel.extif_mutex == external);
}

static int reset(struct syna_tcm_hcd *h, bool hw, bool wd)
{
    assert(hw && wd && h->esd_recovery_mutex && h->supply_paused == 1);
    syna_tcm_pause_supply(h);
    assert(h->supply_paused == 2);
    syna_tcm_refresh_supply(h, true);
    notify(); run(500);
    syna_tcm_resume_supply(h);
    assert(h->supply_paused == 1 && h->supply_deferred && pending < 0);
    return power_err;
}

static void check_resets(void)
{
    const int before = writes, queued = helpers;
    panel.reset_n_reinit = syna_tcm_reset_and_reinit;
    panel.identify = identify;
    /* Successful hardware reset, without an IDENTIFY report or cable event. */
    timing = NO_REPORT;
    assert(!panel.reset_n_reinit(&panel, true, false));
    assert(ic_bit == -1 && helpers == queued);
    run(0);
    assert(writes == before + 1 && ic_bit == 1);

    timing = EARLY_HELPER;
    assert(!panel.reset_n_reinit(&panel, false, false));
    assert(panel.helper.task == HELP_NONE && helpers == queued + 1);
    run(0);
    assert(writes == before + 2 && ic_bit == 1);

    timing = LATE_HELPER;
    assert(!panel.reset_n_reinit(&panel, false, false));
    assert(helpers == queued + 2 && panel.helper.task == HELP_TOUCH_REINIT);
    run(0);
    assert(writes == before + 3 && ic_bit == 1);
    during_reinit = RESET_AGAIN;
    syna_tcm_helper_work(&panel.helper.work);
    assert(during_reinit == NO_EXTRA && panel.helper.task == HELP_NONE && !panel.supply_identify_pending);
    run(0);
    assert(writes == before + 4 && ic_bit == 1);

    /* A spontaneous IDENTIFY still refreshes the bit via the helper. */
    ic_bit = -1;
    report_id(&panel);
    assert(helpers == queued + 3 && panel.helper.task == HELP_TOUCH_REINIT);
    syna_tcm_helper_work(&panel.helper.work);
    run(0);
    assert(writes == before + 5 && ic_bit == 1);

    timing = NO_REPORT;
    identify_ret = -EIO;
    assert(panel.reset_n_reinit(&panel, false, false) == -EIO);
    assert(pending < 0 && panel.supply_mode_unknown && !panel.supply_paused);
    identify_ret = 0;
    panel.id_info.mode = MODE_BOOTLOADER;
    assert(!panel.reset_n_reinit(&panel, false, false) && pending < 0);
    panel.id_info.mode = MODE_APPLICATION_FIRMWARE;
    panel.app_status = APP_STATUS_BOOTING;
    assert(!panel.reset_n_reinit(&panel, false, false) && pending < 0);
    panel.app_status = APP_STATUS_OK;
    panel.in_hdl_mode = true;
    hdl_ret = -EIO;
    assert(panel.reset_n_reinit(&panel, false, false) == -EIO && pending < 0);
    hdl_ret = 0;
    assert(!panel.reset_n_reinit(&panel, false, false));
    run(0);
    assert(writes == before + 6 && ic_bit == 1 && !panel.supply_paused);
    panel.in_hdl_mode = false;
}

static void check_identify_handoff(void)
{
    /* No reset_n_reinit or power notification to rescue a missed report. */
    for (int via_switch = 0; via_switch <= 1; via_switch++) {
        const int before = writes, queued = helpers;
        during_reinit = via_switch ? SWITCH_AGAIN : IDENTIFY_AGAIN;
        ic_bit = -1;
        report_id(&panel);
        syna_tcm_helper_work(&panel.helper.work);
        assert(during_reinit == NO_EXTRA && helpers == queued + 1);
        assert(panel.helper.task == HELP_NONE && !panel.supply_identify_pending);
        assert(writes == before + 1 && ic_bit == -1);
        run(0);
        assert(writes == before + 2 && ic_bit == 1);
    }

    const int before = writes, queued = helpers;
    panel.id_info.mode = MODE_BOOTLOADER;
    report_id(&panel);
    panel.id_info.mode = MODE_PRODUCTIONTEST_FIRMWARE;
    report_id(&panel);
    assert(helpers == queued && !panel.supply_identify_pending && pending < 0);

    /* An application IDENTIFY can also arrive during a different helper. */
    identify_in_mode = true;
    mode_err = -EIO;
    panel.helper.task = HELP_RUN_APPLICATION_FIRMWARE;
    syna_tcm_helper_work(&panel.helper.work);
    run(0);
    assert(panel.supply_mode_unknown && writes == before && ic_bit == -1);
    mode_err = 0;
    panel.helper.task = HELP_RUN_APPLICATION_FIRMWARE;
    syna_tcm_helper_work(&panel.helper.work);
    run(0);
    assert(!panel.supply_mode_unknown && writes == before + 1 && ic_bit == 1);
    assert(helpers == queued && !panel.supply_identify_pending && panel.helper.task == HELP_NONE);
    identify_in_mode = false;
}

int main(void)
{
    panel.write_message = transport;
    panel.set_dynamic_config = syna_tcm_set_dynamic_config;
    syna_tcm_refresh_supply(&panel, true); /* reset before probe has published the work */
    assert(pending < 0);
    spi.of_node = "synaptics,tcm-spi";
    assert(syna_tcm_get_charging_status(&panel) == NOT_CHARGING && !samples);
    struct syna_tcm_hcd generic = panel;
    start(&generic);
    assert(pending < 0);
    spi.of_node = "xiaomi,k9e-spi";
    supplied = 2; /* normalize an online value to a single bit */
    start(&panel);
    run(500);
    assert(samples == 1 && writes == 1 && ic_bit == 1 && panel.charging_status == 1);
    notify(); notify(); run(500);
    assert(samples == 2 && writes == 1);
    supplied = -ENODEV;
    assert(syna_tcm_get_charging_status(&panel) == -ENODEV);
    notify(); run(500);
    assert(writes == 1 && panel.charging_status == 1);
    supplied = 0;
    write_ret = -EIO;
    notify(); run(500);
    assert(writes == 2 && ic_bit == 1 && panel.charging_status < 0);
    write_ret = 0;
    notify(); run(500);
    assert(writes == 3 && !ic_bit && !panel.charging_status);

    /* The chip can accept a request whose reply is lost. Returning to the
     * last acknowledged state then requires another write. */
    supplied = 1;
    write_ret = -ETIME;
    notify(); run(500);
    assert(writes == 4 && ic_bit == 1 && panel.charging_status < 0);
    supplied = write_ret = 0;
    notify(); run(500);
    assert(writes == 5 && !ic_bit);

    supplied = 1;
    during_sample = SUSPEND;
    notify(); run(500);
    panel.in_suspending = false;
    panel.in_suspend = true;
    notify(); run(500);
    panel.in_suspend = false;
    panel.in_sleep = true;
    notify(); run(500);
    panel.in_suspend = true;
    resume_ret = -ETIME;
    syna_tcm_resume_work(&panel.resume_work);
    assert(writes == 5 && !panel.fb_ready && pending < 0);
    resume_ret = 0;
    notify();
    syna_tcm_resume_work(&panel.resume_work);
    supplied = 0; /* resample before sending, even if the last bit was zero */
    run(0);
    assert(writes == 6 && !ic_bit && panel.fb_ready == 1);
    ic_bit = -1;
    syna_tcm_refresh_supply(&panel, true); /* controller reset */
    run(0);
    assert(writes == 7 && !ic_bit);

    supplied = 1;
    panel.irq_enabled = false;
    notify(); run(500);
    panel.irq_enabled = true;
    panel.id_info.mode = MODE_BOOTLOADER;
    notify(); run(500);
    panel.id_info.mode = MODE_APPLICATION_FIRMWARE;
    panel.app_status = APP_STATUS_BOOTING;
    notify(); run(500);
    panel.app_status = APP_STATUS_OK;
    panel.firmware_flashing = 1;
    notify(); run(500);
    panel.firmware_flashing = 0;
    panel.host_downloading = 1;
    notify(); run(500);
    panel.host_downloading = 0;
    assert(writes == 7);
    notify(); run(500);
    assert(writes == 8 && ic_bit == 1);

    /* No subsequent power event. Completion must resample after both a
     * full request with an extra configuration step and an update error. */
    assert(manual_update("17", 2) == 2 && combined == 1 && !panel.extif_mutex);
    assert(writes == 8 && ic_bit == -1 && pending == 0);
    run(0);
    assert(writes == 9 && ic_bit == 1);
    update_ret = -EIO;
    assert(manual_update("2", 1) == -EIO && pending == 0);
    supplied = 0;
    run(0);
    assert(writes == 10 && !ic_bit);
    assert(manual_update("bad", 3) == -EINVAL && pending < 0);

    /* Supply events during mode switches and nested ESD/reset operations
     * cannot use the old "application ready" snapshot. */
    panel.reset_n_reinit = reset;
    supplied = 1;
    mode_err = -EIO;
    assert(syna_tcm_switch_mode(&panel, FW_MODE_APPLICATION) == -EIO);
    assert(!panel.supply_paused && pending == 0 && writes == 10);
    run(0);
    assert(panel.supply_mode_unknown && writes == 10);
    mode_err = 0;
    assert(!syna_tcm_switch_mode(&panel, FW_MODE_APPLICATION));
    assert(!panel.supply_mode_unknown && pending == 0 && writes == 10);
    run(0);
    assert(writes == 11 && ic_bit == 1);
    power_err = -EIO;
    syna_tcm_esd_recovery(&panel);
    assert(!panel.supply_paused && panel.supply_power_lost && pending == 0);
    run(0);
    notify(); run(500);
    assert(writes == 11 && ic_bit == -1);
    power_err = 0;
    syna_tcm_esd_recovery(&panel);
    assert(!panel.supply_power_lost && pending == 0 && writes == 11);
    run(0);
    assert(writes == 12 && ic_bit == 1);

    check_resets();
    check_identify_handoff();
    int before_detach = writes;
    supplied = 0;
    syna_tcm_pause_supply(&panel);
    syna_tcm_refresh_supply(&panel, true);
    during_sample = DETACH;
    notify(); run(500);
    syna_tcm_resume_supply(&panel);
    syna_tcm_refresh_supply(&panel, true);
    syna_tcm_resume_work(&panel.resume_work);
    assert(writes == before_detach && pending < 0 && !syna_tcm_pm_mutex && !panel.supply_paused);
    return 0;
}
"""


if __name__ == "__main__":
    source = build_test(Path(sys.argv[1]))
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("supply.exe" if os.name == "nt" else "supply")
        cc = shlex.split(os.environ.get("HOSTCC", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-x", "c", "-", "-o", str(exe)],
                       input=source, text=True, check=True)
        subprocess.run([str(exe)], check=True, timeout=10)
    print("K9E supply, PM, resets, IDENTIFY handoff, charger commands, retries and unbind tests passed")
