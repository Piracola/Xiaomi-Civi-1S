// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../drivers/zijin/ufs_info.h"

#define COUNT(a) (sizeof(a) / sizeof((a)[0]))

static void test_health(void)
{
	static const unsigned char prefix[] = { 0x25, 9, 1, 0x0a, 0x0b };
	static const char expected[] =
		"Device Descriptor[Byte offset 0x0]: bLength = 0x25\n"
		"Device Descriptor[Byte offset 0x1]: bDescriptorType = 0x9\n"
		"Device Descriptor[Byte offset 0x2]: bPreEOLInfo = 0x1\n"
		"Device Descriptor[Byte offset 0x3]: bDeviceLifeTimeEstA = 0xa\n"
		"Device Descriptor[Byte offset 0x4]: bDeviceLifeTimeEstB = 0xb\n";
	char buf[sizeof(expected) + 1];
	size_t cap;

	for (cap = 0; cap <= sizeof(expected); cap++) {
		int len;

		memset(buf, '#', sizeof(buf));
		len = zijin_format_ufs(buf, cap, prefix, sizeof(prefix),
				       zijin_health_fields, COUNT(zijin_health_fields));
		assert(buf[cap] == '#');
		if (cap < sizeof(expected))
			assert(len == -ENOSPC);
		else {
			assert(len == (int)strlen(expected));
			assert(!strcmp(buf, expected));
		}
	}
}

static void test_device(void)
{
	unsigned char desc[43] = {
		[0] = 0x59, [0x18] = 0x01, [0x19] = 0xce,
		[0x1d] = 0x7a, [0x1e] = 0xbc, [0x25] = 0xfe,
		[0x26] = 0xdc, [0x27] = 0xba, [0x28] = 0x98,
	};
	char buf[4096];
	size_t len, lines = 0;
	int ret;

	assert(COUNT(zijin_device_fields) == 35);
	for (len = 0; len < sizeof(desc); len++) {
		assert(zijin_format_ufs(buf, sizeof(buf), desc, len,
				zijin_device_fields, COUNT(zijin_device_fields)) == -EINVAL);
	}
	ret = zijin_format_ufs(buf, sizeof(buf), desc, sizeof(desc),
				zijin_device_fields, COUNT(zijin_device_fields));
	assert(ret > 0 && (size_t)ret == strlen(buf));
	assert(strstr(buf, "wManufactureID = 0x1ce\n"));
	assert(strstr(buf, "wPeriodicRTCUpdate = 0x7abc\n"));
	assert(strstr(buf, "dPSAMaxDataSize = 0xfedcba98\n"));
	for (len = 0; len < (size_t)ret; len++)
		lines += buf[len] == '\n';
	assert(lines == 35);
	desc[0] = sizeof(desc) - 1;
	assert(zijin_format_ufs(buf, sizeof(buf), desc, sizeof(desc),
				zijin_device_fields, COUNT(zijin_device_fields)) == -EINVAL);
}

static void test_density(void)
{
	const unsigned long long gib = 1ULL << 21;

	assert(zijin_ufs_density(0) == -ERANGE);
	assert(zijin_ufs_density(16 * gib) == -ERANGE);
	assert(zijin_ufs_density(32 * gib) == 32);
	assert(zijin_ufs_density(64 * gib) == 64);
	assert(zijin_ufs_density(65 * gib) == 128);
	assert(zijin_ufs_density(119 * gib) == 128);
	assert(zijin_ufs_density(238 * gib) == 256);
	assert(zijin_ufs_density(1024 * gib) == 1024);
	assert(zijin_ufs_density(1025 * gib) == -ERANGE);
	assert(zijin_ufs_density(~0ULL) == -ERANGE);
}

int main(void)
{
	test_health();
	test_device();
	test_density();
	puts("UFS descriptor and capacity checks passed");
	return 0;
}
