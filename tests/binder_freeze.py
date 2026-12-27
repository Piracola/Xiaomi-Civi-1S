# SPDX-License-Identifier: GPL-2.0-only
"""Compile the patched Binder dispatch and group operations with deterministic waits."""
from pathlib import Path
import subprocess
import sys
import tempfile


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint32_t u32, __u32;
enum { BINDER_FREEZE = 1, BINDER_GET_FROZEN_INFO, CAP_KILL, GFP_KERNEL,
       PID_MAX_LIMIT = 4194304 };
struct binder_freeze_info { u32 pid, enable, timeout_ms; };
struct binder_frozen_status_info { u32 pid, sync_recv, async_recv; };
struct signal_struct { int live; };
struct task_struct { struct task_struct *group_leader; struct signal_struct *signal; };
struct binder_context { const char *name; };
struct binder_proc {
    struct task_struct *tsk;
    struct binder_context *context;
    unsigned tmp_ref, outstanding_txns;
    bool is_frozen, is_dead, sync_recv, async_recv, freeze_pending, stack;
};
static struct task_struct sender, target, stale, *current = &sender;
static struct signal_struct group;
static struct binder_context ctx;
static struct binder_proc a, b, other, extra, client;
static struct binder_proc *procs[5], *held;
static unsigned uid, task_refs, notifications;
static bool cap, fail_alloc, fail_copy, wrong_ns;
static int init_pid_ns, private_ns, wait_mode, waits;
static unsigned long jiffies;
#define READ_ONCE(x) (x)
#define KUIDT_INIT(x) (x)
#define capable(x) (cap && (x) == CAP_KILL)
#define current_euid() uid
#define task_active_pid_ns(t) (wrong_ns ? &private_ns : &init_pid_ns)
#define uid_eq(a,b) ((a)==(b))
#define pid_alive(t) ((t) == &target)
#define atomic_read(v) (*(v))
#define msecs_to_jiffies(t) (t)
#define time_before(x,y) ((long)((x)-(y)) < 0)
#define proc_wrapper(p) (p)
#define kcalloc(n,s,f) (fail_alloc ? NULL : calloc(n,s))
#define kfree free
#define DEFINE_MUTEX(x) int x
static DEFINE_MUTEX(binder_procs_lock);
static int *ctrl_lock;
static void mutex_lock(int *m) {
    assert(!held && !*m);
    if (m == &binder_procs_lock) assert(*ctrl_lock);
    else assert(!binder_procs_lock);
    *m = 1;
}
static void mutex_unlock(int *m) { assert(*m && !held); *m = 0; }
#define hlist_for_each_entry(p,h,n) for (int it=0; ((p)=procs[it]); it++)
static void binder_inner_proc_lock(struct binder_proc *p) { assert(!held); held=p; }
static void binder_inner_proc_unlock(struct binder_proc *p) { assert(held==p); held=NULL; }
static bool binder_txns_pending_ilocked(struct binder_proc *p) {
    assert(held==p);
    return p->outstanding_txns || p->stack;
}
static void binder_proc_dec_tmpref(struct binder_proc *p) {
    assert(p->tmp_ref == 1 && *ctrl_lock && !binder_procs_lock && !held);
    p->tmp_ref--;
}
static void binder_add_freeze_work(struct binder_proc *p, bool freeze) {
    assert(!held && !binder_procs_lock && *ctrl_lock && p->tmp_ref);
    assert(a.is_frozen==freeze && b.is_frozen==freeze);
    assert(!a.freeze_pending && !b.freeze_pending);
    notifications++;
}
static struct task_struct *find_get_task_by_vpid(unsigned pid) {
    assert(!*ctrl_lock);
    if (pid != 42) return NULL;
    task_refs++;
    return &target;
}
static void put_task_struct(struct task_struct *t) {
    assert(t==&target && task_refs==1 && !*ctrl_lock);
    task_refs--;
}
static int copy_data(void *dst, const void *src, size_t n) {
    assert(!*ctrl_lock && !binder_procs_lock && !held);
    if (fail_copy) return 1;
    memcpy(dst,src,n);
    return 0;
}
#define copy_to_user copy_data
#define copy_from_user copy_data
static long drain(struct binder_proc *p, unsigned long timeout) {
    assert(!held && !binder_procs_lock && *ctrl_lock && a.tmp_ref && b.tmp_ref);
    assert((a.is_frozen || a.freeze_pending) && (b.is_frozen || b.freeze_pending));
    waits++;
    if (wait_mode>=2 && wait_mode<=6 && wait_mode!=5)
        p->outstanding_txns=0;
    switch (wait_mode) {
    case 1: return -EINTR;
    case 2: procs[2]=&extra; break;
    case 3: procs[1]=NULL; b.is_dead=true; break;
    case 4: group.live=0; break;
    case 5:
        assert(timeout==(p==&a ? 100 : 60));
        p->outstanding_txns=0;
        jiffies+=40;
        return timeout-40;
    case 6: procs[1]=&extra; break;
    case 7: a.sync_recv=true; b.async_recv=true; break;
    }
    jiffies+=timeout;
    return 0;
}
#define wait_event_interruptible_timeout(q,ready,to) ((ready) ? 1L : drain(proc,(to)))
"""


CASES = r"""
    default: return -EINVAL;
    }
err:
    assert(!task_refs && !held && !binder_procs_lock && !*ctrl_lock);
    assert(!a.tmp_ref && !b.tmp_ref && !other.tmp_ref && !extra.tmp_ref);
    assert(!a.freeze_pending && !b.freeze_pending && !other.is_frozen);
    return ret;
}
static int freeze(unsigned on,unsigned ms) {
    struct binder_freeze_info in={42,on,ms};
    return dispatch(&client,BINDER_FREEZE,&in);
}
static void setup(void) {
    sender.group_leader=&sender;
    target.signal=&group;
    group.live=1;
    uid=1000; cap=true; wrong_ns=false;
    ctx.name="binder"; client.context=&ctx; client.tsk=&sender;
    a=b=extra=(struct binder_proc){.tsk=&target};
    other=(struct binder_proc){.tsk=&stale};
    procs[0]=&a; procs[1]=&b; procs[2]=&other; procs[3]=NULL;
    notifications=waits=wait_mode=0;
    jiffies=0;
}
static void denied(void) {
    struct binder_frozen_status_info out={42,0,0};
    assert(freeze(1,10)==-EPERM);
    assert(dispatch(&client,BINDER_GET_FROZEN_INFO,&out)==-EPERM);
    assert(!a.is_frozen && !b.is_frozen && !notifications);
}
int main(void) {
    struct binder_frozen_status_info out={42,0,0};
    ctrl_lock=&binder_freeze_lock;
    setup(); uid=10001; denied();
    setup(); cap=false; denied();
    setup(); wrong_ns=true; denied();
    setup(); client.tsk=&target; denied();
    setup(); ctx.name="hwbinder"; denied();
    setup(); ctx.name="vndbinder"; denied();
    setup(); fail_copy=true; assert(freeze(1,0)==-EFAULT); fail_copy=false;
    fail_alloc=true; assert(freeze(1,0)==-ENOMEM); fail_alloc=false;
    assert(freeze(2,0)==-EINVAL && freeze(1,1001)==-EINVAL);
    group.live=0; assert(freeze(1,10)==-EINVAL);
    setup(); procs[0]=&other; procs[1]=NULL;
    assert(freeze(1,0)==-EINVAL);
    assert(dispatch(&client,BINDER_GET_FROZEN_INFO,&out)==-EINVAL);

    for(int mode=0; mode<=7; mode++) {
        if (mode==5) continue;
        setup(); wait_mode=mode; b.outstanding_txns=1;
        assert(freeze(1,10)==(mode==1 ? -EINTR : -EAGAIN));
        assert(waits==1 && !notifications && !a.is_frozen && !b.is_frozen);
        assert(!a.sync_recv && !b.async_recv);
    }
    setup(); b.stack=true;
    assert(freeze(1,0)==-EAGAIN && !a.is_frozen && !b.is_frozen && !notifications);
    a.is_frozen=a.sync_recv=true;
    assert(freeze(1,10)==-EAGAIN && a.is_frozen && a.sync_recv && !b.is_frozen);
    assert(!dispatch(&client,BINDER_GET_FROZEN_INFO,&out));
    assert(out.sync_recv==3 && out.async_recv==0);
    assert(!freeze(0,10) && notifications==1 && !a.is_frozen && !a.sync_recv);

    setup(); wait_mode=5; a.outstanding_txns=b.outstanding_txns=1;
    jiffies=~0UL-50;
    assert(!freeze(1,100) && waits==2 && notifications==2);
    a.sync_recv=b.async_recv=true;
    assert(!freeze(1,10) && notifications==2 && a.sync_recv && b.async_recv);
    assert(!dispatch(&client,BINDER_GET_FROZEN_INFO,&out));
    assert(out.sync_recv==1 && out.async_recv==1);
    assert(!freeze(0,10) && notifications==4 && !a.is_frozen && !b.is_frozen);
    assert(!a.sync_recv && !b.async_recv && !freeze(0,0) && notifications==4);
    puts("Binder freeze: authorization, identity, membership, wait budget, notifications and rollback passed");
}
"""


def exercise(source):
    start = source.index("static bool binder_freeze_allowed(")
    helpers = source[start:source.index("static long binder_ioctl(", start)]
    start = source.index("\tcase BINDER_FREEZE:")
    cases = source[start:source.index("\tcase BINDER_ENABLE_ONEWAY_SPAM_DETECTION:", start)]
    dispatch = """
static int dispatch(struct binder_proc *proc, unsigned cmd, void *ubuf) {
    int ret=0;
    switch(cmd) {
"""
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "binder"
        subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-x", "c", "-", "-o", binary], check=True, text=True,
                       input=MODEL + helpers + dispatch + cases + CASES)
        subprocess.run([binary], check=True)


if __name__ == "__main__":
    exercise((Path(sys.argv[1]) / "drivers/android/binder.c").read_text())
