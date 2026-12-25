# SPDX-License-Identifier: GPL-2.0-only
"""Validate each separate radio build, WoW producer, and event metadata."""
import argparse
import json
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from elftools.elf.elffile import ELFFile


DRIVER = Path("drivers/staging/qcacld-3.0")
SYMBOLS = {"cnss_statistic_wow_wakeup": 0x0FC3F432, "wow_suspend_type": 0x635B9CBB}
RADIOS = {
    "6750": (Path("drivers/soc/qcom/icnss2/icnss2.ko"), "of:N*T*Cqcom,wcn6750",
             {"icnss_wlan_enable", "icnss_prevent_l1"}),
    "6490": (Path("drivers/net/wireless/cnss2/cnss2.ko"), "of:N*T*Cqcom,cnss-qca6490",
             {"cnss_wlan_enable", "cnss_pci_prevent_l1"}),
}


def check(ok, context):
    if not ok:
        raise ValueError(context)


def modinfo(elf, key):
    items = elf.get_section_by_name(".modinfo").data().split(b"\0")
    return {v.split(b"=", 1)[1].decode() for v in items if v.startswith(key + b"=")}


def check_provider(elf, path, symbols, table):
    check(modinfo(elf, b"name") == {path.stem}, path)
    entries = {s.name: s for s in elf.get_section_by_name(".symtab").iter_symbols()
               if s["st_shndx"] != "SHN_UNDEF" and s.name.startswith(("__ksymtab_", "__crc_"))}
    versions = {}
    for name in symbols:
        check("__ksymtab_" + name in entries, (path, name))
        crc = entries["__crc_" + name]
        check(crc["st_shndx"] == "SHN_ABS", (path, "CRC type", name))
        versions[name] = crc["st_value"]
        check(table.get(name) == (versions[name], path.with_suffix("").as_posix()),
              (path, "Module.symvers", name))
    return versions


def producer(elf, versions, radio):
    provider, _, transport = RADIOS[radio]
    check(modinfo(elf, b"name") == {"wlan"}, "WLAN module name")
    deps, = modinfo(elf, b"depends")
    deps = set(deps.split(","))
    check(deps & {"cnss2", "icnss2"} == {provider.stem} and "mi_cnss_statistic" in deps,
          (radio, deps))
    imports = {s.split(b"\0", 1)[0].decode(): crc for crc, s in
               struct.iter_unpack("<Q56s", elf.get_section_by_name("__versions").data())}
    for sym, crc in SYMBOLS.items():
        check(imports.get(sym) == crc == versions[sym], (sym, "provider/consumer CRC"))
    for sym in transport:
        check(imports.get(sym) == versions[sym], (sym, "transport CRC"))

    # Check references from actual code. Clang may inline several packet handlers.
    syms = list(elf.get_section_by_name(".symtab").iter_symbols())
    hal = {m.group(1) for s in syms if s["st_info"]["type"] == "STT_FUNC"
           and s["st_shndx"] != "SHN_UNDEF"
           and (m := re.match(r"^(hal_qca\d+_attach)(?:[.$]|$)", s.name))}
    check(hal == {"hal_qca" + radio + "_attach"}, ("HAL choice", hal))
    undefined = {s.name for s in syms if s["st_shndx"] == "SHN_UNDEF"
                 and s["st_info"]["bind"] == "STB_GLOBAL"}
    check(transport <= undefined, (radio, "missing transport", transport - undefined))
    wanted = {i: s.name for i, s in enumerate(syms)
              if s.name in SYMBOLS and s["st_shndx"] == "SHN_UNDEF"
              and s["st_info"]["bind"] == "STB_GLOBAL"}
    callers = {name: set() for name in SYMBOLS}
    for sec in elf.iter_sections():
        if sec["sh_type"] != "SHT_RELA":
            continue
        for reloc in sec.iter_relocations():
            name = wanted.get(reloc["r_info_sym"])
            if name:
                offset = reloc["r_offset"]
                for sym in syms:
                    if (sym["st_shndx"] == sec["sh_info"] and
                            sym["st_info"]["type"] == "STT_FUNC" and
                            sym["st_value"] <= offset < sym["st_value"] + sym["st_size"]):
                        callers[name].add(sym.name.split("$", 1)[0])
    for name, prefix in (("cnss_statistic_wow_wakeup", "wma_"), ("wow_suspend_type", "pmo_")):
        check(any(n.startswith(prefix) for n in callers[name]), (name, callers[name]))
    return {"radio": radio, "hal": sorted(hal), "transport": sorted(transport),
            "dependencies": sorted(deps), "callers": {k: sorted(v) for k, v in callers.items()}}


def verify_links(out, radio):
    provider, alias, transport = RADIOS[radio]
    cfg = set((out / ".config").read_text().splitlines())
    selected = {s for s in cfg if s.startswith(("CONFIG_CNSS_QCA", "CONFIG_CNSS_WCN"))
                and s.endswith("=y")}
    check(selected == {"CONFIG_CNSS_QCA" + radio + "=y"}, (radio, "Kconfig", selected))
    for opt in ("CONFIG_" + provider.stem.upper() + "=m", "CONFIG_QCA_CLD_WLAN=m"):
        check(opt in cfg, opt)
    if radio == "6490":
        check("CONFIG_PCI_MSM=y" in cfg, "6490 PCI")
    rows = [l.split() for l in (out / "Module.symvers").read_text().splitlines()]
    table = {name: (int(crc, 16), path) for crc, name, path, *_ in rows}
    with (out / provider).open("rb") as src:
        elf = ELFFile(src)
        check(alias in modinfo(elf, b"alias"), (radio, alias))
        versions = check_provider(elf, provider, transport, table)
    stats = Path("drivers/zijin/mi_cnss_statistic.ko")
    with (out / stats).open("rb") as src:
        elf = ELFFile(src)
        versions.update(check_provider(elf, stats, SYMBOLS, table))
        undefined = {s.name for s in elf.get_section_by_name(".symtab").iter_symbols()
                     if s["st_shndx"] == "SHN_UNDEF"}
        check({"netlink_broadcast_filtered", "file_ns_capable"} <= undefined, "recipient filter")
    with (out / DRIVER / "wlan.ko").open("rb") as src:
        return producer(ELFFile(src), versions, radio)


# Compile the six real packet helpers against a recording sink. The helpers
# receive a classified packet from QDF, not a raw network socket.
PREAMBLE = r"""
#include <assert.h>
#include <stdint.h>
#define qdf_cpu_to_be16(v) __builtin_bswap16(v)
#define wma_info trace
#define wma_debug trace
#define wma_nofl_debug trace
static void trace(const char *fmt, ...) { assert(fmt[0]); }
static uint16_t get_unaligned_be16(const uint8_t *p) { return (p[0] << 8) | p[1]; }
static int calls, code, src, dst;
static int cnss_statistic_wow_wakeup(uint16_t type, uint16_t from, uint16_t to)
{
    ++calls;
    code = type;
    src = from;
    dst = to;
    return 0;
}
"""

CASES = r"""
int main(void)
{
    uint8_t data[64] = {0};
    data[14] = 0x45;
    data[17] = 40;
    data[34] = 0x12; data[35] = 0x34;
    data[36] = 0xab; data[37] = 0xcd;
    wma_log_pkt_ipv4(data, 42, QDF_PROTO_INVALID);
    wma_log_pkt_eapol(data, 23, QDF_PROTO_INVALID);
    assert(!calls);
    wma_log_pkt_ipv4(data, 41, QDF_PROTO_IPV4_TCP);
    data[21] = 1;
    wma_log_pkt_ipv4(data, 42, QDF_PROTO_IPV4_TCP);
    data[21] = 0; data[14] = 0x46;
    wma_log_pkt_ipv4(data, 42, QDF_PROTO_IPV4_UDP);
    assert(!calls);
    data[14] = 0x45;
    wma_log_pkt_ipv4(data, 42, QDF_PROTO_IPV4_TCP);
    assert(calls == 1 && code == QDF_PROTO_IPV4_TCP && src == 0x1234 && dst == 0xabcd);
    data[14] = 0x60; data[19] = 8;
    data[54] = 0xfe; data[55] = 0xdc; data[57] = 53;
    wma_log_pkt_ipv6(data, 61, QDF_PROTO_IPV6_UDP);
    assert(calls == 1);
    wma_log_pkt_ipv6(data, 62, QDF_PROTO_IPV6_UDP);
    assert(calls == 2 && code == QDF_PROTO_IPV6_UDP && src == 0xfedc && dst == 53);
    wma_log_pkt_eapol(data, 23, QDF_PROTO_EAPOL_M1);
    assert(calls == 3 && code == QDF_PROTO_EAPOL_M1 && !src && !dst);
    wma_log_pkt_dhcp(data, 50, QDF_PROTO_DHCP_OFFER);
    assert(calls == 4 && code == QDF_PROTO_DHCP_OFFER && !src && !dst);
    wma_log_pkt_icmpv4(data, 42, QDF_PROTO_ICMP_REQ);
    assert(calls == 5 && code == QDF_PROTO_ICMP_REQ && !src && !dst);
    wma_log_pkt_icmpv6(data, 62, QDF_PROTO_ICMPV6_NS);
    assert(calls == 6 && code == QDF_PROTO_ICMPV6_NS && !src && !dst);
    return 0;
}
"""


def check_packets(kernel):
    qdf = kernel / "drivers/staging/qca-wifi-host-cmn/qdf/inc"
    wma = kernel / DRIVER / "core/wma"
    src = (wma / "src/wma_features.c").read_text()
    helpers = src[src.index("static void wma_log_pkt_eapol("):
                  src.index("static void wma_log_pkt_tcpv4(")]
    enum = re.search(r"enum qdf_proto_subtype\s*\{[^}]+\};", (qdf / "qdf_types.h").read_text())
    defs = (wma / "inc/wma.h").read_text() + "\n" + (qdf / "qdf_nbuf.h").read_text()
    macros = [s for s in defs.replace("\\\n", " ").splitlines()
              if s.startswith("#define ") and s.split()[1] in helpers]
    body = "\n".join([PREAMBLE, enum.group(), *macros, helpers, CASES])
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("packets.exe" if sys.platform == "win32" else "packets")
        subprocess.run(["gcc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-x", "c", "-", "-o", str(exe)], input=body.encode(), check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--radio", choices=RADIOS, default="6750")
    args = parser.parse_args()
    check_packets(args.kernel)
    print(json.dumps({"packet_helpers": 6, **verify_links(args.out, args.radio)}, indent=2))
