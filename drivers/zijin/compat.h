/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef ZIJIN_COMPAT_H
#define ZIJIN_COMPAT_H

#ifdef __KERNEL__
#include <linux/errno.h>
#include <linux/string.h>
#else
#include <errno.h>
#include <string.h>
#endif

#define ZIJIN_SMEM_ITEM 135
#define ZIJIN_DDR_OFFSET 0x44
#define CAMLOG_MAX_TEXT 1023

static inline int zijin_dram_id(const unsigned char *data, size_t size)
{
	if (!data || size <= ZIJIN_DDR_OFFSET)
		return -ENODATA;
	return data[ZIJIN_DDR_OFFSET];
}

static inline const char *zijin_dram_vendor(int id)
{
	switch (id) {
	case 0x01: return "SAMSUNG";
	case 0x03: return "ELPIDA";
	case 0x05: return "NANYA";
	case 0x06: return "HYNIX";
	case 0x0e: return "INTEL";
	case 0xff: return "MICRON";
	default: return "UNKNOWN";
	}
}

static inline int zijin_dram_gib(unsigned long long bytes)
{
	static const unsigned char bins[] = { 2, 3, 4, 6, 8, 10, 12, 16, 18 };
	size_t i;

	if (bytes <= (1ULL << 30))
		return -ERANGE;
	for (i = 0; i < sizeof(bins) / sizeof(bins[0]); i++)
		if (bytes <= ((unsigned long long)bins[i] << 30))
			return bins[i];
	return -ERANGE;
}

/* A write replaces the previous text. Keep one byte for the newline. */
static inline int camlog_pack(char *dest, const char *src, size_t size)
{
	size_t len;

	if (size > CAMLOG_MAX_TEXT)
		return -EMSGSIZE;
	len = strnlen(src, size);
	if (!len)
		return 0;
	memcpy(dest, src, len);
	dest[len] = '\n';
	return len + 1;
}
#endif
