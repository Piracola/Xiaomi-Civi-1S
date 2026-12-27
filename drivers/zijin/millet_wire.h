/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Civi 1S, HyperOS 1, ARM64 libmillet_comm.so.
 * Field offsets follow Xiaomi's drivers/mihw/uapi/millet.h (Venus 4297757f).
 * Reserved words replace all in-kernel pointers and alignment holes.
 */
#ifndef ZIJIN_MILLET_WIRE_H
#define ZIJIN_MILLET_WIRE_H

#define MILLET_PROTOCOL	29
#define MILLET_FROM_USER	0xabcddcba
#define MILLET_FROM_KERNEL	0x12341234
#define MILLET_FIRST_APP	10000

enum millet_owner {
	MILLET_SIG = 1,
	MILLET_BINDER = 2,
	MILLET_QUERY = 3,
	MILLET_PKG = 5,
	MILLET_HANDSHAKE = 6,
};

enum millet_type { MILLET_REGISTER = 1, MILLET_EVENT, MILLET_COMMAND };
enum millet_watch { MILLET_ADD = 1, MILLET_DEL, MILLET_CLEAR };

struct millet_request {
	u32 owner;
	u32 type;
	u64 src;
	u64 dst;
	u64 reserved[6];
	s32 value;
	s32 uid;
};

struct millet_report {
	u32 owner;
	u32 monitor;
	u32 type;
	u32 reserved;
	u64 src;
	u64 dst;
	u32 uid;
	u32 pad;
	u64 sec;
	u64 nsec;
	u64 pri[6];
	union {
		struct {
			u64 unused;
			s32 pid;
			s32 tid;
			u32 reason;
		} status;
		struct {
			u64 unused[2];
			u32 uid;
			s32 pid;
			s32 tid;
			s32 target;
			u32 oneway;
			u32 code;
		} txn;
		struct {
			u64 unused[2];
			s32 pid;
			u32 reason;
		} sig;
		u32 package_uid;
	};
};

static inline bool millet_valid_request(const struct millet_request *req,
					bool monitor)
{
	if (req->src != MILLET_FROM_USER || req->dst != MILLET_FROM_KERNEL)
		return false;
	if (monitor)
		return req->type == MILLET_REGISTER &&
			(req->owner == MILLET_SIG || req->owner == MILLET_BINDER ||
			 req->owner == MILLET_PKG);
	if (req->type != MILLET_COMMAND)
		return false;

	switch (req->owner) {
	case MILLET_HANDSHAKE:
		return true;
	case MILLET_QUERY:
		return req->value >= MILLET_FIRST_APP;
	case MILLET_PKG:
		if (req->value == MILLET_CLEAR)
			return req->uid == 0;
		return (req->value == MILLET_ADD || req->value == MILLET_DEL) &&
			req->uid >= MILLET_FIRST_APP;
	default:
		return false;
	}
}
#endif
