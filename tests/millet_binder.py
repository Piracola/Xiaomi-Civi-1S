# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the patched Binder query, wait and transaction hooks with synthetic peers."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
enum { TF_ONE_WAY = 1, BR_FROZEN_REPLY = 18, SZ_128K = 1<<17, GFP_NOWAIT = 1 };
struct sock { int id; };
struct signal_struct { int live; };
struct task_struct {
    struct signal_struct *signal;
    struct task_struct *group_leader;
    int pid, tgid, exit_state, refs;
    unsigned uid;
};
struct binder_buffer { char bytes[112]; };
struct binder_alloc { size_t free_async_space; };
struct binder_transaction_data { u32 code, flags; };
struct binder_transaction {
    struct binder_thread *from, *to_thread;
    struct binder_proc *to_proc;
    u32 code, flags;
    int lock;
};
struct binder_thread {
    struct task_struct *task;
    struct binder_proc *proc;
    struct binder_transaction *transaction_stack;
    int pid, todo;
    bool is_dead, ready;
};
struct rb_node { struct binder_thread *item; struct rb_node *next; };
struct binder_proc {
    struct task_struct *tsk;
    struct rb_node *threads;
    int pid, todo;
    bool is_dead;
};
struct list_head { struct list_head *prev, *next; };
#define LIST_HEAD(h) struct list_head h={&h,&h}
#define list_empty(h) ((h)->next==(h))
#define list_for_each_entry_safe(p,n,h,m) for ((p)=(void *)(h)->next; (void *)(p)!=(void *)(h) && (((n)=(void *)(p)->m.next),1); (p)=(n))
static void list_add_tail(struct list_head *node,struct list_head *head) {
    node->prev=head->prev; node->next=head; head->prev->next=node; head->prev=node;
}
static void list_del(struct list_head *node) {
    node->prev->next=node->next; node->next->prev=node->prev;
}
#define hlist_for_each_entry(p,h,n) for(int i=0; ((p)=contexts[i]); i++)
#define rb_first(t) (*(t))
#define rb_next(n) ((n)->next)
#define rb_entry(n,t,f) ((n)->item)
#define task_tgid_nr(t) ((t)->tgid)
#define task_uid(t) ((t)->uid)
#define uid_gt(x,y) ((x)>(y))
#define uid_eq(x,y) ((x)==(y))
#define KUIDT_INIT(x) (x)
#define READ_ONCE(x) (x)
#define pid_alive(t) ((t)->pid>0)
#define atomic_read(p) (*(p))

static struct sock pinned={1};
static struct signal_struct active={1}, remote={1};
static struct task_struct leader, worker, app, peer, t1, t2, *current=&worker;
static struct binder_proc caller, a, b, c, *contexts[]={&a,&b,&c,&caller,NULL};
static struct binder_thread sender, first, second;
static struct binder_transaction txn;
static struct rb_node n1, n2;
static int binder_procs_lock, *spin, tear, fail_alloc, fail_send, allocations, sends, refs;
static struct binder_proc *held;
static void mutex_lock(int *m) { assert(!held && !spin && !*m); *m=1; }
static void mutex_unlock(int *m) { assert(!held && !spin && *m); *m=0; }
static void spin_lock(int *s) { assert(held && !spin); spin=s; }
static void spin_unlock(int *s) { assert(held && spin==s); spin=NULL; }
static void binder_inner_proc_lock(struct binder_proc *p) {
    assert(!held && !spin); held=p;
}
static void binder_inner_proc_unlock(struct binder_proc *p) {
    assert(held==p && !spin); held=NULL;
    if (p==&caller && tear && refs) {
        /* The other end can reply or exit before event delivery. */
        assert(peer.refs==1);
        memset(&txn,0,sizeof(txn));
        sender.transaction_stack=NULL;
        if (tear==2) remote.live=0;
    }
}
static bool binder_worklist_empty_ilocked(int *todo) {
    assert(held && !spin); return !*todo;
}
static bool binder_has_work_ilocked(struct binder_thread *t,bool proc_work) {
    assert(held==t->proc && !proc_work); return t->ready;
}
static void get_task_struct(struct task_struct *t) {
    assert(spin && held); t->refs++; refs++;
}
static void assert_unlocked(void) { assert(!spin && !held && !binder_procs_lock); }
static void put_task_struct(struct task_struct *t) {
    assert_unlocked(); assert(t->refs==1); t->refs--; refs--;
}
static void *kmalloc(size_t n,int mode) {
    assert(!held && !spin && mode==GFP_NOWAIT);
    if(fail_alloc && fail_alloc==allocations+1)return NULL;
    allocations++;
    return malloc(n);
}
static void kfree(void *ptr) { assert(allocations>0); allocations--; free(ptr); }

struct status { u32 uid; int pid,tid; u32 reason; };
static struct status reports[12];
static int zijin_millet_status(struct sock *r,u32 uid,int pid,int tid,u32 reason) {
    assert_unlocked();
    assert(r==&pinned && sends<12);
    reports[sends++]=(struct status){uid,pid,tid,reason};
    if(tear && sends==1) {
        /* Simulate teardown of every context during the first callback. */
        memset(&a,0,sizeof(a)); memset(&b,0,sizeof(b)); memset(&c,0,sizeof(c));
        memset(&first,0,sizeof(first)); memset(&second,0,sizeof(second));
    }
    return fail_send==sends ? -EAGAIN : 0;
}
struct event { u32 kind, code; bool oneway; };
static struct event events[8];
static void zijin_millet_transaction(struct task_struct *dst,struct task_struct *src,
                                     int tid,bool oneway,u32 code,u32 kind) {
    assert_unlocked();
    assert(dst==&peer && src==(kind==0 ? current : &leader) && tid==worker.pid);
    assert(sends<8 && (kind!=3 || peer.refs==1));
    events[sends++]=(struct event){kind,code,oneway};
}
"""


CASES = r"""
static void setup(void) {
    assert_unlocked(); assert(!allocations && !refs);
    sends=tear=fail_alloc=fail_send=0;
    active.live=remote.live=1;
    leader=(struct task_struct){.pid=20,.tgid=20,.uid=1000,.signal=&active};
    worker=(struct task_struct){.pid=21,.tgid=20,.uid=1000,.group_leader=&leader,.signal=&active};
    app=(struct task_struct){.pid=41,.tgid=41,.uid=10123,.signal=&active};
    peer=(struct task_struct){.pid=42,.tgid=42,.uid=10123,.signal=&remote};
    t1=app; t1.pid=51;
    t2=peer; t2.pid=52;
    caller=(struct binder_proc){.tsk=&leader,.pid=20,.todo=1};
    sender=(struct binder_thread){.task=&worker,.proc=&caller,.pid=21};
    a=(struct binder_proc){.tsk=&app,.pid=41};
    b=(struct binder_proc){.tsk=&app,.pid=41,.threads=&n1};
    c=(struct binder_proc){.tsk=&peer,.pid=42,.threads=&n2};
    first=(struct binder_thread){.task=&t1,.proc=&b,.pid=51};
    second=(struct binder_thread){.task=&t2,.proc=&c,.pid=52};
    n1=(struct rb_node){.item=&first}; n2=(struct rb_node){.item=&second};
    txn=(struct binder_transaction){.to_proc=&c,.to_thread=&second,.from=&sender,.code=77};
}
static void busy(void) {
    setup();
    a.todo=1; first.todo=1;
    second.transaction_stack=&txn;
}
static void check(int i,int pid,int tid,u32 reason) {
    struct status s=reports[i];
    assert(s.uid==10123 && s.pid==pid && s.tid==tid && s.reason==reason);
}
static void query(int count) {
    zijin_millet_query(10123,&pinned);
    assert_unlocked();
    assert(!allocations && sends==count);
}
static void queries(void) {
    setup(); query(1); check(0,21,0,0);
    busy(); tear=1; query(4);
    check(0,41,41,3); check(1,41,51,2); check(2,42,52,4); check(3,21,0,1);
    for(int i=1;i<=3;i++) {
        busy(); fail_alloc=i; query(0);
        busy(); fail_send=i; query(i);
    }
    busy(); c.todo=1; second.todo=1; query(4); check(2,42,42,3);
    busy(); second.todo=1; query(4); check(2,42,52,2);
    busy(); txn.to_thread=NULL; query(3); check(2,21,0,1);
    busy(); remote.live=0; t1.exit_state=1; a.is_dead=true; query(1); check(0,21,0,0);
    busy(); peer.pid=0; first.task=NULL; query(2); check(0,41,41,3); check(1,21,0,1);
    busy(); first.is_dead=true; t2.tgid=20; query(2); check(1,21,0,1);
    setup(); n1.next=&n2; c.threads=NULL; t2.tgid=41; second.todo=1;
    first.transaction_stack=&txn; query(2); check(0,41,52,2);
}
static void event_at(int i,u32 kind,u32 code,bool oneway) {
    struct event e=events[i];
    assert(e.kind==kind && e.code==code && e.oneway==oneway);
}
static void transactions(void) {
    size_t n=100000, limit=3*(n+sizeof(struct binder_buffer));
    assert(!binder_millet_low_space(SZ_128K,8));
    assert(binder_millet_low_space(SZ_128K-1,8));
    assert(!binder_millet_low_space(limit,n));
    assert(binder_millet_low_space(limit-1,n));
    assert(binder_millet_low_space(SIZE_MAX,SIZE_MAX));
    setup(); peer.uid=10001;
    send_case(false,false,0,0,0); send_case(false,true,SZ_128K,0,0);
    send_case(true,false,0,0,0);
    assert(sends==2); event_at(0,2,88,false); event_at(1,2,88,true);
    setup(); peer.uid=10000;
    send_case(false,false,0,0,0); send_case(true,false,0,0,0);
    assert(sends==1); event_at(0,1,88,false);
    setup(); peer.uid=9999; send_case(false,true,0,0,0);
    assert(sends==1); event_at(0,0,0,false);
    setup(); send_case(false,true,SZ_128K-1,0,0);
    assert(sends==2); event_at(0,2,88,true); event_at(1,0,0,false);
    setup(); send_case(false,true,0,-ENOSPC,0);
    assert(sends==1); event_at(0,0,0,false);
    setup(); send_case(false,true,0,-ENOMEM,0); send_case(false,true,0,-ESRCH,0);
    send_case(false,true,SZ_128K,-ENOSPC,0); send_case(false,false,0,0,17);
    assert(!sends);
    send_case(false,false,0,0,BR_FROZEN_REPLY);
    assert(sends==1); event_at(0,2,88,false);
    setup(); c.tsk=&leader; send_case(false,true,0,0,0); assert(!sends);
    setup(); caller.tsk=&app; send_case(false,true,0,0,0); assert(!sends);
    setup(); sender.task=&t1; send_case(false,true,0,0,0); assert(!sends);
    setup(); remote.live=0; send_case(false,true,0,0,0); assert(!sends);
}
static void run_wait(int count) {
    sender.transaction_stack=&txn;
    binder_inner_proc_lock(&caller);
    binder_millet_wait_ilocked(&sender);
    assert(held==&caller && !refs && sends==count);
    binder_inner_proc_unlock(&caller);
    if(count)event_at(0,3,77,false);
}
static void waits(void) {
    setup(); peer.uid=10000; tear=1; run_wait(1);
    setup(); peer.uid=1000; tear=2; run_wait(0);
    setup(); run_wait(0);
    setup(); peer.uid=1000; txn.flags=TF_ONE_WAY; run_wait(0);
    setup(); peer.uid=1000; txn.from=&first; run_wait(0);
    setup(); peer.uid=1000; txn.to_proc=NULL; run_wait(0);
    setup(); peer.uid=1000; c.is_dead=true; run_wait(0);
    setup(); peer.uid=1000; sender.ready=true; run_wait(0);
}
int main(void) {
    queries(); transactions(); waits();
    puts("Millet Binder passed five states, delivery failures, identity, pressure and exit races");
}
"""


def region(source, start, end):
    pos = source.index(start)
    return source[pos:source.index(end, pos)]


def hooks(body):
    return re.findall(r"^#ifdef CONFIG_ZIJIN_MILLET\n(.*?)^#endif", body, re.M | re.S)


def exercise(kernel):
    root = Path(kernel) / "drivers/android"
    binder = (root / "binder.c").read_text()
    alloc = (root / "binder_alloc.c").read_text()
    tx = region(binder, "static void binder_transaction(", "static int\nbinder_request_freeze")
    wait = region(binder, "static int binder_wait_for_work(", "static int binder_apply_fd_fixups(")
    locked = region(alloc, "static struct binder_buffer *binder_alloc_new_buf_locked(",
                    " * binder_alloc_new_buf()")
    pressure, = hooks(locked)
    exhausted, frozen, success = hooks(tx)

    # A rejected security check or object translation must not report a transaction.
    assert tx.index("security_binder_transaction(") < tx.index("binder_alloc_new_buf(") < tx.index(exhausted)
    assert tx.index("binder_do_deferred_txn_copies(") < tx.index("binder_proc_transaction(") < tx.index(frozen)
    assert tx.rindex("binder_proc_transaction(") < tx.index(success) < tx.index("binder_proc_dec_tmpref(")
    assert tx.count("binder_millet_event(") == 4 and "zijin_millet_transaction(" not in tx
    assert "IS_ENABLED(CONFIG_ZIJIN_MILLET) ? &low_async : NULL" in tx
    assert locked.index("size = max(size, sizeof(void *))") < locked.index(pressure)
    assert locked.index(pressure) < locked.index("alloc->free_async_space < size")
    assert wait.index("binder_millet_wait_ilocked(") < wait.index("prepare_to_wait(")
    assert "if (!do_proc_work)\n\t\tbinder_millet_wait_ilocked(thread);" in wait

    helpers = (
        region(binder, "static bool binder_group_alive(struct task_struct *task)\n{",
               "static int binder_freeze_wait(")
        + region(binder, "enum binder_millet_kind {", "#endif")
        + region(binder, "enum binder_millet_reason {", "#endif")
        + region(alloc, "static bool binder_millet_low_space(", "#endif")
    )
    calls = r"""
static void send_case(bool reply,bool one,size_t available,u32 return_error_param,u32 return_error) {
    struct binder_alloc store={available}, *alloc=&store;
    struct binder_transaction_data data={88,one ? TF_ONE_WAY : 0}, *tr=&data;
    struct binder_proc *target_proc=&c;
    struct binder_thread *thread=&sender;
    bool is_async=one && !reply, flag=false;
    size_t size=8;
    {
        bool *low_async=&flag;
""" + pressure + """
    }
    bool low_async=flag;
    if(return_error_param) {
""" + exhausted + """
    } else if(return_error) {
""" + frozen + """
    } else {
""" + success + """
    }
}
"""
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "millet_binder"
        subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-x", "c", "-", "-o", exe], check=True, text=True,
                       input=MODEL + helpers + calls + CASES)
        subprocess.run([exe], check=True)


if __name__ == "__main__":
    exercise(sys.argv[1])
