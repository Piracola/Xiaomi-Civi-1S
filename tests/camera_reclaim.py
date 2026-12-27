# SPDX-License-Identifier: GPL-2.0-only
"""Run the patched camera worker and vmscan pass against synthetic LRUs."""
from pathlib import Path
import subprocess
import sys
import tempfile


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef unsigned long long u64;
struct kobject;
struct kobj_attribute;
struct workqueue_struct;
struct work_struct { void (*fn)(struct work_struct *); };
struct sysinfo { unsigned long bufferram, totalswap, freeswap; };
enum { NR_FILE_PAGES, NR_ACTIVE_ANON, NR_INACTIVE_ANON, NR_ACTIVE_FILE, NR_INACTIVE_FILE };
static unsigned long state[] = {1000000, 800000, 100000, 400000, 400000}, swapcache;
static struct sysinfo memory = {10, 800000, 600000};
static struct work_struct *pending;
static u64 now;
static bool queue_failure, pm_freezing;
static unsigned possible_cpus = 4;
#define S8_MAX 127
#define num_possible_cpus() possible_cpus
#define CONFIG_FREEZER 1
#define SWAP_BATCH 64
#define get_nr_swap_pages() ((long)memory.freeswap)
#define PAGE_SHIFT 12
#define PAGE_SIZE 4096
#define totalram_pages() 2097152UL
#define scnprintf snprintf
#define global_node_page_state(i) state[i]
#define total_swapcache_pages() swapcache
#define si_meminfo(p) (*(p) = memory)
#define si_swapinfo(p) (*(p) = memory)
static u64 ktime_get_boottime_ns(void) { return now; }
#define min(a,b) ((a) < (b) ? (a) : (b))
#define DEFINE_MUTEX(name) int name
#define mutex_lock(m) assert(!(*(m))++)
#define mutex_unlock(m) assert(1 == (*(m))--)
#define mutex_trylock(m) (!*(m) && ++*(m))
#define READ_ONCE(a) (a)
#define WRITE_ONCE(a,b) ((a) = (b))
#define cond_resched() ((void)0)
#define DECLARE_WORK(w,f) struct work_struct w = {f}
static bool queue_work(struct workqueue_struct *q, struct work_struct *work)
{
    assert(!pending);
    if (queue_failure)
        return false;
    pending = work;
    return true;
}
static bool sysfs_streq(const char *a, const char *b)
{
    return !strcmp(a, b) || (strlen(a) == strlen(b) + 1 &&
           !strncmp(a, b, strlen(b)) && a[strlen(b)] == '\n');
}
"""

VM = r"""
struct scan_control {
    unsigned long nr_to_reclaim, nr_reclaimed;
    int gfp_mask, reclaim_idx, priority, reclaim_state;
    bool may_unmap, may_swap, may_writepage;
};
struct blk_plug { int active; };
struct mem_cgroup { int protection; };
struct lruvec { int unused; };
typedef struct { int node_id; } pg_data_t;
enum lru_list { ANON, ACTIVE_ANON, FILES, NR_LRU_LISTS };
enum { MEMCG_PROT_NONE, MEMCG_PROT_MIN, MEMCG_PROT_LOW };
enum { GFP_HIGHUSER_MOVABLE=7, __GFP_FS=4, GFP_KERNEL=1, __GFP_HARDWALL=2,
       DEF_PRIORITY=12, MAX_NR_ZONES=3, PF_MEMALLOC=16, SWAP_CLUSTER_MAX=32 };
static struct mem_cgroup groups[] = {{MEMCG_PROT_MIN}, {MEMCG_PROT_LOW}, {0}};
static struct lruvec vec;
static pg_data_t node;
static struct { void *reclaim_state; int flags; } task;
static int vendor_reclaim_lock, fs_depth, refs, batches, chunks, action;
static bool blocked, laptop_mode, unbalanced;
static unsigned long file_pages, mixed_pages, mixed_file, active_pages;
static void (*on_shrink)(void);
#define current (&task)
#define NODE_DATA(n) (&node)
#define pgdat_balanced(n,o,z) (!unbalanced)
#define cpuset_node_allowed(n,m) (!blocked)
#define fs_reclaim_acquire(gfp) assert(!fs_depth++)
#define fs_reclaim_release(gfp) assert(!--fs_depth)
#define set_task_reclaim_state(t,r) ((t)->reclaim_state = (r))
#define memalloc_noreclaim_save() (task.flags |= PF_MEMALLOC, 0u)
#define memalloc_noreclaim_restore(f) (task.flags = (f))
#define blk_start_plug(p) ((p)->active=1)
#define blk_finish_plug(p) assert((p)->active==1)
#define mem_cgroup_protected(root,cg) ((cg)->protection)
#define mem_cgroup_lruvec(n,cg) ((void)(n),&vec)
#define for_each_evictable_lru(i) for ((i)=0; (i)<NR_LRU_LISTS; ++(i))
#define is_file_lru(i) ((i) == FILES)
#define is_active_lru(i) ((i) == ACTIVE_ANON)
#define inactive_list_is_low(vec,file,sc,trace) (!(file))
#define mem_cgroup_iter_break(root,cg) assert(!--refs)
static struct mem_cgroup *mem_cgroup_iter(void *root, struct mem_cgroup *prev, void *cookie)
{
    if (!prev) {
        assert(!refs++);
        return groups;
    }
    if (prev == groups+2) {
        refs--;
        return NULL;
    }
    return prev+1;
}
enum { FULL, CANCEL, TIMEOUT, STALL, SLOW, DROP_SWAP, BOTH, FREEZE, FILE_ONLY, ACTIVE_ONLY };
static void get_scan_count(struct lruvec *v, struct mem_cgroup *cg,
                           struct scan_control *sc, unsigned long *nr, unsigned long *lru,
                           bool anon_only)
{
#ifdef CONFIG_MI_RECLAIM
    assert(anon_only == mi_busy);
#else
    assert(!anon_only);
#endif
    assert(cg == groups+2 && v == &vec && !cam_lock && vendor_reclaim_lock);
    assert(sc->may_unmap && !(sc->gfp_mask & __GFP_FS));
    assert(sc->may_writepage == (sc->may_swap && !laptop_mode));
    assert(sc->nr_to_reclaim && sc->nr_to_reclaim <= 4096);
    ++batches;
    nr[ANON] = sc->may_swap && action != FILE_ONLY && action != ACTIVE_ONLY
               ? (action == BOTH ? 16 : 10000) : 0;
    nr[ACTIVE_ANON] = action == ACTIVE_ONLY ? 10000 : 0;
    nr[FILES] = 10000;
}
static void shrink_active_list(unsigned long n, struct lruvec *v,
                               struct scan_control *sc, enum lru_list lru)
{
    assert(sc->may_swap && lru == ACTIVE_ANON && n > 0 && n <= 32);
    active_pages += n;
}
static unsigned long shrink_inactive_list(unsigned long n, struct lruvec *v,
                                          struct scan_control *sc, enum lru_list lru)
{
    assert(!cam_lock && fs_depth && task.reclaim_state && task.flags == PF_MEMALLOC);
    assert(n > 0 && n <= 32 && (sc->may_swap || lru == FILES));
    if (sc->may_swap && lru == FILES)
        mixed_file += n;
    if (sc->may_swap)
        mixed_pages += n;
    else
        file_pages += n;
    chunks++;
    now++;
    if (on_shrink)
        on_shrink();
    if (action == FREEZE)
        pm_freezing = true;
    if (action == CANCEL)
        assert(event_store(NULL, NULL, "0", 1) == 1);
    if (action == TIMEOUT)
        now = started + CAM_TIMEOUT_NS;
    if (action == DROP_SWAP)
        memory.freeswap = 51200;
    if (action == STALL)
        return 0;
    if (action == SLOW)
        return sc->nr_reclaimed == 0;
    return n;
}
"""

HELPERS = r"""
/* V816.0.12.0.ULPCNXM vendor/etc/init/hw/init.target.rc lines 599-607. */
#define VIDEO "0 1 1 200000 200000 0 0 12000000000"
#define BOOST "0 1 3 400000 400000 0 0 12000000000"
#define write_attr(attr,s) attr##_store(NULL,NULL,(s),sizeof(s)-1)
#define accept(attr,s) assert(write_attr(attr,s) == sizeof(s)-1)
#define show(attr,s) do { \
    assert(attr##_show(NULL,NULL,out) > 0 && !strcmp(out,(s))); \
} while (0)
static void finish(void)
{
    struct work_struct *w = pending;
    assert(w && busy && !cam_lock);
    pending = NULL;
    w->fn(w);
    assert(!busy && !cam_lock && !refs && !fs_depth && !task.flags);
    assert(!task.reclaim_state);
}
static void check_swap_floor(enum vendor_reclaim_lru mode, unsigned long base)
{
    memory.freeswap = base + 64UL * possible_cpus - 1;
    assert(!batch_size(mode, 100));
    memory.freeswap++;
    assert(!batch_size(mode, 100));
    memory.freeswap += 13;
    assert(batch_size(mode, 100) == 13);
    assert(camera_reclaim_stopped(mode, 14));
    assert(!camera_reclaim_stopped(mode, 13));
    memory.freeswap = 600000;
}
"""

CHECK = r"""
static void boost(int mode)
{
    batches = chunks = file_pages = mixed_pages = 0;
    action = mode;
    accept(config,BOOST);
    accept(event,"1");
    finish();
}
static void check_unflushed_counters(void)
{
    /* Both per-CPU s8 buckets can still hide a negative delta. */
    for (possible_cpus = 1; possible_cpus <= 32; possible_cpus *= 2) {
        unsigned long drift = 256UL * possible_cpus;
        unsigned long file = 26200 + drift;
        unsigned long anon = 51500 + drift;

        state[NR_FILE_PAGES] = file + swapcache + memory.bufferram - 1;
        assert(!batch_size(VENDOR_FILE, 100) && !batch_size(VENDOR_MIXED, 100));
        state[NR_FILE_PAGES]++;
        assert(!batch_size(VENDOR_FILE, 100) && !batch_size(VENDOR_MIXED, 100));
        state[NR_FILE_PAGES]++;
        assert(batch_size(VENDOR_FILE, 100) == 1);
        state[NR_FILE_PAGES] = 1000000;
        state[NR_ACTIVE_FILE] = file - 100;
        state[NR_INACTIVE_FILE] = 99;
        assert(!batch_size(VENDOR_FILE, 100) && !batch_size(VENDOR_MIXED, 100));
        state[NR_INACTIVE_FILE]++;
        assert(!batch_size(VENDOR_FILE, 100) && !batch_size(VENDOR_MIXED, 100));
        state[NR_INACTIVE_FILE] += 9;
        assert(batch_size(VENDOR_FILE, 100) == 9 && batch_size(VENDOR_MIXED, 100) == 9);
        state[NR_ACTIVE_FILE] = state[NR_INACTIVE_FILE] = 400000;
        state[NR_ACTIVE_ANON] = anon - 100;
        state[NR_INACTIVE_ANON] = 99;
        assert(!batch_size(VENDOR_MIXED, 100) && batch_size(VENDOR_FILE, 100) == 100);
        state[NR_INACTIVE_ANON]++;
        assert(!batch_size(VENDOR_MIXED, 100) && batch_size(VENDOR_FILE, 100) == 100);
        state[NR_INACTIVE_ANON]++;
        assert(batch_size(VENDOR_MIXED, 100) == 1);
        state[NR_INACTIVE_ANON] += 8;
        assert(batch_size(VENDOR_MIXED, 100) == 9 && batch_size(VENDOR_MIXED, 2) == 2);
        state[NR_ACTIVE_ANON] = 800000;
        state[NR_INACTIVE_ANON] = 100000;
        check_swap_floor(VENDOR_MIXED, 51200);
    }
    possible_cpus = 4;
}
int main(void)
{
    char out[PAGE_SIZE];
    show(enable,"1\n");
    assert(write_attr(event,"1") == -EINVAL);
    assert(write_attr(enable,"2") == -EINVAL);
    assert(write_attr(config,VIDEO " ") == -EINVAL);
    assert(write_attr(config,BOOST "\0x") == -EINVAL);
    assert(write_attr(config,"0 1 2 400000 400000 0 0 12000000000") == -EINVAL);
    assert(write_attr(config,"0 1 3 400000 400000 0 0 18446744073709551616") == -EINVAL);
    accept(config,VIDEO);
    assert(write_attr(config,"0 1 1 -1") == -EINVAL);
    assert(write_attr(event,"1") == -EINVAL);
    assert(config_show(NULL,NULL,out) == -ENODATA);

    accept(config,VIDEO "\n");
    assert(config_show(NULL,NULL,out)>0 && strstr(out,"once_reclaim_time_up 12000000000\n"));
    assert(write_attr(event,"1\0") == -EINVAL);
    assert(write_attr(event,"2") == -EINVAL);
    accept(event,"1\n");
    show(event,"1\n");
    assert(write_attr(config,BOOST) == -EBUSY && write_attr(event,"1") == -EBUSY);
    assert(!chunks);
    finish();
    assert(file_pages == 200000 && mixed_pages == 200000 && total_phases == 2);
    show(stat,"total_reclaim_pages: 400000\ntotal_reclaim_times: 2\ntotal_spent_time: 12500\n");
    show(event,"0\n");
    assert(write_attr(event,"1") == -EINVAL);
    boost(FULL);
    assert(!file_pages && mixed_pages == 400000 && total_pages == 800000 && total_phases == 3);

    swapcache = 100;
    state[NR_FILE_PAGES] = 2;
    assert(!batch_size(VENDOR_FILE,100) && !batch_size(VENDOR_MIXED,100));
    check_unflushed_counters();
    state[NR_ACTIVE_FILE] = 0;
    state[NR_INACTIVE_FILE] = 15360;
    assert(!batch_size(VENDOR_FILE,100));
    state[NR_INACTIVE_FILE] = 400000;
    memory.totalswap = 0;
    assert(!batch_size(VENDOR_MIXED,100) && batch_size(VENDOR_FILE,100) == 100);
    memory.totalswap = 800000;
    memory.freeswap = 51200;
    assert(!batch_size(VENDOR_MIXED,100));
    memory.freeswap += 2;
    assert(!batch_size(VENDOR_MIXED,100));
    memory.freeswap += SWAP_BATCH * possible_cpus;
    assert(batch_size(VENDOR_MIXED,100) == 2);
    memory.freeswap = 600000;
    state[NR_ACTIVE_ANON] = 51500;
    state[NR_INACTIVE_ANON] = 0;
    assert(!batch_size(VENDOR_MIXED,100));
    state[NR_INACTIVE_ANON] = 100000;
    assert(batch_size(VENDOR_MIXED,400000) == 4096);

    queue_failure = true;
    accept(config,BOOST);
    assert(write_attr(event,"1") == -EBUSY && !busy && !pending);
    queue_failure = false;
    accept(config,VIDEO);
    accept(event,"1");
    accept(enable,"0");
    assert(write_attr(event,"1") == -EACCES);
    accept(enable,"1");
    finish();
    accept(config,BOOST);
    accept(event,"1");
    now += CAM_TIMEOUT_NS;
    finish();
    assert(total_pages == 800000 && total_phases == 3);

    blocked = true;
    boost(FULL);
    assert(!chunks);
    blocked = false;
    unbalanced = true;
    boost(FULL);
    assert(!chunks && !vendor_reclaim_lock);
    unbalanced = false;
    vendor_reclaim_lock = 1;
    boost(FULL);
    assert(!chunks && vendor_reclaim_lock && total_pages == 800000);
    vendor_reclaim_lock = 0;
    boost(STALL);
    assert(batches == 1 && mixed_pages == 4096 && total_pages == 800000);
    boost(SLOW);
    assert(mixed_pages == 800000 && total_pages == 800000UL + batches);
    u64 prior = total_pages;
    boost(CANCEL);
    assert(chunks == 1 && total_pages == prior + 32);
    boost(TIMEOUT);
    assert(chunks == 1 && total_pages == prior + 64);
    boost(FREEZE);
    assert(chunks == 1 && total_pages == prior + 96);
    pm_freezing = false;
    boost(BOTH);
    assert(mixed_file && mixed_file < mixed_pages && mixed_pages == 400000);
    prior = total_pages;
    boost(DROP_SWAP);
    assert(chunks == 1 && total_pages == prior + 32 && !vendor_reclaim_lock);
    puts("camera reclaim: stock requests, reserves, cancellation, limits and VM cleanup passed");
}
"""


def exercise(kernel, checks=CHECK, *, mi=False):
    src = (kernel / "mm/camera_reclaim.c").read_text()
    scan = (kernel / "mm/vmscan.c").read_text()
    header = (kernel / "mm/internal.h").read_text()
    start = header.index("enum vendor_reclaim_lru {")
    api = header[start:header.index("#endif", start)]
    body = src[src.index("#define CAM_TIMEOUT_NS"):src.index("static struct kobj_attribute")]
    start = scan.index("static unsigned long shrink_list(")
    shrink = scan[start:scan.index("\n}", start) + 2]
    start = scan.index("unsigned long camera_reclaim_batch(")
    batch = scan[start:scan.index("\n}", start) + 2]
    assert '.name = "cam_reclaim"' in src
    for name in ("config", "event", "enable"):
        assert f"__ATTR({name}, 0600, {name}_show, {name}_store)" in src
    assert "__ATTR(stat, 0400, stat_show, NULL)" in src
    assert "CONFIG_CAM_RECLAIM=y" in (
        kernel / "arch/arm64/configs/vendor/zijin_QGKI.config").read_text().splitlines()
    with tempfile.TemporaryDirectory() as tmp:
        c = Path(tmp) / "camera.c"
        options = ["-DCONFIG_MI_RECLAIM"] if mi else []
        c.write_text("\n".join([MODEL, api, body, VM, shrink, batch, HELPERS, checks]))
        exe = Path(tmp) / "camera"
        subprocess.run(["gcc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", *options, str(c), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    exercise(Path(sys.argv[1]))
