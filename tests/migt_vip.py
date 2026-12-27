# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the patched mi_viptask callbacks, exit hook and WALT cluster order."""
from pathlib import Path
import subprocess
import sys
import tempfile


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <pthread.h>
#include <sched.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef uint32_t u32;
struct kobject;
struct kobj_attribute;
struct signal_struct { unsigned int flags; void *group_exit_task; };
struct task_struct {
    pid_t pid;
    unsigned int flags;
    void *mm;
    struct signal_struct *signal;
    long state;
    bool pi_lock;
};
enum { PID_MAX_LIMIT = 4194304, PF_EXITING = 4, PF_KTHREAD = 8,
       SIGNAL_GROUP_EXIT = 4, PAGE_SIZE = 4096 };
static struct task_struct tasks[128];
static struct signal_struct signals[128];
static unsigned long jiffies = 100;
#define time_after(a, b) ((long)((b) - (a)) < 0)
#define time_before(a, b) time_after(b, a)
#define min(a, b) ((a) < (b) ? (a) : (b))
#define scnprintf snprintf

static int init_user_ns, init_pid_ns;
static int *uns = &init_user_ns, *pns = &init_pid_ns;
static int uid = 1000, euid = 1000;
static u32 sid = 1, labels;
static char *context = "u:r:system_server:s0";
#define current_user_ns() uns
#define task_active_pid_ns(t) pns
#define current_uid() uid
#define current_euid() euid
#define uid_eq(a,b) ((a) == (b))
#define KUIDT_INIT(x) (x)
#define security_cred_getsecid(c, s) (*(s) = sid)
static int security_secid_to_secctx(u32 id, char **label, u32 *len)
{
    assert(id == sid && id);
    if (!context)
        return -ENOMEM;
    *label = context;
    *len = strlen(context) + 1;
    __atomic_add_fetch(&labels, 1, __ATOMIC_SEQ_CST);
    return 0;
}
static void security_release_secctx(char *label, u32 len)
{
    assert(label == context && len == strlen(context) + 1);
    __atomic_sub_fetch(&labels, 1, __ATOMIC_SEQ_CST);
}

#define READ_ONCE(x) __atomic_load_n(&(x), __ATOMIC_SEQ_CST)
#define WRITE_ONCE(x, y) __atomic_store_n(&(x), (y), __ATOMIC_SEQ_CST)
#define DEFINE_SEQLOCK(name) unsigned int name
static pthread_mutex_t writers = PTHREAD_MUTEX_INITIALIZER;
static _Thread_local bool writing;
#define write_seqlock_irqsave(lock, flags) do { \
    assert(!writing && !pthread_mutex_lock(&writers)); \
    (flags) = writing = true; \
    assert(__atomic_add_fetch((lock), 1, __ATOMIC_SEQ_CST) & 1); \
} while (0)
#define write_sequnlock_irqrestore(lock, flags) do { \
    assert(writing && (flags)); \
    assert(!(__atomic_add_fetch((lock), 1, __ATOMIC_SEQ_CST) & 1)); \
    writing = false; \
    assert(!pthread_mutex_unlock(&writers)); \
} while (0)
static unsigned int read_seqbegin(unsigned int *lock)
{
    unsigned int seq;
    assert(!writing);
    while ((seq = READ_ONCE(*lock)) & 1)
        sched_yield();
    return seq;
}
#define read_seqretry(lock,seq) (READ_ONCE(*(lock)) != (seq))

static _Thread_local bool rcu;
static bool exit_on_lookup;
void migt_vip_exit(struct task_struct *p);
#define rcu_read_lock() do { assert(!rcu); rcu = true; } while (0)
#define rcu_read_unlock() do { assert(rcu); rcu = false; } while (0)
static struct task_struct *find_task_by_vpid(pid_t tid)
{
    assert(rcu && !writing && tid > 0);
    if (tid >= 128)
        return NULL;
    if (exit_on_lookup) {
        tasks[tid].flags |= PF_EXITING;
        migt_vip_exit(&tasks[tid]);
        exit_on_lookup = false;
    }
    return &tasks[tid];
}

enum { TASK_BOOST_ON_MID = 1, TASK_BOOST_ON_MAX = 2, SCHED_BOOST_ON_BIG = 2 };
enum { SD_BALANCE_EXEC = 4, SD_BALANCE_FORK = 8, SD_BALANCE_WAKE = 16,
       TASK_RUNNING = 0, TASK_INTERRUPTIBLE = 1, TASK_WAKING = 0x200 };
static int lock_checks, boost;
static bool clamp, wake_idle, latency;
static struct { bool vip, idle, boosted; int end; } result;
#define IS_ENABLED(x) (x)
#define CONFIG_MIGT_VIP 1
#define lockdep_assert_held(lock) do { assert(*(lock)); lock_checks++; } while (0)
#define per_task_boost(p) boost
#define uclamp_boosted(p) clamp
#define wake_to_idle(p) wake_idle
#define uclamp_latency_sensitive(p) latency
static int num_sched_clusters = 3, cpu_array[3][2], demand_calls;
static bool throttle, fits;
#define is_full_throttle_boost() throttle
#define task_boost_policy(p) 0
#define walt_task_skip_min_cpu(p) false
#define cpumask_first(mask) (*(mask))
static bool task_demand_fits(struct task_struct *p, int cpu)
{
    demand_calls++;
    return fits;
}
"""

CHECK = r"""
#define write_str(s) mi_viptask_store(NULL, NULL, s, sizeof(s) - 1)
#define accept(s) assert(write_str(s) == sizeof(s) - 1)
#define invalid(s) assert(write_str(s) == -EINVAL)
#define active(i) migt_vip_active(&tasks[i])
static void show(const char *s)
{
    char buf[PAGE_SIZE];
    assert(mi_viptask_show(NULL, NULL, buf) == (ssize_t)strlen(s));
    assert(!strcmp(buf, s));
    assert(!writing && !rcu && !labels);
}

static void denied(void)
{
    char buf[PAGE_SIZE];
    assert(write_str("42-1") == -EACCES);
    assert(mi_viptask_show(NULL, NULL, buf) == -EACCES);
    assert(!labels && !vip_count);
}

static void permissions(void)
{
    uns = &init_pid_ns; denied(); uns = &init_user_ns;
    pns = &init_user_ns; denied(); pns = &init_pid_ns;
    uid = 0; denied(); uid = 1000;
    euid = 10000; denied(); euid = 1000;
    sid = 0; denied(); sid = 1;
    context = "u:r:system_app:s0"; denied();
    context = "u:r:system_server:s0:c1"; denied();
    context = NULL; denied();
    context = "u:r:system_server:s0";
    show("0:0 0:0 0:0 \n");
}

static void requests(void)
{
    invalid(""); invalid("0-0"); invalid("1"); invalid("42:"); invalid("-10");
    invalid("42-"); invalid("42-1\n\n"); invalid("42-1\0"); invalid("42-0\0x");
    invalid("42::43-1"); invalid("42:43:44:45-1"); invalid("42-1-2");
    invalid("042-3"); invalid("42-01"); invalid("+42-1"); invalid("42-+3");
    invalid("42--1"); invalid("42-3 "); invalid("42- 3"); invalid("4194304-1");
    assert(write_str("4294967296-1") == -ERANGE);
    assert(write_str("42-4294967296") == -ERANGE);
    assert(write_str("999-1") == -ESRCH);
    show("0:0 0:0 0:0 \n");

    accept("42-0");
    jiffies += 29;
    assert(active(42) && !active(43));
    jiffies++;
    assert(!active(42));
    show("0:0 0:0 0:0 \n");
    accept("42:999:44-4294967295\n");
    show("42:2 0:2 44:2 \n");
    jiffies += 14999;
    assert(active(42) && active(44));
    jiffies++;
    assert(!active(42) && !active(44));
    accept("42:43:44-100");
    show("42:3 43:3 44:3 \n");
    accept("42:42-1");
    show("42:3 42:3 0:3 \n");
    jiffies++;
    assert(!active(42) && active(43) && active(44));
    accept("43-200");
    jiffies += 99;
    assert(active(43) && !active(44));
    show("43:1 0:1 0:1 \n");
    jiffies += 101;
    show("0:0 0:0 0:0 \n");
    jiffies = ULONG_MAX - 3;
    accept("50-6");
    assert(active(50));
    jiffies = 1;
    assert(active(50));
    jiffies = 2;
    assert(!active(50));
    show("0:0 0:0 0:0 \n");
}

static void lifetime(void)
{
    struct task_struct reuse = tasks[42];
    tasks[43].signal = tasks[42].signal;
    accept("42:43-15");
    assert(!migt_vip_active(&reuse));
    tasks[42].flags = PF_EXITING;
    assert(!active(42) && active(43));
    migt_vip_exit(&tasks[42]);
    tasks[42] = reuse;
    assert(!active(42));
    show("0:1 43:1 0:1 \n");
    accept("42-10");
    signals[42].flags = SIGNAL_GROUP_EXIT;
    assert(!active(42) && !active(43));
    assert(write_str("42:43-100") == -ESRCH);
    signals[42].flags = 0;
    assert(!active(42) && !active(43));
    signals[42].group_exit_task = &tasks[43];
    assert(write_str("42-1") == -ESRCH);
    signals[42].group_exit_task = NULL;
    tasks[43].signal = &signals[43];
    tasks[42].flags = PF_KTHREAD;
    assert(write_str("42-1") == -ESRCH);
    tasks[42].flags = 0;
    tasks[42].mm = NULL;
    assert(write_str("42-1") == -ESRCH);
    tasks[42] = reuse;
    accept("42-1");
    tasks[42].pid = 43;
    assert(!active(42));
    show("0:0 0:0 0:0 \n");
    tasks[42] = reuse;
    accept("42-1");
    exit_on_lookup = true;
    assert(write_str("42-100") == -ESRCH);
    tasks[42] = reuse;
    assert(!active(42));
    show("0:0 0:0 0:0 \n");
}

static void capacity(void)
{
    char buf[32];
    for (int i = 10; i < 10 + MIGT_TASKS; i++) {
        int len = snprintf(buf, sizeof(buf), "%d-1", i);
        assert(mi_viptask_store(NULL, NULL, buf, len) == len);
        assert(active(i));
    }
    assert(write_str("10:99-100") == -ENOSPC && !active(99));
    accept("11:11-2");
    jiffies++;
    assert(!active(10) && active(11));
    jiffies++;
    show("0:0 0:0 0:0 \n");
}

static void placement(void)
{
    struct task_struct *p = &tasks[42];
    accept("42-1");
    /* qc_vas.c and fork/exec must not consult the hint even on a stale state. */
    p->state = TASK_WAKING;
    assert(find_energy_efficient_cpu(p, 0, 0, 1) == 2 && !result.vip && !result.idle);
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_FORK) == 2 && !result.vip);
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_EXEC) == 2 && !result.vip);
    assert(!lock_checks);
    p->pi_lock = true;
    p->state = TASK_RUNNING;
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_WAKE) == 2 && !result.idle);
    p->state = TASK_INTERRUPTIBLE;
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_WAKE) == 2 && !result.vip);
    p->state = TASK_WAKING;
    demand_calls = 0;
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_WAKE) == 1);
    assert(lock_checks && result.vip && result.idle && !result.boosted);
    assert(!result.end && !demand_calls);

    /* A regular boost still scans from index 1. VIP starts there directly. */
    for (int i = 0; i < 2; i++) {
        boost = i ? TASK_BOOST_ON_MID : 0;
        clamp = !i;
        demand_calls = 0;
        assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_WAKE) == 1);
        assert(!result.end && result.idle && result.boosted && !demand_calls);
        assert(find_energy_efficient_cpu(p, 0, 0, 1) == 2);
        assert(!result.vip && !result.idle && result.boosted && demand_calls == 1);
    }
    boost = TASK_BOOST_ON_MAX;
    demand_calls = 0;
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_WAKE) == 2);
    assert(!result.end && !demand_calls);
    boost = 0;
    throttle = fits = true;
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_WAKE) == 2);
    assert(result.end == 1 && demand_calls == 1);
    throttle = false;

    num_sched_clusters = 2;
    demand_calls = 0;
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_WAKE) == 1);
    assert(!result.end && !demand_calls);
    assert(find_energy_efficient_cpu(p, 0, 0, 1) == 0 && demand_calls == 1);
    num_sched_clusters = 1;
    demand_calls = 0;
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_WAKE) == 0);
    assert(result.idle && !result.end && !demand_calls);
    num_sched_clusters = 3;
    jiffies++;
    assert(walt_energy_cpu(p, 0, 0, 1, SD_BALANCE_WAKE) == 0);
    assert(!result.vip && !result.idle && !result.boosted);
    latency = true;
    assert(find_energy_efficient_cpu(p, 0, 0, 1) == 0 && result.idle);
    latency = false;
    p->state = TASK_RUNNING;
    p->pi_lock = false;
}

static void *race(void *arg)
{
    for (int i = 0; i < 10000; i++) {
        switch ((uintptr_t)arg) {
        case 0: accept("42:43-1"); break;
        case 1: accept("44:45:46-30"); break;
        case 2:
            WRITE_ONCE(tasks[43].flags, PF_EXITING);
            migt_vip_exit(&tasks[43]);
            assert(!active(43));
            WRITE_ONCE(tasks[43].flags, 0);
            break;
        default:
            assert(active(77) && !active(76));
            (void)active(43);
        }
    }
    assert(!writing && !rcu);
    return NULL;
}

int main(void)
{
    pthread_t threads[4];
    for (int i = 1; i < 128; i++)
        tasks[i] = (struct task_struct){i, 0, &tasks[i], &signals[i], TASK_RUNNING, false};
    permissions();
    requests();
    lifetime();
    capacity();
    placement();
    accept("77-1");
    for (uintptr_t i = 0; i < 4; i++)
        assert(!pthread_create(&threads[i], NULL, race, (void *)i));
    for (int i = 0; i < 4; i++)
        assert(!pthread_join(threads[i], NULL));
    assert(vip_count == 5 || vip_count == 6);
    jiffies += 30;
    show("0:0 0:0 0:0 \n");
    puts("MIGT VIP permissions, deadlines, reuse, exits, writers and WALT passed");
}
"""


def function(src, name):
    start = src.index(name)
    return src[start:src.index("\n}", start) + 2]


def placement_model(fair):
    """Use the actual wake gate, boost inputs and WALT index calculation."""
    gate = function(fair, "static bool walt_vip_wakeup(")
    indices = function(fair, "static void walt_get_indicies(")
    migration = function(fair, "int find_energy_efficient_cpu(")
    eas = function(fair, "static int walt_energy_cpu(")
    choose = "\n".join((
        eas[:eas.index("{") + 1],
        eas[eas.index("bool need_idle ="):eas.index("u64 start_t =")],
        eas[eas.index("int task_boost ="):eas.index("int start_cpu, order_index")],
        "int order_index, end_index;",
        eas[eas.index("vip = walt_vip_wakeup("):eas.index("start_cpu = cpumask_first(")],
        "result.vip = vip; result.idle = need_idle; result.boosted = boosted;",
        "result.end = end_index; return order_index; }",
    ))
    return "\n".join((gate, indices, choose, migration))


def main(kernel):
    src = (kernel / "kernel/sched/migt.c").read_text()
    fair = (kernel / "kernel/sched/fair.c").read_text()
    leave = (kernel / "kernel/exit.c").read_text()
    assert "CONFIG_MIGT_VIP=y" in (
        kernel / "arch/arm64/configs/vendor/zijin_QGKI.config").read_text().splitlines()
    assert "depends on SCHED_WALT && ARM64 && HZ_250 && SYSFS && SECURITY_SELINUX" in (
        kernel / "init/Kconfig").read_text()
    assert 'kobject_create_and_add("migt", &module_kset->kobj)' in src
    assert '.name = "parameters"' in src and "__ATTR_RW(mi_viptask)" in src
    assert leave.index("exit_signals(tsk);") < leave.index(
        "migt_vip_exit(tsk);") < leave.index("trace_sched_process_exit(tsk);")
    core = (kernel / "kernel/sched/core.c").read_text()
    ttwu = function(core[core.rindex("\ntry_to_wake_up(struct task_struct *p,"):],
                    "try_to_wake_up(")
    lock = ttwu.index("raw_spin_lock_irqsave(&p->pi_lock, flags);")
    select = ttwu.index("cpu = select_task_rq(p, p->wake_cpu, SD_BALANCE_WAKE")
    assert lock < ttwu.index("p->state = TASK_WAKING;") < select
    assert select < ttwu.index("ttwu_queue(p, cpu, wake_flags);") < ttwu.index(
        "raw_spin_unlock_irqrestore(&p->pi_lock, flags);", lock)
    rq = function(core, "int select_task_rq(struct task_struct *p,")
    assert rq.index("lockdep_assert_held(&p->pi_lock);") < rq.index(
        "p->sched_class->select_task_rq(") < rq.index("if (unlikely(!is_cpu_allowed(p, cpu))")
    assert fair.count("new_cpu = walt_energy_cpu(p, prev_cpu, sync,") == 2
    assert fair.count("sibling_count_hint, sd_flag);") == 2
    assert "vip = walt_vip_wakeup(p, sd_flag);\n\tneed_idle |= vip;" in fair
    assert "walt_get_indicies(p, &order_index, &end_index, task_boost, boosted, vip);" in fair
    assert "fbt_env.boosted = boosted;" in fair
    walt = placement_model(fair)
    body = src[src.index("#define MIGT_TIDS"):src.index("static struct kobj_attribute vip_attr")]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "vip"
        subprocess.run(["gcc", "-std=gnu11", "-O2", "-pthread", "-Wall", "-Wextra",
                        "-Werror", "-Wno-unused-parameter", "-x", "c", "-", "-o", str(exe)],
                       input="\n".join((MODEL, body, walt, CHECK)), text=True, check=True)
        subprocess.run([exe], check=True, timeout=15)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
