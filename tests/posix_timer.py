# SPDX-License-Identifier: GPL-2.0-only
"""Exercise arm_timer from the actual patched tree with instrumented RCU depth."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from display_thermal import extract


MODEL = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>

typedef unsigned long long u64;
struct posix_cputimer_base { int tqhead; u64 nextevt; };
struct timers { struct posix_cputimer_base bases[3]; };
struct cpu_timer { u64 expires; };
struct k_itimer { int it_clock; struct { struct cpu_timer cpu; } it; };
struct signal_struct { struct timers posix_cputimers; };
struct task_struct { struct timers posix_cputimers; struct signal_struct *signal; };
static struct task_struct task;
static struct signal_struct group;
static struct posix_cputimer_base *expected;
static int outer, depth, lookups, enqueues, ticks;
static bool present, first;

#define CPUCLOCK_WHICH(id) ((id) & 3)
#define CPUCLOCK_PERTHREAD(id) ((id) & 4)
#define TICK_DEP_BIT_POSIX_TIMER 1
#define cpu_timer_getexpires(ct) ((ct)->expires)
#define rcu_read_lock() (++depth)
#define rcu_read_unlock() do { assert(depth > outer); --depth; } while (0)

static struct task_struct *cpu_timer_task_rcu(struct k_itimer *timer)
{
    assert(timer && depth == outer + 1);
    ++lookups;
    return present ? &task : NULL;
}

static bool cpu_timer_enqueue(int *head, struct cpu_timer *ct)
{
    assert(ct && head == &expected->tqhead && depth == outer + 1);
    ++enqueues;
    return first;
}

static void tick_dep_set_task(struct task_struct *p, int bit)
{
    assert(!ticks && p == &task && bit == 1 && depth == outer + 1);
    ticks = 1;
}

static void tick_dep_set_signal(struct signal_struct *s, int bit)
{
    assert(!ticks && s == &group && bit == 1 && depth == outer + 1);
    ticks = 2;
}
"""

CHECK = r"""
enum path { NO_TASK, NOT_FIRST, NEW_MIN, EARLIER_CACHE };

static int check(int thread, int clock, enum path path)
{
    struct k_itimer timer = { .it_clock = clock | (thread << 2) };
    struct timers *timers = thread ? &task.posix_cputimers : &group.posix_cputimers;
    u64 previous = (path == EARLIER_CACHE || path == NOT_FIRST) ? 5 : 20;

    depth = outer;
    lookups = enqueues = ticks = 0;
    present = path != NO_TASK;
    first = path == NEW_MIN || path == EARLIER_CACHE;
    timer.it.cpu.expires = 10;
    expected = &timers->bases[clock];
    expected->nextevt = previous;
    arm_timer(&timer);
    assert(lookups == 1 && enqueues == present);
    assert(ticks == (first ? (thread ? 1 : 2) : 0));
    assert(expected->nextevt == (path == NEW_MIN ? 10 : previous));
    return depth != outer;
}

int main(void)
{
    int cases = 0, leaks = 0;
    task.signal = &group;
    for (outer = 0; outer <= 1; ++outer)
        for (int thread = 0; thread <= 1; ++thread)
            for (int clock = 0; clock < 3; ++clock)
                for (int path = NO_TASK; path <= EARLIER_CACHE; ++path) {
                    leaks += check(thread, clock, path);
                    ++cases;
                }
    printf("arm_timer: %d/%d cases with unbalanced RCU depth\n", leaks, cases);
    return leaks != 0 || cases != 48;
}
"""


def main(root):
    source = (root / "kernel/time/posix-cpu-timers.c").read_text()
    arm_timer = extract(source, r"^static void arm_timer\(struct k_itimer \*timer\)\n\{.*?^\}")
    with tempfile.TemporaryDirectory() as folder:
        exe = Path(folder) / ("timer.exe" if os.name == "nt" else "timer")
        subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-O2",
                        "-Wall", "-Wextra", "-Werror", "-x", "c", "-", "-o", exe],
                       input=MODEL + arm_timer + CHECK, text=True, check=True, cwd=folder)
        subprocess.run([exe], check=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
