# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the applied UFS diagnostics with mocked descriptors and PM transitions."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from display_thermal import extract


def sources(root):
    ufs = root / "drivers/scsi/ufs"
    core = (ufs / "ufshcd.c").read_text()
    spec = (ufs / "ufs.h").read_text()
    sdev = (root / "include/scsi/scsi_device.h").read_text()
    host = (root / "include/scsi/scsi_host.h").read_text()
    yield PRELUDE
    yield extract((root / "include/linux/zijin_ufs.h").read_text(),
                  r"^enum zijin_ufs_page .*?^struct zijin_ufs_info .*?^\};")
    yield extract(sdev, r"^enum scsi_device_state .*?^\};")
    yield extract(host, r"^enum scsi_host_state .*?^\};")
    for name in ("desc_idn", "device_desc_param", "geometry_desc_param",
                 "health_desc_param", "query_opcode"):
        yield extract(spec, rf"^enum {name} .*?^\}};")
    for name in ("QUERY_DESC_MAX_SIZE", "QUERY_DESC_HDR_SIZE"):
        yield extract(spec, rf"^#define {name}\s+\d+")
    yield extract(core, r"^enum \{\n\s*UFSHCD_STATE_RESET,.*?^\};")
    yield MODEL
    yield extract(host, r"^static inline int scsi_host_in_recovery\(.*?^\}")
    yield extract(sdev, r"^static inline int scsi_device_online\(.*?^\}")
    yield extract((root / "lib/string.c").read_text(), r"^char \*skip_spaces\(.*?^\}")
    yield extract(core, r"^static bool zijin_ufs_ready\(.*?^static int zijin_collect_info\(.*?^\}")
    yield extract(core, r"^int zijin_ufs_read_info\(.*?^\}")
    yield CHECK


PRELUDE = r"""
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
"""

MODEL = r"""
struct scsi_device { enum scsi_device_state sdev_state; };
struct Scsi_Host { int host_lock; enum scsi_host_state shost_state; bool tmf_in_progress; };
struct ufs_hba {
    struct Scsi_Host *host;
    int is_powered, is_sys_suspended, shutdown, ufshcd_state, eh, pm_op_in_progress;
};
struct device_driver { const char *name; };
struct device { struct device_driver *driver; };
struct platform_device { struct device dev; };
struct device_node { int refs; };
static struct scsi_device lu = {SDEV_RUNNING};
static struct Scsi_Host host = {.shost_state=SHOST_RUNNING};
static struct ufs_hba ctrl = {.host=&host, .is_powered=1, .ufshcd_state=UFSHCD_STATE_OPERATIONAL};
static struct device_driver drv = {"ufshcd-qcom"};
static struct platform_device platform = {{&drv}};
static struct device_node node;
static int devrefs, devlock, lurefs, usage, wakes, reads, sync_puts, noidle, snapshots, labels;
enum fault { NONE, PM_FAIL, CANCEL_AFTER_WAKE, EH_AFTER_DEVICE, BLOCK_AFTER_GEOMETRY,
             RECOVERY_AFTER_MODEL, BLANK_MODEL, BLANK_REV, SERIAL_ALIAS, SHORT, REJECT };
static enum fault fault;
#define READ_ONCE(x) (x)
#define SD_ASCII_STD true
#define ufshcd_is_shutdown_ongoing(h) ((h)->shutdown)
#define ufshcd_eh_in_progress(h) ((h)->eh)
#define spin_lock_irqsave(l,f) do { (f)=1; assert(devlock && !(l)++); } while (0)
#define spin_unlock_irqrestore(l,f) assert((f) && !--(l))
#define of_find_node_by_path(path) (++node.refs,&node)
#define of_device_is_compatible(np,compat) ((np)==&node)
#define of_find_device_by_node(np) (++devrefs,&platform)
#define of_node_put(np) assert(!--(np)->refs)
#define device_lock(d) assert((d)==&platform.dev && devrefs && !devlock++)
#define device_unlock(dev) assert(!usage && !lurefs && !--devlock)
#define put_device(dev) assert(!devlock && !--devrefs)
#define dev_get_drvdata(dev) (&ctrl)
#define scsi_device_lookup(h,c,t,l) (assert((h)==&host && !(c) && !(t) && !(l)),++lurefs,&lu)
#define scsi_device_put(s) assert(!usage && !--lurefs)
#define pm_runtime_put_noidle(dev) do { assert(!--usage && !host.host_lock); ++noidle; } while (0)
#define pm_runtime_put_sync(dev) do { assert(!--usage && !host.host_lock); ++sync_puts; } while (0)
#define zijin_ufs_snapshot(h,s) (++snapshots,0)
#define BUILD_BUG_ON(c) _Static_assert(!(c), #c)
#define kfree(s) do { if (s) { assert(!--labels); free(s); } } while (0)

static int strscpy(char *dst, const char *src, size_t cap)
{
    int n=snprintf(dst,cap,"%s",src);
    return n >= (int)cap ? -E2BIG : n;
}

static u64 get_unaligned_be64(const u8 *p)
{
    u64 val=0;
    for (int i=0; i<8; ++i) val=(val<<8)|p[i];
    return val;
}

static int pm_runtime_get_sync(struct device *dev)
{
    assert(dev==&platform.dev && !host.host_lock && devlock && lurefs && !usage++);
    ++wakes;
    if (fault == CANCEL_AFTER_WAKE) lu.sdev_state=SDEV_CANCEL;
    return fault==PM_FAIL ? -EIO : 1;
}

static int ufshcd_query_descriptor_retry(struct ufs_hba *h, enum query_opcode op,
                                         enum desc_idn id, u8 i, u8 sel, u8 *buf, int *len)
{
    assert(h==&ctrl && usage && !host.host_lock && op==UPIU_QUERY_OPCODE_READ_DESC);
    assert(!i && !sel && *len==QUERY_DESC_MAX_SIZE);
    ++reads;
    if (fault==REJECT) return 1;
    buf[0]=*len=43;
    buf[1]=id;
    if (id==QUERY_DESC_IDN_DEVICE) {
        assert(reads==1);
        buf[0x15]=1; buf[0x16]=3; buf[0x2a]=fault==SERIAL_ALIAS ? 3 : 2;
        if (fault==EH_AFTER_DEVICE) ctrl.eh=1;
    } else if (id==QUERY_DESC_IDN_GEOMETRY) {
        assert(reads==2);
        buf[7]=1; buf[11]=2;
        if (fault==BLOCK_AFTER_GEOMETRY) lu.sdev_state=SDEV_BLOCK;
    } else {
        assert(id==QUERY_DESC_IDN_HEALTH && reads==1);
        if (fault==SHORT) *len=4;
    }
    return 0;
}

static int ufshcd_read_string_desc(struct ufs_hba *h, u8 i, u8 **out, bool ascii)
{
    const char *value;
    assert(h==&ctrl && usage && !host.host_lock && ascii);
    assert((i==1 || i==2) && reads==i+1);
    ++reads;
    if (i==1 && fault==RECOVERY_AFTER_MODEL) host.shost_state=SHOST_RECOVERY;
    value=i==1 ? (fault==BLANK_MODEL ? "   " : " model ") : (fault==BLANK_REV ? "  " : "rev");
    *out=malloc(strlen(value)+1);
    assert(*out && !labels++);
    memcpy(*out,value,strlen(value)+1);
    return (int)strlen(value)+1;
}
"""

CHECK = r"""
static struct zijin_ufs_info info;
static void check(enum zijin_ufs_page page, enum fault f, int rc, int pm, int nr)
{
    fault=f;
    wakes=reads=sync_puts=noidle=snapshots=0;
    assert(zijin_ufs_read_info(page,&info)==rc);
    assert(!node.refs && !devrefs && !devlock && !lurefs && !usage && !host.host_lock && !labels);
    assert(wakes==pm && reads==nr && sync_puts+noidle==pm && noidle==(f==PM_FAIL));
    assert(snapshots==(page==ZIJIN_UFS_STATUS));
    lu.sdev_state=SDEV_RUNNING;
    host.shost_state=SHOST_RUNNING;
    ctrl.eh=ctrl.pm_op_in_progress=0;
}

int main(void)
{
    enum scsi_device_state blocked[]={SDEV_CREATED,SDEV_QUIESCE,SDEV_BLOCK,SDEV_CREATED_BLOCK};
    for (unsigned int i=0; i<sizeof(blocked)/sizeof(*blocked); ++i) {
        lu.sdev_state=blocked[i];
        check(ZIJIN_UFS_HEALTH,NONE,-EBUSY,0,0);
    }
    lu.sdev_state=SDEV_OFFLINE;
    check(ZIJIN_UFS_DEVICE,NONE,-ENODEV,0,0);
    ctrl.ufshcd_state=UFSHCD_STATE_RESET;
    check(ZIJIN_UFS_DEVICE,NONE,-EBUSY,0,0);
    ctrl.ufshcd_state=UFSHCD_STATE_OPERATIONAL;
    host.tmf_in_progress=true;
    check(ZIJIN_UFS_DEVICE,NONE,-EBUSY,0,0);
    host.tmf_in_progress=false;
    ctrl.pm_op_in_progress=1;
    check(ZIJIN_UFS_SUMMARY,NONE,-EBUSY,0,0);
    ctrl.is_sys_suspended=1;
    check(ZIJIN_UFS_DEVICE,NONE,-ENODEV,0,0);
    ctrl.is_sys_suspended=0;
    ctrl.shutdown=1;
    check(ZIJIN_UFS_DEVICE,NONE,-ENODEV,0,0);
    ctrl.shutdown=0;
    platform.dev.driver=NULL;
    check(ZIJIN_UFS_DEVICE,NONE,-ENODEV,0,0);
    platform.dev.driver=&drv;
    ctrl.eh=1;
    check(ZIJIN_UFS_STATUS,NONE,0,0,0);
    check(ZIJIN_UFS_HEALTH,PM_FAIL,-EIO,1,0);
    check(ZIJIN_UFS_HEALTH,SHORT,-EPROTO,1,1);
    check(ZIJIN_UFS_HEALTH,REJECT,-EIO,1,1);
    check(ZIJIN_UFS_HEALTH,NONE,0,1,1);
    check(ZIJIN_UFS_SUMMARY,CANCEL_AFTER_WAKE,-EBUSY,1,0);
    check(ZIJIN_UFS_SUMMARY,EH_AFTER_DEVICE,-EBUSY,1,1);
    check(ZIJIN_UFS_SUMMARY,BLOCK_AFTER_GEOMETRY,-EBUSY,1,2);
    check(ZIJIN_UFS_SUMMARY,RECOVERY_AFTER_MODEL,-EBUSY,1,3);
    check(ZIJIN_UFS_SUMMARY,SERIAL_ALIAS,-ENODATA,1,3);
    check(ZIJIN_UFS_SUMMARY,BLANK_MODEL,-ENODATA,1,3);
    check(ZIJIN_UFS_SUMMARY,BLANK_REV,-ENODATA,1,4);
    check(ZIJIN_UFS_SUMMARY,NONE,0,1,4);
    assert(!strcmp(info.model," model ") && !strcmp(info.revision,"rev"));
    assert(info.sectors==0x100000002ULL);
    printf("UFS diagnostics, PM pairing, interrupted reads and labels passed\n");
    return 0;
}
"""


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        exe = Path(temp) / "ufs-read-test"
        subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-Wall",
                        "-Wextra", "-Werror", "-x", "c", "-", "-o", exe],
                       input="\n".join(sources(Path(sys.argv[1]))), text=True, check=True)
        subprocess.run([exe], check=True, timeout=10)
