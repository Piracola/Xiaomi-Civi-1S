/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef ZIJIN_CNSS_WOW_H
#define ZIJIN_CNSS_WOW_H

#include <linux/types.h>

extern uint8_t wow_suspend_type;
int cnss_statistic_wow_wakeup(u16 proto_subtype, u16 src_port, u16 target_port);

#endif
