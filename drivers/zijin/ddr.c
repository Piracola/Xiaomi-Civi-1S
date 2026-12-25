// SPDX-License-Identifier: GPL-2.0-only
/* Read-only K9E DDR attributes and standard UFS descriptor summaries. */
#include <linux/device.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/soc/qcom/smem.h>
#include <linux/string.h>
#include <linux/zijin_ufs.h>
#include "compat.h"
#include "ram_capacity.h"
#include "ufs_info.h"

static struct class *memory_class;
static struct device *memory_device;
static struct proc_dir_entry *mv_entry;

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

static ssize_t dump_health_desc_show(struct device *dev,
				     struct device_attribute *attr, char *buf)
{
	struct zijin_ufs_info info;
	int ret = zijin_ufs_read_info(ZIJIN_UFS_HEALTH, &info);

	if (ret)
		return ret;
	return zijin_format_ufs(buf, PAGE_SIZE, info.desc, 5,
				zijin_health_fields, ARRAY_SIZE(zijin_health_fields));
}
static DEVICE_ATTR_RO(dump_health_desc);

static ssize_t dump_device_desc_show(struct device *dev,
				     struct device_attribute *attr, char *buf)
{
	struct zijin_ufs_info info;
	int ret = zijin_ufs_read_info(ZIJIN_UFS_DEVICE, &info);

	if (ret)
		return ret;
	return zijin_format_ufs(buf, PAGE_SIZE, info.desc, sizeof(info.desc),
				zijin_device_fields, ARRAY_SIZE(zijin_device_fields));
}
static DEVICE_ATTR_RO(dump_device_desc);

static ssize_t show_hba_show(struct device *dev,
			     struct device_attribute *attr, char *buf)
{
	struct zijin_ufs_info info;
	const struct zijin_ufs_status *s = &info.status;
	int count = 0, ret = zijin_ufs_read_info(ZIJIN_UFS_STATUS, &info);

	if (ret)
		return ret;

#define HBA_HEX(field) \
	count += sysfs_emit_at(buf, count, "hba->" #field " = 0x%x\n", s->field)
#define HBA_DEC(field) \
	count += sysfs_emit_at(buf, count, "hba->" #field " = %d\n", (int)s->field)
#define UFS_COUNT(field) \
	count += sysfs_emit_at(buf, count, #field " = %d\n", (int)s->field)
	HBA_HEX(outstanding_tasks);
	HBA_HEX(outstanding_reqs);
	HBA_HEX(capabilities);
	HBA_DEC(nutrs);
	HBA_DEC(nutmrs);
	HBA_HEX(ufs_version);
	HBA_HEX(irq);
	HBA_DEC(auto_bkops_enabled);
	HBA_HEX(ufshcd_state);
	count += sysfs_emit_at(buf, count, "hba->clk_gating.state = 0x%x\n",
			       s->clk_state);
	HBA_HEX(eh_flags);
	HBA_HEX(intr_mask);
	HBA_HEX(ee_ctrl_mask);
	HBA_HEX(errors);
	HBA_HEX(uic_error);
	HBA_HEX(saved_err);
	HBA_HEX(saved_uic_err);
	UFS_COUNT(power_mode_change_cnt);
	UFS_COUNT(hibern8_exit_cnt);
	UFS_COUNT(pa_err_cnt_total);
	UFS_COUNT(pa_lane_0_err_cnt);
	UFS_COUNT(pa_lane_1_err_cnt);
	UFS_COUNT(pa_line_reset_err_cnt);
	UFS_COUNT(dl_err_cnt_total);
	UFS_COUNT(dl_nac_received_err_cnt);
	UFS_COUNT(dl_tcx_replay_timer_expired_err_cnt);
	UFS_COUNT(dl_afcx_request_timer_expired_err_cnt);
	UFS_COUNT(dl_fcx_protection_timer_expired_err_cnt);
	UFS_COUNT(dl_crc_err_cnt);
	UFS_COUNT(dll_rx_buffer_overflow_err_cnt);
	UFS_COUNT(dl_max_frame_length_exceeded_err_cnt);
	UFS_COUNT(dl_wrong_sequence_number_err_cnt);
	UFS_COUNT(dl_afc_frame_syntax_err_cnt);
	UFS_COUNT(dl_nac_frame_syntax_err_cnt);
	UFS_COUNT(dl_eof_syntax_err_cnt);
	UFS_COUNT(dl_frame_syntax_err_cnt);
	UFS_COUNT(dl_bad_ctrl_symbol_type_err_cnt);
	UFS_COUNT(dl_pa_init_err_cnt);
	UFS_COUNT(dl_pa_error_ind_received);
	UFS_COUNT(dme_err_cnt);
#undef UFS_COUNT
#undef HBA_DEC
#undef HBA_HEX
	return count;
}
static DEVICE_ATTR_RO(show_hba);

static ssize_t err_state_show(struct device *dev,
			      struct device_attribute *attr, char *buf)
{
	struct zijin_ufs_info info;
	int ret = zijin_ufs_read_info(ZIJIN_UFS_STATUS, &info);

	if (ret)
		return ret;
	return sysfs_emit(buf, "%llu\n", (unsigned long long)info.status.error_count);
}
static DEVICE_ATTR_RO(err_state);

static ssize_t err_reason_show(struct device *dev,
			       struct device_attribute *attr, char *buf)
{
	struct zijin_ufs_info info;
	int count = 0, ret = zijin_ufs_read_info(ZIJIN_UFS_STATUS, &info);
	unsigned int i;

	if (ret)
		return ret;
	for (i = 0; i < ZIJIN_UFS_ERROR_DEPTH && i < info.status.error_count; i++)
		count += sysfs_emit_at(buf, count, "%s", info.status.reasons[i]);
	return count;
}
static DEVICE_ATTR_RO(err_reason);

static struct attribute *ufs_attrs[] = {
	&dev_attr_dump_health_desc.attr, &dev_attr_dump_device_desc.attr,
	&dev_attr_show_hba.attr, &dev_attr_err_state.attr,
	&dev_attr_err_reason.attr, NULL,
};

static const struct attribute_group ufs_group = {
	.name = "ufshcd0",
	.attrs = ufs_attrs,
};

static const struct attribute_group *memory_groups[] = {
	&ddr_group, &ufs_group, NULL,
};

static int mv_show(struct seq_file *m, void *unused)
{
	struct zijin_ufs_info info;
	int id, gib, density, ret;
	unsigned int vendor;

	id = read_ddr_id();
	if (id < 0)
		return id;
	gib = zijin_dram_gib(zijin_ram_bytes());
	if (gib < 0)
		return gib;
	ret = zijin_ufs_read_info(ZIJIN_UFS_SUMMARY, &info);
	if (ret)
		return ret;
	density = zijin_ufs_density(info.sectors);
	if (density < 0)
		return density;
	vendor = (info.desc[0x18] << 8) | info.desc[0x19];
	seq_printf(m, "D: 0x%02x %d\n", id, gib);
	seq_printf(m, "U: 0x%04x %d %s %s\n", vendor, density,
		   info.model, info.revision);
	return 0;
}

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
	mv_entry = proc_create_single("mv", 0444, NULL, mv_show);
	if (!mv_entry) {
		device_unregister(memory_device);
		class_destroy(memory_class);
		return -ENOMEM;
	}
	return 0;
}

static void __exit zijin_memory_exit(void)
{
	proc_remove(mv_entry);
	device_unregister(memory_device);
	class_destroy(memory_class);
}

module_init(zijin_memory_init);
module_exit(zijin_memory_exit);
MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("Zijin DDR and UFS information");
