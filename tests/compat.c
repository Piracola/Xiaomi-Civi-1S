// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "../drivers/zijin/compat.h"

static void test_ddr(void)
{
	unsigned char smem[69] = {0};
	const unsigned long long gib = 1ULL << 30;

	smem[68] = 0x06;
	assert(ZIJIN_SMEM_ITEM == 135);
	assert(zijin_dram_id(NULL, 69) == -ENODATA);
	assert(zijin_dram_id(smem, 68) == -ENODATA);
	assert(zijin_dram_id(smem, 69) == 0x06);
	assert(!strcmp(zijin_dram_vendor(0x06), "HYNIX"));
	assert(!strcmp(zijin_dram_vendor(0xff), "MICRON"));
	assert(!strcmp(zijin_dram_vendor(0x17), "UNKNOWN"));
	assert(zijin_dram_gib(0) == -ERANGE);
	assert(zijin_dram_gib(gib) == -ERANGE);
	assert(zijin_dram_gib(6 * gib) == 6);
	assert(zijin_dram_gib(6 * gib + 1) == 8);
	assert(zijin_dram_gib(8 * gib - 1) == 8);
	assert(zijin_dram_gib(8 * gib) == 8);
	assert(zijin_dram_gib(11 * gib) == 12);
	assert(zijin_dram_gib(12 * gib) == 12);
	assert(zijin_dram_gib(18 * gib + 1) == -ERANGE);
}

static void test_camlog(void)
{
	char src[1024], dst[1025];

	memset(src, 'x', sizeof(src));
	memset(dst, 'z', sizeof(dst));
	assert(camlog_pack(dst, "", 0) == 0);
	assert(camlog_pack(dst, "abc\0ignored", 11) == 4);
	assert(!memcmp(dst, "abc\nz", 5));
	assert(camlog_pack(dst, src, 1023) == 1024);
	assert(!memcmp(dst, src, 1023));
	assert(dst[1023] == '\n' && dst[1024] == 'z');
	assert(camlog_pack(dst, src, 1024) == -EMSGSIZE);
	assert(dst[1023] == '\n' && dst[1024] == 'z');
}

int main(void)
{
	test_ddr();
	test_camlog();
	puts("DDR and camlog checks passed");
	return 0;
}
