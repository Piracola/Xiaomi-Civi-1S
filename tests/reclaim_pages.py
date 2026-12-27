# SPDX-License-Identifier: GPL-2.0-only
"""Run the vm/reclaim_pages handler against a model, without host reclaim."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from display_thermal import extract


def functions(root):
    scan = (root / "mm/vmscan.c").read_text()
    table = (root / "kernel/sysctl.c").read_text()
    header = (root / "include/linux/compaction.h").read_text()
    sched = (root / "include/linux/sched/mm.h").read_text()
    convert = (root / "lib/kstrtox.c").read_text()
    api = (root / "include/linux/kernel.h").read_text()
    yield extract(convert, r"^const char \*_parse_integer_fixup_radix\(.*?^int kstrtoull\(.*?^\}")
    yield extract(convert, r"^int _kstrtoul\(.*?^\}")
    yield extract(api, r"^static inline int __must_check kstrtoul\(.*?^\}")
    yield extract(sched, r"^static inline unsigned int memalloc_noreclaim_save\(.*?"
                         r"^static inline void memalloc_noreclaim_restore\(.*?^\}")
    yield extract(scan, r"^struct scan_control \{.*?^\};")
    yield extract(scan, r"^static void set_task_reclaim_state\(.*?^\}")
    yield extract(scan, r"^static DEFINE_MUTEX\(vendor_reclaim_lock\);")
    yield extract(header, r"^extern int sysctl_reclaim_pages_handler\(.*?\);")
    vm = extract(table, r"^static struct ctl_table vm_table\[\] = \{.*?^\};")
    yield "static struct ctl_table entries[] = {"
    yield extract(vm, r'^\t\{\s*\.procname\s*=\s*"reclaim_pages",.*?^\t\},')
    yield "};"
    yield "static unsigned long do_try_to_free_pages(struct zonelist *, struct scan_control *);"
    yield extract(scan, r"^static void reclaim_requested_pages\(.*?^\}")
    yield extract(scan, r"^int sysctl_reclaim_pages_handler\(.*?^\}")


MODEL = r"""
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <pthread.h>
#include <stdint.h>
#include <string.h>
#include <sys/types.h>

#define __must_check
#define KSTRTOX_OVERFLOW (1U << 31)
#define unlikely(x) (x)
#define div_u64(a,b) ((a) / (b))
#define WARN_ON_ONCE(x) assert(!(x))
#define DEFINE_MUTEX(name) pthread_mutex_t name = PTHREAD_MUTEX_INITIALIZER
#define mutex_trylock(m) (!pthread_mutex_trylock(m))
#define mutex_unlock(m) assert(!pthread_mutex_unlock(m))

typedef unsigned int gfp_t, nodemask_t;
typedef int8_t s8;
struct ctl_table {
    const char *procname;
    unsigned int mode;
    int (*proc_handler)(struct ctl_table *, int, void *, size_t *, loff_t *);
};
struct reclaim_state { unsigned long reclaimed_slab; };
struct task_struct { struct reclaim_state *reclaim_state; unsigned int flags; };
static _Thread_local struct task_struct task = { NULL, 0x40 };
#define current (&task)
enum { PF_MEMALLOC = 0x800, GFP_HIGHUSER_MOVABLE = 0x123, MAX_NR_ZONES = 3,
       DEF_PRIORITY = 12 };
static struct zonelist { int id; } zones;
static unsigned long managed = 1500000;
static unsigned long totalram_pages(void) { return managed; }
static int numa_node_id(void) { return 2; }
static struct zonelist *node_zonelist(int id, gfp_t mask)
{
    assert(id == 2 && mask == GFP_HIGHUSER_MOVABLE);
    return &zones;
}
static _Thread_local int acquired;
static void fs_reclaim_acquire(gfp_t mask)
{
    assert(!acquired && mask == GFP_HIGHUSER_MOVABLE && task.flags == 0x40);
    acquired = 1;
}
static void fs_reclaim_release(gfp_t mask)
{
    assert(acquired && mask == GFP_HIGHUSER_MOVABLE && task.flags == 0x40);
    assert(!task.reclaim_state);
    acquired = 0;
}
"""

CHECK = r"""
static unsigned long target, result;
static unsigned int calls;
static void request(int write, const char *input, size_t len, loff_t pos, int expected)
{
    size_t count = len;
    loff_t off = pos;
    struct task_struct before = task;
    unsigned int prev = calls;
    int ret = entries[0].proc_handler(entries, write, (void *)input, &count, &off);
    assert(ret == expected && count == len);
    assert(off == (ret ? pos : pos + (loff_t)len) && calls == prev + !ret);
    assert(!acquired && before.flags == task.flags && before.reclaim_state == task.reclaim_state);
}
#define submit(input, err) request(1, input, sizeof(input) - 1, 0, err)
static void *contender(void *unused)
{
    assert(!task.reclaim_state && task.flags == 0x40);
    submit("19", -EBUSY);
    return NULL;
}
static unsigned long do_try_to_free_pages(struct zonelist *list, struct scan_control *sc)
{
    pthread_t thread;
    assert(acquired && list == &zones && task.flags == (PF_MEMALLOC | 0x40));
    assert(task.reclaim_state == &sc->reclaim_state && !sc->reclaim_state.reclaimed_slab);
    assert(sc->nr_to_reclaim == target && !sc->nr_reclaimed && !sc->nr_scanned);
    assert(sc->priority == DEF_PRIORITY && sc->reclaim_idx == MAX_NR_ZONES - 1);
    assert(sc->gfp_mask == GFP_HIGHUSER_MOVABLE && !sc->order && !sc->hibernation_mode);
    assert(!sc->target_mem_cgroup && !sc->nodemask && !sc->target_vma);
    assert(sc->may_writepage && sc->may_unmap && sc->may_swap);
    ++calls;
    assert(!pthread_create(&thread, NULL, contender, NULL));
    assert(!pthread_join(thread, NULL));
    assert(sc->nr_to_reclaim == target);
    sc->nr_reclaimed = result;
    return result;
}

int main(void)
{
    struct reclaim_state previous = { 5 };
    const char bare[] = { '1', '2', '3', '4' };
    assert(!strcmp(entries[0].procname, "reclaim_pages") && entries[0].mode == 0200);
    target = 123;
    result = 32;
    request(1, bare, 3, 0, 0);
    request(0, "1", 1, 0, -EPERM);
    request(1, "1", 1, 1, -EINVAL);
    submit("", -EINVAL);
    submit("0", -ERANGE);
    submit("1500001", -ERANGE);
    submit("18446744073709551616\n", -ERANGE);
    submit("0000000000000000000001", -EINVAL);
    submit("2\0", -EINVAL);
    submit("2\0" "3", -EINVAL);
    submit("-1", -EINVAL);
    submit("+1", -EINVAL);
    submit("0x20", -EINVAL);
    submit(" 3", -EINVAL);
    submit("3 ", -EINVAL);
    submit("3 4", -EINVAL);
    submit("3\n\n", -EINVAL);
    submit("3\n4", -EINVAL);
    task.reclaim_state = &previous;
    submit("1", -EBUSY);
    task.reclaim_state = NULL;
    task.flags |= PF_MEMALLOC;
    submit("1", -EBUSY);
    task.flags &= ~PF_MEMALLOC;
    assert(!pthread_mutex_lock(&vendor_reclaim_lock));
    submit("1", -EBUSY);
    mutex_unlock(&vendor_reclaim_lock);
    target = managed;
    result = 0;
    submit("1500000\n", 0);
    managed = 64;
    submit("65", -ERANGE);
    target = result = 10;
    submit("010\n", 0);
    target = 1;
    submit("1", 0);
    assert(calls == 4 && mutex_trylock(&vendor_reclaim_lock));
    mutex_unlock(&vendor_reclaim_lock);
    return 0;
}
"""


def main(root):
    source = MODEL + "\n".join(functions(root)) + CHECK
    with tempfile.TemporaryDirectory() as temp:
        exe = Path(temp) / "reclaim-pages-test"
        subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-Wall", "-Wextra",
                        "-Werror", "-Wno-unused-parameter", "-pthread", "-x", "c", "-", "-o", exe],
                       cwd=temp, input=source, text=True, check=True)
        subprocess.run([exe], cwd=temp, check=True, timeout=10)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
