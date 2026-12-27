#!/usr/bin/env python3
"""Exercise K9E mode registration, ioctl and sysfs dispatch on the build host."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from touch_lifecycle import function, ordered


def build_test(kernel):
    base = kernel / "drivers/input/touchscreen"
    xiaomi = (base / "xiaomi/xiaomi_touch.c").read_text(encoding="utf-8")
    xhdr = (base / "xiaomi/xiaomi_touch.h").read_text(encoding="utf-8")
    syna = (base / "synaptics_s3908p/synaptics_tcm_core.c").read_text(encoding="utf-8")
    shdr = (base / "synaptics_s3908p/synaptics_tcm_core.h").read_text(encoding="utf-8")
    board = (base / "synaptics_s3908p/synaptics_tcm_xiaomi_board_data.h").read_text(encoding="utf-8")
    goodix = (base / "gt9916/goodix_ts_core.c").read_text(encoding="utf-8")
    ordered(function(syna, "syna_tcm_probe"),
            "mutex_lock(&tcm_hcd->cmd_update_mutex)", "syna_tcm_init_touchmode_data()",
            "mutex_unlock(&tcm_hcd->cmd_update_mutex)", "tcm_hcd->enable_irq(",
            "touch_init(tcm_hcd)", "mutex_lock(&tcm_hcd->cmd_update_mutex)",
            "syna_tcm_read_touchmode_data()", "mutex_unlock(&tcm_hcd->cmd_update_mutex)",
            "mi_disp_register_client(", "mod_pool.tcm_hcd = tcm_hcd",
            "!tcm_hcd->in_hdl_mode", '"xiaomi,k9e-spi"',
            "xiaomitouch_register_modedata(0, p_xiaomi_touch_interfaces)",
            "sysfs_create_file(tcm_hcd->sysfs_dir, &kobj_attr_cb_debug.attr)")
    ordered(function(syna, "syna_tcm_remove"),
            "sysfs_remove_file(tcm_hcd->sysfs_dir, &kobj_attr_cb_debug.attr)",
            "xiaomitouch_unregister_modedata(0, p_xiaomi_touch_interfaces)",
            "mi_disp_unregister_client(", "syna_tcm_disconnect_modules(",
            "syna_tcm_xiaomi_touchfeature_exit(")
    ordered(goodix, "goodix_init_touchmode_data();", "xiaomitouch_register_modedata(",
            "static int goodix_ts_remove(", "xiaomitouch_unregister_modedata(",
            "cancel_work_sync(&core_data->game_work)", "destroy_workqueue(core_data->game_wq)")
    ordered(function(xiaomi, "xiaomi_touch_remove"),
            "misc_deregister(", "sysfs_remove_group(", "proc_remove(",
            "xiaomi_touch_publish(NULL)", "device_destroy(", "kref_put(")
    ordered(function(xiaomi, "xiaomi_touch_probe"),
            "mutex_lock(&touch_binding_lock)", "misc_dev.minor = MISC_DYNAMIC_MINOR",
            "misc_register(&xiaomi_touch_dev.misc_dev)", "mutex_unlock(&touch_binding_lock)")
    ordered(function(xiaomi, "xiaomi_touch_publish"),
            "mutex_lock(&xiaomi_touch_dev.mutex)", "mutex_lock(&touch_sensor_lock)",
            "smp_store_release(", "synchronize_rcu()")
    ordered(function(xiaomi, "palm_sensor_show"), "mutex_lock(&touch_sensor_lock)",
            "value = pdata->palm_value", "pdata->palm_changed = false",
            "mutex_unlock(&touch_sensor_lock)")
    ordered(function(syna, "syna_tcm_early_suspend_work"), "mutex_lock(&syna_tcm_pm_mutex)",
            "syna_tcm_palm_area_change_setting(1)", "syna_tcm_early_suspend(",
            "mutex_unlock(&syna_tcm_pm_mutex)")

    types = xhdr[xhdr.index("#define VALUE_TYPE_SIZE"):xhdr.index("struct xiaomi_touch {")]
    limits = "\n".join(re.findall(r"(?m)^#define GRIP_(?:RECT|PARAMETER)_NUM .*", shdr))
    show = xiaomi[xiaomi.index("#define TOUCH_MODE_SHOW"):xiaomi.index("int copy_touch_rawdata(")]
    return "\n".join([
        HOST, types, limits, board,
        shdr[shdr.index("enum dynamic_config_id {"):shdr.index("enum status_code {")],
        shdr[shdr.index("enum fod_status {"):shdr.index("struct syna_tcm_helper {")],
        shdr[shdr.index("struct syna_zone {"):shdr.index("struct syna_tcm_hcd {")],
        syna[syna.index("static const unsigned int touch_mode_dc_id_table"):
             syna.index("#if (USE_KOBJ_SYSFS)", syna.index("touch_mode_dc_id_table"))],
        "\n".join(re.findall(r"(?m)^static unsigned int syna_tcm_unconfirmed_modes;", syna)),
        "\n".join(re.findall(r"(?m)^static DEFINE_MUTEX\(syna_tcm_pm_mutex\);", syna)),
        "\n".join(re.findall(r"(?m)^#define FLAG_FOD_(?:ENABLE|DISABLE) .*", syna)),
        MOCKS,
        *(function(xiaomi, name) for name in (
            "xiaomi_touch_publish", "xiaomitouch_register_modedata",
            "xiaomitouch_unregister_modedata", "xiaomi_touch_put_data",
            "xiaomi_touch_dev_open", "xiaomi_touch_dispatch", "xiaomi_touch_dev_ioctl",
            "xiaomi_touch_dev_mmap", "xiaomi_touch_dev_release",
            "update_palm_sensor_value", "palm_sensor_show", "palm_sensor_store")),
        show,
        *(function(syna, f"syna_tcm_{name}") for name in (
            "has_mode_config", "get_mode_value", "get_mode_all", "reset_mode", "set_mode_long_value",
            "set_grip_rect", "deadzone_rejection", "edge_rejection", "corner_rejection",
            "pack_grip_zone", "update_grip_mode", "confirm_grip_mode", "get_grip_mode", "read_touchmode_data",
            "reinit_mode", "apply_grip_mode", "update_touchmode_data", "cmd_update_work",
            "grip_mode_work", "set_cur_value", "palm_sensor_write", "pm_resume", "pm_suspend", "early_suspend",
            "resume_work", "suspend_work", "early_suspend_work")),
        TESTS,
    ])


HOST = r"""
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
typedef unsigned char u8;
#define __user
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define PAGE_SHIFT 12
#define PAGE_SIZE (1UL << PAGE_SHIFT)
#define RAW_SIZE (12 * PAGE_SIZE)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x) = (v))
#define VM_DONTEXPAND 1
#define VM_DONTDUMP 2
#define scnprintf snprintf
#define smp_store_release(p, v) (*(p) = (v))
#define synchronize_rcu() ((void)0)
#define _IOC_NR(n) ((n) & 0xff)
#define _IO(type,nr) (((type) << 8) | (nr))
#define MINOR(n) (n)
#define LOGI(...) ((void)tcm_hcd)
#define LOGE(...) ((void)tcm_hcd)
#define LOGD(...) ((void)tcm_hcd)
#define LOGN(...) ((void)tcm_hcd)
#define pr_info(...) ((void)0)
#define le2_to_uint(p) ((unsigned int)(p)[0] | ((unsigned int)(p)[1] << 8))
#define kzalloc(n, flags) calloc(1, n)
#define DEFINE_MUTEX(name) pthread_mutex_t name = PTHREAD_MUTEX_INITIALIZER
#define mutex_lock(p) observed_lock(p)
#define mutex_trylock(p) (pthread_mutex_trylock(p) == 0)
#define mutex_unlock(p) assert(pthread_mutex_unlock(p) == 0)
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define kfree free
"""

MOCKS = r"""
struct kref { int count; };
struct file { void *private_data; };
struct inode { int i_rdev; };
struct device_attribute { int dummy; };
struct device { int kobj; };
struct work_struct { int dummy; };
struct platform_device { struct device dev; };
static struct platform_device pdev;
struct vm_area_struct {
    unsigned long vm_start, vm_end, vm_pgoff, vm_flags, vm_page_prot;
};
struct xiaomi_touch_pdata {
    struct kref refs;
    struct xiaomi_touch *device;
    int palm_value;
    bool palm_changed;
    struct xiaomi_touch_interface *touch_data[2];
    unsigned long phy_base;
    void *raw_data;
};
static struct xiaomi_touch_pdata *touch_pdata;
static struct device dev;
static struct xiaomi_touch {
    pthread_mutex_t mutex;
    struct device *dev;
} xiaomi_touch_dev = { PTHREAD_MUTEX_INITIALIZER, &dev };
static pthread_mutex_t touch_sensor_lock = PTHREAD_MUTEX_INITIALIZER;
static struct xiaomi_touch_interface *mode_providers[2], provider, other, channel;
static struct xiaomi_touch_interface *p_xiaomi_touch_interfaces = &provider;
static struct syna_tcm_hcd {
    bool gamemode_enable, doubletap_enable, aod_enable, fod_enabled;
    bool fod_display_enabled, fod_icon_status, in_sleep, in_suspend, wakeup_gesture_enabled;
    bool in_hdl_mode, in_suspending, fod_finger, palm_sensor_enable;
    int fb_ready, palm_enable_status, app_status;
    struct platform_device *pdev;
    struct work_struct resume_work, early_suspend_work, suspend_work, cmd_update_work, grip_mode_work;
    int (*reset_n_reinit)(struct syna_tcm_hcd *, bool, bool);
    int finger_unlock_status, power_status, nonui_status, gesture_type;
    struct { unsigned char max_x[2], max_y[2]; } app_info;
    struct syna_tcm_xiaomi_board_data xiaomi_board_data;
    pthread_mutex_t long_mode_value_mutex, cmd_update_mutex;
    int (*sleep)(struct syna_tcm_hcd *, bool);
    int (*enable_irq)(struct syna_tcm_hcd *, bool, bool);
    int (*set_dynamic_config)(struct syna_tcm_hcd *, int, unsigned short);
    int (*get_dynamic_config)(struct syna_tcm_hcd *, int, unsigned short *);
    int (*write_message)(struct syna_tcm_hcd *, int, unsigned char *, unsigned int,
                         unsigned char **, unsigned int *, unsigned int *, void *, int);
} panel = {
    .pdev = &pdev,
    .long_mode_value_mutex = PTHREAD_MUTEX_INITIALIZER,
    .cmd_update_mutex = PTHREAD_MUTEX_INITIALIZER,
    .app_info = { {55, 4}, {95, 9} }, /* 1079 x 2399 maximum coordinates */
    .xiaomi_board_data = {
        .x_max = 1080, .y_max = 2400,
        .deadzone_filter_hor = { DEAD_ZONE, 3, 12, 100, 17, 200 },
        .edgezone_filter_hor = { EDGE_ZONE, 2, 30, 120, 40, 240 },
    },
}, *gloab_tcm_hcd = &panel;
struct syna_tcm_module_handler {
    bool insert;
    struct {
        void (*resume)(struct syna_tcm_hcd *);
        void (*suspend)(struct syna_tcm_hcd *);
        void (*early_suspend)(struct syna_tcm_hcd *);
    } *mod_cb;
};
static struct { pthread_mutex_t mutex; } mod_pool = { PTHREAD_MUTEX_INITIALIZER };
#define list_empty(head) true
#define list_for_each_entry(m, head, link) for ((m) = NULL; (m); )
#define IS_NOT_FW_MODE(mode) false
#define APP_STATUS_OK 0
#define WAKEUP_GESTURE 1
#define dev_get_drvdata(d) ((d) == &pdev.dev ? (void *)&panel : (void *)touch_pdata)
#define syna_tcm_wait_hdl(h) (abort(), -EINVAL)
static int kstrtouint(const char *s, int base, unsigned int *value)
{
    assert(base == 10);
    return sscanf(s, "%u", value) == 1 ? 0 : -EINVAL;
}
static int resumes, suspends, early_suspends, releases, charger_resends;
#define touch_resume(h) (++resumes)
#define touch_suspend(h) (++suspends)
#define touch_early_suspend(h) (++early_suspends)
#define touch_free_objects(h) (++releases)
static int palm_activations, palm_deactivations;
static int syna_tcm_palm_area_change_setting(int v)
{
    assert(pthread_mutex_trylock(&syna_tcm_pm_mutex) == EBUSY);
    assert(!panel.in_suspend && !panel.in_suspending && !panel.in_sleep);
    if (v) {
        ++palm_activations;
        return 0;
    }
    ++palm_deactivations;
    return -EIO;
}
static int touch_set_palm_mode(struct syna_tcm_hcd *h, bool enable)
{
    assert(h == &panel && pthread_mutex_trylock(&xiaomi_touch_dev.mutex) == EBUSY);
    assert(pthread_mutex_trylock(&syna_tcm_pm_mutex) == EBUSY);
    h->palm_sensor_enable = enable;
    return 0;
}
/* touch_supply.py runs the real nested pause and resampling paths. */
#define syna_tcm_pause_supply(h) assert((h) == &panel)
#define syna_tcm_resume_supply(h) assert((h) == &panel)
#define syna_tcm_refresh_supply(h, force) do { assert((h) == &panel && (force)); ++charger_resends; } while (0)
static int syna_tcm_rezero(struct syna_tcm_hcd *h) { return 0; }
static pthread_mutex_t pm_gate = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t pm_changed = PTHREAD_COND_INITIALIZER;
static bool pause_stop, stop_pending, resume_waiting, irq_on = true;
static void observed_lock(pthread_mutex_t *m)
{
    if (m == &syna_tcm_pm_mutex) {
        assert(!pthread_mutex_lock(&pm_gate));
        if (stop_pending) {
            /* The actual resume worker reached the mutex while Nonui was
             * between its successful sleep and its IRQ disable. */
            assert(pthread_mutex_trylock(m) == EBUSY);
            resume_waiting = true;
            pthread_cond_broadcast(&pm_changed);
        }
        assert(!pthread_mutex_unlock(&pm_gate));
    }
    assert(!pthread_mutex_lock(m));
}
static void syna_tcm_power_status_handle(struct syna_tcm_hcd *h) { abort(); }
/* The real transition and contact release are exercised by touch_input.py. */
static int touch_set_fod_mode(struct syna_tcm_hcd *h, int value, bool enabled, int *requested)
{
    h->finger_unlock_status = enabled ? value : FOD_STATUS_INVALID;
    h->fod_enabled = enabled;
    *requested = value;
    return 0;
}
static int grip_status, grip_writes, report_writes, set_error, read_error;
static int config_writes[256];
static int sleep_error, irq_error, sleeps, wakes, irq_stops, irq_starts;
static int sleep_command(struct syna_tcm_hcd *h, bool enter)
{
    if (enter) ++sleeps;
    else ++wakes;
    return sleep_error;
}
static int irq_switch(struct syna_tcm_hcd *h, bool enable, bool nosync)
{
    assert(enable != nosync);
    if (pause_stop && enable) assert(resume_waiting);
    if (pause_stop && !enable) {
        mutex_lock(&pm_gate);
        stop_pending = true;
        pthread_cond_broadcast(&pm_changed);
        while (!resume_waiting)
            pthread_cond_wait(&pm_changed, &pm_gate);
        stop_pending = false;
        mutex_unlock(&pm_gate);
    }
    if (!irq_error) irq_on = enable;
    if (enable) ++irq_starts;
    else ++irq_stops;
    return irq_error;
}
static unsigned short registers[256];
static struct syna_grip_zone ic_grip;
#define grip_type ic_grip.type
static unsigned char grip_checksum(const unsigned char *packet)
{
    unsigned int sum = 0;
    for (size_t i = 0; i < sizeof(ic_grip); i++) sum += packet[i];
    return (sum & 255) + (sum >> 8);
}
static int write_register(struct syna_tcm_hcd *h, int id, unsigned short value)
{
    ++config_writes[id];
    if (id == DC_SET_REPORT_RATE) ++report_writes;
    if (set_error && set_error != -ETIMEDOUT) return set_error;
    registers[id] = value;
    return set_error; /* A write can take effect before its reply times out. */
}
static int read_register(struct syna_tcm_hcd *h, int id, unsigned short *value)
{
    if (read_error) return read_error;
    *value = registers[id];
    return 0;
}
static int transport(struct syna_tcm_hcd *h, int cmd, unsigned char *tx, unsigned int len,
                     unsigned char **rx, unsigned int *cap, unsigned int *n, void *r, int wait)
{
    const unsigned int size = sizeof(struct syna_grip_zone) + 1;
    assert(cmd == CMD_MultiFunction);
    if (grip_status < 0) return grip_status;
    if (tx[0] == C7_SUB_CMD_SET_GRIP_ZONE) {
        assert(len == size + 1);
        ++grip_writes;
        assert(tx[size] == grip_checksum(tx + 1));
        memcpy(&ic_grip, tx + 1, sizeof(ic_grip));
    } else {
        assert(tx[0] == C7_SUB_CMD_GET_GRIP_ZONE && len == 1);
        *rx = calloc(1, size);
        memcpy(*rx, &ic_grip, sizeof(ic_grip));
        (*rx)[size - 1] = grip_checksum(*rx) ^ (grip_status == 2);
        *cap = size;
        *n = size - (grip_status == 1); /* short reply */
    }
    return 0;
}
static int notifications, grip_requests, game_requests, frees, copies_fail, copy_out_fail;
static size_t copied_in, copied_out;
#define xiaomi_touch_dev_get(n) ((n) == 7)
#define kref_get(r) assert((r)->count++ > 0)
static void kref_put(struct kref *r, void (*release)(struct kref *))
{
    if (!--r->count) {
        release(r);
        ++frees;
    }
}
#define sysfs_notify(...) (++notifications)
#define queue_work(...) (++game_requests)
#define schedule_work(...) (++grip_requests)
#define copy_to_user(d, s, n) (copy_out_fail ? 1 : (copied_out = (n), memcpy(d, s, n), 0))
#define copy_from_user(d, s, n) (copies_fail ? 1 : (copied_in = (n), memcpy(d, s, n), 0))
#define remap_pfn_range(v, start, pfn, size, prot) ((pfn) == 11 && (prot) == 1 ? 0 : -EINVAL)
"""

TESTS = r"""
static pthread_mutex_t gate = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static bool entered, attempted, resume_read;
static void check_palm_sensor(void)
{
    char out[PAGE_SIZE];
    const int before = notifications;
    assert(palm_sensor_store(&dev, NULL, "1", 1) == -EOPNOTSUPP);
    provider.palm_sensor_write = syna_tcm_palm_sensor_write;
    assert(palm_sensor_store(&dev, NULL, "1", 1) == 1);
    assert(!update_palm_sensor_value(1) && touch_pdata->palm_changed);
    assert(!update_palm_sensor_value(1) && notifications == before + 1);
    assert(palm_sensor_show(&dev, NULL, out) == 2 && !strcmp(out, "1\n"));
    assert(!touch_pdata->palm_changed);
    assert(palm_sensor_store(&dev, NULL, "0", 1) == -EIO);
    assert(!panel.palm_sensor_enable && palm_deactivations == 1);
    assert(!update_palm_sensor_value(0) && notifications == before + 2);
    assert(palm_sensor_show(&dev, NULL, out) == 2 && !strcmp(out, "0\n"));
    provider.palm_sensor_write = NULL;
}

static void check_modes(void)
{
    int (*m)[VALUE_TYPE_SIZE] = provider.touch_mode;
    int queued = game_requests;
    struct syna_grip_zone packed = {0};
    struct syna_zone *zones[] = { &packed.corner_zone, &packed.edge_zone, &packed.dead_zone };
    assert(sizeof(struct syna_zone) == 32);
    for (int type = CORNER_ZONE; type <= DEAD_ZONE; type++) {
        int last[] = { type, 3, 50 + type, 200, 1079, 2399, 0, 0 };
        syna_tcm_set_grip_rect(last, &packed);
        assert(le2_to_uint(zones[type]->x6) == (unsigned int)last[2]);
        assert(le2_to_uint(zones[type]->y6) == 200);
        assert(le2_to_uint(zones[type]->x7) == 1079);
        assert(le2_to_uint(zones[type]->y7) == 2399);
        assert(!le2_to_uint(zones[type]->x0));
    }
    memset(m, 0, sizeof(provider.touch_mode));
    m[Touch_Report_Rate][GET_MAX_VALUE] = 3;
    assert(!syna_tcm_set_cur_value(Touch_Report_Rate, 2));
    assert(game_requests == queued + 1);
    set_error = -EIO;
    syna_tcm_update_touchmode_data();
    assert(!m[Touch_Report_Rate][GET_CUR_VALUE] && report_writes == 1);
    set_error = 0;
    read_error = -EIO;
    syna_tcm_update_touchmode_data();
    assert(!m[Touch_Report_Rate][GET_CUR_VALUE] && report_writes == 2);
    read_error = 0;
    syna_tcm_update_touchmode_data();
    assert(m[Touch_Report_Rate][GET_CUR_VALUE] == 2 && report_writes == 3);
    syna_tcm_update_touchmode_data();
    assert(report_writes == 3);

    /* A failed read or lost SET reply must not suppress restoration of the
     * previous setting. Confirmed, unchanged settings still skip writes. */
    int controls[] = { Touch_Report_Rate, Touch_UP_THRESHOLD, Touch_Tolerance };
    for (unsigned int j = 0; j < ARRAY_SIZE(controls); j++) {
        int mode = controls[j], id = syna_tcm_get_dc_id(mode);
        int before = config_writes[id], original = m[mode][GET_CUR_VALUE];
        m[mode][GET_MAX_VALUE] = 3;
        assert(!syna_tcm_set_cur_value(mode, 3));
        read_error = -EIO;
        syna_tcm_update_touchmode_data();
        assert(registers[id] == 3 && m[mode][GET_CUR_VALUE] == original);
        read_error = 0;
        assert(!syna_tcm_set_cur_value(mode, original));
        syna_tcm_update_touchmode_data();
        assert(registers[id] == original && config_writes[id] == before + 2);
        assert(!syna_tcm_set_cur_value(mode, 1));
        set_error = -ETIMEDOUT;
        syna_tcm_update_touchmode_data();
        assert(registers[id] == 1 && m[mode][GET_CUR_VALUE] == original);
        set_error = 0;
        assert(!syna_tcm_set_cur_value(mode, original));
        syna_tcm_update_touchmode_data();
        syna_tcm_update_touchmode_data();
        assert(registers[id] == original && config_writes[id] == before + 4);
    }

    assert(!syna_tcm_set_cur_value(Touch_Fod_Enable, FOD_STATUS_UNLOCKING));
    assert(syna_tcm_set_cur_value(Touch_Fod_Enable, 99) == -EINVAL);
    assert(panel.fod_enabled && panel.finger_unlock_status == FOD_STATUS_UNLOCKING);
    assert(syna_tcm_get_mode_value(Touch_Fod_Enable, GET_CUR_VALUE) == FOD_STATUS_UNLOCKING);
    assert(!syna_tcm_set_cur_value(Touch_Fod_Enable, -1) && !panel.fod_enabled);
    assert(syna_tcm_get_mode_value(Touch_Fod_Enable, GET_CUR_VALUE) == FOD_STATUS_INVALID);
    assert(!syna_tcm_set_cur_value(Touch_Fod_Enable, 0) && panel.fod_enabled);
    assert(syna_tcm_get_mode_value(Touch_Fod_Enable, GET_CUR_VALUE) == FOD_STATUS_UNLOCKED);
    assert(!syna_tcm_set_cur_value(Touch_Fod_Enable, 100) && !panel.fod_enabled);
    assert(syna_tcm_get_mode_value(Touch_Fod_Enable, GET_CUR_VALUE) == FOD_STATUS_DELETED);
    assert(syna_tcm_set_cur_value(Touch_Aod_Enable, -1) == -EINVAL);
    assert(!syna_tcm_set_cur_value(Touch_Aod_Enable, 1));
    assert(syna_tcm_get_mode_value(Touch_Aod_Enable, GET_CUR_VALUE) == 1);
    assert(syna_tcm_get_mode_value(Touch_Aod_Enable, GET_MAX_VALUE) == -EOPNOTSUPP);
    assert(syna_tcm_set_cur_value(Touch_Aim_Sensitivity, 1) == -EOPNOTSUPP);
    assert(syna_tcm_get_mode_value(Touch_Aim_Sensitivity, GET_MAX_VALUE) == -EOPNOTSUPP);
    assert(syna_tcm_get_mode_value(Touch_Active_MODE, GET_MAX_VALUE) == -ENODATA);
    m[Touch_Active_MODE][GET_MAX_VALUE] = 1;
    assert(syna_tcm_get_mode_value(Touch_Active_MODE, GET_MIN_VALUE) == 0);
    assert(syna_tcm_get_mode_value(Touch_Active_MODE, GET_DEF_VALUE) == 0);
    assert(syna_tcm_get_mode_value(Touch_Active_MODE, GET_MAX_VALUE) == 1);
    assert(syna_tcm_get_mode_value(Touch_Active_MODE, GET_CUR_VALUE) == -EOPNOTSUPP);
    int all[4];
    assert(syna_tcm_get_mode_all(Touch_Active_MODE, all) == -EOPNOTSUPP);
    assert(syna_tcm_set_cur_value(Touch_Active_MODE, 1) == -EOPNOTSUPP);
    assert(syna_tcm_reset_mode(Touch_Active_MODE) == -EOPNOTSUPP);
    assert(!config_writes[DC_NO_DOZE]);
    assert(syna_tcm_set_cur_value(Touch_Nonui_Mode, 3) == -EINVAL);
    assert(!syna_tcm_set_cur_value(Touch_Nonui_Mode, 1));
    assert(syna_tcm_get_mode_value(Touch_Nonui_Mode, GET_CUR_VALUE) == 1);

    panel.sleep = sleep_command;
    panel.enable_irq = irq_switch;
    panel.in_suspend = panel.wakeup_gesture_enabled = true;
    sleep_error = -EIO;
    assert(syna_tcm_set_cur_value(Touch_Nonui_Mode, 2) == -EIO);
    assert(!panel.in_sleep && panel.nonui_status == 1 && !irq_stops);
    sleep_error = 0;
    irq_error = -ENODEV;
    assert(syna_tcm_set_cur_value(Touch_Nonui_Mode, 2) == -ENODEV);
    assert(panel.in_sleep && panel.nonui_status == 1 && sleeps == 2 && irq_stops == 1);
    irq_error = 0;
    assert(!syna_tcm_set_cur_value(Touch_Nonui_Mode, 2));
    assert(panel.nonui_status == 2 && sleeps == 2 && irq_stops == 2);
    irq_error = -ENODEV;
    assert(syna_tcm_set_cur_value(Touch_Nonui_Mode, 0) == -ENODEV);
    assert(panel.in_sleep && panel.nonui_status == 2 && irq_starts == 1 && !wakes);
    irq_error = 0;
    panel.gesture_type = 1;
    set_error = -EIO;
    assert(syna_tcm_set_cur_value(Touch_Nonui_Mode, 0) == -EIO);
    assert(!panel.in_sleep && wakes == 1 && panel.gesture_type == 1 && panel.nonui_status == 2);
    set_error = 0;
    assert(!syna_tcm_set_cur_value(Touch_Nonui_Mode, 0));
    assert(wakes == 1 && panel.gesture_type == 0x2001 && registers[DC_GESTURE_TYPE_ENABLE] == 0x2001);
    panel.aod_enable = false;
    panel.fod_icon_status = true;
    set_error = -EIO;
    assert(syna_tcm_set_cur_value(Touch_Nonui_Mode, 1) == -EIO);
    assert(panel.gesture_type == 0x2001 && panel.nonui_status == 0);
    set_error = 0;
    assert(!syna_tcm_set_cur_value(Touch_Nonui_Mode, 1));
    assert(panel.gesture_type == 1 && registers[DC_GESTURE_TYPE_ENABLE] == 1);
    panel.in_suspend = panel.wakeup_gesture_enabled = panel.fod_icon_status = false;

    m[Touch_Game_Mode][GET_MAX_VALUE] = 1;
    m[Touch_Panel_Orientation][GET_MAX_VALUE] = 3;
    assert(!syna_tcm_set_cur_value(Touch_Game_Mode, 1));
    assert(!syna_tcm_set_cur_value(Touch_Panel_Orientation, 2));
    grip_status = -EIO;
    syna_tcm_update_touchmode_data();
    assert(!m[Touch_Game_Mode][GET_CUR_VALUE]);
    grip_status = 2;
    syna_tcm_update_touchmode_data();
    assert(!m[Touch_Game_Mode][GET_CUR_VALUE]);
    grip_status = 0;
    syna_tcm_update_touchmode_data();
    assert(m[Touch_Game_Mode][GET_CUR_VALUE] == 1);
    assert(le2_to_uint(ic_grip.edge_zone.x4) == 30 && le2_to_uint(ic_grip.dead_zone.x6) == 12);
    assert(m[Touch_Panel_Orientation][GET_CUR_VALUE] == 2);
    int before = grip_writes;
    assert(!syna_tcm_set_cur_value(Touch_Game_Mode, 0));
    grip_status = 1;
    syna_tcm_update_touchmode_data();
    assert(grip_type == 2 && m[Touch_Game_Mode][GET_CUR_VALUE] == 1);
    grip_status = 0;
    assert(!syna_tcm_set_cur_value(Touch_Game_Mode, 1));
    syna_tcm_update_touchmode_data();
    syna_tcm_update_touchmode_data();
    assert(grip_type == 0x12 && grip_writes == before + 2);

    /* Simulate a controller reset with all cached values equal to the
     * outstanding requests. The first DC read fails, skipping the remaining
     * two registers. The grip report also fails its checksum. */
    assert(!syna_tcm_set_cur_value(Touch_UP_THRESHOLD, 1));
    assert(!syna_tcm_set_cur_value(Touch_Tolerance, 3));
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    int writes[ARRAY_SIZE(controls)];
    for (unsigned int j = 0; j < ARRAY_SIZE(controls); j++) {
        int mode = controls[j], id = syna_tcm_get_dc_id(mode);
        assert(m[mode][SET_CUR_VALUE] && registers[id] == m[mode][GET_CUR_VALUE]);
        assert(m[mode][SET_CUR_VALUE] == m[mode][GET_CUR_VALUE]);
        registers[id] = 0;
        writes[j] = config_writes[id];
    }
    before = grip_writes;
    grip_type = 0;
    read_error = -EIO;
    grip_status = 2;
    queued = game_requests;
    syna_tcm_reinit_mode();
    assert(game_requests == queued + 1 && grip_writes == before);
    assert(m[Touch_Game_Mode][GET_CUR_VALUE] == 1);
    assert(m[Touch_Report_Rate][GET_CUR_VALUE] == 2);
    read_error = grip_status = 0;
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_type == 0x12 && grip_writes == before + 1);
    for (unsigned int j = 0; j < ARRAY_SIZE(controls); j++)
        assert(registers[syna_tcm_get_dc_id(controls[j])] == m[controls[j]][SET_CUR_VALUE]);
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    syna_tcm_reinit_mode(); /* all replies valid, no extra writes */
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_writes == before + 1);
    for (unsigned int j = 0; j < ARRAY_SIZE(controls); j++)
        assert(config_writes[syna_tcm_get_dc_id(controls[j])] == writes[j] + 1);

    /* A normal-mode reset with no supplied rectangles must not send an
     * empty grip table. Explicit game exits still reach the firmware. */
    provider.long_mode_len = 0;
    assert(!syna_tcm_set_cur_value(Touch_Game_Mode, 0));
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_type == 2 && grip_writes == before + 2);
    grip_status = -EIO;
    syna_tcm_reinit_mode();
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    grip_status = 0;
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_writes == before + 2 && !m[Touch_Game_Mode][GET_CUR_VALUE]);
    /* A lost reply to a game enable must still allow an explicit return
     * to the previously confirmed normal mode, even without rectangles. */
    grip_status = 1;
    assert(!syna_tcm_set_cur_value(Touch_Game_Mode, 1));
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_type == 0x12 && !m[Touch_Game_Mode][GET_CUR_VALUE]);
    grip_status = 0;
    assert(!syna_tcm_set_cur_value(Touch_Game_Mode, 0));
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_type == 2 && grip_writes == before + 4);
    provider.long_mode_len = GRIP_RECT_NUM * GRIP_PARAMETER_NUM;
    syna_tcm_grip_mode_work(&panel.grip_mode_work);
    assert(grip_writes == before + 5);
    assert(le2_to_uint(ic_grip.edge_zone.x1) == 1079);
    /* Same mode and orientation, checksum valid, but the IC lost the
     * actual rectangles. A changed reserved byte alone is harmless. */
    memset(&ic_grip.edge_zone, 0, sizeof(ic_grip.edge_zone));
    syna_tcm_reinit_mode();
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_writes == before + 6 && le2_to_uint(ic_grip.edge_zone.x1) == 1079);
    ic_grip.reserved = 0xa5;
    syna_tcm_reinit_mode();
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_writes == before + 6);
    grip_type = 0;
    syna_tcm_reinit_mode();
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_writes == before + 7 && grip_type == 2);
    assert(!syna_tcm_set_cur_value(Touch_Game_Mode, 1));
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_type == 0x12 && grip_writes == before + 8);
    ic_grip.corner_zone.y7[1] ^= 1;
    syna_tcm_reinit_mode();
    syna_tcm_cmd_update_work(&panel.cmd_update_work);
    assert(grip_writes == before + 9 && !ic_grip.corner_zone.y7[1]);

    grip_type = 4; /* valid checksum, orientation outside the board range */
    syna_tcm_reinit_mode();
    assert(m[Touch_Game_Mode][GET_CUR_VALUE] == 1);
    assert(m[Touch_Panel_Orientation][GET_CUR_VALUE] == 2);
    grip_type = 0;
    for (int i = -1; i <= 2; i++) {
        if (!i) continue;
        grip_status = i;
        syna_tcm_reinit_mode();
        assert(m[Touch_Game_Mode][GET_CUR_VALUE] == 1);
        assert(m[Touch_Panel_Orientation][GET_CUR_VALUE] == 2);
    }
    grip_status = 0;
    syna_tcm_reinit_mode();
    assert(!m[Touch_Game_Mode][GET_CUR_VALUE] && !m[Touch_Panel_Orientation][GET_CUR_VALUE]);
}

static void *nonui_deep_sleep(void *unused)
{
    assert(!syna_tcm_set_cur_value(Touch_Nonui_Mode, 2));
    return NULL;
}

static void check_pm_transitions(struct file *f)
{
    int scalar[3] = { 0, Touch_Nonui_Mode, 0 };
    int before = notifications, entries = sleeps, exits = wakes;
    pthread_t setter;

    panel.doubletap_enable = true;
    assert(!syna_tcm_set_cur_value(Touch_Nonui_Mode, 0));
    syna_tcm_early_suspend_work(&panel.early_suspend_work);
    assert(panel.in_suspending && panel.wakeup_gesture_enabled && !panel.in_sleep);
    assert(palm_activations == 1);
    syna_tcm_suspend_work(&panel.suspend_work);
    assert(panel.in_suspend && !panel.in_suspending && irq_on);
    syna_tcm_early_suspend_work(&panel.early_suspend_work);
    assert(palm_activations == 1);
    assert(early_suspends == 1 && suspends == 1 && releases == 1);
    pause_stop = true;
    assert(!pthread_create(&setter, NULL, nonui_deep_sleep, NULL));
    mutex_lock(&pm_gate);
    while (!stop_pending)
        pthread_cond_wait(&pm_changed, &pm_gate);
    assert(panel.in_sleep && irq_on);
    mutex_unlock(&pm_gate);
    /* The other dispatch path cannot block behind PM or publish success. */
    assert(!xiaomi_touch_dev_ioctl(f, SET_CUR_VALUE, (uintptr_t)scalar));
    assert(scalar[0] == -EBUSY && notifications == before);
    scalar[0] = 0;
    assert(xiaomi_touch_dev_ioctl(f, 0x5400, (uintptr_t)scalar) == -EBUSY);
    assert(scalar[0] == -EBUSY && notifications == before);
    provider.palm_sensor_write = syna_tcm_palm_sensor_write;
    assert(palm_sensor_store(&dev, NULL, "0", 1) == -EBUSY);
    assert(!palm_deactivations);
    provider.palm_sensor_write = NULL;
    syna_tcm_resume_work(&panel.resume_work);
    assert(!pthread_join(setter, NULL));
    pause_stop = false;
    assert(resume_waiting && irq_on && !panel.in_sleep && !panel.in_suspend);
    assert(resumes == 1 && charger_resends == 1 && panel.nonui_status == 2);
    assert(sleeps == entries + 1 && wakes == exits + 1);
    assert(!syna_tcm_set_cur_value(Touch_Nonui_Mode, 0));
    assert(irq_on && wakes == exits + 1);

    /* Early suspend may put the IC to sleep before the full blank. A
     * cancelled blank must also release the transition and wake the IC. */
    assert(!syna_tcm_set_cur_value(Touch_Nonui_Mode, 2));
    syna_tcm_early_suspend_work(&panel.early_suspend_work);
    assert(panel.in_suspending && !panel.in_suspend && panel.in_sleep);
    syna_tcm_early_suspend_work(&panel.early_suspend_work);
    assert(palm_activations == 2);
    assert(syna_tcm_set_cur_value(Touch_Nonui_Mode, 0) == -EBUSY);
    assert(panel.nonui_status == 2 && panel.in_sleep);
    irq_error = -ENODEV;
    syna_tcm_resume_work(&panel.resume_work);
    assert(panel.in_suspending && panel.in_sleep && wakes == exits + 1);
    irq_error = 0;
    sleep_error = -EIO;
    syna_tcm_resume_work(&panel.resume_work);
    assert(panel.in_suspending && panel.in_sleep && wakes == exits + 2);
    assert(resumes == 1 && panel.fb_ready == 1 && charger_resends == 1);
    sleep_error = 0;
    syna_tcm_resume_work(&panel.resume_work);
    assert(!panel.in_suspending && !panel.in_sleep && irq_on && resumes == 2 && wakes == exits + 3);
    syna_tcm_resume_work(&panel.resume_work); /* early return releases the mutex */
    assert(resumes == 2 && !syna_tcm_set_cur_value(Touch_Nonui_Mode, 0));
}

static u8 read_vendor(void)
{
    mutex_lock(&gate);
    entered = true;
    pthread_cond_broadcast(&changed);
    while (!resume_read)
        pthread_cond_wait(&changed, &gate);
    mutex_unlock(&gate);
    return 'S';
}

static void *reader(void *unused)
{
    char out[PAGE_SIZE];
    assert(panel_vendor_show(&dev, NULL, out) == 1 && out[0] == 'S');
    return NULL;
}

static void *detach(void *unused)
{
    mutex_lock(&gate);
    attempted = true;
    pthread_cond_broadcast(&changed);
    mutex_unlock(&gate);
    xiaomitouch_unregister_modedata(0, &provider);
    return NULL;
}

static struct xiaomi_touch_pdata *bind_touch(void)
{
    struct xiaomi_touch_pdata *p = calloc(1, sizeof(*p));
    assert(p);
    p->refs.count = 1;
    p->device = &xiaomi_touch_dev;
    p->touch_data[0] = p->touch_data[1] = &channel;
    xiaomi_touch_publish(p);
    return p;
}

int main(void)
{
    struct inode node = {7};
    struct file f = {0}, next = {0};
    struct xiaomi_touch_pdata *p;
    struct vm_area_struct map = { .vm_end = PAGE_SIZE, .vm_pgoff = 11, .vm_page_prot = 1 };
    int buf[MAX_BUF_SIZE] = {0};
    int *grip = &buf[3];
    int scalar_arg[3] = {0, Touch_Doubletap_Mode, 1};
    uintptr_t arg = (uintptr_t)buf;
    pthread_t a, b;
    char out[PAGE_SIZE];

    assert(Touch_Fod_Enable == 10 && Touch_FodIcon_Enable == 16 && BTN_INFO == 0x152);
    assert(xiaomi_touch_dev_open(&node, &f) == -ENODEV);
    panel.write_message = transport;
    panel.set_dynamic_config = write_register;
    panel.get_dynamic_config = read_register;
    provider.setModeValue = syna_tcm_set_cur_value;
    provider.getModeValue = syna_tcm_get_mode_value;
    provider.getModeAll = syna_tcm_get_mode_all;
    provider.setModeLongValue = syna_tcm_set_mode_long_value;
    provider.resetMode = syna_tcm_reset_mode;
    provider.panel_vendor_read = read_vendor;
    assert(xiaomitouch_register_modedata(-1, &provider) == -EINVAL);
    assert(xiaomitouch_register_modedata(2, &provider) == -EINVAL);
    assert(xiaomitouch_register_modedata(0, NULL) == -EINVAL);
    assert(!xiaomitouch_register_modedata(0, &provider)); /* before service probe */
    assert(xiaomitouch_register_modedata(0, &other) == -EBUSY);
    xiaomitouch_unregister_modedata(0, &other);
    p = bind_touch();
    assert(!xiaomi_touch_dev_open(&node, &f));
    assert(p->refs.count == 2);
    assert(!xiaomi_touch_dev_mmap(&f, &map));
    map.vm_pgoff++;
    assert(xiaomi_touch_dev_mmap(&f, &map) == -EINVAL);
    map.vm_pgoff--;

    buf[1] = Touch_Doubletap_Mode;
    buf[2] = 1;
    copies_fail = 1;
    assert(xiaomi_touch_dev_ioctl(&f, SET_CUR_VALUE, arg) == -EFAULT);
    assert(!panel.doubletap_enable && !notifications);
    copies_fail = 0;
    assert(!xiaomi_touch_dev_ioctl(&f, 0x5400, (uintptr_t)scalar_arg));
    assert(copied_in == sizeof(scalar_arg) && copied_out == sizeof(int));
    assert(scalar_arg[0] == 0 && panel.doubletap_enable && notifications == 1);
    assert(channel.thp_cmd_size == 4 && channel.thp_cmd_buf[2] == Touch_Doubletap_Mode);
    assert(!xiaomi_touch_dev_ioctl(&f, GET_CUR_VALUE, arg) && buf[0] == 1);
    buf[0] = 0;
    buf[2] = -2;
    assert(!xiaomi_touch_dev_ioctl(&f, SET_CUR_VALUE, arg));
    assert(buf[0] == -EINVAL && notifications == 1);
    /* The stock TouchFeature HAL uses the ioctl return value for 0x5400.
     * Existing tools still receive the same first word. */
    buf[0] = 0;
    assert(xiaomi_touch_dev_ioctl(&f, 0x5400, arg) == -EINVAL);
    assert(buf[0] == -EINVAL && notifications == 1 && panel.doubletap_enable);
    buf[0] = 0;
    buf[1] = Touch_Active_MODE;
    buf[2] = 1;
    copy_out_fail = 1;
    assert(xiaomi_touch_dev_ioctl(&f, 0x5400, arg) == -EFAULT && !buf[0]);
    copy_out_fail = 0;
    assert(xiaomi_touch_dev_ioctl(&f, 0x5400, arg) == -EOPNOTSUPP);
    assert(buf[0] == -EOPNOTSUPP && !game_requests && notifications == 1);
    buf[0] = 0;
    buf[1] = Touch_Aim_Sensitivity;
    assert(xiaomi_touch_dev_ioctl(&f, 0x5400, arg) == -EOPNOTSUPP);
    assert(buf[0] == -EOPNOTSUPP && !game_requests && notifications == 1);
    buf[0] = 0;
    assert(!xiaomi_touch_dev_ioctl(&f, 0x5401, arg));
    assert(buf[0] == -EOPNOTSUPP && copied_out == sizeof(int));
    buf[0] = 0;
    assert(!xiaomi_touch_dev_ioctl(&f, 0x5406, arg));
    assert(buf[0] == -EOPNOTSUPP && notifications == 1);
    buf[0] = 0;
    buf[1] = -1;
    assert(xiaomi_touch_dev_ioctl(&f, GET_CUR_VALUE, arg) == -EINVAL);
    buf[1] = Touch_Game_Mode;
    provider.touch_mode[Touch_Game_Mode][GET_CUR_VALUE] = 1;
    assert(!xiaomi_touch_dev_ioctl(&f, GET_CUR_VALUE, arg) && buf[0] == 1);
    assert(xiaomi_touch_dev_ioctl(&f, GET_MODE_VALUE, arg) == -ENODEV);
    buf[0] = 0;
    assert(!xiaomi_touch_dev_ioctl(&f, GET_MODE_VALUE, arg) && buf[0] == 1);
    assert(copied_out == 4 * sizeof(int));
    buf[0] = buf[1] = 0;
    provider.touch_mode[Touch_Tolerance][GET_DEF_VALUE] = 3;
    provider.touch_mode[Touch_Panel_Orientation][GET_CUR_VALUE] = 2;
    assert(!xiaomi_touch_dev_ioctl(&f, RESET_MODE, arg) && game_requests == 1);
    assert(provider.touch_mode[Touch_Tolerance][SET_CUR_VALUE] == 3);
    assert(provider.touch_mode[Touch_Panel_Orientation][SET_CUR_VALUE] == 2);

    buf[1] = Touch_Grip_Mode;
    buf[2] = GRIP_RECT_NUM * GRIP_PARAMETER_NUM;
    grip[0] = -1;
    assert(xiaomi_touch_dev_ioctl(&f, SET_LONG_VALUE, arg) == -EINVAL);
    grip[0] = EDGE_ZONE;
    buf[2]--;
    assert(xiaomi_touch_dev_ioctl(&f, SET_LONG_VALUE, arg) == -EINVAL);
    buf[2]++;
    for (int i = 2; i <= 5; i++) {
        grip[i] = -1;
        assert(xiaomi_touch_dev_ioctl(&f, SET_LONG_VALUE, arg) == -EINVAL);
        grip[i] = 65536;
        assert(xiaomi_touch_dev_ioctl(&f, SET_LONG_VALUE, arg) == -EINVAL);
        grip[i] = 0;
    }
    grip[4] = 1080;
    assert(xiaomi_touch_dev_ioctl(&f, SET_LONG_VALUE, arg) == -EINVAL);
    grip[4] = 1079;
    grip[5] = 2399;
    assert(!xiaomi_touch_dev_ioctl(&f, SET_LONG_VALUE, arg) && grip_requests == 1);
    assert(provider.long_mode_value[0] == EDGE_ZONE);
    check_modes();
    check_pm_transitions(&f);
    check_palm_sensor();
    buf[1] = THP_LOCK_SCAN_MODE;
    buf[2] = MAX_BUF_SIZE - 4;
    grip[buf[2] - 1] = 77;
    assert(!xiaomi_touch_dev_ioctl(&f, SET_LONG_VALUE, arg));
    assert(channel.thp_cmd_size == MAX_BUF_SIZE && channel.thp_cmd_buf[MAX_BUF_SIZE - 1] == 77);
    buf[2]++;
    assert(xiaomi_touch_dev_ioctl(&f, SET_LONG_VALUE, arg) == -EINVAL);
    buf[2] = -1;
    assert(xiaomi_touch_dev_ioctl(&f, SET_LONG_VALUE, arg) == -EINVAL);

    xiaomi_touch_publish(NULL);
    assert(update_palm_sensor_value(1) == -ENODEV);
    kref_put(&p->refs, xiaomi_touch_put_data);
    assert(!frees);
    p = bind_touch();
    assert(!p->palm_value && !update_palm_sensor_value(1));
    assert(palm_sensor_show(&dev, NULL, out) == 2 && !strcmp(out, "1\n"));
    assert(xiaomi_touch_dev_ioctl(&f, GET_MODE_VALUE, arg) == -ENODEV);
    assert(xiaomi_touch_dev_mmap(&f, &map) == -ENODEV);
    assert(!xiaomi_touch_dev_release(&node, &f) && frees == 1);
    assert(!xiaomi_touch_dev_open(&node, &next));

    /* Stall an actual sysfs dispatch, then contend for its guard on another thread. */
    assert(!pthread_create(&a, NULL, reader, NULL));
    mutex_lock(&gate);
    while (!entered)
        pthread_cond_wait(&changed, &gate);
    assert(!pthread_create(&b, NULL, detach, NULL));
    while (!attempted)
        pthread_cond_wait(&changed, &gate);
    assert(pthread_mutex_trylock(&xiaomi_touch_dev.mutex) == EBUSY);
    resume_read = true;
    pthread_cond_broadcast(&changed);
    mutex_unlock(&gate);
    assert(!pthread_join(a, NULL) && !pthread_join(b, NULL));
    assert(!panel_vendor_show(&dev, NULL, out));
    assert(!xiaomitouch_register_modedata(0, &other));
    xiaomitouch_unregister_modedata(0, &provider); /* stale detach */
    buf[0] = buf[1] = 0;
    assert(xiaomi_touch_dev_ioctl(&next, GET_MODE_VALUE, arg) == -EOPNOTSUPP);
    xiaomitouch_unregister_modedata(0, &other);
    assert(!xiaomi_touch_dev_release(&node, &next));
    xiaomi_touch_publish(NULL);
    kref_put(&p->refs, xiaomi_touch_put_data);
    assert(frees == 2);
    return 0;
}
"""


if __name__ == "__main__":
    source = build_test(Path(sys.argv[1]))
    if os.name == "nt":
        # MinGW uses LLP64. Keep the simulated ARM64 ioctl argument pointer-sized.
        source = source.replace("unsigned long arg)", "uintptr_t arg)")
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("modes.exe" if os.name == "nt" else "modes")
        cc = shlex.split(os.environ.get("HOSTCC", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-pthread", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-Wno-unused-function", "-Wno-sign-compare",
                        "-Wno-unused-but-set-variable",
                        "-x", "c", "-", "-o", str(exe)], input=source, text=True, check=True)
        subprocess.run([str(exe)], check=True, timeout=10)
    print("K9E mode dispatch, HAL errors, palm sensor, bounds, unregister and rebind tests passed")
