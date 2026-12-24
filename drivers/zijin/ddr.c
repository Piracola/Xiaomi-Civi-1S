// SPDX-License-Identifier: GPL-2.0-only
/* Read-only K9E DDR attributes. No UFS command or serial-number access. */
#include <linux/device.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/soc/qcom/smem.h>
#include <linux/string.h>
#include "compat.h"
#include "ram_capacity.h"

static struct class *memory_class;
static struct device *memory_device;

static int read_ddr_id(void)
{
	size_t size = 0;
	const unsigned char *data;

	data = qcom_smem_get(QCOM_SMEM_HOST_ANY, ZIJIN_SMEM_ITEM, &size);
	if (IS_ERR(data))
		return PTR_ERR(data);
	return zijin_dram_id(data, size);
}

static ssize_t ddr_size_show(struct device *dev, struct device_attribute *attr,
			     char *buf)
{
	int gib = zijin_dram_gib(zijin_ram_bytes());

	if (gib < 0)
		return gib;
	return sysfs_emit(buf, "%d\n", gib);
}
static DEVICE_ATTR_RO(ddr_size);

static ssize_t ddr_id_show(struct device *dev, struct device_attribute *attr,
			   char *buf)
{
	int id = read_ddr_id();

	if (id < 0)
		return id;
	return sysfs_emit(buf, "0x%02x\n", id);
}
static DEVICE_ATTR_RO(ddr_id);

static ssize_t ddr_vendor_show(struct device *dev, struct device_attribute *attr,
			       char *buf)
{
	int id = read_ddr_id();

	if (id < 0)
		return id;
	return sysfs_emit(buf, "%s\n", zijin_dram_vendor(id));
}
static DEVICE_ATTR_RO(ddr_vendor);

static struct attribute *ddr_attrs[] = {
	&dev_attr_ddr_size.attr, &dev_attr_ddr_id.attr, &dev_attr_ddr_vendor.attr,
	NULL,
};

static const struct attribute_group ddr_group = {
	.name = "ddr",
	.attrs = ddr_attrs,
};

static const struct attribute_group *memory_groups[] = { &ddr_group, NULL };

static int __init zijin_memory_init(void)
{
	memory_class = class_create(THIS_MODULE, "mi_memory");
	if (IS_ERR(memory_class))
		return PTR_ERR(memory_class);
	memory_device = device_create_with_groups(memory_class, NULL, 0, NULL,
						  memory_groups, "mi_memory_device");
	if (IS_ERR(memory_device)) {
		class_destroy(memory_class);
		return PTR_ERR(memory_device);
	}
	return 0;
}

static void __exit zijin_memory_exit(void)
{
	device_unregister(memory_device);
	class_destroy(memory_class);
}

module_init(zijin_memory_init);
module_exit(zijin_memory_exit);
MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("Zijin DDR information (DDR only)");
