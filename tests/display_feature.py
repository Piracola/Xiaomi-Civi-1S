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
#define smp_load_acquire(p) (*(p))
#define WRITE_ONCE(x, val) ((x)=(val))
#define atomic_read(x) (*(x))
#define xchg(p,v) __atomic_exchange_n(p,v,__ATOMIC_SEQ_CST)
#define min_t(t,a,b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define strscpy(d,s,n) snprintf(d,n,"%s",s)
#define scnprintf snprintf
#define module_param_string(...)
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
struct file { struct k9e_reader *private_data; int f_flags, f_mode; };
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
    if ((uintptr_t)p<4096 || !data) return 1;
    memcpy(p,data,n); return 0;
}
static uint64_t *replace_session;
static bool *close_reader;
static bool during_payload;
static int copy_from_user(void *dst, const void *src, size_t len) {
    if (!during_payload || len==1) {
        if (replace_session) ++*replace_session;
        if (close_reader) *close_reader=true;
    }
    return copy_to_user(dst,src,len);
}
enum dsi_doze_mode_type {DSI_DOZE_MODE_NOLP, DSI_DOZE_MODE_LP_LBM, DSI_DOZE_MODE_LP_HBM};
struct work_struct { int queued; };
static struct work_struct contact_release;
#define schedule_work(w) do { assert(events_lock.taken); ++(w)->queued; } while (0)
typedef uint8_t u8;
typedef uint64_t u64;
static u64 now;
#define NSEC_PER_MSEC 1000000L
#define ktime_get_boottime_ns() now
static struct mutex *delayed_lock;
static bool mutex_trylock(struct mutex *m) {
    if (m->taken) return false;
    m->taken=1;
    if (m==delayed_lock) now+=250*NSEC_PER_MSEC;
    return true;
}
#define DECLARE_DELAYED_WORK(n,cb) struct work_struct n
#define msecs_to_jiffies(ms) (ms)
#define system_freezable_wq 1
static bool queue_delayed_work(int queue, struct work_struct *w, int ms) {
    assert(queue==system_freezable_wq);
    if (w->queued) return false;
    w->queued=ms+1;
    return true;
}
#define pr_warn_ratelimited(...) ((void)0)
#define FMODE_WRITE 2
#define SDE_MODE_DPMS_LP1 4
#define SDE_MODE_DPMS_LP2 5
#define DSI_BACKLIGHT_DCS 1
#define MIPI_DSI_MODE_LPM 16UL
#define MIPI_DCS_SET_DISPLAY_BRIGHTNESS 0x51
struct mock_ops { int transfer; };
struct mock_host { struct mock_ops *ops; };
struct mipi_dsi_device { struct mock_host *host; unsigned long mode_flags; };
struct sde_vm { struct mutex vm_res_lock; };
struct sde_kms { bool suspend_state, suspend_block, catalog, secure; struct sde_vm *vm; };
struct msm_drm_private {
    bool pending_crtcs, pending_planes, shutdown_in_progress, registered;
    struct sde_kms *kms;
    struct { struct mutex lock; } pending_crtcs_event;
};
struct drm_device {
    struct msm_drm_private *dev_private;
    struct { struct { struct mutex mutex; } connection_mutex; } mode_config;
};
struct sde_vm_ops { bool (*vm_owns_hw)(struct sde_kms *); };
static bool host_ready=true, vm_owner=true;
static u64 lock_delay;
static bool owns(struct sde_kms *kms) { assert(kms->vm->vm_res_lock.taken); return vm_owner; }
static struct sde_vm_ops vm_ops={owns};
#define sde_vm_is_enabled(k) ((k)->vm != NULL)
#define sde_vm_get_ops(k) ((k)->vm ? &vm_ops : NULL)
#define to_sde_kms(k) (k)
#define sde_kms_is_secure_session_inprogress(k) ((k)->secure)
#define sde_vm_lock(k) do { if ((k)->vm) mutex_lock(&(k)->vm->vm_res_lock); } while (0)
#define sde_vm_unlock(k) do { if ((k)->vm) mutex_unlock(&(k)->vm->vm_res_lock); } while (0)
#define spin_lock(m) mutex_lock(m)
#define spin_unlock(m) mutex_unlock(m)
#define ww_mutex_trylock(m) (!(m)->taken && (++(m)->taken==1))
#define ww_mutex_unlock(m) mutex_unlock(m)
#define dsi_ctrl_get_host_engine_init_state(c,b) (now+=lock_delay,*(b)=host_ready,0)
static bool flags_valid=true;
static u32 high=4095;
#define of_property_read_bool(n,key) ((n) && flags_valid)
#define of_property_count_u32_elems(n,key) 2
#define of_property_read_u32_array(n,key,a,count) ((a)[0]=341,(a)[1]=high,0)
struct dsi_panel {
    struct mutex panel_lock;
    bool panel_initialized, esd_recovery_pending, fod_hbm_enabled, fod_hbm_dirty;
    bool fod_hbm_requested, fod_ui, k9e_icon_ready;
    u64 k9e_fod_session, k9e_release_session;
    enum dsi_doze_mode_type doze_mode_active, doze_mode_requested;
    struct { bool valid; } k9e_alpha;
    struct { u32 normal, session; bool valid, selected, zero, uncertain, mode_uncertain; } k9e_aod;
    struct { int type; bool allow_bl_update,lp_mode; u32 real_bl_level; } bl_config;
    int power_mode, panel_of_node;
    struct mipi_dsi_device mipi_device;
};
struct dsi_display {
    struct dsi_panel *panel;
    u32 rate;
    struct device *dev;
    struct drm_device *drm_dev;
    struct mutex display_lock;
    bool trusted_vm_env, hw_ownership, is_cont_splash_enabled;
    int ctrl_count;
    struct { int ctrl; } ctrl[1];
    struct mock_host host;
};
static u8 payload[4];
static int transfers, tx_rc;
static struct dsi_panel *during_tx;
static int mipi_dsi_dcs_write(struct mipi_dsi_device *dev,int cmd,const void *b,size_t n) {
    assert(cmd==0x51 && n==4 && dev->mode_flags==24);
    if (during_tx) during_tx->esd_recovery_pending=true;
    memcpy(payload,b,4);
    ++transfers;
    return tx_rc;
}
static int dsi_display_get_fps(struct dsi_display *d, u32 *out) {
    if (!d->rate) return -EINVAL;
    *out=d->rate; return 0;
}
"""

CHECKS = r"""
#define call(f,cmd,p) feature_ioctl(f,MI_DISP_IOCTL_##cmd,(uintptr_t)(p))
int main(void) {
    _Static_assert(MI_DISP_IOCTL_VERSION == 0x800c4400U, "version");
    _Static_assert(MI_DISP_IOCTL_SET_FEATURE == 0xc0304401U, "feature");
    _Static_assert(sizeof(struct disp_feature_req)==48 && DISP_FEATURE_FP_STATUS==12 &&
                   offsetof(struct disp_feature_req,feature_id)==8 &&
                   offsetof(struct disp_feature_req,feature_val)==12 &&
                   offsetof(struct disp_feature_req,tx_len)==16 &&
                   offsetof(struct disp_feature_req,tx_ptr)==24 &&
                   offsetof(struct disp_feature_req,rx_len)==32 &&
                   offsetof(struct disp_feature_req,rx_ptr)==40, "K9E SurfaceFlinger payload");
    _Static_assert(K9E_SET_LOCAL_HBM == 0x400c440eU, "local HBM");
    _Static_assert(sizeof(struct k9e_local_hbm_req) == 12 &&
                   offsetof(struct k9e_local_hbm_req,target) == 8, "local HBM payload");
    _Static_assert(DISP_FEATURE_DOZE_BRIGHTNESS == 3, "AOD feature");
    _Static_assert(MI_DISP_IOCTL_GET_BRIGHTNESS == 0x8010440bU, "brightness");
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
    struct disp_brightness_req br = {.brightness=25, .brightness_clone=30};
    struct disp_version version = {.base={1,1}};
    struct disp_feature_req ft = {.feature_id=DISP_FEATURE_DOZE_BRIGHTNESS};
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
    assert(!call(&a,VERSION,&version) && version.version==0x100);
    assert(!version.base.disp_id && !version.base.flag);
    assert(call(&a,VERSION,NULL)==-EFAULT);
    assert(call(&a,GET_BRIGHTNESS,&br)==-EAGAIN);
    assert(br.brightness==25 && br.brightness_clone==30);
    assert(feature_ioctl(&a,0x800c440bU,(uintptr_t)&br)==-ENOTTY);
    strcpy(panel_name, "panel_name=k9e\n");
    assert(!call(&a,GET_PANEL_INFO,&info) && info.info_len==strlen(panel_name));
    assert(!memcmp(dst,"panel.",6));
    info.info=NULL; info.info_len=0;
    assert(!call(&a,GET_PANEL_INFO,&info) && info.info_len==strlen(panel_name));
    info.base.disp_id=1;
    assert(call(&a,GET_PANEL_INFO,&info)==-EINVAL);
    assert(call(&a,GET_PANEL_INFO,NULL)==-EFAULT);
    info.base.disp_id=0;
    struct k9e_info32 small = {0};
    assert(K9E_PANEL32==0xc0104404U && K9E_WP32==0xc0104405U);
    assert(!feature_ioctl(&a,K9E_PANEL32,(uintptr_t)&small) && small.info_len==strlen(panel_name));
    small.info=1;
    assert(feature_ioctl(&a,K9E_PANEL32,(uintptr_t)&small)==-EFAULT);
    small.info=0;
    assert(call(&a,GET_WP_INFO,&info)==-ENODATA);
    assert(feature_ioctl(&a,K9E_WP32,(uintptr_t)&small)==-ENODATA);
    strcpy(oled_wp,"test");
    info.info=dst; info.info_len=5;
    assert(!call(&a,GET_WP_INFO,&info) && info.info_len==5 && !memcmp(dst,"test\n",5));
    assert(!feature_ioctl(&a,K9E_WP32,(uintptr_t)&small) && small.info_len==5);
    assert(call(&a,WRITE_DSI_CMD,&info)==-ENOTTY && call(&a,READ_DSI_CMD,&info)==-ENOTTY);
    assert(call(&a,SET_FEATURE,&ft)==-ENOTTY);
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


    struct sde_vm vm = {};
    struct sde_kms kms = {.catalog=true, .vm=&vm};
    struct msm_drm_private priv = {.kms=&kms, .registered=true};
    struct drm_device drm = {.dev_private=&priv};
    struct mock_ops host_ops = {.transfer=1};
    d.drm_dev=&drm; d.dev=&node; d.ctrl_count=1; d.ctrl[0].ctrl=1;
    d.host.ops=&host_ops; d.hw_ownership=true;
    p.mipi_device.host=&d.host; p.mipi_device.mode_flags=8;
    p.panel_of_node=1; p.power_mode=SDE_MODE_DPMS_LP1;
    p.k9e_alpha.valid=true; p.bl_config.type=DSI_BACKLIGHT_DCS;
    p.bl_config.lp_mode=p.bl_config.allow_bl_update=true;
    struct disp_doze_brightness_req set={.doze_brightness=1};
    assert(call(&a,SET_DOZE_BRIGHTNESS,&set)==-EBADF);
    struct k9e_local_hbm_req cancel = {.base={1,0}};
    u8 permission=1;
    struct disp_feature_req stop={.feature_id=12,.feature_val=4,
        .tx_len=1,.tx_ptr=(uintptr_t)&permission};
#define stop_fp() call(&a,SET_FEATURE,&stop)
#define cancel_hbm() feature_ioctl(&a,K9E_SET_LOCAL_HBM,(uintptr_t)&cancel)
    assert(cancel_hbm()==-EBADF);
    assert(stop_fp()==-ENOTTY);
    assert(call(&a,SET_FEATURE,NULL)==-ENOTTY);
    a.f_mode=FMODE_WRITE;
    assert(call(&a,SET_FEATURE,NULL)==-EFAULT);
    assert(call(&a,SET_FEATURE,&ft)==-ENOTTY);
    assert(feature_ioctl(&a,0xc0204401U,(uintptr_t)&stop)==-ENOTTY);
    assert(!stop_fp() && !contact_release.queued);
    assert(feature_ioctl(&a,K9E_SET_LOCAL_HBM,0)==-EFAULT);
    assert(feature_ioctl(&a,0x4010440eU,(uintptr_t)&cancel)==-ENOTTY);
    assert(!cancel_hbm() && !contact_release.queued);
    p.k9e_fod_session = (1ULL << 32) + 5;
    p.fod_hbm_requested = true;
#define bad_stop(field, value, error) do { __typeof__(field) old=(field); \
    (field)=(value); assert(stop_fp()==-(error)); (field)=old; } while (0)
    bad_stop(stop.base.disp_id,1,EINVAL);
    bad_stop(stop.base.disp_id,-1,EINVAL);
    bad_stop(stop.base.flag,2,EINVAL);
    bad_stop(stop.feature_id,DISP_FEATURE_LOCAL_HBM,ENOTTY);
    bad_stop(stop.tx_len,2,EINVAL);
    bad_stop(stop.tx_len,UINT32_MAX,EINVAL);
    bad_stop(stop.tx_ptr,0,EFAULT);
    bad_stop(stop.rx_len,1,EINVAL);
    bad_stop(permission,2,EINVAL);
    for (int status=-1;status<=16;++status)
        if (status!=2 && status!=4 && status!=6 && status!=8)
            bad_stop(stop.feature_val,status,EOPNOTSUPP);
#undef bad_stop
    for (int nested=0;nested<2;nested++) {
        during_payload=nested;
        replace_session=&p.k9e_fod_session;
        assert(stop_fp()==-ECANCELED);
        replace_session=NULL;
        close_reader=&a.private_data->dead;
        assert(stop_fp()==-ENODEV);
        close_reader=NULL;
        a.private_data->dead=false;
    }
    during_payload=false;
    assert(!contact_release.queued && !p.k9e_release_session && !transfers);
    cancel.base.flag=2;
    assert(cancel_hbm()==-EINVAL);
    cancel.base.flag=1;
    cancel.base.disp_id=1;
    assert(cancel_hbm()==-EINVAL);
    cancel.base.disp_id=0;
    for (cancel.target=1;cancel.target<=5;cancel.target++) assert(cancel_hbm()==-EOPNOTSUPP);
    cancel.target=UINT32_MAX;
    assert(cancel_hbm()==-EOPNOTSUPP);
    cancel.target=0;
    fod_off_stopped=true;
    assert(cancel_hbm()==-ENODEV);
    assert(stop_fp()==-ENODEV);
    fod_off_stopped=false;
    replace_session=&p.k9e_fod_session;
    assert(cancel_hbm()==-ECANCELED);
    replace_session=NULL;
    close_reader=&a.private_data->dead;
    assert(cancel_hbm()==-ENODEV);
    close_reader=NULL;
    a.private_data->dead=false;
    assert(!contact_release.queued && !p.k9e_release_session && !transfers);
    mutex_lock(&access_lock);
    mutex_lock(&p.panel_lock);
    assert(!cancel_hbm() && k9e_fod_released(&p) && contact_release.queued==1);
    cancel.base.flag=0;
    assert(!cancel_hbm() && contact_release.queued==1);
    mutex_unlock(&p.panel_lock);
    mutex_unlock(&access_lock);
    assert(!events_lock.taken && !transfers && !feature_ready(a.private_data));
    assert(p.fod_hbm_requested && !p.fod_hbm_enabled && !p.fod_ui && !p.k9e_icon_ready);
    for (stop.feature_val=2;stop.feature_val<=8;stop.feature_val+=2)
        for (stop.base.flag=0;stop.base.flag<=1;stop.base.flag++)
            for (int payload=-2;payload<=1;payload++) {
                ++p.k9e_fod_session;
                contact_release.queued=0;
                permission=payload<0 ? 2 : payload;
                stop.tx_len=payload>=0;
                stop.tx_ptr=payload==-1 ? 0 : (uintptr_t)&permission;
                stop.rx_ptr=payload==-2 ? (uintptr_t)&permission : 0;
                assert(!stop_fp() && k9e_fod_released(&p));
                if (payload<0) assert(permission==2);
                assert(!cancel_hbm() && !stop_fp() && contact_release.queued==1);
                assert(!transfers && !feature_ready(a.private_data));
            }
#undef stop_fp
    ++p.k9e_fod_session;
    p.fod_hbm_requested=false;
    assert(!k9e_fod_released(&p));
    assert(call(&a,SET_DOZE_BRIGHTNESS,&set)==-EAGAIN);
    p.k9e_aod.valid=true;
#define reject(field,bad) do { __typeof__(field) old=(field); (field)=(bad); \
    assert(call(&a,SET_DOZE_BRIGHTNESS,&set)<0 && !transfers); (field)=old; } while (0)
    reject(set.doze_brightness,3);
    reject(set.base.flag,2);
    reject(set.base.disp_id,-1);
    reject(d.trusted_vm_env,true);
    reject(d.hw_ownership,false);
    reject(d.is_cont_splash_enabled,true);
    reject(d.ctrl_count,2);
    reject(kms.suspend_block,true);
    reject(kms.suspend_state,true);
    reject(kms.secure,true);
    reject(priv.registered,false);
    reject(priv.pending_planes,true);
    reject(priv.pending_crtcs,true);
    reject(priv.shutdown_in_progress,true);
    reject(drm.mode_config.connection_mutex.mutex.taken,1);
    reject(host_ready,false);
    reject(vm_owner,false);
    reject(flags_valid,false);
    reject(high,4096);
    reject(p.power_mode,0);
    reject(p.panel_initialized,false);
    reject(p.fod_hbm_enabled,true);
    reject(p.fod_hbm_requested,true);
    reject(p.fod_hbm_dirty,true);
    reject(p.k9e_aod.mode_uncertain,true);
    reject(p.esd_recovery_pending,true);
    reject(p.bl_config.real_bl_level,1);
    reject(p.bl_config.allow_bl_update,false);
    assert(!drm.mode_config.connection_mutex.mutex.taken && !vm.vm_res_lock.taken &&
           !d.display_lock.taken && !p.panel_lock.taken && !access_lock.taken);
    e.type=MI_DISP_EVENT_DOZE;
    assert(!call(&a,REGISTER_EVENT,&e));
    /* Generic AOD can leave a partial DMA batch. Only the HAL's dedicated
     * single-message request is supported, even on a writable LP session.
     */
    for (ft.base.flag=0;ft.base.flag<=MI_DISP_FLAG_NONBLOCK;ft.base.flag++)
        for (ft.feature_val=0;ft.feature_val<DOZE_BRIGHTNESS_MAX;ft.feature_val++) {
            assert(call(&a,SET_FEATURE,&ft)==-ENOTTY);
            assert(!aod.pending && !aod_work.queued && !transfers && !feature_ready(a.private_data));
        }
    for (u32 n=0;n<=4095;n++) {
        p.bl_config.real_bl_level=p.k9e_aod.normal=n;
        for (u32 v=0;v<=2;v++) {
            set.doze_brightness=v;
            assert(!call(&a,SET_DOZE_BRIGHTNESS,&set));
            assert(payload[0]==(n>>8) && payload[1]==(n&255));
            unsigned int val=v==1?4095:v==2?341:0;
            assert(payload[2]==(val>>8) && payload[3]==(val&255));
            assert(p.mipi_device.mode_flags==8 && p.doze_mode_active!=DSI_DOZE_MODE_NOLP);
            assert(!call(&a,GET_DOZE_BRIGHTNESS,&da) && da.doze_brightness==v);
            assert(feature_read(&a,(char *)r,sizeof(r),NULL)==16 && r[0].value==v);
        }
    }
    set.doze_brightness=1; tx_rc=-EIO;
    assert(call(&a,SET_DOZE_BRIGHTNESS,&set)==-EIO && !feature_ready(a.private_data));
    assert(p.mipi_device.mode_flags==8 && p.doze_mode_active==DSI_DOZE_MODE_LP_LBM);
    assert(call(&a,GET_DOZE_BRIGHTNESS,&da)==-EAGAIN);
    assert(call(&b,GET_BRIGHTNESS,&br)==-EAGAIN);
    tx_rc=0; during_tx=&p;
    assert(call(&a,SET_DOZE_BRIGHTNESS,&set)==-EIO && !feature_ready(a.private_data));
    during_tx=NULL; p.esd_recovery_pending=false;
    set.base.flag=MI_DISP_FLAG_NONBLOCK;
    p.power_mode=SDE_MODE_DPMS_LP2;
    struct mutex *submit_locks[] = {&access_lock, &p.panel_lock};
    for (int i=0;i<2;i++) {
        mutex_lock(submit_locks[i]);
        assert(call(&a,SET_DOZE_BRIGHTNESS,&set)==-EBUSY);
        assert(!aod.pending && !aod_work.queued && submit_locks[i]->taken==1);
        mutex_unlock(submit_locks[i]);
        assert(!access_lock.taken && !p.panel_lock.taken);
    }
    delayed_lock=&p.panel_lock;
    int initial_transfers=transfers;
    assert(call(&a,SET_DOZE_BRIGHTNESS,&set)==-ETIMEDOUT);
    assert(!aod.pending && !aod_work.queued && transfers==initial_transfers);
    assert(!access_lock.taken && !p.panel_lock.taken);
    delayed_lock=NULL;
    assert(!call(&a,SET_DOZE_BRIGHTNESS,&set) && aod.pending);
    assert(call(&a,SET_DOZE_BRIGHTNESS,&set)==-EBUSY);
    int before=transfers;
#define run_work() do { assert(aod_work.queued); aod_work.queued=0; aod_worker(&aod_work); } while (0)
    struct mutex *apply_locks[] = {&drm.mode_config.connection_mutex.mutex,
                                  &vm.vm_res_lock, &d.display_lock, &p.panel_lock};
    u64 deadline = aod.expires;
    assert(deadline==now+250*NSEC_PER_MSEC);
    for (int i=0;i<4;i++) {
        mutex_lock(apply_locks[i]);
        run_work();
        assert(aod.pending && aod_work.queued==17 && aod.expires==deadline);
        assert(before==transfers && !access_lock.taken && !feature_ready(a.private_data));
        mutex_unlock(apply_locks[i]);
        for (int j=0;j<4;j++) assert(!apply_locks[j]->taken);
        now+=16*NSEC_PER_MSEC;
    }
    p.fod_hbm_requested=true;
    run_work();
    assert(aod.pending && before==transfers);
    p.fod_hbm_requested=false;
    p.esd_recovery_pending=true;
    run_work();
    assert(aod.pending && before==transfers);
    p.esd_recovery_pending=false;
    vm_owner=false;
    run_work();
    assert(aod.pending && before==transfers && !vm.vm_res_lock.taken);
    vm_owner=true;
    priv.pending_crtcs=true;
    run_work();
    assert(aod.pending && before==transfers);
    priv.pending_crtcs=false;
    run_work();
    assert(!aod.pending && transfers==before+1 && !p.k9e_aod.uncertain);
    assert(feature_read(&a,(char *)r,sizeof(r),NULL)==16 && r[0].value==1);
    assert(!call(&a,SET_DOZE_BRIGHTNESS,&set));
    p.k9e_aod.session++;
    run_work();
    assert(!aod.pending && transfers==before+1 && !feature_ready(a.private_data));
    assert(!call(&a,SET_DOZE_BRIGHTNESS,&set));
    now=aod.expires;
    run_work();
    assert(!aod.pending && transfers==before+1 && !feature_ready(a.private_data));
    assert(!call(&a,SET_DOZE_BRIGHTNESS,&set));
    kms.vm=NULL;
    lock_delay=251*NSEC_PER_MSEC;
    run_work();
    lock_delay=0;
    kms.vm=&vm;
    assert(!aod.pending && transfers==before+1 && !feature_ready(a.private_data));
    assert(!call(&a,SET_DOZE_BRIGHTNESS,&set));
    host_ready=false;
    lock_delay=250*NSEC_PER_MSEC;
    run_work();
    lock_delay=0;
    host_ready=true;
    assert(!aod.pending && !aod_work.queued && transfers==before+1);
    assert(!feature_ready(a.private_data));
    tx_rc=-EAGAIN;
    assert(!call(&a,SET_DOZE_BRIGHTNESS,&set));
    run_work();
    assert(!aod.pending && !aod_work.queued && !feature_ready(a.private_data));
    assert(call(&a,GET_DOZE_BRIGHTNESS,&da)==-EAGAIN);
    tx_rc=0; set.base.flag=MI_DISP_FLAG_BLOCK; set.doze_brightness=2;
    assert(!call(&a,SET_DOZE_BRIGHTNESS,&set));
    assert(feature_read(&a,(char *)r,sizeof(r),NULL)==16 && r[0].value==2);
    assert(!call(&a,DEREGISTER_EVENT,&e));
    e.type=MI_DISP_EVENT_BRIGHTNESS_CLONE;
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
    assert(call(&b,GET_BRIGHTNESS,NULL)==-EFAULT);
#define reject_brightness(field,bad) do { __typeof__(field) old=(field); (field)=(bad); \
    assert(call(&b,GET_BRIGHTNESS,&br)==-EAGAIN && !p.panel_lock.taken && !access_lock.taken); \
    assert(br.brightness==25 && br.brightness_clone==30); (field)=old; } while (0)
    reject_brightness(p.panel_initialized,false);
    reject_brightness(p.esd_recovery_pending,true);
    reject_brightness(p.k9e_aod.mode_uncertain,true);
    reject_brightness(p.fod_hbm_dirty,true);
    reject_brightness(p.bl_config.real_bl_level,0);
    int prior_transfers=transfers;
    for (int n=0;n<4096;n++) {
        char v[12];
        int len=snprintf(v,sizeof(v),"%d\n",n);
        assert(brightness_clone_store(&node,NULL,v,len)==len && clone_value==(u32)n);
        p.bl_config.real_bl_level=p.k9e_aod.normal=4095-n;
        memset(&br,0xff,sizeof(br));
        assert(!call(&b,GET_BRIGHTNESS,&br) && !br.base.disp_id && !br.base.flag);
        assert(br.brightness==(u32)(4095-n) && br.brightness_clone==(u32)n);
        assert(feature_ready(a.private_data)&EPOLLIN);
        assert(feature_read(&a,(char *)r,15,NULL)==-EMSGSIZE);
        assert(feature_read(&a,NULL,16,NULL)==-EFAULT);
        assert(feature_read(&a,(char *)r,sizeof(r),NULL)==16);
        assert(!r[0].header.disp_id && r[0].header.type==5 && r[0].header.length==16);
        assert(r[0].value==(u32)n && !feature_ready(b.private_data));
    }
    assert(transfers==prior_transfers);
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
    assert(call(&a,VERSION,&version)==-ENODEV && call(&a,GET_BRIGHTNESS,&br)==-ENODEV);
    assert(call(&a,GET_FPS,&f)==-ENODEV && feature_ready(a.private_data)&EPOLLHUP);
    assert(feature_read(&a,(char *)r,sizeof(r),NULL)==-ENODEV);
    assert(!feature_release(&i,&a) && !feature_release(&i,&b));
    assert(readers.next==&readers && readers.prev==&readers);
    puts("K9E display: native/compat ABI, events, 4096 brightness/clone/cooling levels and 3 x 4096 AOD values passed");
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
    code = extract((folder / "k9e_display.h").read_text(),
                   r"^static inline bool k9e_aod_lock\(.*?^\}") + "\n"
    code += extract((folder.parent / "dsi/dsi_panel.h").read_text(),
                    r"^static inline bool k9e_fod_released\(.*?^\}")
    code += text[text.index("#define K9E_MAX_CLONE"):text.index("static __poll_t feature_poll")]
    aod = (folder / "k9e_aod.c").read_text()
    code += extract(aod, r"^struct k9e_panel_write \{.*?^\};")
    for name in ("aod_tx", "panel_apply", "aod_apply"):
        code += extract(aod, rf"^(?:static )?int k9e_{name}\(.*?^\}}")
    code += text[text.index("static ssize_t feature_read"):text.index("static const struct file_operations")]
    code += extract(text, r"^static void k9e_release_locked\(.*?^\}")
    code += extract(text, r"^static int k9e_cancel_local_hbm\([^;]+?^\{.*?^\}")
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
