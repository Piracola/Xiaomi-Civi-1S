// SPDX-License-Identifier: GPL-2.0-only
/* Copyright (c) 2018-2020, The Linux Foundation. All rights reserved. */

/* Adapted for the zijin 5.4 build on 2026-12-25. */
#include <linux/capability.h>
#include <linux/err.h>
#include <linux/module.h>
#include <net/netlink.h>
#include <net/genetlink.h>
#include <net/sock.h>
#include "cnss_wow.h"

#define CNSS_STATISTIC_GENL_NAME "cnss_statistic"
#define CNSS_STATISTIC_GENL_VERSION 1
#define CNSS_STATISTIC_MULTICAST_GROUP_EVENT       "events"

enum qdf_suspend_type {
	QDF_SYSTEM_SUSPEND,
	QDF_RUNTIME_SUSPEND
};

/* Only a successful system WoW transition can open the reporting gate. */
uint8_t wow_suspend_type = QDF_RUNTIME_SUSPEND;
EXPORT_SYMBOL(wow_suspend_type);

enum wow_cloud_ctrl_type {
	WOW_CLOUD_CTRL_DISABLED,
	WOW_CLOUD_CTRL_ENABLED
};

enum cnss_statistic_genl_commands {
	CNSS_STATISTIC_GENL_CMD_UNSPEC,
	CNSS_STATISTIC_GENL_EVENT_WOW_WAKEUP,
	CNSS_STATISTIC_GENL_CMD_DEBUG,
	CNSS_STATISTIC_GENL_CMD_ENABLE,
	CNSS_STATISTIC_GENL_CMD_DISABLE,
	__CNSS_STATISTIC_GENL_CMD_MAX,
};
#define CNSS_STATISTIC_GENL_CMD_MAX (__CNSS_STATISTIC_GENL_CMD_MAX - 1)

enum {
	CNSS_STATISTIC_GENL_ATTR_UNSPEC,
	CNSS_STATISTIC_GENL_ATTR_PROTO_SUBTYPE,
	CNSS_STATISTIC_GENL_ATTR_SRC_PORT,
	CNSS_STATISTIC_GENL_ATTR_DST_PORT,
	__CNSS_STATISTIC_GENL_ATTR_MAX,
};
#define CNSS_STATISTIC_GENL_ATTR_MAX (__CNSS_STATISTIC_GENL_ATTR_MAX - 1)

static struct nla_policy cnss_statistic_genl_policy[CNSS_STATISTIC_GENL_ATTR_MAX + 1] = {
	[CNSS_STATISTIC_GENL_ATTR_PROTO_SUBTYPE] = { .type = NLA_U16 },
	[CNSS_STATISTIC_GENL_ATTR_SRC_PORT] = { .type = NLA_U16 },
	[CNSS_STATISTIC_GENL_ATTR_DST_PORT] = { .type = NLA_U16 },
};

static int wow_statistic_enable = WOW_CLOUD_CTRL_DISABLED;

static int cnss_statistic_genl_enable(struct sk_buff *skb, struct genl_info *info)
{
	WRITE_ONCE(wow_statistic_enable, WOW_CLOUD_CTRL_ENABLED);
	return 0;
}

static int cnss_statistic_genl_disable(struct sk_buff *skb, struct genl_info *info)
{
	WRITE_ONCE(wow_statistic_enable, WOW_CLOUD_CTRL_DISABLED);
	return 0;
}

static struct genl_ops cnss_statistic_genl_ops[] = {
	{
		.cmd = CNSS_STATISTIC_GENL_CMD_ENABLE,
		.flags = GENL_ADMIN_PERM,
		.doit = cnss_statistic_genl_enable,
	},
	{
		.cmd = CNSS_STATISTIC_GENL_CMD_DISABLE,
		.flags = GENL_ADMIN_PERM,
		.doit = cnss_statistic_genl_disable,
	},
};

static struct genl_multicast_group cnss_statistic_genl_mcgrps[] = {
	{
		.name = CNSS_STATISTIC_MULTICAST_GROUP_EVENT,
	},
};

static struct genl_family cnss_statistic_genl_family = {
	.id = 0,
	.hdrsize = 0,
	.name = CNSS_STATISTIC_GENL_NAME,
	.version = CNSS_STATISTIC_GENL_VERSION,
	.maxattr = CNSS_STATISTIC_GENL_ATTR_MAX,
	.module = THIS_MODULE,
	.ops = cnss_statistic_genl_ops,
	.policy = cnss_statistic_genl_policy,
	.n_ops = ARRAY_SIZE(cnss_statistic_genl_ops),
	.mcgrps = cnss_statistic_genl_mcgrps,
	.n_mcgrps = ARRAY_SIZE(cnss_statistic_genl_mcgrps),
};

/* On 5.4 a Generic Netlink command's flags do not restrict subscribers.
 * The broadcast callback runs with the netlink socket table locked.
 */
static int cnss_skip_listener(struct sock *sk, struct sk_buff *skb, void *data)
{
	if (!net_eq(sock_net(sk), &init_net) ||
	    !sk->sk_socket || !sk->sk_socket->file)
		return 1;
	return !file_ns_capable(sk->sk_socket->file, init_net.user_ns,
				CAP_NET_ADMIN);
}

int cnss_statistic_wow_wakeup(u16 proto_subtype, u16 src_port, u16 target_port)
{
	struct sk_buff *msg;
	unsigned int group;
	void *hdr;
	int ret = 0;

	/* WMA consumes the system suspend flag before signaling PM resume. */
	if (!proto_subtype ||
	    READ_ONCE(wow_statistic_enable) != WOW_CLOUD_CTRL_ENABLED)
		return 0;
	msg = nlmsg_new(NLMSG_DEFAULT_SIZE, GFP_ATOMIC);
	if (!msg)
		return -ENOMEM;

	hdr = genlmsg_put(msg, 0, 0, &cnss_statistic_genl_family, 0,
			  CNSS_STATISTIC_GENL_EVENT_WOW_WAKEUP);
	if (!hdr) {
		ret = -EMSGSIZE;
		goto nla_put_failure;
	}

	ret = nla_put_u16(msg, CNSS_STATISTIC_GENL_ATTR_PROTO_SUBTYPE, proto_subtype);
	if (ret < 0)
		goto nla_put_failure;
	ret = nla_put_u16(msg, CNSS_STATISTIC_GENL_ATTR_SRC_PORT, src_port);
	if (ret < 0)
		goto nla_put_failure;
	ret = nla_put_u16(msg, CNSS_STATISTIC_GENL_ATTR_DST_PORT, target_port);
	if (ret < 0)
		goto nla_put_failure;

	genlmsg_end(msg, hdr);
	group = cnss_statistic_genl_family.mcgrp_offset;
	NETLINK_CB(msg).dst_group = group;
	ret = netlink_broadcast_filtered(init_net.genl_sock, msg, 0, group,
					 GFP_ATOMIC, cnss_skip_listener, NULL);
	return ret > 0 ? 0 : ret;

nla_put_failure:
	nlmsg_free(msg);
	return ret;
}

EXPORT_SYMBOL(cnss_statistic_wow_wakeup);

static int __cnss_statistic_init(void)
{
	int err;
	pr_info("mi_cnss_statistic: Initializing\n");
	err = genl_register_family(&cnss_statistic_genl_family);
	if (err)
		pr_err("mi_cnss_statistic: Failed to register cnss_statistic family: %d\n",
		       err);
	return err;
}

static void __cnss_statistic_exit(void)
{
	genl_unregister_family(&cnss_statistic_genl_family);
}

static int __init cnss_statistic_init(void)
{
	return __cnss_statistic_init();
}

static void cnss_statistic_exit(void)
{
	__cnss_statistic_exit();
}

module_init(cnss_statistic_init);
module_exit(cnss_statistic_exit);

MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("MI CNSS STATISTIC module");
