# SPDX-License-Identifier: GPL-2.0-only
"""Offline checks for the ARM64 driver candidates. No module is loaded."""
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
    "hid-aksys": {},
    "usb_f_dtp": {},
    "usbdtp": {},
    "fragmentize": {},
    "bootinfo": {},
}

MARKERS = {
    "mi_cnss_statistic": ["cnss_statistic", "events"],
    "cameralog": ["camlog", "camlog_send_message ss  \n"],
    "mi_memory": ["ddr_size", "ddr_id", "ddr_vendor", "mi_memory_device",
                  "ufshcd0", "dump_health_desc", "dump_device_desc", "show_hba",
                  "err_state", "err_reason", "mv"],
    "sla": ["sla_voip_state", "voip_uid=", "voip_enable="],
    "hid-aksys": ["aksys_qrd_gamepad"],
    "usb_f_dtp": ["gadget_dtp"],
    "usbdtp": ["usb_dtp"],
    "fragmentize": ["alloc_size_total", "fragmentize"],
    "bootinfo": ["powerup_reason", "poweroff_reason"],
}

ALIASES = {
    "hid-aksys": {"hid:b0003g*v00000A12p00001000", "hid:b0003g*v00001234p00001000",
                  "hid:b0005g*v00000A12p00000016"},
    "usb_f_dtp": {"usbfunc:dtp"},
    "usbdtp": {"usb:v*p*d*dc*dsc*dp*icFFiscFFip*in40*"},
}

PARAMETERS = {
    "fragmentize": {"alloc_times:ulong", "real_alloc_times:ulong", "block_order:ulong",
                    "accupy:ulong", "real_accupy:ulong"},
    "bootinfo": {"pureason:string", "pdreason:string"},
    "usb_f_dtp": {"rx_req_len:uint", "tx_req_len:uint", "tx_reqs:uint"},
}

HARDWARE = (
    "drivers/input/fingerprint/goodix_fod/goodix_fod.ko",
    "drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_spi.ko",
    "drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core_module.ko",
    "drivers/input/touchscreen/xiaomi/xiaomi_touch.ko",
    "techpack/display/msm/msm_drm.ko",
)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def check_exports(elf, name, advertised):
    # This 5.4.302 tree produces absolute __crc_* symbols on arm64.
    exports = set()
    values = {}
    for symbol in elf.get_section_by_name(".symtab").iter_symbols():
        if symbol.name.startswith("__ksymtab_"):
            require(symbol["st_shndx"] != "SHN_UNDEF", (name, symbol.name))
            exports.add(symbol.name[len("__ksymtab_"):])
        if symbol.name.startswith("__crc_"):
            require(symbol["st_shndx"] == "SHN_ABS", (name, symbol.name))
            values[symbol.name[len("__crc_"):]] = symbol["st_value"]
    require(exports == advertised.keys(), (name, "ELF exports", sorted(exports)))
    require(values == advertised, (name, "ELF export CRCs", values))


def check_hardware(out, profile, builtin):
    require(profile in ("modular", "builtin"), profile)
    for path in HARDWARE:
        require((path in builtin) == (profile == "builtin"), (profile, path))
        require((out / path).is_file() == (profile == "modular"), (profile, path))


def check_power(cfg, builtin):
    for flag in ("THERMAL", "THERMAL_OF", "THERMAL_GOV_STEP_WISE", "QTI_THERMAL",
                 "ARM_PSCI_FW", "ARM_GIC_V3", "QCOM_PDC", "SPMI",
                 "STATIC_USERMODEHELPER", "SPMI_MSM_PMIC_ARB", "MFD_SPMI_PMIC", "QCOM_SPMI_ADC5",
                 "QCOM_SPMI_TEMP_ALARM", "INPUT_QPNP_POWER_ON"):
        require("CONFIG_" + flag + "=y" in cfg, flag)
    require("CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS=10000" in cfg,
            "thermal shutdown fallback delay")
    require('CONFIG_STATIC_USERMODEHELPER_PATH=""' in cfg,
            "unexpected static usermode helper path")
    for path in ("drivers/irqchip/qcom-pdc.ko", "drivers/spmi/spmi-pmic-arb.ko",
                 "drivers/mfd/qcom-spmi-pmic.ko",
                 "drivers/iio/adc/qcom-spmi-adc5.ko", "drivers/input/misc/qpnp-power-on.ko",
                 "drivers/thermal/qcom/qcom-spmi-temp-alarm.ko"):
        require(path in builtin, ("power driver not built in", path))


def inspect_module(path, release, symbols):
    name = path.stem
    with path.open("rb") as src:
        elf = ELFFile(src)
        require(elf.header.e_machine == "EM_AARCH64" and elf.little_endian, name)
        info = elf.get_section_by_name(".modinfo").data().split(b"\0")
        require(("name=" + name.replace("-", "_")).encode() in info, (name, "modinfo name"))
        for tag, expected in (("alias", ALIASES), ("parmtype", PARAMETERS)):
            if name in expected:
                found = {field.split(b"=", 1)[1].decode() for field in info
                         if field.startswith((tag + "=").encode())}
                require(found == expected[name], (name, tag, sorted(found)))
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
        check_exports(elf, name, exported)
        expected_imports = {
            "mi_memory": {"zijin_ram_bytes", "qcom_smem_get", "zijin_ufs_read_info",
                          "proc_create_single_data", "proc_remove", "seq_printf",
                          "sysfs_emit_at"},
            "mi_cnss_statistic": {"genl_register_family", "genl_unregister_family"},
            "cameralog": {"__register_chrdev", "simple_read_from_buffer",
                          "__wake_up", "memdup_user_nul", "printk"},
            "sla": {"nf_register_net_hooks", "nf_unregister_net_hooks"},
            "hid-aksys": {"hid_hw_start", "input_ff_create_memless"},
            "usb_f_dtp": {"usb_function_register", "usb_function_unregister"},
            "usbdtp": {"usb_register_driver", "usb_deregister"},
            "fragmentize": {"sysfs_create_group", "__alloc_pages_nodemask"},
            "bootinfo": {"sysfs_create_group", "sysfs_remove_group", "kobject_put",
                         "kernel_param_lock", "kernel_param_unlock", "sysfs_emit"},
        }
        require(expected_imports[name] <= imports.keys(), (name, "required imports"))
        if name == "mi_memory":
            require(symbols["zijin_ram_bytes"][1] == "vmlinux", "RAM provider")
            require(symbols["zijin_ufs_read_info"][1] == "vmlinux", "UFS provider")
            require(not any(s.startswith(("ufshcd_", "scsi_")) for s in imports),
                    "direct storage access from mi_memory")
        rodata = b"\0".join(s.data() for s in elf.iter_sections()
                           if s.name.startswith((".rodata", ".data")))
        for marker in MARKERS[name]:
            # SLA also concatenates the two control labels into format strings.
            suffix = b"" if name == "sla" and marker.endswith("=") else b"\0"
            require(marker.encode() + suffix in rodata, (name, "marker", marker))
    return {"imports_checked": len(imports),
            "aliases_checked": len(ALIASES.get(name, ())),
            "parameters_checked": len(PARAMETERS.get(name, ())),
            "exports": {s: f"0x{v:08x}" for s, v in exported.items()}}


def check_contact_link(out, profile, symbols):
    name = "k9e_fod_contact"
    provider = "vmlinux" if profile == "builtin" else "techpack/display/msm/msm_drm"
    require(name in symbols and symbols[name][1] == provider, (name, provider))
    crc = symbols[name][0]
    if profile == "modular":
        core = out / "drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core_module.ko"
        with core.open("rb") as src:
            elf = ELFFile(src)
            require(any(s.name == name and s["st_shndx"] == "SHN_UNDEF" and
                        s["st_info"]["bind"] == "STB_GLOBAL"
                        for s in elf.get_section_by_name(".symtab").iter_symbols()),
                    "touch contact callback not linked")
            versions = elf.get_section_by_name("__versions").data()
            require(any(s.split(b"\0", 1)[0] == name.encode() and v == crc
                        for v, s in struct.iter_unpack("<Q56s", versions)),
                    "touch/display contact CRC mismatch")
    return {"provider": provider, "crc": hex(crc)}


def main(out, profile):
    release = (out / "include/config/kernel.release").read_text().strip()
    require(release.startswith("5.4.302-"), release)
    builtin = set((out / "modules.builtin").read_text().splitlines())
    check_hardware(out, profile, builtin)
    cfg = (out / ".config").read_text().splitlines()
    check_power(cfg, builtin)
    for flag in ("MODVERSIONS", "CFI_CLANG", "SECURITY_SELINUX", "RANDOMIZE_BASE",
                 "STACKPROTECTOR_STRONG", "SHADOW_CALL_STACK", "HARDENED_USERCOPY",
                 "STRICT_KERNEL_RWX", "STRICT_MODULE_RWX"):
        require("CONFIG_" + flag + "=y" in cfg, flag)
    for flag in ("MODULE_FORCE_LOAD", "MODULE_FORCE_UNLOAD", "CFI_PERMISSIVE"):
        require("# CONFIG_" + flag + " is not set" in cfg and
                "CONFIG_" + flag + "=y" not in cfg, flag)
    symbols = {}
    for line in (out / "Module.symvers").read_text().splitlines():
        crc, name, owner, *_ = line.split()
        symbols[name] = (int(crc, 16), owner)
    results = {}
    for name in EXPECTED:
        results[name] = inspect_module(out / "drivers/zijin" / (name + ".ko"),
                                       release, symbols)
    print(json.dumps({"release": release, "profile": profile,
                      "k9e_fod_contact": check_contact_link(out, profile, symbols),
                      "hardware_checked": len(HARDWARE), "modules": results}, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
