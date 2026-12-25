/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef ZIJIN_UFS_INFO_H
#define ZIJIN_UFS_INFO_H

#ifdef __KERNEL__
#include <linux/errno.h>
#include <linux/kernel.h>
#else
#include <errno.h>
#include <stdio.h>
#endif

/* Public K9E field order, also used by MiCode's mi_ufs_info.c. */
struct zijin_ufs_field {
	const char *name;
	unsigned char offset;
	unsigned char width;
};

static const struct zijin_ufs_field zijin_health_fields[] = {
	{ "bLength", 0x00, 1 },
	{ "bDescriptorType", 0x01, 1 },
	{ "bPreEOLInfo", 0x02, 1 },
	{ "bDeviceLifeTimeEstA", 0x03, 1 },
	{ "bDeviceLifeTimeEstB", 0x04, 1 },
};

static const struct zijin_ufs_field zijin_device_fields[] = {
	{ "bLength", 0x00, 1 },
	{ "bDescriptorType", 0x01, 1 },
	{ "bDevice", 0x02, 1 },
	{ "bDeviceClass", 0x03, 1 },
	{ "bDeviceSubClass", 0x04, 1 },
	{ "bProtocol", 0x05, 1 },
	{ "bNumberLU", 0x06, 1 },
	{ "bNumberWLU", 0x07, 1 },
	{ "bBootEnable", 0x08, 1 },
	{ "bDescrAccessEn", 0x09, 1 },
	{ "bInitPowerMode", 0x0a, 1 },
	{ "bHighPriorityLUN", 0x0b, 1 },
	{ "bSecureRemovalType", 0x0c, 1 },
	{ "bSecurityLU", 0x0d, 1 },
	{ "Reserved", 0x0e, 1 },
	{ "bInitActiveICCLevel", 0x0f, 1 },
	{ "wSpecVersion", 0x10, 2 },
	{ "wManufactureDate", 0x12, 2 },
	{ "iManufactureName", 0x14, 1 },
	{ "iProductName", 0x15, 1 },
	/* Index in the descriptor table only. Never read its string. */
	{ "iSerialNumber", 0x16, 1 },
	{ "iOemID", 0x17, 1 },
	{ "wManufactureID", 0x18, 2 },
	{ "bUD0BaseOffset", 0x1a, 1 },
	{ "bUDConfigPLength", 0x1b, 1 },
	{ "bDeviceRTTCap", 0x1c, 1 },
	{ "wPeriodicRTCUpdate", 0x1d, 2 },
	{ "bUFSFeaturesSupport", 0x1f, 1 },
	{ "bFFUTimeout", 0x20, 1 },
	{ "bQueueDepth", 0x21, 1 },
	{ "wDeviceVersion", 0x22, 2 },
	{ "bNumSecureWpArea", 0x24, 1 },
	{ "dPSAMaxDataSize", 0x25, 4 },
	{ "bPSAStateTimeout", 0x29, 1 },
	{ "iProductRevisionLevel", 0x2a, 1 },
};

/* 'size' is the validated prefix, not necessarily the whole descriptor. */
static inline int zijin_format_ufs(char *buf, size_t capacity,
				   const unsigned char *desc, size_t size,
				   const struct zijin_ufs_field *fields, size_t n)
{
	size_t i, used = 0;

	if (!buf || !desc || !fields || !n || !size)
		return -EINVAL;
	for (i = 0; i < n; i++) {
		const struct zijin_ufs_field *f = &fields[i];
		unsigned int value = 0, j;
		int len;

		if (!f->width || f->width > sizeof(value) ||
		    f->offset + f->width > size ||
		    f->offset + f->width > desc[0])
			return -EINVAL;
		for (j = 0; j < f->width; j++)
			value = (value << 8) | desc[f->offset + j];
		len = snprintf(buf + used, capacity - used,
			       "Device Descriptor[Byte offset 0x%x]: %s = 0x%x\n",
			       f->offset, f->name, value);
		if (len < 0)
			return len;
		if ((size_t)len >= capacity - used)
			return -ENOSPC;
		used += len;
	}
	return used;
}

/* qTotalRawDeviceCapacity counts 512-byte sectors. Report the MiCode bin. */
static inline int zijin_ufs_density(unsigned long long sectors)
{
	unsigned long long gib = sectors >> 21;
	int bin;

	if (gib <= 16 || gib > 1024)
		return -ERANGE;
	for (bin = 32; bin < 1024 && gib > (unsigned int)bin; bin <<= 1)
		;
	return bin;
}

#endif
