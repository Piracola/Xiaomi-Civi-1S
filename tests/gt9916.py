#!/usr/bin/env python3
"""Run GT9916 driver functions on the build host with mocked kernel resources."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from touch_lifecycle import function, ordered


def build_test(kernel):
    ts = kernel / "drivers/input/touchscreen"
    gt = ts / "gt9916"
    core = (gt / "goodix_ts_core.c").read_text(encoding="utf-8")
    tools = (gt / "goodix_ts_tools.c").read_text(encoding="utf-8")
    hw = (gt / "goodix_brl_hw.c").read_text(encoding="utf-8")
    service = (ts / "xiaomi/xiaomi_touch.c").read_text(encoding="utf-8")
    probe = function(core, "goodix_ts_probe")
    ordered(probe, "->dev_confirm(", "goto err_out;", "goodix_ts_register_notifier(",
            "init_completion(&core_data->pm_resume_completion)",
            "init_completion(&core_data->init_done)", "goodix_start_later_init(",
            "goodix_ts_unregister_notifier(", "goodix_release_board(")
    ordered(function(core, "goodix_ts_remove"),
            "wait_for_completion(&core_data->init_done)", "goodix_ts_unregister_notifier(",
            "xiaomitouch_unregister_modedata(", "xiaomitouch_unregister_test_device(",
            "mi_disp_unregister_client(", "power_supply_unreg_notifier(",
            "goodix_tools_exit()", "goodix_ts_sysfs_exit(", "goodix_ts_procfs_exit(",
            "cancel_work_sync(&core_data->power_supply_work)",
            "destroy_workqueue(core_data->event_wq)", "gesture_module_exit()",
            "cancel_delayed_work_sync(", "devm_free_irq(", "goodix_ts_input_dev_remove(",
            "goodix_release_board(")
    ordered(function(service, "xiaomi_touch_remove"), "mutex_lock(&touch_binding_lock)",
            "xiaomi_touch_drop_test_device()", "class_destroy(", "mutex_unlock(&touch_binding_lock)")
    ordered(function(service, "xiaomi_touch_probe"), "misc_register(",
            "xiaomi_touch_create_test_device()", "mutex_unlock(&touch_binding_lock)")
    ordered(function(tools, "goodix_tools_init"),
            "goodix_tools_miscdev.minor = MISC_DYNAMIC_MINOR", "misc_register(")
    ordered(function(core, "goodix_ts_procfs_exit"),
            "proc_remove(core_data->tp_data_dump_proc)", "proc_remove(core_data->proc_dir)")
    for bus in ("spi", "i2c"):
        source = (gt / f"goodix_brl_{bus}.c").read_text(encoding="utf-8")
        ordered(source, "platform_device_register_data(", "if (IS_ERR(pdev))",
                f"static int goodix_{bus}_remove(", "platform_device_unregister(")
    if any(s in core for s in ("TS_ID_DET", "global_spi_parent_device", "class_destroy(")):
        raise ValueError("GT9916 must not own unrequested GPIOs, controller PM or the touch class")
    diag = core.replace("static ssize_t ", "static long ")
    return "\n".join([
        HOST,
        function(hw, "brl_power_on"),
        *(function(core, name) for name in (
            "goodix_ts_input_dev_remove", "goodix_ts_pen_dev_remove",
            "goodix_ts_stage2_init", "goodix_ts_pm_suspend", "goodix_ts_pm_resume")),
        function(diag, "goodix_selftest_write"),
        *(function(service, name) for name in (
            "xiaomi_touch_create_test_device", "xiaomi_touch_drop_test_device",
            "xiaomitouch_register_test_device", "xiaomitouch_unregister_test_device")),
        *(function(tools, name) for name in (
            "goodix_tools_free", "goodix_tools_open", "goodix_tools_ioctl",
            "goodix_tools_disconnect", "goodix_tools_release", "goodix_tools_exit")),
        WORKER,
        function(core, "goodix_later_init_worker"),
        function(core, "goodix_ts_remove"),
        TESTS,
    ])


HOST = r"""
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdint.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#define loff_t int64_t
#define __user
#define CONFIG_TOUCHSCREEN_QGKI_GOODIX
#define GOODIX_XIAOMI_TOUCHFEATURE
#define CORE_MODULE_PROB_FAILED 1
#define CORE_MODULE_REMOVED 2
#define CORE_INIT_STAGE2 2
#define GOODIX_MAX_CONFIG_GROUP 2
#define GTP_RESULT_INVALID 0
#define GTP_RESULT_PASS 1
#define GTP_RESULT_FAIL 2
#define NOTIFY_ESD_ON 1
#define NOTIFY_ESD_OFF 0
#define ts_info(...) ((void)0)
#define ts_err(...) ((void)0)
#define usleep_range(...) ((void)0)
#define msleep(...) ((void)0)
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define WRITE_ONCE(x, v) ((x) = (v))
#define mutex_init(m) ((void)0)
#define mutex_lock(m) assert(!pthread_mutex_lock(m))
#define mutex_unlock(m) assert(!pthread_mutex_unlock(m))
#define atomic_read(p) (*(p))
#define atomic_inc(p) (++*(p))
#define atomic_dec_and_test(p) (!--*(p))
#define atomic_xchg(p, v) exchange(p, v)
static int exchange(int *p, int v) { int n = *p; *p = v; return n; }

struct file { void *private_data; };
struct inode { int unused; };
struct device { void *data; };
struct attribute_group { int unused; };
struct goodix_ts_core;
struct goodix_ts_esd { int esd_notifier, esd_work; void *ts_core; };
struct goodix_fw_version { int sensor_id; };
struct goodix_ts_hw_ops {
    void (*irq_enable)(struct goodix_ts_core *, bool);
    int (*read_version)(struct goodix_ts_core *, struct goodix_fw_version *);
};
struct goodix_ts_core {
    struct { int avdd_gpio, reset_gpio, panel_max_x, pen_enable; } board_data;
    struct { struct { int screen_max_x; } other; } ic_info;
    struct goodix_ts_hw_ops *hw_ops;
    struct goodix_ts_esd ts_esd;
    int *input_dev, *pen_dev, *event_wq, *gesture_wq, *game_wq;
    int irq, pm_resume_completion, init_done, init_stage, gesture_enabled, result_type;
    bool pm_irq_wake, gesture_irq_wake, tp_pm_suspend, tools_ctrl_sync;
    bool display_registered, charger_registered, tools_registered, esd_registered, sysfs_registered;
    int gesture_work, suspend_work, resume_work, power_supply_work, game_work;
    int charger_notifier, notifier, ts_notifier;
    int tp_lockdown_info_proc, tp_fw_version_proc, tp_selftest_proc;
    void *ic_configs[GOODIX_MAX_CONFIG_GROUP];
};
struct platform_device { struct device dev; };
static struct goodix_ts_core *goodix_core_data;
static int bad, pins[3], rail, lines, irq, wake, refused, queues, allocated, copies;
static int inputs[2], workqueues[3], core_module_prob_sate;
static int regulator_enable_impl(void) { assert(!rail++); return 0; }
static int regulator_disable_impl(void) { assert(rail-- == 1); return 0; }
#define regulator_enable(...) regulator_enable_impl()
#define regulator_disable(...) regulator_disable_impl()
static int gpio_direction_output(int pin, int value) {
    if (value && pin == bad) return -EIO;
    pins[pin] = value;
    return 0;
}
#define brl_reset_after(cd) (bad == 3 ? -EIO : 0)
static int goodix_ts_input_dev_config(struct goodix_ts_core *cd) {
    if (bad == 1) return -ENOMEM;
    cd->input_dev = &inputs[0];
    ++lines;
    return 0;
}
static int goodix_ts_pen_dev_config(struct goodix_ts_core *cd) {
    if (bad == 2) return -ENOMEM;
    cd->pen_dev = &inputs[1];
    ++lines;
    return 0;
}
static void input_unregister_device(int *p) { assert(p && !irq && lines-- > 0); }
static int *new_queue(void) {
    if (++allocated + 2 == bad) return NULL;
    ++queues;
    return &workqueues[allocated - 1];
}
#define alloc_workqueue(...) new_queue()
#define INIT_WORK(p, callback) (*(p) = 1)
static void destroy_workqueue(int *q) { assert(q && queues-- > 0); }
static int goodix_ts_irq_setup(struct goodix_ts_core *cd) {
    assert(cd->gesture_work && cd->suspend_work && cd->resume_work && queues == 2);
    if (bad == 5) return -EIO;
    irq = cd->irq = 1;
    return 0;
}
#define dev_get_drvdata(d) ((d)->data)
#define device_may_wakeup(d) true
#define reinit_completion(p) (*(p) = 0)
#define complete_all(p) (*(p) = 1)
static int enable_irq_wake(int n) { assert(n); if (refused) return -EIO; ++wake; return 0; }
static int disable_irq_wake(int n) { assert(n && wake-- > 0); return 0; }
#define copy_from_user(dst, src, n) (++copies, memcpy(dst, src, n), 0)
#define goodix_short_open_test() GTP_RESULT_PASS

static pthread_mutex_t touch_binding_lock = PTHREAD_MUTEX_INITIALIZER;
static struct device *touch_test_dev, test_dev;
static void *touch_test_owner;
static const struct attribute_group **touch_test_groups;
static struct { int class; } xiaomi_touch_dev;
static int devices, create_error;
#define IS_ERR(p) (!(p))
#define PTR_ERR(p) (-EIO)
#define device_create_with_groups(c, p, n, owner, groups, name) create_test(owner, groups)
static struct device *create_test(void *owner, const struct attribute_group **groups) {
    if (create_error) return NULL;
    assert(owner && groups && !devices++);
    test_dev.data = owner;
    return &test_dev;
}
static void device_unregister(struct device *dev) { assert(dev == &test_dev && devices-- == 1); }

struct kref { int n; };
struct goodix_tools_dev {
    struct kref refs;
    int module, in_use;
    struct goodix_ts_core *ts_core;
};
static pthread_mutex_t tools_lifetime_lock = PTHREAD_MUTEX_INITIALIZER;
static struct goodix_tools_dev *goodix_tools_dev;
static int attached, freed, esd, open_err;
#define kref_get(p) (++(p)->n)
#define kref_put(p, f) do { if (!--(p)->n) { ++freed; f(p); } } while (0)
#define kfree free
#define misc_deregister(p) ((void)0)
static int goodix_register_ext_module_no_wait(int *module) {
    if (open_err) return -EIO;
    assert(!attached++);
    return 0;
}
static int goodix_unregister_ext_module(int *module) { assert(attached-- == 1); return 0; }
#define goodix_ts_blocking_notify(event, data) (esd = (event))
static long goodix_tools_ioctl_locked(struct file *f, unsigned int cmd, unsigned long arg) {
    assert(attached && f->private_data == goodix_tools_dev);
    assert(pthread_mutex_trylock(&tools_lifetime_lock) == EBUSY);
    return cmd;
}
"""


WORKER = r"""
static pthread_mutex_t gate = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static int waiting, published, released, sources, version_error;
static int read_version(struct goodix_ts_core *cd, struct goodix_fw_version *version) {
    version->sensor_id = 255;
    return version_error;
}
static void stop_irq(struct goodix_ts_core *cd, bool enable) {
    assert(!enable && irq && !queues && !sources);
}
static int goodix_later_init_thread(void *data) {
    struct goodix_ts_core *cd = data;
    int ret = goodix_ts_stage2_init(cd);
    cd->init_stage = ret ? 0 : CORE_INIT_STAGE2;
    return ret;
}
static void goodix_publish_clients(struct goodix_ts_core *cd) {
    assert(!released && irq && !published++);
    cd->display_registered = cd->charger_registered = cd->esd_registered = true;
    cd->power_supply_work = 1;
    cd->ts_esd.ts_core = cd;
    sources = 2;
}
static void mark_done(int *p) {
    mutex_lock(&gate);
    *p = 1;
    pthread_cond_broadcast(&changed);
    mutex_unlock(&gate);
}
#define complete_and_exit(p, ret) do { mark_done(p); return ret; } while (0)
static void wait_for_completion(int *p) {
    mutex_lock(&gate);
    waiting = 1;
    pthread_cond_broadcast(&changed);
    while (!*p) pthread_cond_wait(&changed, &gate);
    mutex_unlock(&gate);
}
#define platform_get_drvdata(p) ((p)->dev.data)
#define goodix_ts_unregister_notifier(p) assert(goodix_core_data->init_done)
#define xiaomitouch_unregister_modedata(id, p) assert(published)
#define mi_disp_unregister_client(p) assert(sources-- == 2)
#define power_supply_unreg_notifier(p) assert(sources-- == 1)
#define goodix_ts_sysfs_exit(cd) assert(0)
#define proc_remove(p) ((void)0)
#define goodix_ts_procfs_exit(cd) assert(published)
#define inspect_module_exit() assert(published)
#define cancel_work_sync(p) assert(!sources && *(p))
#define gesture_module_exit() assert(!queues)
#define goodix_ts_esd_off(cd) assert(!queues)
#define cancel_delayed_work_sync(p) assert(!sources)
#define goodix_fw_update_uninit() assert(published)
#define devm_free_irq(d, n, cd) do { assert(!wake && irq); irq = 0; } while (0)
#define goodix_release_board(cd) do { assert(!lines && !irq && !queues); ++released; } while (0)
"""


TESTS = r"""
static void *remove_core(void *p) {
    assert(!goodix_ts_remove(p));
    return NULL;
}
static void bind_tools(struct goodix_ts_core *cd) {
    assert(!goodix_tools_dev);
    goodix_tools_dev = calloc(1, sizeof(*goodix_tools_dev));
    assert(goodix_tools_dev);
    goodix_tools_dev->refs.n = 1;
    goodix_tools_dev->ts_core = cd;
}
int main(void) {
    struct goodix_ts_hw_ops ops = { stop_irq, read_version };
    struct goodix_ts_core cd = { .hw_ops = &ops };
    struct platform_device pdev = { { &cd } };
    goodix_core_data = &cd;

    /* A remove already waiting at worker entry must not free any resources. */
    for (bad = 0; bad <= 6; bad++) {
        pthread_t thread;
        cd = (struct goodix_ts_core){ .hw_ops = &ops };
        cd.board_data.pen_enable = 1;
        cd.board_data.panel_max_x = 1080;
        cd.ic_info.other.screen_max_x = bad == 6 ? 0 : 1080;
        allocated = published = waiting = released = 0;
        assert(!pthread_create(&thread, NULL, remove_core, &pdev));
        mutex_lock(&gate);
        while (!waiting) pthread_cond_wait(&changed, &gate);
        assert(!released && !cd.init_done);
        mutex_unlock(&gate);
        assert((goodix_later_init_worker(&cd) == 0) == (bad == 0));
        assert(!pthread_join(thread, NULL));
        assert(released == 1 && published == !bad);
        assert(!lines && !queues && !irq && !sources);
    }

    cd.board_data.avdd_gpio = 1;
    cd.board_data.reset_gpio = 2;
    for (bad = 0; bad <= 3; bad++) {
        assert((brl_power_on(&cd, true) == 0) == !bad);
        if (!bad) assert(rail && pins[1] && pins[2] && !brl_power_on(&cd, false));
        assert(!rail && !pins[1] && !pins[2]);
    }
    cd.irq = 1;
    cd.gesture_enabled = 1;
    refused = 1;
    assert(!goodix_ts_pm_suspend(&pdev.dev) && !goodix_ts_pm_resume(&pdev.dev));
    assert(!wake);
    refused = 0;
    assert(!goodix_ts_pm_suspend(&pdev.dev) && wake == 1);
    cd.gesture_enabled = 0;
    assert(!goodix_ts_pm_resume(&pdev.dev) && !wake);

    assert(goodix_selftest_write(NULL, "bad", 7, NULL) == -EINVAL && !copies);
    assert(goodix_selftest_write(NULL, "short\n", 6, NULL) == 6);
    assert(cd.result_type == GTP_RESULT_PASS);
    version_error = -EIO;
    assert(goodix_selftest_write(NULL, "i2c", 3, NULL) == -EIO);
    assert(cd.result_type == GTP_RESULT_INVALID);

    const struct attribute_group *groups[] = { NULL };
    int other = 0;
    assert(!xiaomitouch_register_test_device(&cd, groups) && !devices);
    xiaomi_touch_dev.class = 1;
    assert(!xiaomi_touch_create_test_device() && devices == 1);
    assert(xiaomitouch_register_test_device(&other, groups) == -EBUSY);
    xiaomitouch_unregister_test_device(&other);
    assert(devices == 1);
    xiaomi_touch_drop_test_device();
    assert(!devices && touch_test_owner == &cd);
    assert(!xiaomi_touch_create_test_device() && test_dev.data == &cd);
    xiaomitouch_unregister_test_device(&cd);
    assert(!devices && !touch_test_owner);
    create_error = 1;
    assert(xiaomitouch_register_test_device(&cd, groups) == -EIO);
    assert(!touch_test_owner && !touch_test_groups && !devices);

    struct file a, b, next;
    bind_tools(&cd);
    open_err = 1;
    assert(goodix_tools_open(NULL, &a) == -EIO && !attached);
    open_err = 0;
    assert(!goodix_tools_open(NULL, &a) && !goodix_tools_open(NULL, &b));
    assert(!goodix_tools_release(NULL, &a) && !esd && attached == 1);
    assert(goodix_tools_ioctl(&b, 71, 0) == 71);
    goodix_tools_exit();
    assert(!attached && esd && !freed);
    assert(goodix_tools_ioctl(&b, 71, 0) == -ENODEV);
    bind_tools(&cd);
    assert(!goodix_tools_open(NULL, &next));
    assert(goodix_tools_ioctl(&b, 71, 0) == -ENODEV);
    assert(!goodix_tools_release(NULL, &b) && freed == 1 && attached && !esd);
    assert(!goodix_tools_release(NULL, &next) && !attached && esd);
    goodix_tools_exit();
    assert(freed == 2 && !goodix_tools_dev);
    return 0;
}
"""


if __name__ == "__main__":
    source = build_test(Path(sys.argv[1]))
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("gt9916.exe" if os.name == "nt" else "gt9916")
        cc = shlex.split(os.environ.get("HOSTCC", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-pthread", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-x", "c", "-", "-o", str(exe)],
                       input=source, text=True, check=True)
        subprocess.run([str(exe)], check=True, timeout=10)
    print("GT9916 host tests passed for init/remove, power, wake, diagnostics, class and file lifetime")
