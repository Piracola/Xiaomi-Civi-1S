# SPDX-License-Identifier: GPL-2.0-only
"""Run the patched ZRAM sysfs and slot paths with an in-memory BIO model."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from display_thermal import extract


def callbacks(root):
    zram = root / "drivers/block/zram"
    src = (zram / "zram_drv.c").read_text()
    header = (zram / "zram_drv.h").read_text()
    convert = (root / "lib/kstrtox.c").read_text()
    kernel = (root / "include/linux/kernel.h").read_text()
    strings = (root / "lib/string.c").read_text()
    for attr in ("idle", "writeback"):
        assert f"static DEVICE_ATTR_WO({attr});" in src
    assert "static DEVICE_ATTR_RO(idle_stat);" in src
    assert "#if ZRAM_EXTM\n\t&dev_attr_idle_stat.attr,\n#endif" in src
    yield extract(convert, r"^const char \*_parse_integer_fixup_radix\(.*?^int kstrtoull\(.*?^\}")
    yield extract(convert, r"^int _kstrtoul\(.*?^\}")
    yield extract(kernel, r"^static inline int __must_check kstrtoul\(.*?^\}")
    yield extract(convert, r"^int kstrtouint\(.*?^\}")
    yield extract(strings, r"^bool sysfs_streq\(.*?^\}")
    yield extract(header, r"^#define ZRAM_FLAG_SHIFT .*?^struct zram \{.*?^\};")
    yield MODEL
    yield extract(src, r"^static void zram_slot_lock\(.*?^static inline bool init_done\(.*?^\}")
    yield extract(src, r"^static unsigned long zram_get_handle\(.*?^static inline bool zram_allocated\(.*?^\}")
    yield extract(src, r"^#if defined\(CONFIG_ZRAM_WRITEBACK\).*?^static ssize_t idle_store\(.*?^\}")
    yield extract(src, r"^static ssize_t writeback_limit_store\(.*?^\}")
    yield extract(src, r"^static void zram_free_page\([^\n]+\)\n\{.*?^\}")
    tracked, plain = re.findall(r"^static void zram_accessed\(.*?^\}", src, re.S | re.M)
    yield f"#ifdef CONFIG_ZRAM_MEMORY_TRACKING\n{tracked}\n#else\n{plain}\n#endif"
    yield extract(src, r"^static bool zram_camera_page\(.*?^static int __zram_bvec_write\(.*?^\}")
    yield extract(src, r"^static int zram_bvec_rw\(.*?^\}")
    yield extract(src, r"^#define HUGE_WRITEBACK .*?^static ssize_t writeback_store\(.*?^\}")
    yield extract(src, r"^static void zram_meta_free\(.*?^\}")
    yield extract(src, r"^static void zram_reset_device\(.*?^\}")


PREAMBLE = r"""
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>

#define CONFIG_ZRAM_WRITEBACK 1
#define PAGE_SIZE (1UL << PAGE_SHIFT)
#define BITS_PER_LONG (sizeof(unsigned long) * CHAR_BIT)
#define BIT(n) (1UL << (n))
#define BUILD_BUG_ON(cond) _Static_assert(!(cond), #cond)
#define WARN_ON_ONCE(cond) assert(!(cond))
#define CRYPTO_MAX_ALG_NAME 64
#define __must_check
#define KSTRTOX_OVERFLOW (1U << 31)
#define unlikely(x) (x)
#define div_u64(a,b) ((a) / (b))
#define clamp(x,a,b) ((x) < (a) ? (a) : (x) > (b) ? (b) : (x))
typedef unsigned long long u64;
typedef unsigned int u32;
typedef long atomic64_t, atomic_long_t, ktime_t;
typedef int spinlock_t;
struct rw_semaphore { int depth; };
struct gendisk { struct request_queue *queue; };
"""

MODEL = r"""
#define SLOTS 16
static struct zram_table_entry slots[SLOTS];
static struct gendisk disk;
static struct zram z;
struct device;
struct device_attribute;
#define dev_to_zram(d) (&z)
#define scnprintf snprintf
#define DEVICE_ATTR_RO(n) int dev_attr_##n __attribute__((unused))
#define atomic64_inc(v) (++*(v))
#define atomic64_dec(v) (--*(v))
#define atomic64_add(n,v) (*(v) += (n))
#define atomic64_sub(n,v) (*(v) -= (n))
#define ktime_get_boottime() 73
#define down_read(l) ((l)->depth++)
#define up_read(l) assert((l)->depth-- > 0)
#define down_write(l) assert(!(l)->depth++)
#define up_write(l) assert((l)->depth-- == 1)
#define spin_lock(l) assert(!(*(l))++)
#define spin_unlock(l) assert((*(l))-- == 1)
#define spin_lock_irq spin_lock
#define spin_unlock_irq spin_unlock
static int held, memcg_pins;
#define bit_spin_lock(bit,p) do { assert(!held++ && !(*(p) & BIT(bit))); *(p) |= BIT(bit); } while (0)
#define bit_spin_unlock(bit,p) do { assert(held-- && (*(p) & BIT(bit))); *(p) &= ~BIT(bit); } while (0)
#define cond_resched() assert(!held && !z.wb_limit_lock && z.init_lock.depth)
struct pending { sigset_t signal; };
static struct { int siglock; } handlers;
static struct { struct pending shared_pending; } group;
static struct {
    struct pending pending;
    typeof(handlers) *sighand;
    typeof(group) *signal;
} task = { .sighand = &handlers, .signal = &group };
#define current (&task)
#define signal_pending(t) (sigismember(&(t)->pending.signal, SIGUSR1) || \
                           sigismember(&(t)->pending.signal, SIGUSR2) || \
                           sigismember(&(t)->signal->shared_pending.signal, SIGUSR1))
struct mem_cgroup { unsigned long soft_limit; };
struct page { char data[PAGE_SIZE]; struct mem_cgroup *owner; u32 index; };
struct bio_vec { struct page *bv_page; unsigned bv_len, bv_offset; };
struct bio { struct { unsigned long bi_sector; } bi_iter; int bi_opf; struct page *page; };
static int pages, blocks, submitted;
static bool oom, full;
static int (*on_read)(u32), (*on_submit)(u32);
#define lock_page_memcg(p) (assert(!held && !memcg_pins++), (p)->owner)
#define READ_ONCE(x) (assert(memcg_pins == 1), (x))
#define unlock_page_memcg(p) assert(memcg_pins-- == 1)
#define alloc_page(gfp) (oom ? NULL : (pages++, calloc(1, sizeof(struct page))))
#define __free_page(p) do { assert(pages-- > 0); free(p); } while (0)
#define alloc_block_bdev(d) (full ? 0 : ++blocks)
#define free_block_bdev(d,i) assert((i) && blocks-- > 0)
#define bio_init(bio,vec,n) ((void)(vec), memset(bio, 0, sizeof(*(bio))))
#define bio_set_dev(bio,bdev) ((void)0)
#define bio_add_page(b,p,len,off) ((b)->page = (p))
enum { REQ_OP_WRITE = 1, REQ_SYNC = 2 };
static int submit_bio_wait(struct bio *bio)
{
    assert(!held && !z.wb_limit_lock && z.init_lock.depth);
    assert(bio->bi_iter.bi_sector && bio->bi_opf == (REQ_OP_WRITE | REQ_SYNC));
    submitted++;
    return on_submit ? on_submit(bio->page->index) : 0;
}
static int zram_bvec_read(struct zram *dev, struct bio_vec *v, u32 i, int offset, struct bio *b)
{
    assert(!held && !z.wb_limit_lock);
    v->bv_page->index = i;
    return on_read ? on_read(i) : 0;
}

static unsigned size;
static char scratch[PAGE_SIZE];
static struct zcomp_strm { char buffer[PAGE_SIZE]; } stream;
#define huge_class_size PAGE_SIZE
#define kmap_atomic(p) ((p)->data)
#define kunmap_atomic(p) ((void)0)
#define page_same_filled(p,e) ((void)(p), !size)
#define zcomp_stream_get(c) (&stream)
#define zcomp_stream_put(c) ((void)0)
#define zcomp_compress(s,src,len) (*(len) = size, 0)
#define pr_err(...) ((void)0)
#define zs_malloc(pool,len,gfp) 42
#define zs_free(pool,h) assert((h) == 42)
#define zs_get_total_pages(pool) 1
#define update_used_max(d,n) ((void)0)
#define zs_map_object(pool,h,mode) scratch
#define zs_unmap_object(pool,h) ((void)0)
#define jiffies 1
#define op_is_write(op) ((op) == REQ_OP_WRITE)
#define generic_start_io_acct(q,...) ((void)(q))
#define generic_end_io_acct(q,op,part,t) ((void)(t))
#define flush_dcache_page(p) ((void)0)
#define zram_bvec_write(d,v,i,o,b) __zram_bvec_write(d,v,i,b)
#define zs_destroy_pool(pool) ((void)0)
#define vfree(t) assert((t) == slots && !z.disksize)
#define zcomp_destroy(c) ((void)(c))
#define reset_bdev(d) ((d)->backing_dev = NULL)
#define set_capacity(d,n) ((void)0)
#define part_stat_set_all(p,n) ((void)0)
"""


CHECK = r"""
_Static_assert(ZRAM_EXTM == EXPECT_EXTM, "incorrect ExtM configuration");
#define mark(s) idle_store(NULL, NULL, s, sizeof(s) - 1)
#define wb(s) writeback_store(NULL, NULL, s, sizeof(s) - 1)
#define flush(s) assert(wb(s) == (ssize_t)sizeof(s) - 1)
#define reject(s) assert(wb(s) == -EINVAL)
#define flag(i,f) zram_test_flag(&z, i, f)
#define rounds(i) zram_idle_rounds(&z, i)
#define all() assert(mark("all\n") == 4)

static void fresh(void)
{
    assert(!held && !z.init_lock.depth && !z.wb_limit_lock && !memcg_pins && !pages);
    zram_reset_device(&z);
    assert(!blocks && !z.disksize && !z.stats.pages_stored && !z.backing_dev);
    for (int i = 0; i < SLOTS; i++)
        assert(!slots[i].flags && !slots[i].handle);
    z = (struct zram){ .disk = &disk, .table = slots, .disksize = SLOTS * PAGE_SIZE,
                       .backing_dev = (void *)&disk };
    submitted = 0;
    on_read = on_submit = NULL;
}
static void store(u32 i, unsigned bytes, struct mem_cgroup *owner)
{
    struct page p = { .owner = owner };
    struct bio_vec vec = { &p, PAGE_SIZE, 0 };
    size = bytes;
    assert(!zram_bvec_rw(&z, &vec, i, 0, REQ_OP_WRITE, NULL));
    assert(!held && !memcg_pins && !rounds(i));
    assert(zram_get_obj_size(&z, i) == bytes);
}
static void access_slot(u32 i)
{
    struct page p;
    struct bio_vec vec = { &p, PAGE_SIZE, 0 };
    assert(!zram_bvec_rw(&z, &vec, i, 0, 0, NULL));
    assert(!flag(i, ZRAM_IDLE) && !rounds(i));
#ifdef CONFIG_ZRAM_MEMORY_TRACKING
    assert(slots[i].ac_time == 73);
#endif
}

#if ZRAM_EXTM
static struct mem_cgroup camera = { 8988778932UL };
static void stats(const char *expected)
{
    char buf[PAGE_SIZE];
    assert(idle_stat_show(NULL, NULL, buf) == (ssize_t)strlen(expected));
    assert(!strcmp(buf, expected));
}

static void commands(void)
{
    char buf[PAGE_SIZE];
    assert(idle_stat_show(NULL, NULL, buf) == -EINVAL);
    assert(mark("all") == -EINVAL && wb("idle 1 1") == -EINVAL);
    fresh();
    z.backing_dev = NULL;
    assert(wb("idle 0") == -ENODEV && wb("idle 1 2\n") == -ENODEV);
    assert(wb("idle") == -ENODEV && wb("huge") == -ENODEV);
    fresh();
    store(0, PAGE_SIZE, NULL);
    assert(mark("") == -EINVAL && mark("all\0") == -EINVAL);
    assert(mark("all ") == -EINVAL && mark("all\n\n") == -EINVAL);
    assert(mark("all") == 3);
    reject(""); reject("huge 1"); reject("all"); reject("idle ");
    reject("idle\0 1"); reject("idle 1\0"); reject("idle 1\0 9");
    reject("idle  2"); reject("idle 1  2"); reject("idle 3 4 5");
    reject("idle +1"); reject("idle 2 +3"); reject("idle -2"); reject("idle 2 -1");
    reject("idle 0x20"); reject("idle 2 ten"); reject("idle\t1");
    reject("idle 1\n 2"); reject("idle 1 2\n\n"); reject("idle 2 3 ");
    reject("idle 18446744073709551616"); reject("idle 1 4294967296");
    reject("idle 12345678901234567890123456789012");
    flush("idle 0"); flush("idle 0 1");
    flush("idle 18446744073709551615 4294967295\n");
    assert(!submitted && !pages && !blocks && rounds(0) == 1);
    oom = true;
    assert(wb("idle 1") == -ENOMEM);
    oom = false;
    full = true;
    assert(wb("idle 1") == -ENOSPC);
    full = false;
    flush("idle 01 0\n");
    assert(submitted == 1 && flag(0, ZRAM_WB));
}

static void aging(void)
{
    fresh();
    store(0, 0, NULL);
    store(1, 2048, NULL);
    store(2, 2049, NULL);
    store(3, PAGE_SIZE, NULL);
    stats("0 0 0 0 0 0 0 0 0 0\n");
    all();
    stats("2 0 0 0 0 0 0 0 0 0\n");
    access_slot(2);
    all();
    stats("1 1 0 0 0 0 0 0 0 0\n");
    flush("idle 1 2");
    assert(submitted == 1 && flag(3, ZRAM_WB) && !rounds(3));
    for (int i = 0; i < 20; i++)
        all();
    stats("0 0 0 0 0 0 0 0 0 1\n");
    assert(rounds(2) == 10 && !rounds(0) && !rounds(1) && !rounds(3));
    flush("idle 5 11");
    assert(submitted == 2 && flag(2, ZRAM_WB));
    flush("idle\n");
    assert(submitted == 3 && flag(1, ZRAM_WB) && flag(0, ZRAM_SAME));

    fresh();
    for (int i = 0; i < 10; i++) {
        store(i, 3000, NULL);
        all();
    }
    stats("1 1 1 1 1 1 1 1 1 1\n");
    access_slot(0);
    all();
    flush("idle 1");
    assert(submitted == 1 && flag(0, ZRAM_WB) && rounds(1) == 10);
    flush("idle 2 8");
    assert(submitted == 3 && flag(1, ZRAM_WB) && flag(2, ZRAM_WB));
    store(3, 3000, NULL);
    stats("0 1 1 1 1 1 1 0 0 0\n");

    fresh();
    store(0, PAGE_SIZE, &camera);
    camera.soft_limit--;
    store(1, PAGE_SIZE, &camera);
    camera.soft_limit++;
    all();
    stats("2 0 0 0 0 0 0 0 0 0\n");
    flush("idle 2");
    flush("idle");
    flush("huge\n");
    assert(submitted == 1 && flag(1, ZRAM_WB) && flag(0, ZRAM_CAMERA));
    access_slot(0);
    assert(flag(0, ZRAM_CAMERA));
    store(0, PAGE_SIZE, NULL);
    flush("huge");
    assert(submitted == 2 && flag(0, ZRAM_WB));
}

static int fail(u32 i) { return -EIO; }
static int replace(u32 i)
{
    on_read = NULL;
    assert(flag(i, ZRAM_UNDER_WB));
    stats("1 0 0 0 0 0 0 0 0 0\n");
    store(i, PAGE_SIZE, &camera);
    all();
    assert(!flag(i, ZRAM_IDLE) && flag(i, ZRAM_UNDER_WB));
    return 0;
}
static int compete(u32 i)
{
    assert(flag(i, ZRAM_UNDER_WB) && z.init_lock.depth == 1);
    on_read = NULL;
    flush("idle 1 1");
    return 0;
}
static int renew_quota(u32 i)
{
    assert(!z.bd_wb_limit && flag(i, ZRAM_UNDER_WB));
    assert(writeback_limit_store(NULL, NULL, "3", 1) == 1);
    return 0;
}
static int cancel(u32 i)
{
    access_slot(i);
    all();
    assert(!flag(i, ZRAM_IDLE));
    sigaddset(&group.shared_pending.signal, SIGUSR1);
    return 0;
}
static void prepare(void)
{
    fresh();
    store(0, PAGE_SIZE, NULL);
    store(1, PAGE_SIZE, NULL);
    all();
    z.wb_limit_enable = true;
    z.bd_wb_limit = 1;
}
static void races(void)
{
    prepare();
    z.bd_wb_limit = 0;
    flush("idle 0 10");
    assert(wb("idle 1") == -EIO && !submitted && !pages && !blocks);
    z.bd_wb_limit = 1;
    sigaddset(&task.pending.signal, SIGUSR1);
    assert(wb("idle 1 1") == -EINTR && !submitted && !blocks && z.bd_wb_limit == 1);
    sigdelset(&task.pending.signal, SIGUSR1);
    on_read = fail;
    assert(wb("idle 1 1") == -EIO && !submitted && !blocks && z.bd_wb_limit == 1);
    assert(!flag(0, ZRAM_UNDER_WB) && !rounds(0) && rounds(1) == 1);
    flush("idle");
    assert(!submitted && z.bd_wb_limit == 1 && !blocks && !rounds(1));
    prepare();
    on_submit = fail;
    assert(wb("idle 1") == -EIO && submitted == 1 && !z.bd_wb_limit && !blocks);
    assert(!z.stats.bd_writes && !flag(0, ZRAM_UNDER_WB) && !rounds(0) && rounds(1));
    prepare();
    on_read = compete;
    assert(wb("idle 1") == -EIO && submitted == 1 && !z.bd_wb_limit && blocks == 1);
    assert(flag(1, ZRAM_WB) && !flag(0, ZRAM_UNDER_WB) && !flag(0, ZRAM_WB));
    assert(flag(0, ZRAM_IDLE) && rounds(0) == 1);
    prepare();
    sigaddset(&task.pending.signal, SIGUSR2);
    on_submit = renew_quota;
    flush("idle 1 1");
    sigdelset(&task.pending.signal, SIGUSR2);
    assert(submitted == 1 && flag(0, ZRAM_WB) && z.bd_wb_limit == 3);
    prepare();
    access_slot(0);
    on_read = compete;
    assert(wb("huge") == -EIO && submitted == 1 && !z.bd_wb_limit && blocks == 1);
    assert(flag(1, ZRAM_WB) && !flag(0, ZRAM_UNDER_WB) && !flag(0, ZRAM_IDLE));
    prepare();
    on_read = replace;
    flush("idle 1");
    assert(submitted == 1 && !z.bd_wb_limit && blocks == 1);
    assert(flag(0, ZRAM_CAMERA) && !flag(0, ZRAM_WB) && flag(1, ZRAM_WB));
    prepare();
    on_submit = replace;
    z.bd_wb_limit = 2;
    flush("idle 1");
    assert(submitted == 1 && z.bd_wb_limit == 1 && !blocks && z.stats.bd_writes == 1);
    assert(flag(0, ZRAM_CAMERA) && !flag(0, ZRAM_WB) && !rounds(0) && rounds(1) == 2);
    prepare();
    on_submit = cancel;
    assert(wb("idle 2") == -EINTR && submitted == 1 && !blocks && !z.bd_wb_limit);
    sigdelset(&group.shared_pending.signal, SIGUSR1);
    assert(!flag(0, ZRAM_UNDER_WB) && !flag(0, ZRAM_WB) && !rounds(0));
}
#endif

int main(void)
{
#if ZRAM_EXTM
    commands();
    aging();
    races();
    fresh();
    stats("0 0 0 0 0 0 0 0 0 0\n");
#else
    fresh();
    store(0, PAGE_SIZE, NULL);
    all();
    assert(!rounds(0));
    reject("idle 1"); reject("idle 1 1");
    access_slot(0);
    flush("huge");
    assert(submitted == 1 && flag(0, ZRAM_WB));
    fresh();
    store(SLOTS - 1, PAGE_SIZE, NULL);
    z.wb_limit_enable = true;
    char quota[16];
    int len = snprintf(quota, sizeof(quota), "%lu", PAGE_SIZE / 4096 - 1);
    assert(writeback_limit_store(NULL, NULL, quota, len) == len);
    assert(wb("huge") == -EIO && !submitted && !blocks);
    assert(z.bd_wb_limit == PAGE_SIZE / 4096 - 1);
    z.bd_wb_limit++;
    flush("huge");
    assert(submitted == 1 && flag(SLOTS - 1, ZRAM_WB) && !z.bd_wb_limit);
    fresh();
#endif
    assert(!handlers.siglock);
    return 0;
}
"""


def main(root):
    source = "\n".join([PREAMBLE, *callbacks(root), CHECK])
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "zram-idle"
        target = ["-DPAGE_SHIFT=12", "-DCONFIG_MEMCG", "-DCONFIG_ARM64", "-DEXPECT_EXTM=1"]
        for settings in (target, [*target, "-DCONFIG_ZRAM_MEMORY_TRACKING"],
                         ["-DPAGE_SHIFT=14", "-DCONFIG_ARM64", "-DEXPECT_EXTM=0"],
                         ["-DPAGE_SHIFT=12", "-DEXPECT_EXTM=0"]):
            subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-Wall", "-Wextra",
                            "-Werror", "-Wno-unused-parameter", "-fno-strict-aliasing", *settings,
                            "-x", "c", "-", "-o", exe], cwd=tmp, input=source, text=True, check=True)
            subprocess.run([exe], cwd=tmp, check=True, timeout=10)
    print("zram idle: ten age buckets, selection, camera exclusion, quota and cancellation passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
