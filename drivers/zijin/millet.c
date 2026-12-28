// SPDX-License-Identifier: GPL-2.0-only
/*
 * HyperOS 1 frozen-app event transport for zijin. See docs/backports.md.
 * The monitor owns the receive socket. System server issues requests from
 * another socket. Neither a port number nor a userspace UID alone is an
 * identity. No task, socket or kernel address is part of an on-wire record.
 */
#include <linux/cgroup.h>
#include <linux/compat.h>
#include <linux/filter.h>
#include <linux/freezer.h>
#include <linux/init.h>
#include <linux/jiffies.h>
#include <linux/netfilter_ipv4.h>
#include <linux/netfilter_ipv6.h>
#include <linux/pid_namespace.h>
#include <linux/security.h>
#include <linux/workqueue.h>
#include <linux/zijin_millet.h>
#include <net/netlink.h>
#include <net/sock.h>

#include "millet_wire.h"

#define MILLET_SLOTS 64
#define MILLET_CONTROL 0
#define MILLET_RETRIES 10

static struct sock *millet_server;
static DEFINE_SPINLOCK(millet_lock);
static struct sock *peers[MILLET_PKG + 1];
static bool acknowledged[MILLET_PKG + 1];
static bool ack_inflight[MILLET_PKG + 1];
static bool retry_pending[MILLET_PKG + 1];
static u8 retry_count[MILLET_PKG + 1];
static void millet_retry_work(struct work_struct *work);
static DECLARE_DELAYED_WORK(millet_retry, millet_retry_work);
static bool handshake_pending;
static u64 handshake_seq;
static u64 registration_seq;
static u64 watch_seq;
static struct {
	u32 uid;
	u64 delivering;
} watched[MILLET_SLOTS];
static unsigned int watch_count;

static bool millet_domain(const struct cred *cred, bool monitor)
{
	const char *expected = monitor ? "u:r:millet:s0" : "u:r:system_server:s0";
	u32 sid = 0, len = 0;
	char *ctx = NULL;
	bool match;

	security_cred_getsecid(cred, &sid);
	if (!sid || security_secid_to_secctx(sid, &ctx, &len))
		return false;
	match = ctx && len == strlen(expected) + 1 && !memcmp(ctx, expected, len);
	security_release_secctx(ctx, len);
	return match;
}

/* Netlink dispatch here is synchronous in the sending thread. The socket's
 * file credentials also have to match, including for passed descriptors.
 */
static bool millet_sender(struct sk_buff *skb, bool monitor)
{
	const struct netlink_skb_parms *cb = &NETLINK_CB(skb);
	struct sock *src = cb->sk;
	kuid_t uid = KUIDT_INIT(monitor ? 0 : 1000);
	const struct cred *opener;
	struct socket *socket;

	if (!src || !net_eq(sock_net(src), &init_net) ||
	    current_user_ns() != &init_user_ns ||
	    task_active_pid_ns(current) != &init_pid_ns ||
	    !uid_eq(current_uid(), uid) || !uid_eq(current_euid(), uid) ||
	    !uid_eq(cb->creds.uid, uid) || !uid_eq(src->sk_uid, uid) ||
	    cb->creds.pid != task_tgid_nr(current) ||
	    cb->portid != task_tgid_nr(current) || cb->dst_group ||
	    nlmsg_hdr(skb)->nlmsg_pid != cb->portid)
		return false;

	socket = src->sk_socket;
	if (!socket || !socket->file)
		return false;
	opener = socket->file->f_cred;
	return opener->user_ns == &init_user_ns && uid_eq(opener->euid, uid) &&
		millet_domain(current_cred(), monitor) &&
		millet_domain(opener, monitor);
}

static void reset_controller(void)
{
	retry_pending[MILLET_CONTROL] = false;
	retry_count[MILLET_CONTROL] = 0;
	handshake_pending = false;
	handshake_seq++;
	memset(watched, 0, sizeof(watched));
	WRITE_ONCE(watch_count, 0);
}

/* Called with millet_lock held. A live monitor cannot be displaced. */
static bool claim_peer(unsigned int role, struct sock *src, struct sock **old)
{
	unsigned int i;

	if (sock_flag(src, SOCK_DEAD))
		return false;
	if (peers[role] == src)
		return true;
	if (peers[role] && !sock_flag(peers[role], SOCK_DEAD))
		return false;
	for (i = 0; i < ARRAY_SIZE(peers); i++)
		if (peers[i] == src)
			return false;
	/* Only the controller owns subscriptions and the handshake request. */
	if (role == MILLET_CONTROL)
		reset_controller();
	sock_hold(src);
	*old = peers[role];
	acknowledged[role] = role == MILLET_CONTROL;
	ack_inflight[role] = false;
	retry_pending[role] = false;
	retry_count[role] = 0;
	WRITE_ONCE(peers[role], src);
	return true;
}

static int millet_release(struct notifier_block *nb, unsigned long event,
			  void *data)
{
	const struct netlink_notify *n = data;
	struct sock *drop[ARRAY_SIZE(peers)];
	unsigned int i, count = 0;
	unsigned long flags;

	if (event != NETLINK_URELEASE || n->protocol != MILLET_PROTOCOL ||
	    !net_eq(n->net, &init_net))
		return NOTIFY_DONE;

	/* Release follows sock_orphan(). A new peer may have rebound the
	 * same port before this notifier ran. Only retire dead sockets.
	 */
	spin_lock_irqsave(&millet_lock, flags);
	for (i = 0; i < ARRAY_SIZE(peers); i++) {
		if (!peers[i] || !sock_flag(peers[i], SOCK_DEAD))
			continue;
		drop[count++] = peers[i];
		WRITE_ONCE(peers[i], NULL);
		acknowledged[i] = false;
		ack_inflight[i] = false;
		retry_pending[i] = false;
		retry_count[i] = 0;
		if (i == MILLET_CONTROL)
			reset_controller();
	}
	spin_unlock_irqrestore(&millet_lock, flags);
	while (count)
		sock_put(drop[--count]);
	return NOTIFY_OK;
}

static struct notifier_block millet_notifier = {
	.notifier_call = millet_release,
};

static bool peer_live(unsigned int role)
{
	return acknowledged[role] && peers[role] && !sock_flag(peers[role], SOCK_DEAD);
}

static struct sock *millet_receiver(unsigned int role)
{
	struct sock *sk = NULL;
	unsigned long flags;

	spin_lock_irqsave(&millet_lock, flags);
	if (peer_live(role)) {
		sk = peers[role];
		sock_hold(sk);
	}
	spin_unlock_irqrestore(&millet_lock, flags);
	return sk;
}

/* Keep the exact authenticated socket pinned through delivery. Looking up
 * its port again would race release and reuse. Mirror nonblocking unicast,
 * including the receiver's filter and queue limit. Caller keeps its ref.
 */
static int millet_send(struct sock *sk, struct millet_report *report)
{
	struct sk_buff *skb;
	struct nlmsghdr *nlh;
	struct timespec64 now;
	long timeout = 0;
	int ret;

	if (sock_flag(sk, SOCK_DEAD))
		return -ENOTCONN;
	skb = nlmsg_new(sizeof(*report), GFP_ATOMIC);
	if (!skb)
		return -ENOMEM;
	nlh = nlmsg_put(skb, 0, 0, 0, sizeof(*report), 0);
	if (!nlh) {
		kfree_skb(skb);
		return -EMSGSIZE;
	}
	report->src = MILLET_FROM_KERNEL;
	report->dst = MILLET_FROM_USER;
	ktime_get_ts64(&now);
	report->sec = now.tv_sec;
	report->nsec = now.tv_nsec;
	memcpy(nlmsg_data(nlh), report, sizeof(*report));
	if (sk_filter(sk, skb) || skb->len != NLMSG_SPACE(sizeof(*report))) {
		kfree_skb(skb);
		return -EPERM;
	}

	sock_hold(sk);
	ret = netlink_attachskb(sk, skb, &timeout, millet_server);
	if (ret)
		return ret;
	if (sock_flag(sk, SOCK_DEAD)) {
		netlink_detachskb(sk, skb);
		return -ENOTCONN;
	}
	ret = netlink_sendskb(sk, skb);
	return ret < 0 ? ret : 0;
}

static void millet_watch(const struct millet_request *req)
{
	unsigned int i, empty = MILLET_SLOTS;

	if (req->value == MILLET_CLEAR) {
		memset(watched, 0, sizeof(watched));
		WRITE_ONCE(watch_count, 0);
		return;
	}
	for (i = 0; i < MILLET_SLOTS; i++) {
		if (watched[i].uid == req->uid) {
			if (req->value == MILLET_DEL) {
				watched[i].uid = 0;
				WRITE_ONCE(watch_count, watch_count - 1);
			}
			/* A new request supersedes an in-flight notification. */
			watched[i].delivering = 0;
			return;
		}
		if (!watched[i].uid)
			empty = i;
	}
	if (req->value == MILLET_ADD && empty < MILLET_SLOTS) {
		watched[empty].uid = req->uid;
		WRITE_ONCE(watch_count, watch_count + 1);
	}
}

/* Only transient failures get a delayed attempt. Keep no socket reference
 * across the delay. Release and replacement invalidate the role's request.
 * A fresh request restarts the bounded retry budget.
 */
static void millet_defer(u32 role, int error)
{
	if (error != -ENOMEM && error != -EAGAIN) {
		retry_pending[role] = false;
		retry_count[role] = 0;
		return;
	}
	if (retry_count[role] >= MILLET_RETRIES) {
		retry_pending[role] = false;
		retry_count[role] = 0;
		return;
	}
	retry_pending[role] = true;
	retry_count[role]++;
	schedule_delayed_work(&millet_retry, msecs_to_jiffies(100));
}

/* Greeze can request its first loop before the last monitor starts.
 * A monitor becomes visible only after its registration reply is queued.
 */
static void millet_complete_loop(struct sock *registered, u32 role, bool delayed)
{
	struct millet_report out = {};
	u64 sequence;
	unsigned long flags;
	bool retried = false;

	out.owner = MILLET_HANDSHAKE;
	out.monitor = MILLET_SIG;
	out.type = MILLET_EVENT;
	spin_lock_irqsave(&millet_lock, flags);
	if ((delayed && !retry_pending[MILLET_CONTROL]) ||
	    (registered && registered != peers[role]))
		goto unlock;
	retry_pending[MILLET_CONTROL] = false;
	if (registered) {
		ack_inflight[role] = false;
		retry_pending[role] = false;
		retry_count[role] = 0;
		acknowledged[role] = true;
		registration_seq++;
	}
	sequence = handshake_seq;
	while (handshake_pending && peer_live(MILLET_CONTROL) &&
	       peer_live(MILLET_SIG) && peer_live(MILLET_BINDER) &&
	       peer_live(MILLET_PKG)) {
		struct sock *receiver = peers[MILLET_SIG];
		u64 registrations = registration_seq;
		int ret;

		sock_hold(receiver);
		handshake_pending = false;
		spin_unlock_irqrestore(&millet_lock, flags);
		ret = millet_send(receiver, &out);
		sock_put(receiver);
		if (!ret)
			return;

		/* A registration may have completed while the failed send
		 * owned the request. Catch up once, without spinning on a
		 * full queue or reviving an old controller's handshake.
		 */
		spin_lock_irqsave(&millet_lock, flags);
		if (handshake_seq != sequence || !peer_live(MILLET_CONTROL))
			break;
		handshake_pending = true;
		if (retried || registrations == registration_seq) {
			millet_defer(MILLET_CONTROL, ret);
			break;
		}
		retried = true;
	}
unlock:
	spin_unlock_irqrestore(&millet_lock, flags);
}

/* A second request during a send is satisfied by the same successful ACK.
 * If it fails, keep the new request eligible for its own delayed attempt.
 */
static struct sock *millet_begin_ack(u32 role)
{
	if (ack_inflight[role]) {
		retry_pending[role] = true;
		return NULL;
	}
	ack_inflight[role] = true;
	retry_pending[role] = false;
	return peers[role];
}

static void millet_ack(struct sock *sk, u32 role)
{
	struct millet_report out = {};
	unsigned long flags;
	int ret;

	out.owner = out.monitor = role;
	out.type = MILLET_REGISTER;
	ret = millet_send(sk, &out);
	if (!ret) {
		millet_complete_loop(sk, role, false);
		return;
	}
	spin_lock_irqsave(&millet_lock, flags);
	if (peers[role] == sk) {
		ack_inflight[role] = false;
		if (!acknowledged[role] && !sock_flag(sk, SOCK_DEAD))
			millet_defer(role, ret);
		else {
			retry_pending[role] = false;
			retry_count[role] = 0;
		}
	}
	spin_unlock_irqrestore(&millet_lock, flags);
}

static void millet_retry_work(struct work_struct *work)
{
	unsigned long flags;
	unsigned int i;

	millet_complete_loop(NULL, MILLET_CONTROL, true);
	for (i = 1; i < ARRAY_SIZE(peers); i++) {
		struct sock *sk = NULL;

		spin_lock_irqsave(&millet_lock, flags);
		if (retry_pending[i] && !ack_inflight[i] && peers[i] &&
		    !sock_flag(peers[i], SOCK_DEAD)) {
			sk = millet_begin_ack(i);
			sock_hold(sk);
		}
		spin_unlock_irqrestore(&millet_lock, flags);
		if (sk) {
			millet_ack(sk, i);
			sock_put(sk);
		}
	}
}

static void millet_input(struct sk_buff *skb)
{
	struct millet_request req;
	struct sock *retry[ARRAY_SIZE(peers)] = {};
	struct sock *receiver = NULL, *old = NULL;
	struct sock *src = NETLINK_CB(skb).sk;
	unsigned long flags;
	unsigned int i;
	bool monitor;
	u32 role;

	if (!READ_ONCE(millet_server) || in_compat_syscall() ||
	    skb->len != NLMSG_SPACE(sizeof(req)) ||
	    !nlmsg_ok(nlmsg_hdr(skb), skb->len) ||
	    nlmsg_hdr(skb)->nlmsg_len != skb->len ||
	    nlmsg_hdr(skb)->nlmsg_flags)
		return;
	memcpy(&req, nlmsg_data(nlmsg_hdr(skb)), sizeof(req));
	monitor = req.type == MILLET_REGISTER;
	if (!millet_valid_request(&req, monitor) || !millet_sender(skb, monitor))
		return;

	role = monitor ? req.owner : MILLET_CONTROL;
	spin_lock_irqsave(&millet_lock, flags);
	if (claim_peer(role, src, &old)) {
		if (monitor) {
			retry_count[role] = 0;
			receiver = millet_begin_ack(role);
		} else if (req.owner == MILLET_QUERY) {
			if (peer_live(MILLET_BINDER))
				receiver = peers[MILLET_BINDER];
		} else if (req.owner == MILLET_PKG) {
			millet_watch(&req);
		} else {
			handshake_seq++;
			retry_pending[MILLET_CONTROL] = false;
			retry_count[MILLET_CONTROL] = 0;
			handshake_pending = true;
			receiver = src;
			/* Stock monitors wait in recvmsg() without re-registering. */
			for (i = 1; i < ARRAY_SIZE(peers); i++) {
				if (!peers[i] || acknowledged[i] ||
				    sock_flag(peers[i], SOCK_DEAD))
					continue;
				retry_count[i] = 0;
				retry[i] = millet_begin_ack(i);
				if (retry[i])
					sock_hold(retry[i]);
			}
		}
		if (receiver)
			sock_hold(receiver);
	}
	spin_unlock_irqrestore(&millet_lock, flags);
	if (old)
		sock_put(old);
	if (!receiver)
		return;

	if (req.owner == MILLET_QUERY) {
		zijin_millet_query(req.value, receiver);
	} else if (monitor) {
		millet_ack(receiver, role);
	} else {
		millet_complete_loop(NULL, MILLET_CONTROL, false);
		for (i = 1; i < ARRAY_SIZE(retry); i++) {
			if (!retry[i])
				continue;
			millet_ack(retry[i], i);
			sock_put(retry[i]);
		}
	}
	sock_put(receiver);
}

int zijin_millet_status(struct sock *receiver, u32 uid, int pid, int tid,
			u32 reason)
{
	struct millet_report out = {};

	out.type = MILLET_EVENT;
	out.owner = MILLET_QUERY;
	out.monitor = MILLET_BINDER;
	out.uid = uid;
	out.status.pid = pid;
	out.status.tid = tid;
	out.status.reason = reason;
	return millet_send(receiver, &out);
}

static bool millet_frozen(struct task_struct *task)
{
	/* Only the cgroup freezer is relevant, not suspend of the device. */
	return cgroup_task_freeze(task) || cgroup_freezing(task);
}

void zijin_millet_transaction(struct task_struct *dst, struct task_struct *src,
			     int caller_tid, bool oneway, u32 code, u32 kind)
{
	struct millet_report out = {};
	struct sock *sk;

	if (!READ_ONCE(peers[MILLET_BINDER]) || !millet_frozen(dst))
		return;
	sk = millet_receiver(MILLET_BINDER);
	if (!sk)
		return;
	out.type = MILLET_EVENT;
	out.monitor = out.owner = MILLET_BINDER;
	out.uid = task_uid(dst).val;
	out.pri[0] = kind;
	out.txn.uid = task_uid(src).val;
	out.txn.pid = task_pid_nr(src);
	out.txn.tid = caller_tid;
	out.txn.target = task_pid_nr(dst);
	out.txn.oneway = oneway;
	out.txn.code = code;
	millet_send(sk, &out);
	sock_put(sk);
}

void zijin_millet_signal(int sig, struct task_struct *dst)
{
	struct millet_report out = {};
	struct sock *sk;

	if (!READ_ONCE(peers[MILLET_SIG]) ||
	    (sig != SIGKILL && sig != SIGTERM && sig != SIGABRT && sig != SIGQUIT) ||
	    !millet_frozen(dst))
		return;
	sk = millet_receiver(MILLET_SIG);
	if (!sk)
		return;
	out.type = MILLET_EVENT;
	out.monitor = out.owner = MILLET_SIG;
	out.uid = task_uid(dst).val;
	out.sig.pid = task_tgid_nr(dst);
	millet_send(sk, &out);
	sock_put(sk);
}

/* An incoming TCP event consumes one subscription. The packet itself,
 * remote address and ports never leave the networking stack.
 */
static unsigned int millet_tcp(void *priv, struct sk_buff *skb,
			       const struct nf_hook_state *state)
{
	struct millet_report out = {};
	struct sock *sk, *receiver = NULL;
	unsigned long flags;
	unsigned int i = 0;
	u64 token = 0;
	int ret;
	u32 uid;

	if (!READ_ONCE(watch_count))
		return NF_ACCEPT;
	sk = skb_to_full_sk(skb);
	if (!sk || !sk_fullsock(sk) || sk->sk_protocol != IPPROTO_TCP)
		return NF_ACCEPT;
	uid = sock_i_uid(sk).val;
	if (uid < MILLET_FIRST_APP)
		return NF_ACCEPT;

	spin_lock_irqsave(&millet_lock, flags);
	if (peer_live(MILLET_PKG) && peer_live(MILLET_CONTROL)) {
		for (i = 0; i < MILLET_SLOTS; i++) {
			if (watched[i].uid != uid || watched[i].delivering)
				continue;
			token = ++watch_seq;
			if (!token)
				token = ++watch_seq;
			watched[i].delivering = token;
			receiver = peers[MILLET_PKG];
			sock_hold(receiver);
			break;
		}
	}
	spin_unlock_irqrestore(&millet_lock, flags);
	if (receiver) {
		out.type = MILLET_EVENT;
		out.monitor = out.owner = MILLET_PKG;
		out.uid = uid;
		out.package_uid = uid;
		ret = millet_send(receiver, &out);
		spin_lock_irqsave(&millet_lock, flags);
		if (watched[i].delivering == token) {
			watched[i].delivering = 0;
			if (!ret) {
				watched[i].uid = 0;
				WRITE_ONCE(watch_count, watch_count - 1);
			}
		}
		spin_unlock_irqrestore(&millet_lock, flags);
		sock_put(receiver);
	}
	return NF_ACCEPT;
}

static const struct nf_hook_ops millet_hooks[] = {
	{
		.hook = millet_tcp,
		.pf = NFPROTO_IPV4,
		.hooknum = NF_INET_LOCAL_IN,
		.priority = NF_IP_PRI_SELINUX_LAST + 1,
	},
	{
		.hook = millet_tcp,
		.pf = NFPROTO_IPV6,
		.hooknum = NF_INET_LOCAL_IN,
		.priority = NF_IP6_PRI_SELINUX_LAST + 1,
	},
};

static int __init millet_init(void)
{
	struct netlink_kernel_cfg cfg = { .input = millet_input };
	int ret;

	BUILD_BUG_ON(sizeof(struct millet_request) != 80);
	BUILD_BUG_ON(offsetof(struct millet_request, value) != 72);
	BUILD_BUG_ON(sizeof(struct millet_report) != 144);
	BUILD_BUG_ON(offsetof(struct millet_report, status) != 104);

	ret = netlink_register_notifier(&millet_notifier);
	if (ret)
		return ret;
	ret = nf_register_net_hooks(&init_net, millet_hooks, ARRAY_SIZE(millet_hooks));
	if (ret)
		goto unregister;

	millet_server = netlink_kernel_create(&init_net, MILLET_PROTOCOL, &cfg);
	if (millet_server)
		return 0;
	ret = -EADDRINUSE;
	nf_unregister_net_hooks(&init_net, millet_hooks, ARRAY_SIZE(millet_hooks));
unregister:
	netlink_unregister_notifier(&millet_notifier);
	return ret;
}
late_initcall(millet_init);
