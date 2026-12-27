# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the actual helper and thermal code. All machine actions are counters."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from display_thermal import extract


def functions(root):
    umh = (root / "kernel/umh.c").read_text()
    reboot = (root / "kernel/reboot.c").read_text()
    thermal = (root / "drivers/thermal/thermal_core.c").read_text()
    for prefix in ("struct subprocess_info *call_usermodehelper_setup",
                   "int call_usermodehelper_exec", "int call_usermodehelper"):
        yield extract(umh, "^" + prefix.replace("*", r"\*") + r"\(.*?^\}")
    yield extract(reboot, r"^char poweroff_cmd\[.*?^EXPORT_SYMBOL_GPL\(orderly_poweroff\);")
    yield extract(thermal, r"^static void thermal_emergency_poweroff_func\(.*?"
                           r"^static void handle_critical_trips\(.*?^\}")


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct work_struct { void (*fn)(struct work_struct *); };
struct completion { int done; };
struct cred;
typedef int gfp_t;
struct subprocess_info {
    struct work_struct work;
    const char *path;
    char **argv, **envp;
    int (*init)(struct subprocess_info *, struct cred *);
    void (*cleanup)(struct subprocess_info *);
    void *data;
    int retval, wait;
    struct completion *complete;
};
enum { GFP_KERNEL, GFP_ATOMIC, UMH_NO_WAIT=0, UMH_WAIT_EXEC=1, UMH_KILLABLE=4 };
static int usermodehelper_disabled, helper_depth, exec_error, executed;
static int syncs, poweroffs, restarts, emergency_restarts, queued, backup, warnings;
static bool power_off_triggered;
static int poweroff_lock;
#define POWEROFF_CMD_PATH_LEN 256
#define DECLARE_COMPLETION_ONSTACK(name) struct completion name = {0}
#define INIT_WORK(work, f) ((work)->fn = NULL)
#define DECLARE_WORK(w, f) struct work_struct w = {f}
#define DECLARE_DELAYED_WORK(w, f) DECLARE_WORK(w, f)
#define EXPORT_SYMBOL_GPL(name)
#define kzalloc(size, flags) calloc(1, size)
#define helper_lock() assert(!helper_depth++)
#define helper_unlock() assert(!--helper_depth)
#define call_usermodehelper_freeinfo(p) free(p)
#define xchg(ptr, v) (*(ptr))
#define wait_for_completion_killable(c) 0
#define wait_for_completion(c) assert((c)->done)
#define queue_work(q, w) do { \
    assert(helper_depth && sub_info->path[0] && sub_info->wait==UMH_WAIT_EXEC); \
    ++executed; sub_info->retval=exec_error; sub_info->complete->done=1; \
} while (0)
static char **argv_split(int flags, const char *cmd, int *argc)
{
    static char *args[2];
    args[0] = (char *)cmd;
    return args;
}
#define argv_free(args) ((void)0)
#define pr_warn(...) (++warnings)
#define emergency_sync() (++syncs)
#define kernel_power_off() (++poweroffs)
#define kernel_restart(cmd) (++restarts)
#define emergency_restart() (++emergency_restarts)
#define WARN(cond, ...) (++warnings)
#define dev_emerg(dev, ...) ((void)0)
#define mutex_lock(p) assert(!(*(p))++)
#define mutex_unlock(p) assert(!--(*(p)))
#define msecs_to_jiffies(ms) (ms)
#define CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS 10000
#define schedule_delayed_work(w, ms) do { \
    assert((w)->fn && (ms)==10000 && !queued && poweroff_lock); ++backup; \
} while (0)
#define schedule_work(w) do { assert((w)->fn && backup==1 && poweroff_lock); ++queued; } while (0)
enum thermal_trip_type { THERMAL_TRIP_HOT, THERMAL_TRIP_CRITICAL };
struct thermal_zone_device;
struct ops {
    int (*get_trip_temp)(struct thermal_zone_device *, int, int *);
    void (*notify)(struct thermal_zone_device *, int, enum thermal_trip_type);
};
struct thermal_zone_device { int temperature; struct ops *ops; };
static int temp(struct thermal_zone_device *tz, int trip, int *t)
{
    *t=100000;
    return 0;
}
"""

CHECK = r"""
int main(void)
{
    struct ops ops={.get_trip_temp=temp};
    struct thermal_zone_device tz={.temperature=99999,.ops=&ops};
    assert(!__orderly_poweroff(false));
    assert(!syncs && !poweroffs && executed==!EMPTY);
    assert(!__orderly_reboot() && !restarts);
    assert(executed==2*!EMPTY && !helper_depth);

    usermodehelper_disabled=1;
    assert(__orderly_poweroff(false)==-EBUSY);
    assert(!syncs && !poweroffs && !helper_depth);
    assert(__orderly_poweroff(true)==-EBUSY);
    assert(syncs==1 && poweroffs==1 && !helper_depth);
    usermodehelper_disabled=0;
    if (!EMPTY) {
        exec_error=-EIO;
        assert(__orderly_poweroff(true)==-EIO);
        assert(syncs==2 && poweroffs==2);
        exec_error=0;
    }
    syncs=poweroffs=executed=warnings=0;
    handle_critical_trips(&tz,0,THERMAL_TRIP_CRITICAL);
    assert(!queued && !backup);
    tz.temperature=100000;
    handle_critical_trips(&tz,0,THERMAL_TRIP_HOT);
    assert(!queued && !backup);
    handle_critical_trips(&tz,0,THERMAL_TRIP_CRITICAL);
    handle_critical_trips(&tz,0,THERMAL_TRIP_CRITICAL);
    assert(queued==1 && backup==1 && !poweroff_lock && !poweroffs && !executed);
    poweroff_work.fn(&poweroff_work);
    printf("empty=%d launched=%d sync=%d immediate=%d delayed=%d\n",
           EMPTY, executed, syncs, poweroffs, backup);
    fflush(stdout);
    assert(executed==!EMPTY && poweroffs==EMPTY && syncs==EMPTY && warnings==EMPTY);
    assert(!emergency_restarts && !restarts && !helper_depth);
    /* Simulate a machine still running when the backup expires. */
    thermal_emergency_poweroff_work.fn(&thermal_emergency_poweroff_work);
    assert(poweroffs==EMPTY+1 && emergency_restarts==1 && !restarts);
    return 0;
}
"""


def main(root):
    source = MODEL + "\n".join(functions(root)) + CHECK
    with tempfile.TemporaryDirectory() as temp:
        exe = Path(temp) / "shutdown-test"
        for path in ("", "/system/bin/test-helper", None):
            opts = [f"-DEMPTY={int(path == '')}"]
            if path is not None:
                opts += ["-DCONFIG_STATIC_USERMODEHELPER=1",
                         f'-DCONFIG_STATIC_USERMODEHELPER_PATH="{path}"']
            subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-Wall",
                            "-Wextra", "-Werror", "-Wno-unused-parameter", *opts,
                            "-x", "c", "-", "-o", exe], cwd=temp, input=source,
                           text=True, check=True)
            subprocess.run([exe], cwd=temp, check=True, timeout=10)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
