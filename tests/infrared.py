# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the compiled K9E IR callbacks with a fake SPI bus, then audit DT/ELF."""
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

from elftools.elf.elffile import ELFFile


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def read_fdt(path):
    """Only the structure, strings and properties of a compiled DTB are needed."""
    blob = path.read_bytes()
    magic, size, pos, names = struct.unpack_from(">4I", blob)
    require(magic == 0xD00DFEED and size <= len(blob), path)
    nodes, stack = {}, []
    while pos < size:
        tag, = struct.unpack_from(">I", blob, pos)
        pos += 4
        if tag == 1:
            end = blob.index(b"\0", pos)
            stack.append(blob[pos:end].decode())
            nodes["/".join(stack)] = {}
            pos = (end + 4) & ~3
        elif tag == 2:
            stack.pop()
        elif tag == 3:
            length, name = struct.unpack_from(">II", blob, pos)
            pos += 8
            name += names
            key = blob[name:blob.index(b"\0", name)].decode()
            nodes["/".join(stack)][key] = blob[pos:pos + length]
            pos = (pos + length + 3) & ~3
        elif tag == 9 and not stack:
            return nodes
        elif tag != 4:
            raise ValueError((path, tag))
    raise ValueError(("unfinished device tree", path))


def check_wiring(base, overlay):
    # Values match the public Yupik base and zijin overlay, entry 8.
    se = base["/__symbols__"]["qupv3_se15_spi"].rstrip(b"\0").decode()
    require(se == "/soc/spi@a9c000", se)
    require(base[se]["compatible"] == b"qcom,spi-geni\0", "SPI controller")
    for idx, (mode, function) in enumerate((("active", b"qup17\0"), ("sleep", b"gpio\0"))):
        pin = base["/__symbols__"]["qupv3_se15_spi_" + mode].rstrip(b"\0").decode()
        require(base[se][f"pinctrl-{idx}"] == base[pin]["phandle"], mode)
        pins = b"gpio60\0gpio61\0gpio62\0gpio63\0"
        require(base[pin + "/mux"]["function"] == function, mode)
        require(base[pin + "/mux"]["pins"] == pins, mode)
        cfg = base[pin + "/config"]
        require(cfg["pins"] == pins and cfg["drive-strength"] == struct.pack(">I", 6)
                and cfg["bias-disable"] == b"", mode)
    ref = overlay["/__fixups__"]["qupv3_se15_spi"]
    require(re.fullmatch(rb"/fragment@[0-9a-fA-F]+:target:0\x00", ref), ref)
    bus = ref.split(b":")[0].decode() + "/__overlay__"
    require(overlay[bus]["status"] == b"ok\0", bus)
    require(overlay[bus + "/ir-spi@0"] == {
        "compatible": b"ir-spi\0", "reg": struct.pack(">I", 0),
        "spi-max-frequency": struct.pack(">I", 19200000), "status": b"ok\0",
    }, "IR child or clock changed")


def check_module(file):
    with file.open("rb") as stream:
        obj = ELFFile(stream)
        info = set(obj.get_section_by_name(".modinfo").data().split(b"\0"))
        require({b"name=ir_spi", b"alias=of:N*T*Cir-spi", b"alias=of:N*T*Cir-spiC*",
                 b"alias=of:N*T*Cir-spi-led", b"alias=of:N*T*Cir-spi-ledC*"} <= info,
                "stock or rc-core OF alias missing")
        imports = {s.name for s in obj.get_section_by_name(".symtab").iter_symbols()
                   if s["st_shndx"] == "SHN_UNDEF"}
        required = {"misc_register", "misc_deregister", "spi_sync", "memdup_user",
                    "compat_ptr_ioctl", "devm_rc_register_device"}
        require(required <= imports, sorted(required - imports))


MOCK = r"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <errno.h>
#include <string.h>
#include <sys/types.h>
#ifdef _WIN32
typedef long long loff_t;
#endif
typedef uint32_t u32;
struct inode;
struct file { void *private_data; };
struct spi_device { int dev; unsigned int max_speed_hz; void *data; };
struct spi_transfer { int bits_per_word, speed_hz; size_t len; const void *tx_buf; };
struct file_operations {
    void *owner;
    int (*open)(struct inode *, struct file *);
    int (*release)(struct inode *, struct file *);
    ssize_t (*write)(struct file *, const char *, size_t, loff_t *);
    long (*unlocked_ioctl)(struct file *, unsigned int, unsigned long);
    void *compat_ioctl, *llseek;
};
struct miscdevice {
    int minor;
    const char *name;
    const struct file_operations *fops;
    void *parent;
};
struct mutex { int taken; };
struct kref { int refs; };
static int objects, registered, registration_error, write_error, transfers, bad_input;
static u32 value;
static size_t bus_limit = 200000;
static unsigned char received[150000];
#define THIS_MODULE NULL
#define GFP_KERNEL 0
#define MISC_DYNAMIC_MINOR 255
#define LIRC_SET_SEND_MODE 0x40046911U
#define compat_ptr_ioctl NULL
#define noop_llseek NULL
#define __user
#define container_of(p, type, m) ((type *)((char *)(p) - offsetof(type, m)))
#define mutex_init(p) ((p)->taken = 0)
#define mutex_lock(p) assert(++(p)->taken == 1)
#define mutex_unlock(p) assert(--(p)->taken == 0)
#define kref_init(p) ((p)->refs = 1)
#define kref_get(p) (++(p)->refs)
#define kref_put(p, f) do { assert((p)->refs > 0); if (!--(p)->refs) f(p); } while (0)
#define get_user(v, ptr) ((v) = value, bad_input)
#define IS_ERR(p) ((p) == NULL)
#define PTR_ERR(p) (-EFAULT)
#define kzalloc(n, gfp) (++objects, calloc(1, (n)))
#define kfree(p) do { --objects; free(p); } while (0)
#define spi_set_drvdata(spi,p) ((spi)->data = (p))
#define spi_get_drvdata(spi) ((spi)->data)
#define spi_is_bpw_supported(spi,bpw) ((bpw) == 32)
#define spi_max_transfer_size(spi) bus_limit
static int misc_register(struct miscdevice *m) {
    assert(!registered && !strcmp(m->name, "ir_spi") && m->parent && m->fops);
    if (!registration_error) ++registered;
    return registration_error;
}
static void misc_deregister(struct miscdevice *m) { assert(--registered == 0); }
static void *memdup_user(const char *p, size_t n) {
    if (bad_input) return NULL;
    ++objects;
    return memcpy(malloc(n), p, n);
}
static int spi_sync_transfer(struct spi_device *spi, struct spi_transfer *x, int n) {
    assert(spi->data && n == 1 && x->speed_hz == 1920000 && x->bits_per_word == 32);
    assert(x->len <= sizeof(received) && x->len <= bus_limit && x->len % 4 == 0);
    ++transfers;
    memcpy(received, x->tx_buf, x->len);
    return write_error;
}
"""

CHECKS = r"""
int main(void) {
    struct spi_device spi = { .max_speed_hz = 1000 };
    struct ir_raw *raw;
    struct file f, other;
    static char bytes[150000] = "abcdefgh";
    assert(ir_raw_probe(&spi) == -EINVAL);
    spi.max_speed_hz = 19200000;
    registration_error = -EBUSY;
    assert(ir_raw_probe(&spi) == -EBUSY && !spi.data && !objects);
    registration_error = 0;
    assert(ir_raw_probe(&spi) == 0 && registered);
    raw = spi.data;
    f.private_data = other.private_data = &raw->misc;
    assert(ir_raw_open(NULL, &f) == 0 && f.private_data == raw);
    assert(ir_raw_write(&f, bytes, 0, NULL) == 0 && !transfers);
    assert(ir_raw_write(&f, bytes, 3, NULL) == -EINVAL);
    assert(ir_raw_write(&f, bytes, 150004, NULL) == -EMSGSIZE);
    assert(ir_raw_ioctl(&f, 0, 0) == -ENOTTY);
    value = 150004;
    assert(ir_raw_ioctl(&f, LIRC_SET_SEND_MODE, 0) == -EMSGSIZE);
    value = 8;
    assert(ir_raw_ioctl(&f, LIRC_SET_SEND_MODE, 0) == 0);
    assert(ir_raw_write(&f, bytes, 4, NULL) == -EINVAL && !transfers);
    assert(ir_raw_write(&f, bytes, 8, NULL) == 8 && transfers == 1);
    assert(!memcmp(bytes, received, 8));
    assert(ir_raw_open(NULL, &other) == 0);
    assert(ir_raw_ioctl(&other, LIRC_SET_SEND_MODE, 0) == 0);
    value = 0;
    assert(ir_raw_ioctl(&other, LIRC_SET_SEND_MODE, 0) == -EPERM);
    assert(ir_raw_release(NULL, &other) == 0 && raw->length == 8);
    bad_input = 1;
    assert(ir_raw_ioctl(&f, LIRC_SET_SEND_MODE, 0) == -EFAULT);
    assert(ir_raw_write(&f, bytes, 8, NULL) == -EFAULT && transfers == 1);
    bad_input = 0;
    assert(ir_raw_ioctl(&f, LIRC_SET_SEND_MODE, 0) == 0);
    bus_limit = 4;
    assert(ir_raw_write(&f, bytes, 8, NULL) == -EMSGSIZE);
    bus_limit = 200000;
    write_error = -EIO;
    assert(ir_raw_write(&f, bytes, 4, NULL) == -EIO && transfers == 2);
    write_error = 0;
    assert(ir_raw_write(&f, bytes, 150000, NULL) == 150000 && transfers == 3);
    assert(objects == 1 && !raw->lock.taken);
    ir_raw_remove(&spi);
    assert(!registered && !spi.data && objects == 1);
    assert(ir_raw_write(&f, bytes, 8, NULL) == -ENODEV && transfers == 3);
    assert(ir_raw_ioctl(&f, LIRC_SET_SEND_MODE, 0) == -ENODEV);
    assert(ir_raw_release(NULL, &f) == 0 && !objects);
    return 0;
}
"""


def check_callbacks(source):
    code = source[source.index("#define IR_RAW_HZ"):source.index("static int ir_spi_probe(")]
    require("ir_raw_probe(spi)" in source and "ir_raw_remove(spi)" in source,
            "IR driver entry points")
    with tempfile.TemporaryDirectory(prefix="zijin-ir-") as tmp:
        exe = Path(tmp) / ("ir-test.exe" if os.name == "nt" else "ir-test")
        subprocess.run([os.environ.get("HOSTCC", "gcc"), "-std=gnu11", "-Wall", "-Wextra",
                        "-Werror", "-Wno-unused-parameter", "-x", "c", "-", "-o", str(exe)],
                       input=(MOCK + code + CHECKS).encode(), cwd=tmp, check=True)
        subprocess.run([str(exe)], cwd=tmp, check=True, timeout=10)


def main(src, out):
    check_callbacks((src / "drivers/media/rc/ir-spi.c").read_text())
    dt = out / "arch/arm64/boot/dts/vendor/qcom"
    check_wiring(read_fdt(dt / "yupik.dtb"), read_fdt(dt / "zijin-sm7325-overlay.dtbo"))
    check_module(out / "drivers/media/rc/ir-spi.ko")
    print("IR callback, SE15 pinmux, overlay and ARM64 module checks passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
