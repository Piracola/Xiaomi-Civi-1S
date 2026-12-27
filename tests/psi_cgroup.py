# SPDX-License-Identifier: GPL-2.0-only
"""Run 5.4 PSI boot, pressure callbacks, group lifetime and accounting on a host."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from display_thermal import extract


def functions(root):
    psi = (root / "kernel/sched/psi.c").read_text()
    cgroup = (root / "kernel/cgroup/cgroup.c").read_text()
    cg_header = (root / "include/linux/cgroup.h").read_text()
    kernfs = (root / "include/linux/kernfs.h").read_text()
    stats = (root / "kernel/sched/stats.h").read_text()
    types = (root / "include/linux/psi_types.h").read_text()
    convert = (root / "lib/kstrtox.c").read_text()
    # The file mask and global read/trigger guards are separate from the
    # accounting key. In particular, psi=0 alone need not remove the files.
    assert '__setup("cgroup_disable=", cgroup_disable);' in cgroup
    assert '__setup("psi=", setup_psi);' in psi
    for resource in ("cpu", "memory", "io"):
        assert re.search(rf'\.name\s*=\s*"{resource}\.pressure",\s*'
                         r'\.flags\s*=\s*CFTYPE_PRESSURE,\s*'
                         rf'\.seq_show\s*=\s*cgroup_{resource}_pressure_show,\s*'
                         rf'\.write\s*=\s*cgroup_{resource}_pressure_write,', cgroup)
        assert f'proc_create("pressure/{resource}"' in psi
    skip = "if ((cft->flags & CFTYPE_PRESSURE) && !cgroup_psi_enabled()) continue;"
    assert " ".join(cgroup.split()).count(skip) == 3
    guards = {
        "psi_show": ("-EOPNOTSUPP", "group->"),
        "psi_trigger_create": ("ERR_PTR(-EOPNOTSUPP)", "sscanf("),
        "psi_trigger_poll": ("DEFAULT_POLLMASK | EPOLLERR | EPOLLPRI", "smp_load_acquire("),
        "psi_write": ("-EOPNOTSUPP", "if (!nbytes)"),
    }
    for name, (result, first_use) in guards.items():
        body = extract(psi, rf"^[^\n]*\b{name}\(.*?^\}}")
        guard = f"if (static_branch_likely(&psi_disabled)) return {result};"
        assert guard in " ".join(body[:body.index(first_use)].split())
        assert "psi_cgroups_enabled" not in body

    yield types[types.index("enum psi_task_count"):types.index("struct psi_group_cpu {")]
    yield MODEL
    yield extract(kernfs, r"^static inline ino_t kernfs_id_ino\(.*?^\}")
    yield extract(kernfs, r"^static inline ino_t kernfs_ino\(.*?^\}")
    yield extract(cg_header, r"^static inline u64 cgroup_id\(.*?^\}")
    yield extract(cg_header, r"^static inline ino_t cgroup_ino\(.*?^\}")
    yield extract(cg_header, r"^static inline struct cgroup \*cgroup_parent\(.*?^\}")
    yield extract(convert, r"^int kstrtobool\(.*?^\}")
    yield extract(cgroup, r"^enum cgroup_opt_features \{.*?^static u16 cgroup_feature_disable_mask.*?;")
    yield extract(cgroup, r"^static int __init cgroup_disable\(.*?^\}")
    yield extract(cgroup, r"^bool cgroup_psi_enabled\(.*?^\}")
    yield extract(psi, r"^DEFINE_STATIC_KEY_FALSE\(psi_disabled\);.*?^static int __init setup_psi\(.*?^\}")
    yield extract(psi, r"^void __init psi_init\(.*?^\}")
    yield extract(psi, r"^static bool test_state\(.*?^\}")
    yield extract(psi, r"^static u32 psi_group_change\(.*?^void psi_memstall_tick\(.*?^\}")
    yield extract(stats, r"^static inline void psi_task_tick\(.*?^\}")
    yield extract(psi, r"^int psi_cgroup_alloc\(.*?^void cgroup_move_task\(.*?^\}")
    yield PRESSURE
    yield extract(cgroup, r"^static int cgroup_io_pressure_show\(.*?"
                          r"^static ssize_t cgroup_cpu_pressure_write\(.*?^\}")


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>

typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define CONFIG_PSI 1
#define CONFIG_CGROUPS 1
#define __init
#define __read_mostly
#define DEFINE_STATIC_KEY_FALSE(k) bool k = false
#define DEFINE_STATIC_KEY_TRUE(k) bool k = true
#define static_branch_enable(k) (*(k) = true)
#define static_branch_disable(k) (*(k) = false)
#define static_branch_likely(k) (*(k))
#define pr_info(...) ((void)0)
#define printk_deferred(...) assert(0)
#define WARN_ONCE(cond,...) assert(!(cond))
#define unlikely(x) (x)
#define PSI_FREQ 501
#define jiffies_to_nsecs(n) (n)
struct cgroup_subsys { const char *name, *legacy_name; };
static struct cgroup_subsys cpu = {"cpu", "cpu"};
static bool cpu_key = true;
static bool *cgroup_subsys_enabled_key[] = { &cpu_key };
#define for_each_subsys(ss,i) for ((i)=0, (ss)=&cpu; (i)<1; (i)++)

enum { PF_MEMSTALL = 1, PF_WQ_WORKER = 2, CPUS = 4 };
struct psi_group_cpu {
    unsigned int tasks[NR_PSI_TASK_COUNTS], seq, records, ticks, state_mask;
};
struct psi_group {
    struct psi_group_cpu *pcpu;
    bool ready, avgs_work;
    unsigned int poll_states, polls;
};
struct kernfs_node { u64 id; };
struct cgroup_subsys_state { struct cgroup_subsys_state *parent; };
struct cgroup {
    struct kernfs_node *kn;
    struct cgroup_subsys_state self;
    struct psi_group psi;
};
struct css_set { struct cgroup *dfl_cgrp; };
struct task_struct {
    int pid, flags, psi_flags;
    bool queued, in_iowait;
    struct css_set *cgroups;
};
struct rq { struct task_struct *curr; };
struct rq_flags { int unused; };
static struct rq queue;
static struct psi_group_cpu system_pcpu[CPUS];
static struct psi_group psi_system = {.pcpu = system_pcpu};
static int psi_period, psi_bug, allocs, frees, inits, cancels, locks, assignments;
static bool fail, locked;
#define container_of(ptr,type,member) ((type *)((char *)(ptr) - offsetof(type,member)))
#define cgroup_psi(g) (&(g)->psi)
#define task_cpu(t) (CPUS - 1)
#define cpu_of(rq) (CPUS - 1)
#define task_on_rq_queued(t) ((t)->queued)
#define per_cpu_ptr(p,c) (&(p)[c])
#define write_seqcount_begin(s) assert(!(*(s))++)
#define write_seqcount_end(s) assert(1 == (*(s))--)
#define wq_worker_last_func(task) 0
#define psi_avgs_work 1
#define delayed_work_pending(w) (*(w))
#define schedule_delayed_work(w,n) (*(w) = true)
#define psi_schedule_poll_work(g,n) ((g)->polls++)
#define rcu_assign_pointer(ptr,to) do { \
    assert(locked == psi_cgroups_enabled); assignments++; (ptr) = (to); \
} while (0)

static struct rq *task_rq_lock(struct task_struct *task, struct rq_flags *rf)
{
    assert(!locked && task == queue.curr);
    locked = true;
    locks++;
    return &queue;
}
static void task_rq_unlock(struct rq *rq, struct task_struct *task, struct rq_flags *rf)
{
    assert(locked && rq == &queue && task == queue.curr);
    locked = false;
}
static void record_times(struct psi_group_cpu *pcpu, int id, bool tick)
{
    assert(id == CPUS - 1 && pcpu->seq == 1);
    pcpu->records++;
    pcpu->ticks += tick;
}
static struct psi_group_cpu *allocate(void)
{
    allocs++;
    return fail ? NULL : calloc(CPUS, sizeof(struct psi_group_cpu));
}
#define alloc_percpu(type) allocate()
static void group_init(struct psi_group *g)
{
    assert(g->pcpu && !g->ready && psi_period);
    g->ready = true;
    inits++;
}
static void cancel_delayed_work_sync(bool *work)
{
    *work = false;
    cancels++;
}
static void free_percpu(struct psi_group_cpu *pcpu)
{
    assert(pcpu && pcpu != system_pcpu && cancels == frees + 1);
    free(pcpu);
    frees++;
}
"""

PRESSURE = r"""
struct psi_trigger { int unused; };
struct seq_file { struct cgroup *cgroup; };
struct cgroup_file_ctx { struct { struct psi_trigger *trigger; } psi; };
struct kernfs_open_file { struct cgroup_file_ctx *priv; struct cgroup *kn; };
#define seq_css(seq) (seq)
#define cgroup_kn_lock_live(kn,wait) (kn)
#define cgroup_kn_unlock(kn) ((void)0)
#define cgroup_get(g) assert(!refs++)
#define cgroup_put(g) assert(refs-- == 1)
#define IS_ERR(ptr) ((intptr_t)(ptr) < 0)
#define PTR_ERR(ptr) ((intptr_t)(ptr))
#define smp_store_release(ptr,value) (*(ptr) = (value))
static int refs;
static struct psi_trigger trigger;
static struct psi_group *accessed;
static enum psi_res resource;

/* Observe the target before any collector could touch an uninitialized group. */
static int psi_show(struct seq_file *seq, struct psi_group *group, enum psi_res res)
{
    accessed = group;
    resource = res;
    return psi_disabled ? -EOPNOTSUPP : 0;
}
static struct psi_trigger *psi_trigger_create(struct psi_group *group, char *buf,
                                              size_t nbytes, enum psi_res res)
{
    assert(refs == 1);
    accessed = group;
    resource = res;
    return psi_disabled ? (struct psi_trigger *)(intptr_t)-EOPNOTSUPP : &trigger;
}
"""

CHECK = r"""
static void check_pressure(struct cgroup *cg, struct psi_group *target, bool enabled)
{
    int (*show[])(struct seq_file *, void *) = {
        cgroup_io_pressure_show, cgroup_memory_pressure_show, cgroup_cpu_pressure_show
    };
    ssize_t (*set[])(struct kernfs_open_file *, char *, size_t, loff_t) = {
        cgroup_io_pressure_write, cgroup_memory_pressure_write, cgroup_cpu_pressure_write
    };
    struct seq_file seq = {cg};
    char buf[] = "some 1000 500000";
    ssize_t len = strlen(buf);
    assert(target->ready == enabled && (!enabled || target->pcpu));
    for (enum psi_res i = PSI_IO; i < NR_PSI_RESOURCES; i++) {
        struct cgroup_file_ctx ctx = {0};
        struct kernfs_open_file of = {&ctx, cg};
        accessed = NULL;
        assert(show[i](&seq, NULL) == (enabled ? 0 : -EOPNOTSUPP));
        assert(accessed == target && resource == i);
        accessed = NULL;
        assert(set[i](&of, buf, len, 0) == (enabled ? len : -EOPNOTSUPP));
        assert(accessed == target && resource == i && !refs);
        assert(ctx.psi.trigger == (enabled ? &trigger : NULL));
        if (enabled)
            assert(set[i](&of, buf, len, 0) == -EBUSY && !refs);
    }
}

static void check_counts(struct psi_group *g, int bits)
{
    assert(g->ready && g->pcpu);
    for (int cpu = 0; cpu < CPUS; cpu++)
        for (int i = 0; i < NR_PSI_TASK_COUNTS; i++)
            assert(g->pcpu[cpu].tasks[i] == (cpu == CPUS - 1 && (bits & (1 << i))));
}

static void move(struct css_set *src, struct css_set *dst, int flags, bool global, bool groups)
{
    struct task_struct task = {.pid = 42, .cgroups = src, .queued = flags & TSK_RUNNING,
        .in_iowait = flags & TSK_IOWAIT, .flags = flags & TSK_MEMSTALL ? PF_MEMSTALL : 0};
    struct psi_group_cpu *system = &system_pcpu[CPUS-1];
    unsigned int ticks = system->ticks, polls = psi_system.polls;
    queue.curr = &task;
    if (global && flags)
        psi_task_change(&task, 0, flags);
    psi_task_tick(&queue);
    assert(system->ticks == ticks + (global && (flags & TSK_MEMSTALL)));
    assert(psi_system.polls == polls + (global && (flags & TSK_MEMSTALL)));
    if (groups)
        check_counts(&src->dfl_cgrp->psi, flags);
    unsigned int before = system->records;
    assignments = locks = 0;
    cgroup_move_task(&task, dst);
    assert(!locked && locks == groups && assignments == 1 && task.cgroups == dst);
    assert(system->records == before + (groups && flags ? 2 : 0));
    assert(task.psi_flags == (global ? flags : 0) && !psi_bug);
    if (global)
        check_counts(&psi_system, flags);
    if (groups) {
        check_counts(&src->dfl_cgrp->psi, 0);
        check_counts(&dst->dfl_cgrp->psi, flags);
        check_counts(&cgroup_parent(dst->dfl_cgrp)->psi, flags);
    }
    if (global && flags)
        psi_task_change(&task, flags, 0);
    if (global)
        check_counts(&psi_system, 0);
}

int main(int argc, char **argv)
{
    bool global = atoi(argv[1]), groups = atoi(argv[2]), visible = atoi(argv[3]);
    /* kernfs stores the generation above the inode, including on this arm64 tree. */
    struct kernfs_node root_kn = {(1ULL << 32) | 1}, child_kn = {(1ULL << 32) | 2};
    struct cgroup root = {.kn=&root_kn}, parent = {.kn=&child_kn, .self.parent=&root.self};
    struct cgroup a = {.self.parent=&parent.self}, b = {.self.parent=&parent.self};
    struct cgroup rollback = {.self.parent=&root.self};
    struct css_set src = {&a}, dst = {&b};
    for (int i = 4; i < argc; ++i) {
        if (!strncmp(argv[i], "cgroup_disable=", 15))
            assert(cgroup_disable(argv[i]+15) == 1);
        else {
            assert(!strncmp(argv[i], "psi=", 4));
            assert(setup_psi(argv[i]+4) == 1);
        }
    }
    psi_init();
    assert(cgroup_psi_enabled() == visible);
    assert(psi_disabled == !global && psi_cgroups_enabled == groups);
    assert(psi_system.ready == global && inits == global);
    if (global)
        psi_system.poll_states = 1 << PSI_MEM_SOME;

    fail = true;
    assert(psi_cgroup_alloc(&rollback) == (groups ? -ENOMEM : 0));
    assert(allocs == groups && !rollback.psi.pcpu && !rollback.psi.ready);
    fail = false;
    /* A later creation failure, e.g. cgroup_bpf_inherit(), must unwind. */
    assert(!psi_cgroup_alloc(&rollback));
    psi_cgroup_free(&rollback);
    assert(cancels == groups && frees == groups);
    assert(!psi_cgroup_alloc(&parent) && !psi_cgroup_alloc(&a) && !psi_cgroup_alloc(&b));
    assert(allocs == 5 * groups && inits == global + 4 * groups);
    assert(cgroup_id(&root) != 1 && cgroup_ino(&root) == 1 && !cgroup_parent(&root));
    assert(cgroup_ino(&parent) != 1 && cgroup_parent(&parent) == &root);
    if (visible) {
        check_pressure(&root, &psi_system, global);
        check_pressure(&parent, &parent.psi, global);
    }
    for (int bits = 0; bits < 8; bits++) {
        if ((bits & TSK_RUNNING) && (bits & TSK_IOWAIT))
            continue;
        move(&src, &dst, bits, global, groups);
        move(&dst, &src, bits, global, groups);
    }
    assert(!root.psi.ready && !root.psi.pcpu);
    assert(psi_system.avgs_work == global && a.psi.avgs_work == groups);
    psi_cgroup_free(&a);
    psi_cgroup_free(&b);
    psi_cgroup_free(&parent);
    assert(frees == 4 * groups && cancels == frees && !psi_bug);
}
"""


def main(root):
    source = "\n".join([*functions(root), CHECK])
    cases = [
        (True, True, True, []),
        (True, False, False, ["cgroup_disable=pressure"]),
        (True, False, False, ["cgroup_disable=pressure", "psi=1"]),
        (True, False, False, ["psi=on", "cgroup_disable=cpu,,pressure,pressure"]),
        (True, True, True, ["cgroup_disable=pressurex", "psi=1"]),
        (False, False, True, ["psi=0"]),
        (False, False, False, ["cgroup_disable=pressure", "psi=off"]),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "psi"
        for default_off in (False, True):
            options = ["-DCONFIG_PSI_DEFAULT_DISABLED"] if default_off else []
            subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-O2",
                            "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                            *options, "-x", "c", "-", "-o", exe], input=source,
                           text=True, cwd=tmp, check=True)
            for enabled, groups, visible, args in cases:
                if default_off and not any(arg.startswith("psi=") for arg in args):
                    enabled = groups = False
                expected = [str(int(value)) for value in (enabled, groups, visible)]
                subprocess.run([exe, *expected, *args], cwd=tmp, check=True, timeout=5)
    print("PSI: 14 boot cases, root and child pressure callbacks, allocation failures, "
          "rollback and 168 task moves passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
