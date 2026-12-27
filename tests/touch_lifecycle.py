#!/usr/bin/env python3
"""Run host-side lifetime and diagnostic tests on patched S3908P and Goodix FOD functions.

The mocked GPIO, IRQ, work and locking operations check their ownership and
ordering. No phone access, real IRQ scheduling or biometric test is involved.
"""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile


def function(source, name):
    start = re.search(r"(?m)^(?:static )?(?:(?:int|void|u8|long|ssize_t) |struct syna_tcm_hcd \*)"
                      + name + r"\([^;{]*\)\n\{", source)
    if not start:
        raise ValueError(f"Missing C function {name}")
    return source[start.start():source.index("\n}", start.end()) + 2] + "\n"


def ordered(source, *operations):
    offset = 0
    for op in operations:
        offset = source.index(op, offset) + len(op)


def build_test(kernel):
    syna = kernel / "drivers/input/touchscreen/synaptics_s3908p"
    gf = kernel / "drivers/input/fingerprint/goodix_fod"
    core = (syna / "synaptics_tcm_core.c").read_text(encoding="utf-8")
    hdr = (syna / "synaptics_tcm_core.h").read_text(encoding="utf-8")
    rf = (syna / "synaptics_tcm_reflash.c").read_text(encoding="utf-8")
    device = (syna / "synaptics_tcm_device.c").read_text(encoding="utf-8")
    testing = (syna / "synaptics_tcm_testing.c").read_text(encoding="utf-8")
    touch = (syna / "synaptics_tcm_touch.c").read_text(encoding="utf-8")
    fp = (gf / "gf_spi.c").read_text(encoding="utf-8")
    platform = (gf / "platform.c").read_text(encoding="utf-8")

    ordered(function(core, "syna_tcm_remove"),
            "mi_disp_unregister_client(", "power_supply_unreg_notifier(",
            "cancel_delayed_work_sync(&tcm_hcd->power_supply_work)",
            "proc_remove(tcm_hcd->tp_lockdown_info_proc)",
            "flush_workqueue(tcm_hcd->event_wq)", "syna_tcm_disconnect_modules(",
            "syna_tcm_stop_irq(", "destroy_workqueue(tcm_hcd->helper.workqueue)",
            "touch_remove(", "kfree(tcm_hcd)")
    ordered(function(rf, "reflash_init"),
            "if (!of_device_is_compatible(", '"xiaomi,k9e-spi"',
            "queue_work(reflash_hcd->workqueue", "lockdown_owner = THIS_MODULE",
            "syna_tcm_lockdown_info = syna_tcm_lockdown_info")
    ordered(function(rf, "reflash_remove"),
            "syna_tcm_lockdown_info = NULL", "lockdown_owner = NULL",
            "cancel_work_sync(", "kfree(reflash_hcd)")
    if "extif_mutex" in function(testing, "testing_device_id"):
        raise ValueError("testing_sysfs_show already owns extif_mutex")
    ordered(function(testing, "testing_xiaomi_chip_id_read"),
            "mutex_lock(", "testing_device_id()", "mutex_unlock(")
    gap = function(testing, "testing_gap_diff")
    if gap.count("UNLOCK_BUFFER(testing_hcd->output)") != 1:
        raise ValueError("unbalanced GAP_DIFF output buffer lock")
    ordered(gap, "limits_size != testing_hcd->pt_hi_limits.data_length",
            "retval = -EINVAL", "goto exit", "LOCK_BUFFER(testing_hcd->output)")
    ordered(function(testing, "testing_self_test"),
            "testing_gap_diff()", "gap_diff_test_result = (testing_hcd->result)",
            "testing_hcd->result = (result_flag & mask) == mask && gap_diff_test_result")
    ordered(function(testing, "testing_remove"), "testing_xiaomi_report_data = NULL",
            "testing_xiaomi_self_test = NULL", "testing_xiaomi_chip_id_read = NULL",
            "testing_owner = NULL", "kfree(testing_hcd)")
    ordered(function(touch, "touch_suspend"), "irq_requested && !tcm_hcd->irq_wake",
            "irq_wake = !enable_irq_wake(")
    ordered(function(touch, "touch_resume"), "disable_irq_wake(", "if (tcm_hcd->wakeup_gesture_enabled)")
    for fn in ("syna_tcm_enable_irq", "syna_tcm_stop_irq"):
        ordered(function(core, fn), "if (tcm_hcd->irq_wake)", "disable_irq_wake(", "free_irq(")
    ordered(function(device, "device_init"), "cdev_alloc()", "cdev_add(",
            "device_create(", "smp_store_release(&syna_tcm_device_online, true)")
    io_guard = ("device_begin_io(filp)", "mutex_lock(&tcm_hcd->extif_mutex)",
                "mutex_unlock(&device_lifetime_lock)")
    ordered(device, *(io_guard * 3))
    for part in ("testing", "reflash", "device", "diagnostics"):
        path = syna / f"synaptics_tcm_{part}.c"
        if "_remove_complete" in path.read_text(encoding="utf-8"):
            raise ValueError(f"{part} still waits for asynchronous detach")
    ordered(fp[fp.index("static int gf_probe("):],
            "gf_parse_dts(", "gf_irq_num(", "input_register_device(",
            "enable_regulator_3V0(", "wakeup_source_register(", "device_create(",
            "static int gf_remove(", "gf_close_locked(", "wakeup_source_unregister(",
            "input_unregister_device(", "regulator_disable(")

    types = hdr[hdr.index("struct syna_tcm_module_cb {"):
                hdr.index("struct syna_tcm_bus_io {")]
    pool = core[core.index("static DEFINE_MUTEX(module_lifecycle_lock);"):]
    pool = pool[:pool.index("\n};") + 3]
    return "\n".join([
        HOST, types, pool, SYNAPTICS,
        *(function(core, f"syna_tcm_{name}") for name in (
            "add_module", "module_work", "disconnect_modules", "get_panel_info",
            "panel_vendor_read", "panel_color_read", "panel_display_read",
            "lock_testing", "unlock_testing")),
        DEVICE,
        *(function(device, f"device_{name}") for name in (
            "open", "begin_io", "release", "remove")),
        DIAGNOSTICS,
        testing[testing.index("#if (USE_KOBJ_SYSFS)"):testing.index("struct testing_hcd {")],
        function(testing, "testing_device_id"), "testing_sysfs_show(device_id)",
        function(testing, "testing_xiaomi_chip_id_read"),
        function(testing, "testing_self_test"),
        function(testing, "testing_sysfs_self_test_show"),
        function(testing, "testing_xiaomi_self_test"),
        function(core, "syna_tcm_selftest_write"), function(core, "syna_tcm_selftest_read"),
        GOODIX, function(platform, "gf_cleanup"),
        *(function(fp, f"gf_{name}") for name in (
            "disable_irq", "open", "close_locked", "release", "ioctl")),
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
struct mutex { int held; };
#define DEFINE_MUTEX(name) struct mutex name
#define __MUTEX_INITIALIZER(x) {0}
#define mutex_lock(m) assert((m)->held++ == 0)
#define mutex_unlock(m) assert((m)->held-- == 1)
#define READ_ONCE(x) (x)
#define BUILD_BUG_ON(c) _Static_assert(!(c), #c)
#define kzalloc(size, flags) calloc(1, size)
#define kfree free

struct list_head { struct list_head *next, *prev; };
#define LIST_HEAD_INIT(h) { &(h), &(h) }
static void list_add_tail(struct list_head *item, struct list_head *head)
{
    item->prev = head->prev;
    item->next = head;
    item->prev->next = head->prev = item;
}
static void list_del(struct list_head *item)
{
    item->prev->next = item->next;
    item->next->prev = item->prev;
}
#define list_for_each_entry(it, head, member) \
    for (struct list_head *p = (head)->next; p != (head) && \
        ((it) = (void *)((char *)p - offsetof(__typeof__(*(it)), member))); p = p->next)

struct work_struct { int pending; };
struct workqueue_struct { int live; };
enum module_type { TCM_REFLASH };
struct module { bool going; int refs; };
struct syna_tcm_identification { char part_number[16]; };
struct syna_tcm_hcd {
    bool in_suspend;
    struct mutex extif_mutex;
    struct syna_tcm_identification id_info;
    int maintenance_result;
    int (*enable_irq)(struct syna_tcm_hcd *, bool, bool);
    int (*identify)(struct syna_tcm_hcd *, bool);
    struct module *lockdown_owner, *testing_owner;
    int (*testing_xiaomi_report_data)(int, char *);
    int (*testing_xiaomi_self_test)(char *);
    int (*testing_xiaomi_chip_id_read)(void);
    int (*syna_tcm_lockdown_info)(void);
    char lockdown_info[8];
};
"""

SYNAPTICS = r"""
static struct workqueue_struct queue;
static struct module owner;
static struct syna_tcm_hcd panel;
static int reads, removes, init_error, read_error;
static const u8 metadata[8] = { 0x80, 0xa1, 0xff, 3, 4, 5, 6, 7 };

#define queue_work(q, w) do { assert((q)->live); (w)->pending = 1; } while (0)
#define cancel_work_sync(w) do { assert(!mod_pool.mutex.held); (w)->pending = 0; } while (0)
#define destroy_workqueue(q) assert((q)->live-- == 1)
static bool try_module_get(struct module *m)
{
    assert(mod_pool.mutex.held && module_lifecycle_lock.held);
    if (m && m->going)
        return false;
    if (m)
        ++m->refs;
    return true;
}
static void module_put(struct module *m)
{
    if (m)
        assert(m->refs-- == 1);
}
static int read_panel(void)
{
    assert(module_lifecycle_lock.held && !mod_pool.mutex.held);
    assert(!panel.lockdown_owner || owner.refs == 1);
    ++reads;
    memcpy(panel.lockdown_info, metadata, sizeof(metadata));
    return read_error;
}
static int attach(struct syna_tcm_hcd *h)
{
    assert(h == &panel && mod_pool.mutex.held);
    if (init_error)
        return init_error;
    h->lockdown_owner = &owner;
    h->syna_tcm_lockdown_info = read_panel;
    return 0;
}
static int detach(struct syna_tcm_hcd *h)
{
    assert(h == &panel && module_lifecycle_lock.held && !mod_pool.mutex.held);
    assert(!owner.refs && h->syna_tcm_lockdown_info == read_panel);
    ++removes;
    h->syna_tcm_lockdown_info = NULL;
    h->lockdown_owner = NULL;
    return 0;
}
static void bind_panel(void)
{
    assert(!mod_pool.tcm_hcd && !queue.live);
    mod_pool.workqueue = &queue;
    mod_pool.queue_work = true;
    queue.live = 1;
    mod_pool.tcm_hcd = &panel;
    queue_work(&queue, &mod_pool.work);
}
"""

DEVICE = r"""
struct file { void *private_data; };
struct inode { int i_rdev; int *i_cdev; };
static DEFINE_MUTEX(device_lifetime_lock);
static struct file *device_owner;
static bool syna_tcm_device_online;
static struct device_hcd {
    int *char_dev;
    struct syna_tcm_hcd *tcm_hcd;
} *device_hcd;
#define smp_load_acquire(p) (*(p))
#define WRITE_ONCE(x, v) ((x) = (v))
#define device_destroy(...) assert(!syna_tcm_device_online && !device_owner)
#define class_destroy(...) assert(!syna_tcm_device_online)
#define cdev_del(c) assert((c) && !syna_tcm_device_online)
#define unregister_chrdev_region(...) assert(!syna_tcm_device_online)
#define RELEASE_BUFFER(...) assert(!device_owner)
static void bind_tcm(struct inode *node)
{
    device_hcd = calloc(1, sizeof(*device_hcd));
    assert(device_hcd && !syna_tcm_device_online);
    device_hcd->tcm_hcd = &panel;
    device_hcd->char_dev = node->i_cdev;
    syna_tcm_device_online = true;
}
static int report(int type, char *buf) { return -EIO; }
"""

DIAGNOSTICS = r"""
#define USE_KOBJ_SYSFS 1
#define PAGE_SIZE 4096
#define RESULT_INFO_LEN 200
#define LOGE(...) ((void)0)
#define LOGI(...) ((void)0)
#define LOGN(...) ((void)0)
#define vzalloc(size) calloc(1, size)
#define vfree free
#define __user
#define loff_t long long
#define copy_from_user(dst, src, len) (memcpy(dst, src, len), 0)
#define sysfs_streq(a, b) (!strcmp(a, b))
#define scnprintf snprintf
#define strnstr(s, needle, size) strstr(s, needle)
struct kobject;
struct kobj_attribute;
static const char device_id_limit[] = "s3908p-15.0.0";
static struct syna_tcm_hcd *gloab_tcm_hcd = &panel;
static struct testing_hcd {
    bool result;
    struct syna_tcm_hcd *tcm_hcd;
} tester = { .tcm_hcd = &panel }, *testing_hcd = &tester;
static int irq_calls, irq_error, test_error, id_error;
static bool gap_failed;
static ssize_t simple_read_from_buffer(char *dst, size_t size, loff_t *pos,
                                       const char *src, size_t length)
{
    assert(!*pos && size >= length);
    memcpy(dst, src, length);
    *pos += length;
    return length;
}
static int identify(struct syna_tcm_hcd *h, bool read_id)
{
    assert(h == &panel && h->extif_mutex.held && read_id);
    return id_error;
}
static int panel_enable_irq(struct syna_tcm_hcd *h, bool enable, bool ns)
{
    assert(h == &panel && h->extif_mutex.held && enable);
    ++irq_calls;
    return irq_error;
}
static int test_item(bool passed, int error)
{
    assert(panel.extif_mutex.held && !irq_error);
    testing_hcd->result = passed;
    return error;
}
#define testing_pt01_trx_trx_short() test_item(true, 0)
#define testing_pt03_trx_ground() test_item(true, 0)
#define testing_pt22_trans_raw_cap() test_item(true, 0)
#define testing_gap_diff() test_item(!gap_failed, 0)
#define testing_pt10_noise() test_item(true, test_error)
#define testing_pt18_hybrid_abs_raw() test_item(true, 0)
static unsigned int testing_save_output(char *buf, unsigned int offset, char *name)
{
    return offset;
}
"""

GOODIX = r"""
static DEFINE_MUTEX(device_list_lock);
static struct gf_dev {
    int devt, reset_gpio, irq_gpio, irq, irq_enabled, device_available;
    bool irq_wake;
    struct file *owner;
} gf = { .devt = 8, .reset_gpio = 1, .irq_gpio = 2, .irq = 3 };
static int fail_at, gpios, interrupt, wake;
#define pr_info(...)
#define pr_warn(...)
#define gpio_is_valid(n) ((n) > 0)
#define gf_power_off(d) assert(!interrupt)
#define nonseekable_open(i, f) assert((f)->private_data == &gf)
#define gpio_direction_output(n, val) (fail_at == 2 ? -EIO : 0)
#define gpio_direction_input(n) (fail_at == 4 ? -EIO : 0)
#define request_threaded_irq(...) (fail_at == 5 ? -EIO : irq_request())
#define disable_irq(n) assert(interrupt && (n) == gf.irq)
#define enable_irq_wake(n) (fail_at == 6 ? -EIO : (++wake, 0))
#define disable_irq_wake(n) assert(wake-- == 1)
#define free_irq(n, dev) assert(!wake && interrupt-- == 1)
static int irq_request(void)
{
    assert(!interrupt && gpios == 3);
    interrupt = 1;
    return 0;
}
static int gpio_request(int n, const char *name)
{
    assert(device_list_lock.held && !(gpios & n));
    if (fail_at == (n == 1 ? 1 : 3))
        return -EIO;
    gpios |= n;
    return 0;
}
static void gpio_free(int n)
{
    assert(!interrupt && (gpios & n));
    gpios &= ~n;
}
static long gf_ioctl_locked(struct file *f, unsigned int cmd, unsigned long arg)
{
    assert(device_list_lock.held && f == gf.owner);
    return 42;
}
"""

TESTS = r"""
static void check_selftest(const char *command, int expected)
{
    char result[16] = {0}, wanted[16], buf[PAGE_SIZE];
    loff_t pos = 0;
    int per_test = strcmp(command, "i2c") != 0;
    irq_calls = 0;
    ssize_t count = strlen(command);
    ssize_t ret = syna_tcm_selftest_write(NULL, command, count, NULL);
    assert(ret == (expected < 0 ? expected : count));
    assert(irq_calls == per_test && tester.result == (expected == 2));
    assert(!owner.refs && !module_lifecycle_lock.held && !panel.extif_mutex.held);
    int len = snprintf(wanted, sizeof(wanted), "%d\n", expected);
    assert(syna_tcm_selftest_read(NULL, result, sizeof(result), &pos) == len);
    assert(!strcmp(result, wanted));

    ret = !strcmp(command, "i2c") ? testing_sysfs_device_id_show(NULL, NULL, buf)
                                  : testing_sysfs_self_test_show(NULL, NULL, buf);
    assert(irq_calls == 2 * per_test && tester.result == (expected == 2));
    assert(!panel.extif_mutex.held);
    if (expected < 0)
        assert(ret == expected);
    else
        assert(ret == 7 && !strcmp(buf, expected == 2 ? "Passed\n" : "Failed\n"));
}

int main(void)
{
    struct syna_tcm_module_cb client = { .init = attach, .remove = detach };
    struct inode node = { .i_rdev = gf.devt };
    struct file first = {0}, second = {0};
    u8 buf[8] = {0};
    int cdev[2];
    struct inode old_node = { .i_cdev = &cdev[0] }, new_node = { .i_cdev = &cdev[1] };

    assert(!syna_tcm_add_module(&client, true));
    assert(!syna_tcm_add_module(&client, false));
    assert(!removes && !mod_pool.work.pending);
    assert(syna_tcm_get_panel_info(buf) == -ENODEV);
    bind_panel();
    assert(!syna_tcm_add_module(&client, true));
    syna_tcm_disconnect_modules(&panel);
    assert(!removes && !mod_pool.work.pending);

    bind_panel();
    init_error = -ENOMEM;
    syna_tcm_module_work(&mod_pool.work);
    syna_tcm_disconnect_modules(&panel);
    assert(!removes);
    bind_panel();
    init_error = 0;
    syna_tcm_module_work(&mod_pool.work);
    assert(!syna_tcm_lock_testing());
    panel.testing_xiaomi_report_data = report;
    panel.testing_xiaomi_self_test = testing_xiaomi_self_test;
    panel.testing_xiaomi_chip_id_read = testing_xiaomi_chip_id_read;
    panel.testing_owner = &owner;
    assert(syna_tcm_lock_testing() == &panel);
    assert(owner.refs == 1 && module_lifecycle_lock.held && !mod_pool.mutex.held);
    syna_tcm_unlock_testing(&panel);
    panel.enable_irq = panel_enable_irq;
    panel.identify = identify;
    check_selftest("short", 2);
    irq_error = -ENODEV; /* IRQ teardown in progress */
    check_selftest("short", irq_error);
    irq_error = 0;
    test_error = -EIO;
    check_selftest("open", test_error);
    test_error = 0;
    gap_failed = true;
    check_selftest("open", 1);
    gap_failed = false;
    check_selftest("open", 2);
    check_selftest("i2c", 1);
    strcpy(panel.id_info.part_number, device_id_limit);
    check_selftest("i2c", 2);
    id_error = -ETIMEDOUT;
    check_selftest("i2c", id_error);
    id_error = 0;
    check_selftest("i2c", 2);
    owner.going = true;
    assert(!syna_tcm_lock_testing());
    assert(syna_tcm_get_panel_info(buf) == -ENODEV);
    owner.going = false;
    panel.in_suspend = true;
    assert(syna_tcm_get_panel_info(buf) == -ENODEV && !reads);
    panel.in_suspend = false;
    read_error = -EIO;
    assert(syna_tcm_get_panel_info(buf) == -EIO && !buf[0] && !owner.refs);
    read_error = 0;
    assert(!syna_tcm_get_panel_info(buf) && !memcmp(buf, metadata, 8));
    assert(syna_tcm_panel_vendor_read() == metadata[0]);
    assert(syna_tcm_panel_color_read() == metadata[2]);
    assert(syna_tcm_panel_display_read() == metadata[1]);
    syna_tcm_disconnect_modules(&panel);
    assert(removes == 1 && !syna_tcm_panel_vendor_read());
    bind_panel();
    syna_tcm_module_work(&mod_pool.work);
    panel.lockdown_owner = NULL; /* built-in implementation */
    assert(!syna_tcm_get_panel_info(buf));
    assert(!syna_tcm_add_module(&client, false));
    assert(removes == 2 && syna_tcm_get_panel_info(buf) == -ENODEV);
    syna_tcm_disconnect_modules(&panel);
    assert(!module_lifecycle_lock.held && !mod_pool.mutex.held && !owner.refs);

    bind_tcm(&old_node);
    assert(!device_open(&old_node, &first));
    assert(device_open(&old_node, &second) == -EACCES);
    assert(device_begin_io(&first) == &panel);
    mutex_unlock(&device_lifetime_lock);
    assert(!device_remove(&panel));
    assert(!device_begin_io(&first) && !device_hcd);
    bind_tcm(&new_node);
    assert(device_open(&old_node, &second) == -ENODEV);
    assert(!device_open(&new_node, &second));
    assert(!device_release(&old_node, &first));
    assert(!device_begin_io(&first));
    assert(device_begin_io(&second) == &panel);
    mutex_unlock(&device_lifetime_lock);
    assert(!device_release(&new_node, &second));
    assert(!device_remove(&panel) && !device_lifetime_lock.held);

    for (fail_at = 1; fail_at <= 5; ++fail_at) {
        assert(gf_open(&node, &first) == -EIO);
        assert(!device_list_lock.held && !gpios && !interrupt && !gf.owner);
    }
    assert(!gf_open(&node, &first) && !wake); /* enable_irq_wake failed */
    assert(!gf_release(&node, &first));
    fail_at = 0;
    assert(!gf_open(&node, &first) && wake == 1);
    assert(gf_open(&node, &second) == -EBUSY);
    assert(gf_ioctl(&first, 0, 0) == 42);
    mutex_lock(&device_list_lock);
    gf_close_locked(&gf);
    mutex_unlock(&device_list_lock);
    assert(!gf_open(&node, &second));
    assert(gf_ioctl(&first, 0, 0) == -ENODEV);
    assert(!gf_release(&node, &first));
    assert(gf.owner == &second && gpios == 3 && interrupt == 1 && wake == 1);
    assert(!gf_release(&node, &second));
    assert(!gpios && !interrupt && !wake && !gf.owner && !device_list_lock.held);
    return 0;
}
"""


if __name__ == "__main__":
    source = build_test(Path(sys.argv[1]))
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("touch.exe" if os.name == "nt" else "touch")
        cc = shlex.split(os.environ.get("HOSTCC", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-x", "c", "-", "-o", str(exe)],
                       input=source, text=True, check=True)
        subprocess.run([str(exe)], check=True, timeout=10)
    print("S3908P self-tests, panel/module lifetime and Goodix GPIO/IRQ ownership host tests passed")
