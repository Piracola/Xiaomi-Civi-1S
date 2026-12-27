# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the patched HyperOS anonymous reclaim worker and shared LRU pass."""
from pathlib import Path
import subprocess
import sys
import tempfile

from camera_reclaim import exercise


SCAN_MODEL = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

typedef uint64_t u64;
enum lru_list { LRU_INACTIVE_ANON, LRU_ACTIVE_ANON, LRU_INACTIVE_FILE,
                LRU_ACTIVE_FILE, NR_LRU_LISTS };
enum { MAX_NR_ZONES = 1, NR_FREE_PAGES, NR_ACTIVE_FILE, NR_INACTIVE_FILE };
struct zone { int unused; };
struct pglist_data { struct zone node_zones[MAX_NR_ZONES]; };
struct zone_reclaim_stat { unsigned long recent_scanned[2], recent_rotated[2]; };
struct lruvec { struct zone_reclaim_stat reclaim_stat; unsigned long sizes[NR_LRU_LISTS]; };
struct mem_cgroup { long swap; int swappiness; unsigned long pages, reserve; };
struct scan_control {
    int priority, reclaim_idx;
    bool may_swap, memcg_low_reclaim, memcg_low_skipped;
    struct mem_cgroup *target_mem_cgroup;
};
static struct pglist_data node;
#define max(a,b) ((a) > (b) ? (a) : (b))
#define min(a,b) ((a) < (b) ? (a) : (b))
#define SWAP_CLUSTER_MAX 32UL
#define IS_ENABLED(c) (c)
#define CONFIG_BALANCE_ANON_FILE_RECLAIM 1
#define unlikely(x) (x)
#define BUG() assert(0)
#define div64_u64(a,b) ((a) / (b))
#define DIV64_U64_ROUND_UP(a,b) (((a) + (b) - 1) / (b))
#define global_reclaim(sc) (!(sc)->target_mem_cgroup)
#define mem_cgroup_swappiness(cg) ((cg)->swappiness)
#define mem_cgroup_get_nr_swap_pages(cg) ((cg)->swap)
#define mem_cgroup_online(cg) true
#define mem_cgroup_size(cg) ((cg)->pages)
#define mem_cgroup_protection(root,cg,m,l) do { *(m) = 0; *(l) = (cg)->reserve; } while (0)
#define lruvec_pgdat(vec) (&node)
#define sum_zone_node_page_state(node,item) 200000UL
#define node_page_state(node,item) 0UL
#define managed_zone(zone) ((zone) != NULL)
#define high_wmark_pages(zone) 8000UL
#define inactive_list_is_low(vec,file,sc,trace) false
#define lruvec_lru_size(vec,lru,idx) ((vec)->sizes[lru])
#define spin_lock_irq(lock) ((void)0)
#define spin_unlock_irq(lock) ((void)0)
#define for_each_evictable_lru(i) for ((i)=0; (i)<NR_LRU_LISTS; ++(i))
#define is_file_lru(i) ((i) >= LRU_INACTIVE_FILE)
"""

SCAN_CHECK = r"""
int main(void)
{
    struct scan_control sc = {.priority = 9, .may_swap = true};
    struct mem_cgroup group = {.swap = 196607, .swappiness = 60, .pages = 700000};
    /* Reproduce the single-read VM's post-decay scan and rotation counts. */
    struct lruvec vec = {
        .sizes = {342147, 0, 323584, 0},
        .reclaim_stat = {.recent_scanned = {743160, 332680}, .recent_rotated = {370672, 4}}
    };
    unsigned long nr[NR_LRU_LISTS], pages;
    get_scan_count(&vec, &group, &sc, nr, &pages, false);
    assert(!nr[LRU_INACTIVE_ANON] && nr[LRU_INACTIVE_FILE] == 631);
    get_scan_count(&vec, &group, &sc, nr, &pages, true);
    assert(nr[LRU_INACTIVE_ANON] == (342147 >> 9) && !nr[LRU_INACTIVE_FILE]);
    assert(pages == 342147);
    group.reserve = 350000;
    get_scan_count(&vec, &group, &sc, nr, &pages, true);
    assert(nr[LRU_INACTIVE_ANON] == (171074 >> 9) && !nr[LRU_INACTIVE_FILE]);
    group.reserve = 0;
    group.swap = 0;
    get_scan_count(&vec, &group, &sc, nr, &pages, true);
    assert(!nr[LRU_INACTIVE_ANON]);
    group.swap = 196607;
    sc.may_swap = false;
    get_scan_count(&vec, &group, &sc, nr, &pages, true);
    assert(!nr[LRU_INACTIVE_ANON]);
    sc.may_swap = true;
    group.swappiness = 0;
    get_scan_count(&vec, &group, &sc, nr, &pages, true);
    assert(!nr[LRU_INACTIVE_ANON]);
    group.swappiness = 60;
    vec.reclaim_stat.recent_rotated[1] = vec.reclaim_stat.recent_scanned[1];
    get_scan_count(&vec, &group, &sc, nr, &pages, false);
    assert(nr[LRU_INACTIVE_ANON] && nr[LRU_INACTIVE_FILE]);
    puts("scan counts: cold files, mixed reclaim, swap policy and memory.low passed");
}
"""


CHECK = r"""
/* MiuiMemReclaimer.runGlobalCompaction in V816.0.12.0.ULPCNXM sends 30/50/100 MiB. */
#define INTERVAL 3000000000ULL
#define TIMEOUT_NS 500000000ULL
#define invalid(s) assert(write_attr(mi_event, s) == -EINVAL)

static void check_floors(void)
{
    swapcache = 80;
    state[NR_FILE_PAGES] = 1;
    assert(!batch_size(VENDOR_ANON, 100));
    for (possible_cpus = 1; possible_cpus <= 32; possible_cpus *= 2) {
        unsigned long floor = 314572 + 256UL * possible_cpus;
        state[NR_FILE_PAGES] = floor + swapcache + memory.bufferram - 1;
        assert(!batch_size(VENDOR_ANON, 100));
        state[NR_FILE_PAGES]++;
        assert(!batch_size(VENDOR_ANON, 100));
        state[NR_FILE_PAGES]++;
        assert(batch_size(VENDOR_ANON, 100) == 1);
        state[NR_FILE_PAGES] = 1000000;
        state[NR_ACTIVE_FILE] = floor - 100;
        state[NR_INACTIVE_FILE] = 99;
        assert(!batch_size(VENDOR_ANON, 100));
        state[NR_INACTIVE_FILE]++;
        assert(!batch_size(VENDOR_ANON, 100));
        state[NR_INACTIVE_FILE] += 7;
        assert(batch_size(VENDOR_ANON, 100) == 7);
        state[NR_ACTIVE_FILE] = state[NR_INACTIVE_FILE] = 400000;
        state[NR_ACTIVE_ANON] = floor - 100;
        state[NR_INACTIVE_ANON] = 99;
        assert(!batch_size(VENDOR_ANON, 100));
        state[NR_INACTIVE_ANON]++;
        assert(!batch_size(VENDOR_ANON, 100));
        state[NR_INACTIVE_ANON] += 9;
        assert(batch_size(VENDOR_ANON, 100) == 9);
        assert(batch_size(VENDOR_ANON, 3) == 3);
        state[NR_ACTIVE_ANON] = 800000;
        state[NR_INACTIVE_ANON] = 100000;
        check_swap_floor(VENDOR_ANON, 128000);
    }
    possible_cpus = 4;
    assert(batch_size(VENDOR_ANON, 25600) == 4096);
}

static void complete(unsigned long expected)
{
    u64 pages = mi_total_pages, times = mi_total_times;
    struct work_struct *work = pending;
    void *prior = task.reclaim_state;
    int flags = task.flags;
    assert(work == &mi_work && mi_busy && !cam_lock);
    pending = NULL;
    work->fn(work);
    assert(!mi_busy && !cam_lock && !refs && !fs_depth);
    assert(task.flags == flags && task.reclaim_state == prior && !file_pages && !mixed_file);
    assert(mi_total_pages == pages + expected && mi_total_times == times + 1);
}

static void submit(int scenario, void (*step)(void))
{
    now += INTERVAL;
    action = scenario;
    on_shrink = step;
    chunks = batches = mixed_pages = 0;
    accept(mi_event, "30");
}

static void disable(void)
{
    accept(mi_enable, "0");
    assert(write_attr(mi_event, "50") == -EACCES);
    accept(mi_enable, "1");
    assert(write_attr(mi_event, "30") == -EBUSY);
}

static void expire(void) { now = mi_started + TIMEOUT_NS; }
static void lose_swap(void) { memory.freeswap = 128000 + SWAP_BATCH * possible_cpus; }
static void lose_anon(void) { state[NR_ACTIVE_ANON] = 0; }
static void camera(void)
{
    accept(config, BOOST);
    accept(event, "1");
    assert(pending == &cam_work && busy && mi_busy);
}

int main(void)
{
    char out[PAGE_SIZE];
    show(mi_enable, "1\n");
    invalid(""); invalid("0"); invalid("1"); invalid("2");
    invalid("29"); invalid("31"); invalid("101"); invalid("150");
    invalid("030"); invalid("-30"); invalid("+30"); invalid("30 ");
    invalid("30\n\n"); invalid("50\0"); invalid("100\0x"); invalid("30 50");
    invalid("18446744073709551616");
    assert(write_attr(mi_enable, "2") == -EINVAL);
    assert(write_attr(mi_enable, "1\0") == -EINVAL);
    assert(!pending && !mi_busy && !mi_total_times);
    check_floors();

    now = INTERVAL - 1;
    assert(write_attr(mi_event, "30") == -EAGAIN);
    now++;
    queue_failure = true;
    assert(write_attr(mi_event, "100") == -EBUSY && !pending && !mi_busy);
    queue_failure = false;
    /* Cached between MiCode's low/high gates must not upscale a small request. */
    state[NR_FILE_PAGES] = 400000;
    accept(mi_event, "30");
    assert(write_attr(mi_event, "50") == -EBUSY);
    assert(!chunks && !total_pages);
    accept(enable, "0");
    complete(7680);
    accept(enable, "1");
    show(mi_stat, "total_reclaim_pages: 7680\ntotal_reclaim_times: 1\ntotal_spent_time: 240\n");
    now = mi_started + INTERVAL - 1;
    assert(write_attr(mi_event, "30") == -EAGAIN);
    now++;
    accept(mi_event, "50\n");
    complete(12800);
    now += INTERVAL;
    accept(mi_event, "100");
    complete(25600);
    assert(mixed_pages == 46080 && mi_total_times == 3);

    memory.totalswap = 0;
    submit(FULL, NULL);
    complete(0);
    assert(!batches);
    memory.totalswap = 800000;
    vendor_reclaim_lock = 1;
    submit(FULL, NULL);
    complete(0);
    assert(vendor_reclaim_lock && !batches);
    vendor_reclaim_lock = 0;
    task.flags = PF_MEMALLOC;
    submit(FULL, NULL);
    complete(0);
    task.flags = 0;
    task.reclaim_state = &task;
    submit(FULL, NULL);
    complete(0);
    task.reclaim_state = NULL;
    blocked = true;
    submit(FULL, NULL);
    complete(0);
    blocked = false;
    unbalanced = true;
    submit(FULL, NULL);
    complete(0);
    unbalanced = false;
    submit(FILE_ONLY, NULL);
    complete(0);
    assert(!chunks && batches == 1);
    submit(ACTIVE_ONLY, NULL);
    complete(0);
    assert(!chunks && batches == 1 && active_pages == 4096);
    submit(BOTH, NULL);
    complete(7680);
    assert(mixed_pages == 7680 && !mixed_file);
    submit(STALL, NULL);
    complete(0);
    assert(batches == 1 && mixed_pages == 4096);
    submit(SLOW, NULL);
    complete(2);
    assert(batches == 2 && mixed_pages == 7680);
    submit(FULL, NULL);
    now += TIMEOUT_NS;
    complete(0);
    assert(!batches);
    submit(FULL, expire);
    complete(32);
    submit(FREEZE, NULL);
    complete(32);
    pm_freezing = false;
    submit(FULL, lose_swap);
    complete(32);
    memory.freeswap = 600000;
    submit(FULL, lose_anon);
    complete(4096);
    state[NR_ACTIVE_ANON] = 800000;
    submit(FULL, disable);
    complete(32);
    submit(FULL, NULL);
    disable();
    complete(0);
    assert(!chunks && !vendor_reclaim_lock);

    submit(FULL, camera);
    complete(32);
    on_shrink = NULL;
    assert(!total_pages && !total_phases && !vendor_reclaim_lock);
    show(enable, "1\n");
    show(event, "1\n");
    assert(config_show(NULL, NULL, out) > 0 && strstr(out, "reclaim_type 3\n"));
    now += INTERVAL;
    assert(write_attr(mi_event, "30") == -EBUSY);
    finish();
    assert(total_pages == 400000 && total_phases == 1);
    assert(stat_show(NULL, NULL, out) > 0 && strstr(out, "total_reclaim_pages: 400000\n"));
    submit(FULL, NULL);
    complete(7680);
    assert(!vendor_reclaim_lock && !pending && !busy);
    puts("mi reclaim: MiB sizes, anonymous LRUs, reserves, cancellation and camera priority passed");
}
"""


def main(kernel):
    src = (kernel / "mm/camera_reclaim.c").read_text()
    scan = (kernel / "mm/vmscan.c").read_text()
    assert "get_scan_count(lruvec, memcg, sc, nr, lru_pages, false);" in scan
    start = scan.index("enum scan_balance {")
    body = scan[start:scan.index("\n}", scan.index("static void get_scan_count(", start)) + 2]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "scan"
        subprocess.run(["gcc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-x", "c", "-", "-o", str(exe)],
                       input="\n".join((SCAN_MODEL, body, SCAN_CHECK)), text=True, check=True)
        subprocess.run([exe], check=True, timeout=10)
    assert "CONFIG_MI_RECLAIM=y" in (
        kernel / "arch/arm64/configs/vendor/zijin_QGKI.config").read_text().splitlines()
    assert "depends on CAM_RECLAIM && !TRANSPARENT_HUGEPAGE" in (
        kernel / "mm/Kconfig").read_text()
    assert 'alloc_ordered_workqueue("cam_reclaim", WQ_FREEZABLE)' in src
    assert "queue_work(cam_wq, &mi_work)" in src
    assert 'sysfs_create_group(kernel_kobj, &mi_group)' in src
    assert '.name = "mi_reclaim"' in src
    assert "__ATTR(event, 0200, NULL, mi_event_store)" in src
    assert "__ATTR(enable, 0600, mi_enable_show, mi_enable_store)" in src
    assert "__ATTR(stat, 0400, mi_stat_show, NULL)" in src
    exercise(kernel, CHECK, mi=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
