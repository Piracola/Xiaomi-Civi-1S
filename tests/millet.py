# SPDX-License-Identifier: GPL-2.0-only
"""Run the ARM64 Millet transport against synthetic tasks and in-memory queues."""
from pathlib import Path
import subprocess
import sys
import tempfile


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <linux/netlink.h>
#include <signal.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint32_t u32;
typedef int32_t s32;
typedef uint64_t u64;
#include "millet_wire.h"

#define OFFSET(type, field, n) _Static_assert(offsetof(struct type, field) == n, #field)
_Static_assert(sizeof(struct millet_request) == 80 && sizeof(struct millet_report) == 144, "ARM64");
OFFSET(millet_request, value, 72);
OFFSET(millet_request, uid, 76);
OFFSET(millet_report, uid, 32);
OFFSET(millet_report, sec, 40);
OFFSET(millet_report, pri, 56);
OFFSET(millet_report, package_uid, 104);
OFFSET(millet_report, status.pid, 112);
OFFSET(millet_report, status.reason, 120);
OFFSET(millet_report, sig.pid, 120);
OFFSET(millet_report, txn.uid, 120);
OFFSET(millet_report, txn.oneway, 136);
OFFSET(millet_report, txn.code, 140);

typedef struct { u32 val; } kuid_t;
struct cred { kuid_t euid; int *user_ns; u32 sid; };
struct task_struct { u32 pid, tgid; kuid_t uid; bool v1, v2; };
struct file { struct cred *f_cred; };
struct socket { struct file *file; };
struct sock {
    struct socket *sk_socket;
    kuid_t sk_uid;
    int *net, refs, sk_protocol;
    bool dead;
};
struct netlink_notify { int *net; u32 protocol, portid; };
struct notifier_block { int (*notifier_call)(struct notifier_block *, unsigned long, void *); };
struct netlink_skb_parms {
    struct sock *sk;
    struct { kuid_t uid; u32 pid; } creds;
    u32 portid, dst_group;
};
struct sk_buff {
    struct netlink_skb_parms cb;
    u32 len;
    _Alignas(8) struct nlmsghdr hdr;
    union { struct millet_request req; struct millet_report reply; };
};
_Static_assert(offsetof(struct sk_buff, req) == offsetof(struct sk_buff, hdr) + 16, "payload");
struct timespec64 { u64 tv_sec, tv_nsec; };
struct nf_hook_state;
static int init_net, init_user_ns, init_pid_ns, other, *pid_ns;
static struct task_struct sender, *current = &sender;
static struct cred active;
static bool compat;
static const char *labels[] = {NULL, "u:r:millet:s0", "u:r:system_server:s0", "u:r:system_app:s0"};
enum { NOTIFY_DONE, NOTIFY_OK, NETLINK_URELEASE, GFP_ATOMIC, NF_ACCEPT, IPPROTO_TCP = 6 };
#define KUIDT_INIT(v) ((kuid_t){(v)})
#define uid_eq(a,b) ((a).val == (b).val)
#define task_uid(t) ((t)->uid)
#define task_pid_nr(t) ((t)->pid)
#define task_tgid_nr(t) ((t)->tgid)
#define cgroup_freezing(t) ((t)->v1)
#define cgroup_task_freeze(t) ((t)->v2)
#define current_uid() task_uid(current)
#define current_euid() active.euid
#define current_user_ns() active.user_ns
#define current_cred() (&active)
#define task_active_pid_ns(t) pid_ns
#define in_compat_syscall() compat
#define security_cred_getsecid(c,p) (*(p) = (c)->sid)
static int security_secid_to_secctx(u32 sid, char **ctx, u32 *len) {
    if (sid >= sizeof(labels)/sizeof(*labels)) return -EINVAL;
    *ctx = (char *)labels[sid];
    *len = strlen(*ctx) + 1;
    return 0;
}
#define security_release_secctx(ctx,len) ((void)0)
#define NETLINK_CB(s) ((s)->cb)
#define nlmsg_hdr(s) (&(s)->hdr)
#define nlmsg_data(h) NLMSG_DATA(h)
#define nlmsg_ok(h,n) NLMSG_OK(h,n)
#define skb_to_full_sk(s) ((s)->cb.sk)
#define sk_fullsock(s) true
#define sock_i_uid(s) ((s)->sk_uid)
#define sock_net(s) ((s)->net)
#define net_eq(a,b) ((a) == (b))
#define sock_flag(s,f) ((s)->dead)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof(*(a)))
struct work_struct { void (*fn)(struct work_struct *); bool pending; };
#define DECLARE_DELAYED_WORK(w, f) struct work_struct w = {.fn = f}
#define msecs_to_jiffies(t) (t)
static void schedule_delayed_work(struct work_struct *w, unsigned delay) {
    assert(delay > 0);
    w->pending = true;
}
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x) = (v))
#define DEFINE_SPINLOCK(l) int l
#define spin_lock_irqsave(l,f) do { assert(!*(l)); (f) = 1; *(l) = 1; } while (0)
#define spin_unlock_irqrestore(l,f) do { assert(*(l) && (f)); *(l) = 0; } while (0)
static void sock_hold(struct sock *s) { assert(s->refs > 0); s->refs++; }
static void sock_put(struct sock *s) { assert(s->refs > 1); s->refs--; }
static void ktime_get_ts64(struct timespec64 *t) { *t = (struct timespec64){12, 34}; }

/* Follow the 5.4 nonblocking attach contract. An error consumes both references. */
static enum { OK, NOMEM, NOHDR, FILTER, TRUNCATE, FULL, ORPHAN } fault;
static void (*on_full)(void);
static unsigned full_attempts;
static struct sk_buff outgoing, *queued;
static struct sk_buff *nlmsg_new(size_t n, int flags) {
    assert(!queued && n == 144 && flags == GFP_ATOMIC);
    if (fault == NOMEM) return NULL;
    memset(&outgoing, 0, sizeof(outgoing));
    queued = &outgoing;
    return queued;
}
static struct nlmsghdr *nlmsg_put(struct sk_buff *s, int p, int seq, int type, size_t n, int flags) {
    if (fault == NOHDR) return NULL;
    s->len = s->hdr.nlmsg_len = NLMSG_SPACE(n);
    return &s->hdr;
}
static void kfree_skb(struct sk_buff *s) { assert(queued == s); queued = NULL; }
static int sk_filter(struct sock *sk, struct sk_buff *s) {
    if (fault == TRUNCATE) s->len--;
    return fault == FILTER;
}
static void netlink_detachskb(struct sock *sk, struct sk_buff *s) {
    sock_put(sk);
    kfree_skb(s);
}
static int netlink_attachskb(struct sock *sk, struct sk_buff *s, long *timeout, struct sock *from) {
    assert(!*timeout && from);
    if (fault == FULL) {
        full_attempts++;
        netlink_detachskb(sk, s);
        if (on_full) on_full();
        return -EAGAIN;
    }
    if (fault == ORPHAN) sk->dead = true;
    return 0;
}
static int netlink_sendskb(struct sock *, struct sk_buff *);
static void zijin_millet_query(u32, struct sock *);
"""


CASES = r"""
_Static_assert(MILLET_RETRIES == 10, "bounded retry budget");
struct client { struct sock sk; struct socket socket; struct file file; struct cred opener; u32 pid; };
static struct client ctl, sig, binder, pkg, replacement;
static struct sock server;
static struct millet_report last;
static struct sock *recipient;
static unsigned sent, loops;
static void tick(void) {
    assert(!millet_lock && millet_retry.pending);
    millet_retry.pending = false;
    millet_retry.fn(&millet_retry);
    assert(!millet_lock && !queued);
}

static int netlink_sendskb(struct sock *sk, struct sk_buff *s) {
    assert(!millet_lock && !sk->dead && sk->refs >= 3);
    assert(s->len == 160 && s->hdr.nlmsg_len == 160);
    last = s->reply;
    if (last.type == MILLET_REGISTER) {
        assert(last.owner == 1 || last.owner == 2 || last.owner == 5);
        assert(last.monitor == last.owner && sk == peers[last.owner]);
    }
    assert(last.src == 0x12341234 && last.dst == 0xabcddcba);
    assert(!last.reserved && !last.pad && last.sec == 12 && last.nsec == 34);
    if (last.owner == 6) {
        assert(last.type == 2 && last.monitor == 1 && sk == peers[1]);
        loops++;
    }
    recipient = sk;
    sent++;
    netlink_detachskb(sk, s);
    return 160;
}
static void zijin_millet_query(u32 uid, struct sock *sk) {
    assert(!millet_lock && sk == &binder.sk && uid == 10007);
    assert(!zijin_millet_status(sk, uid, 21, 22, 4));
}
static void init_client(struct client *c, u32 pid, bool monitor) {
    c->pid = pid;
    c->opener = (struct cred){KUIDT_INIT(monitor ? 0 : 1000), &init_user_ns, monitor ? 1 : 2};
    c->file.f_cred = &c->opener;
    c->socket.file = &c->file;
    c->sk = (struct sock){&c->socket, c->opener.euid, &init_net, 1, 29, false};
}
static struct sk_buff input(struct client *c, u32 owner, u32 type, int value, int uid) {
    active = c->opener;
    sender = (struct task_struct){.pid = c->pid + 17, .tgid = c->pid, .uid = active.euid};
    pid_ns = &init_pid_ns;
    compat = false;
    return (struct sk_buff){
        .cb = {&c->sk, {sender.uid, sender.tgid}, sender.tgid, 0}, .len = 96,
        .hdr = {.nlmsg_len = 96, .nlmsg_pid = c->pid, .nlmsg_seq = 1234},
        .req = {.owner = owner, .type = type, .src = 0xabcddcba, .dst = 0x12341234,
                .value = value, .uid = uid}
    };
}
static void request(struct client *c, u32 owner, u32 type, int value, int uid) {
    struct sk_buff s = input(c, owner, type, value, uid);
    millet_input(&s);
    assert(!queued && !millet_lock);
}
static void retire(struct client *c) {
    struct netlink_notify n = {&init_net, 29, c->pid};
    c->sk.dead = true;
    millet_notifier.notifier_call(&millet_notifier, NETLINK_URELEASE, &n);
    assert(c->sk.refs == 1);
}
static void start(void) {
    init_client(&ctl, 101, false);
    init_client(&sig, 102, true);
    init_client(&binder, 103, true);
    init_client(&pkg, 104, true);
    sent = loops = 0;
    fault = OK;
    millet_server = &server;
}
static void finish(void) {
    retire(&sig); retire(&binder); retire(&pkg); retire(&ctl);
    unsigned before = sent;
    if (millet_retry.pending) tick();
    assert(sent == before && !millet_retry.pending);
    for (unsigned i = 0; i < ARRAY_SIZE(peers); ++i) assert(!peers[i]);
    assert(!queued && !watch_count && !handshake_pending);
}

static void rejected(void) {
    start();
    struct sk_buff s;
#define REJECT(c,o,t,change) do { \
    s = input(c,o,t,0,0); change; millet_input(&s); \
    assert(!sent && !watch_count && !handshake_pending && (c)->sk.refs == 1); \
    for (unsigned i=0; i<ARRAY_SIZE(peers); i++) assert(!peers[i]); \
} while (0)
#define BAD(change) REJECT(&sig,1,1,change)
    BAD(s.len = s.hdr.nlmsg_len = 95);
    BAD(s.len = s.hdr.nlmsg_len = 97);
    BAD(s.hdr.nlmsg_len--); BAD(s.hdr.nlmsg_len++);
    BAD(s.hdr.nlmsg_flags = 1); BAD(s.hdr.nlmsg_pid++); BAD(compat = true);
    BAD(s.req.src++); BAD(s.req.dst++); BAD(s.req.type = 2);
    BAD(s.cb.creds.pid = sender.pid); BAD(s.cb.creds.uid.val++);
    BAD(s.cb.portid = s.hdr.nlmsg_pid = sender.pid);
    BAD(s.cb.dst_group = 1); BAD(s.cb.sk = NULL); BAD(sender.uid.val++); BAD(active.euid.val++);
    BAD(pid_ns = &other); BAD(active.user_ns = &other);
    BAD(active.sid = 0); BAD(active.sid = 2); BAD(active.sid = 99);
    BAD(sig.sk.sk_uid.val++); init_client(&sig, 102, true);
    BAD(sig.sk.net = &other); init_client(&sig, 102, true);
    BAD(sig.opener.sid = 2); init_client(&sig, 102, true);
    BAD(sig.opener.euid.val++); init_client(&sig, 102, true);
    BAD(sig.socket.file = NULL); init_client(&sig, 102, true);
    REJECT(&ctl,1,1,(void)0);
    REJECT(&sig,6,3,(void)0);
    REJECT(&ctl,6,2,(void)0);
    REJECT(&ctl,6,0,(void)0);
    REJECT(&ctl,6,3,active.sid = 3);
    REJECT(&ctl,6,3,ctl.opener.sid = 3); init_client(&ctl, 101, false);
    for (int i = 0; i <= 7; i++)
        if (i != 1 && i != 2 && i != 5) BAD(s.req.owner = i);
    REJECT(&ctl,3,3,s.req.value = 9999);
    REJECT(&ctl,5,3,s.req.value = 1; s.req.uid = -1);
    REJECT(&ctl,5,3,s.req.value = 3; s.req.uid = 10000);
    REJECT(&ctl,5,3,s.req.value = 4; s.req.uid = 10000);
    REJECT(&ctl,1,3,(void)0);
    BAD(millet_server = NULL);
#undef BAD
#undef REJECT
    finish();
}

static void startup(unsigned mask) {
    static unsigned order[4];
    struct client *cs[] = {&ctl, &sig, &binder, &pkg};
    unsigned roles[] = {6, 1, 2, 5};
    if (mask != 15) {
        for (unsigned i = 0; i < 4; i++)
            if (!(mask & (1u << i))) {
                order[__builtin_popcount(mask)] = i;
                startup(mask | (1u << i));
            }
        return;
    }
    start();
    for (unsigned n = 0; n < 4; n++) {
        unsigned i = order[n], before = sent;
        request(cs[i], roles[i], i ? 1 : 3, 0, 0);
        assert(loops == (n == 3) && sent == before + !!i + (n == 3));
        if (n != 3 && i)
            assert(last.type == 1 && last.owner == roles[i] && last.monitor == roles[i] &&
                   recipient == &cs[i]->sk);
    }
    assert(last.owner == 6 && !handshake_pending);
    request(&pkg, 5, 1, 0, 0);
    assert(loops == 1 && last.type == 1);
    finish();
}

static void failures(void) {
    start();
    request(&ctl, 6, 3, 0, 0);
    request(&sig, 1, 1, 0, 0);
    request(&binder, 2, 1, 0, 0);
    for (fault = NOMEM; fault <= ORPHAN; fault++) {
        request(&pkg, 5, 1, 0, 0);
        assert(sent == 2 && !peer_live(5) && handshake_pending);
        assert(pkg.sk.refs == 2);
    }
    fault = OK;
    struct netlink_notify unrelated = {&init_net, 30, pkg.pid};
    assert(millet_release(NULL, NETLINK_URELEASE, &unrelated) == NOTIFY_DONE);
    assert(peers[5] == &pkg.sk);
    init_client(&replacement, pkg.pid, true);
    request(&replacement, 5, 1, 0, 0);
    assert(sent == 4 && loops == 1 && pkg.sk.refs == 1);
    retire(&pkg);  /* delayed release for the old socket, same port */
    assert(peers[5] == &replacement.sk && peer_live(5));
    init_client(&pkg, 105, true);
    request(&pkg, 5, 1, 0, 0);
    assert(sent == 4 && peers[5] == &replacement.sk && pkg.sk.refs == 1);
    request(&sig, 5, 1, 0, 0);
    assert(sent == 4 && peers[5] == &replacement.sk);
    retire(&replacement);
    request(&sig, 5, 1, 0, 0);
    assert(!peers[5] && sent == 4);
    finish();

    start();
    request(&ctl, 6, 3, 0, 0);
    retire(&ctl);
    request(&sig, 1, 1, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    assert(sent == 3 && !loops);
    init_client(&ctl, 101, false);
    request(&ctl, 3, 3, 10007, 0);
    assert(sent == 4 && !loops && recipient == &binder.sk && last.owner == 3 &&
           last.type == 2 && last.monitor == 2 && last.uid == 10007 &&
           last.status.pid == 21 && last.status.tid == 22 && last.status.reason == 4);
    init_client(&replacement, 301, false);
    request(&replacement, 6, 3, 0, 0);
    assert(sent == 4 && !handshake_pending && peers[0] == &ctl.sk);
    retire(&replacement);
    fault = FULL;
    request(&ctl, 6, 3, 0, 0);
    assert(sent == 4 && handshake_pending);
    fault = OK;
    request(&pkg, 5, 1, 0, 0);
    assert(sent == 6 && loops == 1 && !handshake_pending);
    fault = NOMEM;
    request(&ctl, 6, 3, 0, 0);
    assert(handshake_pending);
    retire(&ctl);
    init_client(&ctl, 101, false);
    fault = OK;
    request(&ctl, 5, 3, 3, 0);
    request(&binder, 2, 1, 0, 0);
    assert(sent == 7 && loops == 1 && !handshake_pending);
    finish();
}

static void queue_drained(void) {
    on_full = NULL;
    fault = OK;
}
static void loop_during_ack(void) {
    queue_drained();
    request(&ctl, 6, 3, 0, 0);
    assert(sent == 2 && !loops);
}
static void rebind_during_ack(void) {
    queue_drained();
    sig.sk.dead = true;
    init_client(&replacement, sig.pid, true);
    request(&replacement, 1, 1, 0, 0);
}
/* The stock monitors send one registration, then block in recvmsg(). */
static void missed_ack(void) {
    start();
    fault = NOMEM;
    request(&sig, 1, 1, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    fault = OK;
    request(&ctl, 3, 3, 10007, 0);
    request(&ctl, 5, 3, 3, 0);
    struct sk_buff bad = input(&ctl, 6, 3, 0, 0);
    active.sid = 3;
    millet_input(&bad);
    assert(!sent && !handshake_pending);
    full_attempts = 0;
    fault = FULL;
    request(&ctl, 6, 3, 0, 0);
    assert(full_attempts == 3 && !sent && handshake_pending);
    fault = OK;
    request(&ctl, 6, 3, 0, 0);
    assert(sent == 4 && loops == 1 && !handshake_pending);
    request(&ctl, 6, 3, 0, 0);
    assert(sent == 5 && loops == 2);
    finish();

    void (*const actions[])(void) = {queue_drained, loop_during_ack, rebind_during_ack};
    for (unsigned i = 0; i < ARRAY_SIZE(actions); i++) {
        start();
        request(&binder, 2, 1, 0, 0);
        request(&pkg, 5, 1, 0, 0);
        if (actions[i] != loop_during_ack)
            request(&ctl, 6, 3, 0, 0);
        on_full = actions[i];
        fault = FULL;
        request(&sig, 1, 1, 0, 0);
        if (actions[i] != rebind_during_ack) {
            assert(sent == 2 && !loops);
            tick();
        }
        assert(!on_full && sent == 4 && loops == 1 && !handshake_pending);
        if (actions[i] == rebind_during_ack) {
            assert(recipient == &replacement.sk && sig.sk.refs == 1);
            retire(&replacement);
        } else {
            assert(recipient == &sig.sk);
        }
        finish();
    }
}

static void renew_during_retry(void) {
    on_full = NULL;
    request(&sig, 1, 1, 0, 0);
    request(&ctl, 6, 3, 0, 0);
}
static void restart_during_retry(void) {
    on_full = NULL;
    retire(&ctl);
    init_client(&ctl, 101, false);
    request(&ctl, 6, 3, 0, 0);
}
static void replace_during_retry(void) {
    on_full = NULL;
    sig.sk.dead = true;
    init_client(&replacement, sig.pid, true);
    fault = NOMEM;
    request(&replacement, 1, 1, 0, 0);
}
static void deferred(void) {
    void (*const actions[])(void) = {NULL, renew_during_retry, restart_during_retry};
    for (unsigned i = 0; i < ARRAY_SIZE(actions); ++i) {
        start();
        request(&binder, 2, 1, 0, 0);
        request(&pkg, 5, 1, 0, 0);
        fault = NOMEM;
        request(&sig, 1, 1, 0, 0);
        full_attempts = 0;
        fault = FULL;
        request(&ctl, 6, 3, 0, 0);
        on_full = actions[i];
        tick();
        assert(full_attempts == 2 && !loops && !on_full && sent == 2);
        assert(millet_retry.pending);
        fault = OK;
        tick();
        assert(!millet_retry.pending && sent == 4 && loops == 1 && !handshake_pending);
        finish();
    }

    /* A retry that fails again stays armed instead of leaving the monitor
     * blocked forever; draining the queue lets a later retry finish. */
    start();
    request(&ctl, 6, 3, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    full_attempts = 0;
    fault = FULL;
    request(&sig, 1, 1, 0, 0);
    for (unsigned n = 0; n < 2; n++) {
        assert(millet_retry.pending);
        tick();
    }
    assert(full_attempts == 3 && sent == 2 && !loops && handshake_pending);
    fault = OK;
    tick();
    assert(sent == 4 && loops == 1 && !handshake_pending && !millet_retry.pending);
    finish();

    /* The bounded budget stops retrying and a fresh registration restarts it. */
    start();
    request(&ctl, 6, 3, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    full_attempts = 0;
    fault = FULL;
    request(&sig, 1, 1, 0, 0);
    for (unsigned n = 0; n < MILLET_RETRIES; n++) {
        assert(millet_retry.pending);
        tick();
    }
    assert(full_attempts == MILLET_RETRIES + 1 && sent == 2 && !loops &&
           handshake_pending && !millet_retry.pending);
    fault = OK;
    request(&sig, 1, 1, 0, 0);
    assert(sent == 4 && loops == 1 && !handshake_pending && !millet_retry.pending);
    finish();

    /* A fresh request resets a partially spent retry budget. */
    start();
    request(&ctl, 6, 3, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    full_attempts = 0;
    fault = FULL;
    request(&sig, 1, 1, 0, 0);
    tick();
    tick();
    assert(full_attempts == 3 && millet_retry.pending);
    request(&sig, 1, 1, 0, 0);
    assert(full_attempts == 4 && millet_retry.pending);
    for (unsigned n = 0; n < MILLET_RETRIES; n++) {
        assert(millet_retry.pending);
        tick();
    }
    assert(full_attempts == 4 + MILLET_RETRIES && !millet_retry.pending &&
           handshake_pending && sent == 2 && !loops);
    fault = OK;
    request(&sig, 1, 1, 0, 0);
    assert(sent == 4 && loops == 1 && !handshake_pending && !millet_retry.pending);
    finish();

    /* An exhausted handshake budget is not renewed without a new request. */
    start();
    request(&ctl, 6, 3, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    request(&sig, 1, 1, 0, 0);
    assert(sent == 4 && loops == 1 && !handshake_pending);
    full_attempts = 0;
    fault = FULL;
    request(&ctl, 6, 3, 0, 0);
    for (unsigned n = 0; n < MILLET_RETRIES; n++) {
        assert(millet_retry.pending);
        tick();
    }
    assert(full_attempts == MILLET_RETRIES + 1 && !millet_retry.pending &&
           handshake_pending && sent == 4);
    millet_complete_loop(NULL, MILLET_CONTROL, false);
    assert(full_attempts == MILLET_RETRIES + 2 && !millet_retry.pending &&
           handshake_pending && sent == 4);
    fault = OK;
    request(&ctl, 6, 3, 0, 0);
    assert(sent == 5 && loops == 2 && !handshake_pending && !millet_retry.pending);
    finish();

    /* A new ctl handshake renews an exhausted handshake budget. */
    start();
    request(&ctl, 6, 3, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    request(&sig, 1, 1, 0, 0);
    assert(sent == 4 && loops == 1 && !handshake_pending);
    full_attempts = 0;
    fault = FULL;
    request(&ctl, 6, 3, 0, 0);
    for (unsigned n = 0; n < MILLET_RETRIES; n++) {
        assert(millet_retry.pending);
        tick();
    }
    assert(full_attempts == MILLET_RETRIES + 1 && !millet_retry.pending &&
           handshake_pending && sent == 4);
    request(&ctl, 6, 3, 0, 0);
    assert(full_attempts == MILLET_RETRIES + 2 && millet_retry.pending);
    for (unsigned n = 0; n < MILLET_RETRIES; n++) {
        assert(millet_retry.pending);
        tick();
    }
    assert(full_attempts == 2 * MILLET_RETRIES + 2 && !millet_retry.pending &&
           handshake_pending && sent == 4);
    fault = OK;
    request(&ctl, 6, 3, 0, 0);
    assert(sent == 5 && loops == 2 && !handshake_pending && !millet_retry.pending);
    finish();

    /* A new ctl handshake resets an exhausted monitor budget. */
    start();
    request(&ctl, 6, 3, 0, 0);
    full_attempts = 0;
    fault = FULL;
    request(&sig, 1, 1, 0, 0);
    for (unsigned n = 0; n < MILLET_RETRIES; n++) {
        assert(millet_retry.pending);
        tick();
    }
    assert(full_attempts == MILLET_RETRIES + 1 && !millet_retry.pending &&
           handshake_pending && !sent && !loops);
    fault = OK;
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    assert(sent == 2 && !loops && handshake_pending);
    fault = FULL;
    request(&ctl, 6, 3, 0, 0);
    assert(full_attempts == MILLET_RETRIES + 2 && millet_retry.pending &&
           sent == 2 && !loops && retry_count[1] == 1);
    for (unsigned n = 0; n < MILLET_RETRIES; n++) {
        assert(millet_retry.pending);
        tick();
    }
    assert(full_attempts == 2 * MILLET_RETRIES + 2 && !millet_retry.pending &&
           handshake_pending && !loops && retry_count[1] == MILLET_RETRIES);
    fault = OK;
    request(&ctl, 6, 3, 0, 0);
    assert(sent == 4 && loops == 1 && !handshake_pending && !millet_retry.pending);
    finish();

    /* A non-transient failure keeps a partially spent budget. */
    start();
    request(&ctl, 6, 3, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    request(&sig, 1, 1, 0, 0);
    assert(sent == 4 && loops == 1 && !handshake_pending);
    full_attempts = 0;
    fault = FULL;
    request(&ctl, 6, 3, 0, 0);
    tick();
    assert(full_attempts == 2 && millet_retry.pending &&
           retry_count[MILLET_CONTROL] == 2);
    fault = FILTER;
    tick();
    assert(!millet_retry.pending && handshake_pending &&
           retry_count[MILLET_CONTROL] == 2);
    fault = FULL;
    millet_complete_loop(NULL, MILLET_CONTROL, false);
    assert(millet_retry.pending && retry_count[MILLET_CONTROL] == 3);
    for (unsigned n = 0; n < MILLET_RETRIES - 2; n++) {
        assert(millet_retry.pending);
        tick();
    }
    assert(full_attempts == MILLET_RETRIES + 1 && !millet_retry.pending &&
           handshake_pending && retry_count[MILLET_CONTROL] == MILLET_RETRIES);
    fault = OK;
    request(&ctl, 6, 3, 0, 0);
    assert(sent == 5 && loops == 2 && !handshake_pending && !millet_retry.pending);
    finish();

    start();
    request(&ctl, 6, 3, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    fault = FULL;
    request(&sig, 1, 1, 0, 0);
    on_full = replace_during_retry;
    tick();
    assert(!on_full && sig.sk.refs == 1 && sent == 2 && !loops);
    fault = OK;
    tick();
    assert(sent == 4 && loops == 1 && recipient == &replacement.sk);
    retire(&replacement);
    finish();

    start();
    fault = FILTER;
    request(&sig, 1, 1, 0, 0);
    assert(!millet_retry.pending && !sent);
    fault = NOMEM;
    request(&sig, 1, 1, 0, 0);
    retire(&sig);
    init_client(&sig, 102, true);
    fault = OK;
    tick();
    assert(!sent && sig.sk.refs == 1);
    request(&sig, 1, 1, 0, 0);
    request(&binder, 2, 1, 0, 0);
    request(&pkg, 5, 1, 0, 0);
    fault = FULL;
    request(&ctl, 6, 3, 0, 0);
    fault = OK;
    tick();
    assert(loops == 1 && sent == 4 && !millet_retry.pending);
    full_attempts = 0;
    fault = FULL;
    request(&ctl, 6, 3, 0, 0);
    tick();
    assert(full_attempts == 2 && millet_retry.pending && handshake_pending && sent == 4);
    fault = NOMEM;
    request(&ctl, 6, 3, 0, 0);
    retire(&ctl);
    init_client(&ctl, 101, false);
    fault = OK;
    request(&ctl, 5, 3, 3, 0);
    tick();
    assert(sent == 4 && loops == 1 && !handshake_pending);
    finish();
}

/* Interleave a successful ACK with the original failed unicast. */
static void replace_sig(void) {
    assert(!millet_lock && !handshake_pending);
    sig.sk.dead = true;
    init_client(&replacement, sig.pid, true);
    fault = OK;
    request(&replacement, 1, 1, 0, 0);
}
static unsigned acks;
static void renew_ack(void) {
    assert(++acks <= 2 && !handshake_pending);
    fault = OK;
    request(&pkg, 5, 1, 0, 0);
    fault = FULL;
}
static void supersede(void) {
    fault = OK;
    request(&pkg, 5, 1, 0, 0);
    request(&ctl, 6, 3, 0, 0);
}
static void overlapping(void) {
    void (*const actions[])(void) = {replace_sig, renew_ack, supersede};
    for (unsigned i = 0; i < ARRAY_SIZE(actions); ++i) {
        start();
        request(&sig, 1, 1, 0, 0);
        request(&binder, 2, 1, 0, 0);
        request(&pkg, 5, 1, 0, 0);
        on_full = actions[i];
        fault = FULL;
        request(&ctl, 6, 3, 0, 0);
        on_full = NULL;
        fault = OK;
        if (actions[i] == replace_sig) {
            assert(recipient == &replacement.sk && sig.sk.refs == 1);
            retire(&replacement);
        } else if (actions[i] == renew_ack) {
            assert(acks == 2 && !loops && handshake_pending);
            request(&binder, 2, 1, 0, 0);
        }
        assert(loops == 1 && !handshake_pending);
        finish();
    }
}

static void events(void) {
    start();
    struct task_struct task = {.pid=201, .tgid=200, .uid=KUIDT_INIT(10000)};
    request(&sig, 1, 1, 0, 0);
    zijin_millet_signal(SIGKILL, &task);
    task.v1 = true;
    zijin_millet_signal(SIGSTOP, &task);
    assert(sent == 1);
    int signals[] = {SIGQUIT, SIGKILL, SIGABRT, SIGTERM};
    for (unsigned i = 0; i < ARRAY_SIZE(signals); ++i) {
        task.v1 = i < 2;
        task.v2 = !task.v1;
        zijin_millet_signal(signals[i], &task);
        assert(sent == i+2 && recipient == &sig.sk && last.owner == 1 && last.monitor == 1 &&
               last.type == 2 && last.uid == 10000 && last.sig.pid == 200 && !last.sig.unused[0]);
    }
    request(&binder, 2, 1, 0, 0);
    zijin_millet_transaction(&task, current, 33, true, 81, 2);
    assert(sent == 7 && recipient == &binder.sk && last.pri[0] == 2 &&
           last.txn.tid == 33 && last.txn.oneway == 1 && last.txn.code == 81);

    struct sock tcp = {.sk_uid=KUIDT_INIT(10000)};
    struct sk_buff packet = {.cb.sk=&tcp};
    request(&ctl, 5, 3, 1, 10000);
    request(&ctl, 5, 3, 1, 10000);
    assert(watch_count == 1);
    request(&pkg, 5, 1, 0, 0);
    retire(&pkg);
    init_client(&pkg, 105, true);
    request(&pkg, 5, 1, 0, 0);
    assert(millet_tcp(NULL, &packet, NULL) == NF_ACCEPT && watch_count == 1);
    tcp.sk_protocol = IPPROTO_TCP;
    fault = FULL;
    assert(millet_tcp(NULL, &packet, NULL) == NF_ACCEPT && watch_count == 1);
    fault = NOMEM;
    assert(millet_tcp(NULL, &packet, NULL) == NF_ACCEPT && watch_count == 1);
    fault = OK;
    for (int i = 0; i < 2; i++) assert(millet_tcp(NULL, &packet, NULL) == NF_ACCEPT);
    assert(sent == 10 && !loops && !watch_count && recipient == &pkg.sk &&
           last.owner == 5 && last.monitor == 5 && last.uid == 10000 && last.package_uid == 10000);
    for (int id = 10000; id < 10065; id++) request(&ctl, 5, 3, 1, id);
    assert(watch_count == 64);
    request(&ctl, 5, 3, 2, 10000);
    request(&ctl, 5, 3, 2, 10000);
    assert(watch_count == 63);
    request(&ctl, 5, 3, 3, 0);
    assert(!watch_count);
    request(&ctl, 5, 3, 1, 10063);
    assert(watch_count == 1);
    finish();
}

int main(void) {
    rejected();
    startup(0);
    failures();
    missed_ack();
    deferred();
    overlapping();
    events();
    puts("Millet host checks passed: ABI, sender, 24 startup orders, ACK recovery, "
         "socket replacement, Binder, signals and subscriptions");
}
"""


def exercise(kernel):
    root = Path(kernel) / "drivers/zijin"
    source = (root / "millet.c").read_text()
    # Keep the transport intact. Only kernel includes and hook installation are omitted.
    core = source[source.index("#define MILLET_SLOTS"):source.index("static const struct nf_hook_ops")]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "millet"
        subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-Wno-sign-compare", "-I", root,
                        "-x", "c", "-", "-o", exe], input=MODEL + core + CASES,
                       check=True, text=True)
        subprocess.run([exe], check=True)


if __name__ == "__main__":
    exercise(sys.argv[1])
