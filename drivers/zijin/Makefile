# SPDX-License-Identifier: GPL-2.0-only
# Only included by the isolated zijin compatibility build.
obj-y += ram_capacity.o
obj-$(CONFIG_ZIJIN_MILLET) += millet.o
obj-$(CONFIG_ZIJIN_K8_CHARGER) += k8_capacity.o
obj-m += cameralog.o mi_cnss_statistic.o mi_memory.o
cameralog-y := cam_log.o
mi_cnss_statistic-y := cnss.o
mi_memory-y := ddr.o

# Compile the pinned, unmodified network collector separately.
ifeq ($(ZIJIN_SLA_CHECK),1)
obj-m += sla.o
sla-y := stats.o
endif

# The MiCode sources are pinned in micode.sha256 and staged only by CI.
ifeq ($(ZIJIN_MICODE_CHECK),1)
obj-$(CONFIG_HID_AKSYS_QRD) += hid-aksys.o
obj-$(CONFIG_USB_F_DTP) += usb_f_dtp.o usbdtp.o
usb_f_dtp-y := f_dtp.o
CFLAGS_f_dtp.o += -I$(srctree)/drivers/usb/gadget -I$(srctree)/drivers/usb/gadget/udc
ifeq ($(CONFIG_POWER_RESET_MSM),y)
obj-m += bootinfo.o
CFLAGS_bootinfo.o += -include $(srctree)/drivers/zijin/bootinfoconf.h -Werror=unused-result
endif
obj-m += fragmentize.o
fragmentize-y := fragmentize_main.o
endif
