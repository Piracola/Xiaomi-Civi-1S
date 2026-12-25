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
    goodix = (base / "gt9916/goodix_ts_core.c").read_text(encoding="utf-8")
    ordered(function(syna, "syna_tcm_probe"),
            "touch_init(tcm_hcd)", "syna_tcm_init_touchmode_data()",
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

    types = xhdr[xhdr.index("#define VALUE_TYPE_SIZE"):xhdr.index("struct xiaomi_touch {")]
    limits = "\n".join(re.findall(r"(?m)^#define GRIP_(?:RECT|PARAMETER)_NUM .*", shdr))
    show = xiaomi[xiaomi.index("#define TOUCH_MODE_SHOW"):xiaomi.index("int copy_touch_rawdata(")]
    return "\n".join([
        HOST, types, limits,
        shdr[shdr.index("enum dynamic_config_id {"):shdr.index("enum status_code {")],
        shdr[shdr.index("enum fod_status {"):shdr.index("struct syna_tcm_helper {")],
        shdr[shdr.index("struct syna_zone {"):shdr.index("struct syna_tcm_hcd {")],
        syna[syna.index("static const unsigned int touch_mode_dc_id_table"):
             syna.index("#if (USE_KOBJ_SYSFS)", syna.index("touch_mode_dc_id_table"))],
        "\n".join(re.findall(r"(?m)^#define FLAG_FOD_(?:ENABLE|DISABLE) .*", syna)),
        MOCKS,
        *(function(xiaomi, name) for name in (
            "xiaomi_touch_publish", "xiaomitouch_register_modedata",
            "xiaomitouch_unregister_modedata", "xiaomi_touch_put_data",
            "xiaomi_touch_dev_open", "xiaomi_touch_dispatch", "xiaomi_touch_dev_ioctl",
            "xiaomi_touch_dev_mmap", "xiaomi_touch_dev_release")),
        show,
        *(function(syna, f"syna_tcm_{name}") for name in (
            "has_mode_config", "get_mode_value", "get_mode_all", "reset_mode", "set_mode_long_value",
            "set_grip_rect", "update_grip_mode", "get_grip_mode", "read_touchmode_data",
            "reinit_mode", "update_touchmode_data", "set_cur_value")),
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
#define MINOR(n) (n)
#define LOGI(...) ((void)tcm_hcd)
#define LOGE(...) ((void)tcm_hcd)
#define LOGD(...) ((void)tcm_hcd)
#define LOGN(...) ((void)tcm_hcd)
#define le2_to_uint(p) ((unsigned int)(p)[0] | ((unsigned int)(p)[1] << 8))
#define kzalloc(n, flags) calloc(1, n)
#define mutex_lock(p) assert(pthread_mutex_lock(p) == 0)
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
struct vm_area_struct {
    unsigned long vm_start, vm_end, vm_pgoff, vm_flags, vm_page_prot;
};
struct xiaomi_touch_pdata {
    struct kref refs;
    struct xiaomi_touch_interface *touch_data[2];
    unsigned long phy_base;
    void *raw_data;
};
static struct xiaomi_touch_pdata *touch_pdata;
static struct device dev;
static struct {
    pthread_mutex_t mutex;
    struct device *dev;
} xiaomi_touch_dev = { PTHREAD_MUTEX_INITIALIZER, &dev };
static pthread_mutex_t touch_sensor_lock = PTHREAD_MUTEX_INITIALIZER;
static struct xiaomi_touch_interface *mode_providers[2], provider, other, channel;
static struct xiaomi_touch_interface *p_xiaomi_touch_interfaces = &provider;
static struct syna_tcm_hcd {
    bool gamemode_enable, doubletap_enable, aod_enable, fod_enabled;
    bool fod_display_enabled, fod_icon_status, in_sleep, in_suspend, wakeup_gesture_enabled;
    int finger_unlock_status, power_status, nonui_status, gesture_type;
    struct { unsigned char max_x[2], max_y[2]; } app_info;
    pthread_mutex_t long_mode_value_mutex, cmd_update_mutex;
    int (*sleep)(struct syna_tcm_hcd *, bool);
    void (*enable_irq)(struct syna_tcm_hcd *, bool, bool);
    int (*set_dynamic_config)(struct syna_tcm_hcd *, int, unsigned short);
    int (*get_dynamic_config)(struct syna_tcm_hcd *, int, unsigned short *);
    int (*write_message)(struct syna_tcm_hcd *, int, unsigned char *, unsigned int,
                         unsigned char **, unsigned int *, unsigned int *, void *, int);
} panel = {
    .long_mode_value_mutex = PTHREAD_MUTEX_INITIALIZER,
    .cmd_update_mutex = PTHREAD_MUTEX_INITIALIZER,
    .app_info = { {55, 4}, {95, 9} }, /* 1079 x 2399 maximum coordinates */
}, *gloab_tcm_hcd = &panel;
static void syna_tcm_power_status_handle(struct syna_tcm_hcd *h) { abort(); }
static int grip_calls, grip_status, report_writes, set_error, read_error;
static unsigned short registers[256];
static unsigned char grip_type;
#define syna_tcm_deadzone_rejection(...) (grip_calls |= 1)
#define syna_tcm_edge_rejection(...) (grip_calls |= 2)
#define syna_tcm_corner_rejection(...) (grip_calls |= 4)
static int write_register(struct syna_tcm_hcd *h, int id, unsigned short value)
{
    if (id == DC_SET_REPORT_RATE) ++report_writes;
    if (set_error) return set_error;
    registers[id] = value;
    return 0;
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
        grip_type = tx[1];
    } else {
        assert(tx[0] == C7_SUB_CMD_GET_GRIP_ZONE && len == 1);
        *rx = calloc(1, size);
        (*rx)[0] = grip_type;
        (*rx)[size - 1] = grip_type ^ (grip_status == 2); /* corrupt checksum */
        *cap = size;
        *n = size - (grip_status == 1); /* short reply */
    }
    return 0;
}
static int notifications, grip_requests, game_requests, frees, copies_fail;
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
#define copy_to_user(d, s, n) (copied_out = (n), memcpy(d, s, n), 0)
#define copy_from_user(d, s, n) (copies_fail ? 1 : (copied_in = (n), memcpy(d, s, n), 0))
#define remap_pfn_range(v, start, pfn, size, prot) ((pfn) == 11 && (prot) == 1 ? 0 : -EINVAL)
"""

TESTS = r"""
static pthread_mutex_t gate = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static bool entered, attempted, resume_read;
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
    assert(syna_tcm_set_cur_value(Touch_Active_MODE, 1) == -EOPNOTSUPP);
    assert(syna_tcm_reset_mode(Touch_Active_MODE) == -EOPNOTSUPP);
    assert(syna_tcm_set_cur_value(Touch_Nonui_Mode, 3) == -EINVAL);
    assert(!syna_tcm_set_cur_value(Touch_Nonui_Mode, 1));
    assert(syna_tcm_get_mode_value(Touch_Nonui_Mode, GET_CUR_VALUE) == 1);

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
    assert(grip_calls == 7 && m[Touch_Game_Mode][GET_CUR_VALUE] == 1);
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
    kref_put(&p->refs, xiaomi_touch_put_data);
    assert(!frees);
    p = bind_touch();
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
    print("K9E mode dispatch, firmware errors, bounds, concurrent unregister and rebind tests passed")
