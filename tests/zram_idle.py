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
struct gendisk { struct request_queue *queue; void *private_data; };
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


def reset_callbacks(root):
    zram = root / "drivers/block/zram"
    src = (zram / "zram_drv.c").read_text()
    header = (zram / "zram_drv.h").read_text()
    convert = (root / "lib/kstrtox.c").read_text()
    yield extract(header, r"^#define ZRAM_FLAG_SHIFT .*?^struct zram \{.*?^\};")
    yield RESET_MODEL
    yield extract(convert, r"^const char \*_parse_integer_fixup_radix\(.*?^int kstrtoull\(.*?^\}")
    yield extract(convert, r"^int kstrtou16\(.*?^\}")
    yield extract(src, r"^static inline bool init_done\(.*?^\}")
    yield extract(src, r"^static ssize_t disksize_show\(.*?^\}")
    yield extract(src, r"^static void reset_bdev\(.*?^static ssize_t backing_dev_store\(.*?^\}")
    yield extract(src, r"^static void zram_meta_free\(.*?^static bool zram_meta_alloc\(.*?^\}")
    yield extract(src, r"^static void zram_reset_device\(.*?^static ssize_t reset_store\(.*?^\}")
    yield extract(src, r"^static int zram_open\(.*?^\}")
    yield extract(src, r"^static ssize_t read_block_state\(.*?^\}")
    yield extract(src, r"^static int zram_remove\(.*?^\}")


RESET_MODEL = r"""
#include <pthread.h>
#include <stdint.h>
#include <sys/stat.h>

typedef unsigned short u16;
typedef long long s64;
typedef unsigned int fmode_t;
struct device;
struct device_attribute;
struct backing_dev_info { unsigned capabilities; };
struct request_queue { struct backing_dev_info *backing_dev_info; };
struct block_device { int bd_openers, bd_mutex, refs; unsigned size; struct gendisk *bd_disk; };
struct inode { int i_mode; struct block_device *dev; };
struct address_space { struct inode *host; };
struct file { struct address_space *f_mapping; void *private_data; const char *name; int refs; };
enum { BDI_CAP_SYNCHRONOUS_IO = 1, FMODE_READ = 1, FMODE_WRITE = 2, FMODE_EXCL = 4 };
static struct backing_dev_info bdi = { BDI_CAP_SYNCHRONOUS_IO };
static struct request_queue queue = { &bdi };
static struct gendisk disk = { .queue = &queue };
static struct zram z = { .disk = &disk };
static struct block_device device = { .bd_disk = &disk }, replacement;
static struct block_device *part0 = &device;
static struct block_device backend[2] = {{.size = 512}, {.size = 1024}};
static struct inode inodes[] = {{S_IFBLK, backend}, {S_IFBLK, backend+1}};
static struct address_space mapping[] = {{inodes}, {inodes+1}};
static struct file files[] = {{.f_mapping = mapping, .name = "a"},
                              {.f_mapping = mapping+1, .name = "b"}};
static unsigned long capacity, huge_class_size;
static enum { OK, OPEN, CLAIM, BITMAP, BLOCKSIZE, TABLE, POOL, COMP } fault;
static enum { NONE, FREE_SLOT, DESTROY_COMP, CLOSE_FILE } pause_at;

/* Rendezvous inside teardown. A second thread must encounter the held lock. */
static pthread_rwlock_t gate = PTHREAD_RWLOCK_INITIALIZER;
static pthread_barrier_t barrier;
static _Thread_local bool contender, owns_device;
static bool detached;
static void rendezvous(void)
{
    int rc = pthread_barrier_wait(&barrier);
    assert(!rc || rc == PTHREAD_BARRIER_SERIAL_THREAD);
}
static void checkpoint(int step)
{
    if (pause_at != step)
        return;
    pause_at = NONE;
    rendezvous();
    rendezvous();
}
static void acquire(struct rw_semaphore *sem, bool write)
{
    assert(sem == &z.init_lock && !owns_device);
    if (contender) {
        int rc = write ? pthread_rwlock_trywrlock(&gate) : pthread_rwlock_tryrdlock(&gate);
        assert(rc == EBUSY);
        contender = false;
        rendezvous();
    }
    assert(!(write ? pthread_rwlock_wrlock(&gate) : pthread_rwlock_rdlock(&gate)));
}
#define down_write(l) acquire(l, true)
#define down_read(l) acquire(l, false)
#define up_write(l) assert((l) == &z.init_lock && !pthread_rwlock_unlock(&gate))
#define up_read up_write
static void mutex_lock(int *m)
{
    assert(m == &device.bd_mutex && device.refs && !owns_device && !*m);
    if (!detached)
        assert(disk.private_data == &z);
    owns_device = true;
    *m = 1;
}
static void mutex_unlock(int *m)
{
    assert(m == &device.bd_mutex && device.refs && owns_device && *m);
    if (part0 != &device) {
        assert(!disk.private_data);
        detached = true;
    }
    owns_device = false;
    *m = 0;
}
#define mutex_is_locked(m) (owns_device && *(m))
#define WARN_ON(cond) assert(!(cond))
#define bdget_disk(d,n) (assert((d) == &disk && !(n)), part0->refs++, part0)
#define bdput(d) assert(!owns_device && (d)->refs-- > 0)
#define fsync_bdev(b) assert(z.claim && !(b)->bd_mutex)
#define set_capacity(d,n) (capacity = (n))
#define revalidate_disk(d) assert(!owns_device)
#define part_stat_set_all(part,n) ((void)0)
#define pr_info(...) ((void)0)
#define pr_err(...) ((void)0)
#define dev_to_zram(d) (&z)
#define scnprintf snprintf
#define memparse(s,end) strtoull(s, end, 10)
#define SECTOR_SHIFT 9
#define PAGE_ALIGN(n) (((n) + PAGE_SIZE - 1) & ~(PAGE_SIZE - 1))
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define kmalloc(n,gfp) malloc(n)
static void kfree(void *p) { if (p != &z) free(p); }
#define kvfree(p) free(p)
#define kvzalloc(n,gfp) (fault == BITMAP ? NULL : calloc(1, (n)))
#define BITS_TO_LONGS(n) (((n) + BITS_PER_LONG - 1) / BITS_PER_LONG)
#define strlcpy(dst,src,n) snprintf(dst, n, "%s", src)
#define filp_open(name,flags,mode) open_file(name)
static struct file *open_file(const char *name)
{
    struct file *f = &files[!strcmp(name, "b")];
    assert(!strcmp(f->name, name));
    if (fault == OPEN)
        return ERR_PTR(-ENOENT);
    f->refs++;
    return f;
}
#define file_path(f,buf,n) strcpy(buf, (f)->name)
#define I_BDEV(inode) ((inode)->dev)
#define bdgrab(b) (b)
#define blkdev_get(b,flags,d) (fault == CLAIM ? -EBUSY : ((b)->refs++, 0))
#define i_size_read(inode) (32 * PAGE_SIZE)
#define block_size(b) ((b)->size)
#define set_blocksize(b,n) ((n) == PAGE_SIZE && fault == BLOCKSIZE ? -EIO : ((b)->size = (n), 0))
#define blkdev_put(b,flags) assert(!owns_device && (b)->refs-- > 0)
#define filp_close(f,c) (checkpoint(CLOSE_FILE), assert(!owns_device && (f)->refs-- > 0))
#define array_size(n,m) ((n) * (m))
#define vzalloc(n) (fault == TABLE ? NULL : calloc(1, (n)))
#define zs_create_pool(name) (fault == POOL ? NULL : malloc(1))
#define zs_huge_class_size(pool) PAGE_SIZE
#define zcomp_create(name) (fault == COMP ? ERR_PTR(-ENOMEM) : malloc(1))
#define zram_free_page(d,i) do { assert((d)->table && (d)->mem_pool); checkpoint(FREE_SLOT); } while (0)
#define zs_destroy_pool(pool) free(pool)
#define vfree(table) free(table)
#define zcomp_destroy(c) do { assert(c); checkpoint(DESTROY_COMP); free(c); } while (0)

#define __user
struct timespec64 { s64 tv_sec; unsigned long tv_nsec; };
static void *shrink_before_lock(size_t len);
#define kvmalloc(len,gfp) shrink_before_lock(len)
#define ktime_to_timespec64(t) ((struct timespec64){0})
#define NSEC_PER_USEC 1000
#define zram_slot_lock(d,i) assert((unsigned long)(i) < (d)->disksize / PAGE_SIZE)
#define zram_slot_unlock(d,i) ((void)0)
#define zram_allocated(d,i) false
#define zram_test_flag(d,i,f) false
#define copy_to_user(dst,src,n) (memcpy(dst, src, n), 0)
#define zram_debugfs_unregister(d) ((void)0)
static void del_gendisk(struct gendisk *d);
static void check_empty(int refs);
#define blk_cleanup_queue(q) (assert(detached), check_empty(1))
#define put_disk(d) ((void)0)
"""


RESET_CHECK = r"""
#define bind_to(s) backing_dev_store(NULL, NULL, s, sizeof(s) - 1)
#define resize(s) disksize_store(NULL, NULL, s, sizeof(s) - 1)
#define reset() assert(reset_store(NULL, NULL, "1", 1) == 1)

static void check_empty(int refs)
{
    assert(!z.disksize && !capacity && !z.table && !z.mem_pool && !z.comp);
    assert(!z.backing_dev && !z.bdev && !z.bitmap && !z.nr_pages && !z.old_block_size);
    assert(device.refs == refs && !device.bd_mutex && !z.limit_pages && !z.stats.bd_writes);
    assert(bdi.capabilities == BDI_CAP_SYNCHRONOUS_IO);
    for (int i = 0; i < 2; i++)
        assert(!files[i].refs && !backend[i].refs && backend[i].size == (512U << i));
}
static void *reset_thread(void *arg)
{
    reset();
    return NULL;
}
enum operation { RESIZE, REBIND, READ_SIZE, READ_BACKEND };
static void overlap(int step, enum operation op)
{
    pthread_t thread;
    char buf[PAGE_SIZE];

    assert(bind_to("a") == 1 && resize("65536") == 5);
    z.stats.bd_writes = 8;
    z.bd_wb_limit = 7;
    z.wb_limit_enable = true;
    z.limit_pages = 4;
    pause_at = step;
    assert(!pthread_create(&thread, NULL, reset_thread, NULL));
    rendezvous();
    contender = true;
    switch (op) {
    case RESIZE: assert(resize("8192") == 4); break;
    case REBIND: assert(bind_to("b\n") == 2); break;
    case READ_SIZE:
        assert(disksize_show(NULL, NULL, buf) == 2 && !strcmp(buf, "0\n"));
        break;
    case READ_BACKEND:
        assert(backing_dev_show(NULL, NULL, buf) == 5 && !memcmp(buf, "none\n", 5));
        break;
    }
    assert(!contender && !pthread_join(thread, NULL));
    assert(!z.claim && !z.limit_pages && !z.stats.bd_writes);
    assert(z.wb_limit_enable && z.bd_wb_limit == 7);
    if (op == RESIZE) {
        assert(z.disksize == 8192 && capacity == 16 && z.table && z.mem_pool && z.comp);
        assert(!z.bdev && !z.backing_dev && !z.bitmap);
    }
    if (op == REBIND) {
        assert(z.backing_dev == &files[1] && z.bdev == &backend[1] && z.bitmap && z.nr_pages == 32);
        assert(!files[0].refs && !backend[0].refs && !z.disksize && !bdi.capabilities);
        assert(resize("8192") == 4);
    }
    reset();
    check_empty(0);
}
static void failures(void)
{
    assert(bind_to("a") == 1);
    /* Replacing a binding with the same bdev must preserve the original size. */
    assert(bind_to("a\n") == 2 && backend[0].size == PAGE_SIZE && z.old_block_size == 512);
    assert(files[0].refs == 1 && backend[0].refs == 1);
    for (fault = OPEN; fault <= BLOCKSIZE; fault++) {
        int expected = fault == OPEN ? -ENOENT : fault == CLAIM ? -EBUSY :
                       fault == BITMAP ? -ENOMEM : -EIO;
        assert(bind_to("b") == expected);
        assert(z.backing_dev == &files[0] && files[0].refs == 1 && backend[0].refs == 1);
        assert(!files[1].refs && !backend[1].refs && backend[1].size == 1024);
    }
    fault = OK;
    assert(resize("18446744073709551615") == -EINVAL);
    reset();
    check_empty(0);
    for (fault = TABLE; fault <= COMP; fault++) {
        assert(bind_to("a") == 1);
        assert(resize("8192") == -ENOMEM);
        assert(!z.disksize && !z.table && !z.mem_pool && !z.comp && !capacity);
        assert(z.backing_dev == &files[0] && z.bitmap);
        reset();
        reset();
        check_empty(0);
    }
    fault = OK;
    assert(bind_to("a") == 1 && resize("1") == 1);
    assert(bind_to("b") == -EBUSY && resize("8192") == -EBUSY);
    device.bd_openers = 1;
    assert(reset_store(NULL, NULL, "1", 1) == -EBUSY);
    assert(zram_remove(&z) == -EBUSY);
    device.bd_openers = 0;
    z.claim = true;
    assert(reset_store(NULL, NULL, "1", 1) == -EBUSY);
    assert(zram_remove(&z) == -EBUSY);
    z.claim = false;
    assert(reset_store(NULL, NULL, "0", 1) == -EINVAL);
    assert(z.disksize == PAGE_SIZE && z.backing_dev == &files[0]);
    reset();
    check_empty(0);
}
static void *shrink_before_lock(size_t len)
{
    reset();
    assert(resize("1") == 1);
    return malloc(len);
}
static void del_gendisk(struct gendisk *d)
{
    /* The opener pins the old bdev and disk. Unhashing changes new lookups. */
    assert(d == &disk && d->private_data == &z && part0 == &device);
    check_empty(2);
    mutex_lock(&device.bd_mutex);
    assert(zram_open(&device, FMODE_READ) == -EBUSY);
    mutex_unlock(&device.bd_mutex);
    part0 = &replacement;
    /* Model a last pair of sysfs stores before attribute removal finishes. */
    assert(z.claim && bind_to("b") == 1 && resize("8192") == 4);
    assert(d->private_data == &z);
}
static void remove_with_opener(void)
{
    struct block_device *old = bdget_disk(&disk, 0);
    mutex_lock(&old->bd_mutex);
    assert(!zram_open(old, FMODE_READ));
    mutex_unlock(&old->bd_mutex);
    assert(!zram_remove(&z));
    assert(detached && part0 != old && !replacement.refs);
    /* An open that already passed lookup reaches the driver after removal. */
    mutex_lock(&old->bd_mutex);
    assert(zram_open(old, FMODE_READ) == -ENXIO);
    mutex_unlock(&old->bd_mutex);
    bdput(old);
    check_empty(0);
}
int main(void)
{
    struct file debug = { .private_data = &z };
    loff_t pos = 0;
    char buf[128];

    disk.private_data = &z;
    assert(!pthread_barrier_init(&barrier, NULL, 2));
    for (int stage = FREE_SLOT; stage <= CLOSE_FILE; stage++)
        for (int op = RESIZE; op <= READ_BACKEND; op++)
            overlap(stage, op);
    assert(!pthread_barrier_destroy(&barrier));
    failures();
    assert(resize("65536") == 5);
    assert(!read_block_state(&debug, buf, sizeof(buf), &pos) && pos == 1);
    remove_with_opener();
    puts("zram reset: 12 lock interleavings, 7 setup faults, resize, rebind and late open passed");
}
"""


def main(root):
    source = "\n".join([PREAMBLE, *callbacks(root), CHECK])
    reset = "\n".join([PREAMBLE, *reset_callbacks(root), RESET_CHECK])
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "zram-idle"
        target = ["-DPAGE_SHIFT=12", "-DCONFIG_MEMCG", "-DCONFIG_ARM64", "-DEXPECT_EXTM=1"]
        for code, settings in (
            (source, target),
            (source, [*target, "-DCONFIG_ZRAM_MEMORY_TRACKING"]),
            (source, ["-DPAGE_SHIFT=14", "-DCONFIG_ARM64", "-DEXPECT_EXTM=0"]),
            (source, ["-DPAGE_SHIFT=12", "-DEXPECT_EXTM=0"]),
            (reset, [*target, "-DCONFIG_ZRAM_MEMORY_TRACKING", "-pthread", "-Wno-sign-compare"]),
        ):
            subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-Wall", "-Wextra",
                            "-Werror", "-Wno-unused-parameter", "-fno-strict-aliasing", *settings,
                            "-x", "c", "-", "-o", exe], cwd=tmp, input=code, text=True, check=True)
            subprocess.run([exe], cwd=tmp, check=True, timeout=10)
    print("zram idle: ten age buckets, selection, camera exclusion, quota and cancellation passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
