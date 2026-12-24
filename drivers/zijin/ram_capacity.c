// SPDX-License-Identifier: GPL-2.0-only
/* Keep the memblock structures private to the kernel. */
#include <linux/export.h>
#include <linux/memblock.h>
#include "ram_capacity.h"

#ifndef CONFIG_ARCH_KEEP_MEMBLOCK
#error "zijin RAM reporting needs persistent memblock data"
#endif

u64 zijin_ram_bytes(void)
{
	return memblock_phys_mem_size();
}
EXPORT_SYMBOL_GPL(zijin_ram_bytes);
