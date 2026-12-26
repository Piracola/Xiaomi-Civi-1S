// SPDX-License-Identifier: GPL-2.0-only
/* K9E battery presentation for HyperOS. No policy or GLINK writes. */
#include <linux/device.h>
#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/power_supply.h>

static unsigned int k8_mode = 1;

static ssize_t power_mode_show(struct class *class, struct class_attribute *attr,
			       char *buf)
{
	return sysfs_emit(buf, "%u\n", READ_ONCE(k8_mode));
}

static ssize_t power_mode_store(struct class *class, struct class_attribute *attr,
				const char *buf, size_t count)
{
	unsigned int mode;
	int ret;

	ret = kstrtouint(buf, 10, &mode);
	if (ret)
		return ret;
	if (mode > 4)
		return -ERANGE;
	WRITE_ONCE(k8_mode, mode);
	return count;
}

static struct class_attribute class_attr_power_mode =
	__ATTR(power_mode, 0664, power_mode_show, power_mode_store);

static struct attribute *k8_power_class_attrs[] = {
	&class_attr_power_mode.attr,
	NULL,
};
ATTRIBUTE_GROUPS(k8_power_class);

static struct class k8_power_class = {
	.name = "power_debug",
	.owner = THIS_MODULE,
	.class_groups = k8_power_class_groups,
};

/* Expose the class early so init can set ownership even if probe defers. */
static int __init k8_power_init(void)
{
	return class_register(&k8_power_class);
}
subsys_initcall(k8_power_init);

/* Both sysfs reads and uevents use this path. Kernel consumers never do. */
int k8_supply_property(struct power_supply *psy, enum power_supply_property psp,
		       union power_supply_propval *val)
{
	unsigned int mode, percent;
	int raw;

	if (psp != POWER_SUPPLY_PROP_CAPACITY ||
	    !psy->desc->get_capacity_hundredths)
		return power_supply_get_property(psy, psp, val);

	/* Same lifetime gate as power_supply_get_property(). */
	if (atomic_read(&psy->use_cnt) <= 0)
		return psy->initialized ? -ENODEV : -EAGAIN;

	raw = psy->desc->get_capacity_hundredths(psy);
	if (raw < 0)
		return raw;
	if (raw > 10000)
		return -ENODATA;

	percent = raw / 100;
	mode = READ_ONCE(k8_mode);
	if (mode >= 2 && mode <= 4) {
		if (percent <= 20)
			percent = DIV_ROUND_UP(percent * 100, 80);
		else
			percent = 25 + DIV_ROUND_UP((percent - 20) * 100, 107);
	}
	val->intval = min(percent, 100U);
	return 0;
}
