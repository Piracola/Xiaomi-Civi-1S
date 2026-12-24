# SPDX-License-Identifier: GPL-2.0-only
# Only included by the isolated zijin compatibility build.
obj-y += ram_capacity.o
obj-m += cameralog.o mi_cnss_statistic.o mi_memory.o
cameralog-y := cam_log.o
mi_cnss_statistic-y := cnss.o
mi_memory-y := ddr.o

# Compile the pinned, unmodified network collector separately.
ifeq ($(ZIJIN_SLA_CHECK),1)
obj-m += sla.o
sla-y := stats.o
endif
