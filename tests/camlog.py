# SPDX-License-Identifier: GPL-2.0-only
"""Drive the actual camlog callbacks with host mocks for Linux I/O."""
import os
import subprocess
import tempfile
from pathlib import Path


MOCK = r"""
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include "compat.h"

#define __user
#define KBUILD_MODNAME "cameralog"
#define KERN_DEBUG "\0017"
#define EXPORT_SYMBOL(name)
#define DEFINE_MUTEX(lock) int lock
#define DECLARE_WAIT_QUEUE_HEAD(queue) int queue
#define mutex_lock(m) assert(++(*(m)) == 1)
#define mutex_unlock(m) assert(--(*(m)) == 0)
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v, x) ((v) = (x))
#define EPOLLIN 1
#define EPOLLRDNORM 64
#define THIS_MODULE NULL
#define nonseekable_open NULL
#define no_llseek NULL
#define kfree free
#define IS_ERR(ptr) ((ptr) == NULL)
#define PTR_ERR(ptr) (-EFAULT)
#define loff_t int64_t
#define ssize_t int64_t

struct file { int unused; };
struct inode { int unused; };
typedef unsigned int __poll_t;
typedef int poll_table;
struct file_operations {
    void *owner, *open, *llseek;
    int (*release)(struct inode *, struct file *);
    __poll_t (*poll)(struct file *, poll_table *);
    ssize_t (*read)(struct file *, char *, size_t, loff_t *);
    ssize_t (*write)(struct file *, const char *, size_t, loff_t *);
};

static int logs, wakes, polls;
static int *waiters;

static int printk(const char *event)
{
    assert(!strcmp(event, KERN_DEBUG "cameralog:  camlog_send_message ss  \n"));
    logs++;
    return strlen(event);
}

static void poll_wait(struct file *file, int *queue, poll_table *table)
{
    if (!waiters)
        waiters = queue;
    assert(waiters == queue);
    polls++;
}

static void wake_up_interruptible(int *queue)
{
    assert(queue == waiters);
    wakes++;
}

static char *memdup_user_nul(const char *buf, size_t size)
{
    if (!buf)
        return NULL;
    char *p = malloc(size + 1);
    assert(p);
    memcpy(p, buf, size);
    p[size] = '\0';
    return p;
}

static ssize_t simple_read_from_buffer(char *buf, size_t size, loff_t *offset,
                                       const char *src, size_t length)
{
    assert(*offset >= 0 && (size_t)*offset <= length);
    size_t n = length - *offset;
    if (n > size)
        n = size;
    if (!n)
        return 0;
    if (!buf)
        return -EFAULT;
    memcpy(buf, src + *offset, n);
    *offset += n;
    return n;
}
"""


CASES = r"""
#define READ(buf, n) camlog_fops.read(NULL, buf, n, NULL)
#define WRITE(buf, n) camlog_fops.write(NULL, buf, n, NULL)
#define POLL() camlog_fops.poll(NULL, NULL)

int main(void)
{
    char text[1024], out[1025];
    memset(text, 'x', sizeof(text));
    assert(!POLL() && polls == 1);
    assert(!READ(out, sizeof(out)));
    camlog_send_message();
    assert(logs == 1 && !wakes && !POLL());
    assert(!camlog_fops.release(NULL, NULL));
    assert(wakes == 1 && !POLL());
    assert(!WRITE(NULL, 0) && !READ(NULL, 0));
    assert(WRITE("abc\0extra", 9) == 3 && POLL() == 0x41 && wakes == 2);
    assert(READ(NULL, 1) == -EFAULT && POLL() == 0x41);
    assert(READ(out, 2) == 2 && !memcmp(out, "ab", 2) && POLL() == 0x41);
    camlog_send_message();
    assert(logs == 2 && wakes == 2 && POLL() == 0x41);
    assert(!camlog_fops.release(NULL, NULL));
    assert(wakes == 3 && POLL() == 0x41);
    assert(WRITE(text, sizeof(text)) == -EMSGSIZE);
    assert(WRITE(NULL, 3) == -EFAULT && wakes == 3);
    assert(READ(out, sizeof(out)) == 2 && !memcmp(out, "c\n", 2) && !POLL());
    assert(WRITE("previous", 8) == 8 && READ(out, 1) == 1);
    assert(WRITE("x\n", 2) == 2);
    assert(READ(out, sizeof(out)) == 3 && !memcmp(out, "x\n\n", 3));
    assert(!READ(out, sizeof(out)) && !POLL());
    assert(WRITE("pending", 7) == 7);
    assert(!WRITE("\0", 1) && !POLL() && wakes == 7);
    for (int n = 1; n <= 1023; n++) {
        memset(out, 0, sizeof(out));
        assert(WRITE(text, n) == n);
        int off = 0;
        while (POLL()) {
            int chunk = READ(out + off, 7);
            assert(chunk > 0 && chunk <= 7 && off + chunk <= n + 1);
            off += chunk;
        }
        assert(off == n + 1 && !memcmp(text, out, n));
        assert(out[n] == '\n' && out[n + 1] == '\0');
    }
    assert(logs == 2 && wakes == 1030 && !message_lock);
    puts("camlog debug event, poll/release, replacement, failures and 1023 sizes passed");
}
"""


def test():
    root = Path(__file__).resolve().parents[1] / "drivers/zijin"
    source = (root / "cam_log.c").read_text()
    start = source.index("static DEFINE_MUTEX(message_lock);")
    end = source.index("static int __init camlog_init(", start)
    program = MOCK + source[start:end] + CASES
    with tempfile.TemporaryDirectory() as temp:
        exe = Path(temp) / ("camlog.exe" if os.name == "nt" else "camlog")
        subprocess.run([os.environ.get("HOSTCC", "gcc"), "-x", "c", "-std=gnu11",
                        "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                        "-I", str(root), "-", "-o", str(exe)],
                       input=program.encode(), check=True, cwd=temp)
        subprocess.run([str(exe)], check=True, cwd=temp, timeout=20)


if __name__ == "__main__":
    test()
