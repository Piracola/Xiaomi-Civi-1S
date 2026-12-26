# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the real K9E callbacks against the pinned userspace ABI on the host."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from display_thermal import extract


MOCK = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define __user
#ifdef _WIN32
typedef uint32_t __u32;
typedef uint64_t __u64;
typedef int32_t __s32;
typedef uint8_t __u8;
typedef long long loff_t;
#define _IOC(d,t,n,s) (((d##U) << 30) | (sizeof(s) << 16) | ((t) << 8) | (n))
#define _IOR(t,n,s) _IOC(2,t,n,s)
#define _IOW(t,n,s) _IOC(1,t,n,s)
#define _IOWR(t,n,s) _IOC(3,t,n,s)
#else
#include <sys/types.h>
#include <sys/ioctl.h>
#include <linux/types.h>
#endif
typedef uint32_t u32;
typedef int wait_queue_head_t;
typedef unsigned int __poll_t;
#define EPOLLERR 8
#define EPOLLHUP 16
#define EPOLLIN 1
#define EPOLLRDNORM 64
#define O_NONBLOCK 1
#define BIT(n) (1UL << (n))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, val) ((x)=(val))
#define atomic_read(x) (*(x))
#define xchg(p,v) __atomic_exchange_n(p,v,__ATOMIC_SEQ_CST)
#define min_t(t,a,b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define strscpy(d,s,n) snprintf(d,n,"%s",s)
#define GFP_KERNEL_ACCOUNT 0
#define kzalloc(n, fl) calloc(1,n)
#define kfree(p) free(p)
#define nonseekable_open(i,f) 0
#define wait_event_interruptible(w,c) ((c) ? 0 : -EINTR)
#define wake_up_interruptible(w) (++*(w))
#define init_waitqueue_head(w) (*(w) = 0)
struct mutex { int taken; };
#define DEFINE_MUTEX(n) struct mutex n __attribute__((unused))
#define DEFINE_SPINLOCK(n) struct mutex n
#define mutex_init(m) ((m)->taken=0)
#define mutex_lock(m) assert(!(m)->taken++)
#define mutex_unlock(m) assert((m)->taken--==1)
#define mutex_lock_interruptible(m) (mutex_lock(m),0)
#define spin_lock_irqsave(m,f) do { (f)=1; mutex_lock(m); } while (0)
#define spin_unlock_irqrestore(m,f) do { assert(f); mutex_unlock(m); } while (0)
struct list_head { struct list_head *next, *prev; };
#define LIST_HEAD(n) struct list_head n = {&n,&n}
static void list_add_tail(struct list_head *p, struct list_head *h) {
    p->next=h; p->prev=h->prev; h->prev->next=p; h->prev=p;
}
static void list_del_init(struct list_head *p) {
    p->prev->next=p->next; p->next->prev=p->prev; p->next=p->prev=p;
}
#define entry(l) ((struct k9e_reader *)((char *)(l)-offsetof(struct k9e_reader,link)))
#define list_for_each_entry(p,h,m) for (struct list_head *l=(h)->next; l!=(h) && ((p)=entry(l)); l=l->next)
#define DECLARE_KFIFO(n,t,z) struct { t data[z]; unsigned int in,out; } n
#define INIT_KFIFO(q) ((q).in=(q).out=0)
#define kfifo_put(q,v) ((q)->in-(q)->out>=256 ? 0 : ((q)->data[(q)->in++%256]=(v),1))
#define kfifo_is_empty(q) ((q)->in==(q)->out)
#define kfifo_size(q) 256
#define kfifo_peek(q,v) (kfifo_is_empty(q) ? 0 : (*(v)=(q)->data[(q)->out%256],1))
#define kfifo_skip(q) ((q)->out++)
struct cdev { int id; };
struct inode { struct cdev *i_cdev; };
struct file { struct k9e_reader *private_data; int f_flags; };
struct attribute_group { int id; };
struct device { int kobj; void *data; const struct attribute_group **groups; };
struct device_attribute { int id; };
struct thermal_instance { unsigned long target; };
struct thermal_cooling_device;
struct thermal_ops { int (*get_max_state)(struct thermal_cooling_device *, unsigned long *); };
struct thermal_cooling_device {
    struct device device;
    struct thermal_ops *ops;
    const char *type;
    struct mutex lock;
    struct thermal_instance thermal_instances;
    bool updated;
};
static const struct attribute_group cooling_device_attr_group = {1}, stats_group = {2};
static const struct attribute_group *cooling_device_attr_groups[] =
    {&cooling_device_attr_group, &stats_group, NULL};
static int updates, stats;
#define cooling_device_stats_setup(c) (++stats)
#define thermal_cdev_update(c) (++updates)
#define to_cooling_device(dev) ((struct thermal_cooling_device *)(dev))
#define list_first_entry(p,t,n) (p)
static int kstrtol(const char *s, int base, long *out) {
    char *end;
    errno=0;
    *out=strtol(s,&end,base);
    return errno || s==end || (*end && strcmp(end,"\n")) ? -EINVAL : 0;
}
#define dev_get_drvdata(d) ((d)->data)
static int notifications;
#define sysfs_notify(k,g,n) do { assert(!strcmp(n,"cur_state")); ++notifications; } while (0)
static int kstrtou32(const char *s, int base, u32 *out) {
    char *end;
    unsigned long long parsed = strtoull(s, &end, base);
    if (s==end || (*end && *end!='\n') || parsed>UINT32_MAX || *s=='-') return -EINVAL;
    *out=parsed; return 0;
}
static int copy_to_user(void *p, const void *data, size_t n) {
    if (!p || !data) return 1;
    memcpy(p,data,n); return 0;
}
#define copy_from_user(p,d,n) copy_to_user(p,d,n)
enum dsi_doze_mode_type {DSI_DOZE_MODE_NOLP, DSI_DOZE_MODE_LP_LBM, DSI_DOZE_MODE_LP_HBM};
struct dsi_panel {
    struct mutex panel_lock;
    bool panel_initialized, esd_recovery_pending, fod_hbm_enabled, fod_hbm_dirty;
    bool fod_hbm_requested, fod_ui, k9e_icon_ready;
    enum dsi_doze_mode_type doze_mode_active, doze_mode_requested;
};
struct dsi_display { struct dsi_panel *panel; u32 rate; };
static int dsi_display_get_fps(struct dsi_display *d, u32 *out) {
    if (!d->rate) return -EINVAL;
    *out=d->rate; return 0;
}
"""

CHECKS = r"""
#define call(f,cmd,p) feature_ioctl(f,MI_DISP_IOCTL_##cmd,(uintptr_t)(p))
int main(void) {
    _Static_assert(MI_DISP_IOCTL_REGISTER_EVENT == 0x400c4407U, "register");
    _Static_assert(MI_DISP_IOCTL_DEREGISTER_EVENT == 0x400c4408U, "deregister");
    _Static_assert(MI_DISP_IOCTL_GET_FPS == 0x800c4406U, "fps");
    _Static_assert(MI_DISP_IOCTL_GET_PANEL_INFO == 0xc0184404U, "panel");
    _Static_assert(MI_DISP_IOCTL_GET_DOZE_BRIGHTNESS == 0x800c4403U, "doze");
    _Static_assert(sizeof(struct k9e_record)==16, "event");
    struct dsi_panel p = {.panel_initialized=true};
    struct dsi_display d = {&p, 120}, wrong = { &p, 60 };
    struct device node = {.data=&d};
    struct cdev c = {0}, stale = {0};
    struct inode i = {&c};
    struct file a = {.f_flags=O_NONBLOCK}, b = {.f_flags=O_NONBLOCK};
    struct disp_event_req e = {.type=MI_DISP_EVENT_BRIGHTNESS_CLONE};
    struct k9e_record r[8];
    struct disp_doze_brightness_req da;
    struct disp_fps_info f;
    char dst[6] = "......";
    struct disp_panel_info info = {.info_len=5, .info=dst};
    struct thermal_ops ops = {.get_max_state=clone_max};
    struct thermal_cooling_device tc = {.type="brightness0-clone",.ops=&ops};
    struct thermal_cooling_device other = {.type="panel0-backlight"};
    unsigned long state;

    thermal_cooling_device_setup_sysfs(&other);
    thermal_cooling_device_setup_sysfs(&tc);
    assert(stats==1 && other.device.groups[1]==&stats_group);
    assert(tc.device.groups[0]==&cooling_device_attr_group && !tc.device.groups[1]);
    assert(cur_state_store(&tc.device,NULL,"4095\n",5)==5 && updates==1);
    assert(cur_state_store(&tc.device,NULL,"-1",2)==-EINVAL);
    assert(cur_state_store(&tc.device,NULL,"4096",4)==-EINVAL);
    assert(cur_state_store(&tc.device,NULL,"1x",2)==-EINVAL);
    assert(tc.thermal_instances.target==4095 && updates==1);
    assert(cur_state_store(&tc.device,NULL,"0",1)==1 && !tc.thermal_instances.target && updates==2);
    assert(!cooler && feature_open(&i,&a)==-ENODEV);
    primary=&d; feature=&stale;
    assert(feature_open(&i,&a)==-ENODEV);
    feature=&c;
    assert(!feature_open(&i,&a) && !feature_open(&i,&b));
    strcpy(panel_name, "panel_name=k9e\n");
    assert(!call(&a,GET_PANEL_INFO,&info) && info.info_len==strlen(panel_name));
    assert(!memcmp(dst,"panel.",6));
    info.info=NULL; info.info_len=0;
    assert(!call(&a,GET_PANEL_INFO,&info) && info.info_len==strlen(panel_name));
    info.base.disp_id=1;
    assert(call(&a,GET_PANEL_INFO,&info)==-EINVAL);
    assert(call(&a,GET_PANEL_INFO,NULL)==-EFAULT);
    assert(call(&a,GET_WP_INFO,&info)==-ENOTTY);
    assert(call(&a,WRITE_DSI_CMD,&info)==-ENOTTY && call(&a,READ_DSI_CMD,&info)==-ENOTTY);
    assert(call(&a,SET_FEATURE,&info)==-ENOTTY);
    assert(feature_ioctl(&a,0x40044407,0)==-ENOTTY);
    assert(!call(&a,GET_FPS,&f) && f.fps==120 && !f.base.disp_id && !f.base.flag);
    d.rate=0;
    assert(call(&a,GET_FPS,&f)==-EINVAL);
    assert(!call(&a,GET_DOZE_BRIGHTNESS,&da) && da.doze_brightness==0);
    p.doze_mode_requested=DSI_DOZE_MODE_LP_HBM;
    assert(call(&a,GET_DOZE_BRIGHTNESS,&da)==-EAGAIN);
    p.doze_mode_active=p.doze_mode_requested;
    assert(!call(&a,GET_DOZE_BRIGHTNESS,&da) && da.doze_brightness==1);
    p.doze_mode_active=p.doze_mode_requested=DSI_DOZE_MODE_LP_LBM;
    assert(!call(&a,GET_DOZE_BRIGHTNESS,&da) && da.doze_brightness==2);
    p.fod_hbm_dirty=true;
    assert(call(&a,GET_DOZE_BRIGHTNESS,&da)==-EAGAIN);
    p.fod_hbm_dirty=false; p.esd_recovery_pending=true;
    assert(call(&a,GET_DOZE_BRIGHTNESS,&da)==-EAGAIN);
    p.esd_recovery_pending=false;

    assert(!call(&a,REGISTER_EVENT,&e));
    e.base.disp_id=1;
    assert(call(&a,REGISTER_EVENT,&e)==-EINVAL);
    e.base.disp_id=0; e.type=MI_DISP_EVENT_FOD;
    assert(!call(&a,REGISTER_EVENT,&e));
    k9e_update_icon(&p,true);
    assert(!feature_ready(a.private_data));
    p.fod_hbm_requested=p.fod_hbm_enabled=p.fod_ui=true;
    k9e_update_icon(&p,true);
    k9e_update_icon(&p,true);
    p.fod_hbm_dirty=true;
    k9e_update_icon(&p,true);
    assert(feature_read(&a,(char *)r,sizeof(r),NULL)==32);
    assert(r[0].header.type==2 && r[0].value==3 && r[1].header.type==2 && !r[1].value);
    assert(!feature_ready(b.private_data));
    p.fod_hbm_requested=p.fod_hbm_enabled=p.fod_ui=p.fod_hbm_dirty=false;
    e.type=32;
    assert(call(&a,REGISTER_EVENT,&e)==-EOPNOTSUPP);
    assert(feature_read(&a,(char *)r,sizeof(r),NULL)==-EAGAIN);
    assert(brightness_clone_store(&node,NULL,"-1",2)<0);
    assert(brightness_clone_store(&node,NULL,"4096",4)==-ERANGE);
    assert(!feature_ready(a.private_data));
    for (int n=0;n<4096;n++) {
        char v[12];
        int len=snprintf(v,sizeof(v),"%d\n",n);
        assert(brightness_clone_store(&node,NULL,v,len)==len && clone_value==(u32)n);
        assert(feature_ready(a.private_data)&EPOLLIN);
        assert(feature_read(&a,(char *)r,15,NULL)==-EMSGSIZE);
        assert(feature_read(&a,NULL,16,NULL)==-EFAULT);
        assert(feature_read(&a,(char *)r,sizeof(r),NULL)==16);
        assert(!r[0].header.disp_id && r[0].header.type==5 && r[0].header.length==16);
        assert(r[0].value==(u32)n && !feature_ready(b.private_data));
    }
    for (int n=0;n<6;n++) {
        if (n==2) continue;
        e.type=n;
        assert(!call(&b,REGISTER_EVENT,&e));
    }
    assert(!call(&a,DEREGISTER_EVENT,&e));
    p.esd_recovery_pending=true;
    k9e_backlight_event(&d,80);
    assert(!feature_ready(b.private_data));
    p.esd_recovery_pending=false;
    k9e_fps_event(&wrong,60);
    k9e_fps_event(&d,120);
    k9e_doze_event(&p);
    k9e_power_event(&d,3);
    k9e_backlight_event(&d,0);
    assert(brightness_clone_store(&node,NULL,"500",3)==3);
    assert(!feature_ready(a.private_data));
    assert(feature_read(&b,(char *)r,sizeof(r),NULL)==80);
    assert(r[0].header.type==4 && r[0].value==120 && r[1].header.type==3 && r[1].value==2);
    assert(!r[2].header.type && r[2].value==3 && r[3].header.type==1 && !r[3].value);
    assert(r[4].header.type==5 && r[4].value==500);
    for (int n=0;n<257;n++) k9e_backlight_event(&d,n);
    assert((feature_ready(b.private_data)&(EPOLLIN|EPOLLERR))==(EPOLLIN|EPOLLERR));
    assert(feature_read(&b,(char *)r,sizeof(r),NULL)==-EOVERFLOW);
    assert(feature_ready(b.private_data)==(EPOLLIN|EPOLLRDNORM));
    for (int n=0;n<256;n+=8) {
        assert(feature_read(&b,(char *)r,sizeof(r),NULL)==128);
        assert(r[0].value==(u32)n && r[7].value==(u32)n+7);
    }
    cooling_state=4095;
    assert(!clone_max(&tc,&state) && state==4095 && clone_set(&tc,4096)==-EINVAL);
    for (int n=4095;n>=0;n--) {
        assert(!clone_set(&tc,n) && !clone_set(&tc,n) && notifications==4095-n);
        assert(!clone_get(&tc,&state) && state==(unsigned long)n);
        assert(clone_value==500 && !feature_ready(b.private_data));
    }
    a.private_data->dead=true;
    assert(call(&a,GET_FPS,&f)==-ENODEV && feature_ready(a.private_data)&EPOLLHUP);
    assert(feature_read(&a,(char *)r,sizeof(r),NULL)==-ENODEV);
    assert(!feature_release(&i,&a) && !feature_release(&i,&b));
    assert(readers.next==&readers && readers.prev==&readers);
    puts("K9E display: native ABI, subscriptions, event queue, doze, 4096 clone and cooling levels passed");
    return 0;
}
"""


def check(root):
    folder = root / "techpack/display/msm/mi_disp"
    raw = (folder / "k9e_uapi.h").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "7f749b10afa61fd12f59f5591f59d8346efb0639a3cde460504c37141ef97e64":
        raise ValueError("unexpected MiCode ABI")
    header = raw.decode()
    # Use the unmodified declarations and ioctl expressions on both hosts.
    start = header.index("enum disp_display_type")
    macros = header.index("#define MI_DISP_FLAG_BLOCK")
    header = (header[start:header.index("#if defined(__KERNEL__)", start)] +
              header[macros:header.index("#if defined(__cplusplus)", macros)])
    text = (folder / "k9e_display.c").read_text()
    code = text[text.index("#define K9E_MAX_CLONE"):text.index("static __poll_t feature_poll")]
    code += text[text.index("static ssize_t feature_read"):text.index("static const struct file_operations")]
    for function in ("brightness_clone_store", "clone_max", "clone_get", "clone_set"):
        code += extract(text, rf"^static (?:int|ssize_t) {function}\(.*?^\}}")
    thermal = (root / "drivers/thermal/thermal_sysfs.c").read_text()
    code += extract(thermal, r"^static ssize_t\s+cur_state_store\(.*?^\}")
    code += extract(thermal, r"^void thermal_cooling_device_setup_sysfs\(.*?^\}")
    if os.name == "nt":
        # LLP64 host, LP64 target.
        code = code.replace("unsigned long arg)", "uintptr_t arg)")
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / ("k9e.exe" if os.name == "nt" else "k9e")
        subprocess.run([os.getenv("HOSTCC", "gcc"), "-std=gnu11", "-O2", "-Wall",
                        "-Werror", "-x", "c", "-", "-o", str(exe)],
                       input=(MOCK + header + code + CHECKS).encode(), cwd=work, check=True)
        subprocess.run([str(exe)], timeout=15, check=True)


if __name__ == "__main__":
    check(Path(sys.argv[1]))
