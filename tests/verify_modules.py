"""Offline checks for the four ARM64 modules. No module is loaded."""
import json
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile


# Public zijin sample, dec45d95f5ca563cc1614532ea6d150a5be75807.
# Only compare the ABI computed by Kbuild. These are never compiler inputs.
EXPECTED = {
    "mi_cnss_statistic": {
        "cnss_statistic_wow_wakeup": 0x0FC3F432,
        "wow_suspend_type": 0x635B9CBB,
    },
    "cameralog": {"camlog_send_message": 0x0B8A021C},
    "mi_memory": {},
    "sla": {},
}

MARKERS = {
    "mi_cnss_statistic": ["cnss_statistic", "events"],
    "cameralog": ["camlog"],
    "mi_memory": ["ddr_size", "ddr_id", "ddr_vendor", "mi_memory_device"],
    "sla": ["sla_voip_state", "voip_uid=", "voip_enable="],
}


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def inspect_module(path, release, symbols):
    name = path.stem
    with path.open("rb") as src:
        elf = ELFFile(src)
        require(elf.header.e_machine == "EM_AARCH64" and elf.little_endian, name)
        info = elf.get_section_by_name(".modinfo").data().split(b"\0")
        require(("name=" + name).encode() in info, (name, "modinfo name"))
        require(any(i.startswith(("vermagic=" + release + " ").encode())
                    for i in info), (name, "vermagic"))
        data = elf.get_section_by_name("__versions").data()
        imports = {s.split(b"\0", 1)[0].decode(): crc
                   for crc, s in struct.iter_unpack("<Q56s", data)}
        require("module_layout" in imports, (name, "module_layout"))
        undefined = {s.name for s in elf.get_section_by_name(".symtab").iter_symbols()
                     if s["st_shndx"] == "SHN_UNDEF" and
                     s["st_info"]["bind"] == "STB_GLOBAL"}
        require(undefined <= imports.keys(), (name, "missing versions",
                                              sorted(undefined - imports.keys())))
        for sym, crc in imports.items():
            require(sym in symbols and symbols[sym][0] == crc, (name, sym, hex(crc)))
        exported = {
            sym: crc for sym, (crc, owner) in symbols.items()
            if owner == "drivers/zijin/" + name
        }
        require(exported == EXPECTED[name], (name, "exports", exported))
        expected_imports = {
            "mi_memory": {"zijin_ram_bytes", "qcom_smem_get"},
            "mi_cnss_statistic": {"genl_register_family", "genl_unregister_family"},
            "cameralog": {"__register_chrdev", "simple_read_from_buffer"},
            "sla": {"nf_register_net_hooks", "nf_unregister_net_hooks"},
        }
        require(expected_imports[name] <= imports.keys(), (name, "required imports"))
        if name == "mi_memory":
            require(symbols["zijin_ram_bytes"][1] == "vmlinux", "RAM provider")
            require(not any("ufs" in s or "scsi" in s for s in imports), "DDR only")
        rodata = b"\0".join(s.data() for s in elf.iter_sections()
                           if s.name.startswith((".rodata", ".data")))
        for marker in MARKERS[name]:
            # SLA also concatenates the two control labels into format strings.
            suffix = b"" if name == "sla" and marker.endswith("=") else b"\0"
            require(marker.encode() + suffix in rodata, (name, "marker", marker))
    return {"imports_checked": len(imports),
            "exports": {s: f"0x{v:08x}" for s, v in exported.items()}}


def main(out):
    release = (out / "include/config/kernel.release").read_text().strip()
    require(release.startswith("5.4.302-"), release)
    cfg = (out / ".config").read_text().splitlines()
    require("CONFIG_MODVERSIONS=y" in cfg, "CONFIG_MODVERSIONS")
    require("CONFIG_MODULE_FORCE_LOAD=y" not in cfg, "force loading")
    symbols = {}
    for line in (out / "Module.symvers").read_text().splitlines():
        crc, name, owner, *_ = line.split()
        symbols[name] = (int(crc, 16), owner)
    results = {}
    for name in EXPECTED:
        results[name] = inspect_module(out / "drivers/zijin" / (name + ".ko"),
                                       release, symbols)
    print(json.dumps({"release": release, "modules": results}, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
