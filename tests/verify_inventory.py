# SPDX-License-Identifier: GPL-2.0-only
"""Cross-check the complete stock inventory against one fresh Kbuild output."""
import csv
import hashlib
import json
import re
import struct
import subprocess
import sys
from collections import Counter
from pathlib import Path

from elftools.elf.elffile import ELFFile
from verify_modules import check_exports, require


MANIFEST = Path(__file__).resolve().parents[1] / "docs/stock-manifest.csv"
MANIFEST_SHA256 = "fb9fc9f740ead518f6094a1ba5a15174ecc391f1cd3c8c6b43a5bbe8b22771d2"
GROUP_SIZE = {"vendor": 111, "vendor_boot": 1, "gki": 45, "boot": 5, "vendor_gki": 230}
LOAD_HASH = {
    "vendor": "5f1c81ccbef3690d774dc1903089f0bcf15cd0739ddf8e134c2e32e566d453d1",
    "vendor_gki": "17ee31f50bbdf1ba5d7c95d5f1ea416fccde90fa17005ef151a4271668bbc785",
}
# These techpacks use lowercase obj-y in their own .conf files. Kbuild links
# them but scripts/Makefile.modbuiltin only records the obj-Y form.
TECHPACK = {
    "ipa_clientsm": ("ipa_mhi_register", "ipa_clients_manager_init4"),
    "msm_vidc": ("msm_vidc_open", "msm_vidc_init6"),
    "gsim": ("gsi_register_device", "gsi_init3"),
    "rndisipam": ("rndis_ipa_init", "rndis_ipa_init_module7"),
}
RECOVERY = ("q6_pdr_dlkm", "q6_notifier_dlkm", "snd_event_dlkm",
            "mmhardware_sysfs_dlkm", "apr_dlkm", "adsp_loader_dlkm")


def internal(name):
    return name.replace("-", "_")


def stock():
    raw = MANIFEST.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == MANIFEST_SHA256, "unreviewed stock manifest")
    with MANIFEST.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(Counter(r["group"] for r in rows) == GROUP_SIZE, "manifest size")
    require(len({r["sha256"] for r in rows}) == 387, "distinct stock files")
    require(len({r["target_path"] for r in rows}) == 319, "distinct build targets")
    for group, size in GROUP_SIZE.items():
        subset = [r for r in rows if r["group"] == group]
        positions = [int(r["position"]) for r in subset]
        expected = [1, 2, 3, 5, 6] if group == "boot" else list(range(1, size + 1))
        require(positions == expected, (group, "load order"))
        require(len({r["stock_file"] for r in subset}) == size, group)
        if group in LOAD_HASH:
            listing = "".join(r["stock_file"] + "\n" for r in subset).encode()
            require(hashlib.sha256(listing).hexdigest() == LOAD_HASH[group], group)
    for row in rows:
        name = row["stock_name"]
        file = row["stock_file"]
        original = ("wlan" if file in ("qca_cld3_wlan.ko", "qca_cld3_qca6750.ko")
                    else internal(Path(file).stem))
        require(original == name and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
                (file, "stock metadata"))
        path = Path(row["target_path"])
        require(path.suffix == ".ko" and not path.is_absolute() and
                ".." not in path.parts, (name, path))
        expected = "qti_battery_charger_main" if name == "qti_battery_charger_main_k8" else name
        require(internal(path.stem) == expected, (name, path))
    return rows


def inspect(stream, path, symbols, release):
    obj = ELFFile(stream)
    require(obj.header.e_machine == "EM_AARCH64" and obj.little_endian, path)
    info = obj.get_section_by_name(".modinfo").data().split(b"\0")
    name = internal(Path(path).stem)
    require(("name=" + name).encode() in info, (path, "name"))
    magic, = [s[9:].decode() for s in info if s.startswith(b"vermagic=")]
    require(magic.startswith(release + " ") and "modversions" in magic.split(),
            (path, "release", magic))
    deps = {internal(d) for s in info if s.startswith(b"depends=")
            for d in s[8:].decode().split(",") if d}
    aliases = {s[6:].decode() for s in info if s.startswith(b"alias=")}
    soft = [s[8:].decode().split() for s in info if s.startswith(b"softdep=")]
    for words in soft:
        require(len(words) > 1 and words[0] == "pre:" and
                all(re.fullmatch(r"[\w-]+", d) for d in words[1:]),
                (name, "unreviewed softdep", words))
    pre = [internal(d) for words in soft for d in words[1:]]
    raw = obj.get_section_by_name("__versions").data()
    imports = {s.split(b"\0", 1)[0].decode(): value
               for value, s in struct.iter_unpack("<Q56s", raw)}
    require(len(imports) * 64 == len(raw) and "module_layout" in imports,
            (name, "version table"))
    needed = {s.name for s in obj.get_section_by_name(".symtab").iter_symbols()
              if s["st_shndx"] == "SHN_UNDEF" and s["st_info"]["bind"] == "STB_GLOBAL"}
    require(needed <= imports.keys(), (name, "unversioned imports", needed - imports.keys()))
    if name == "mi_thermal_interface":
        require({"power_supply_get_property", "power_supply_reg_notifier",
                 "power_supply_unreg_notifier", "mi_disp_register_client",
                 "mi_disp_unregister_client", "sysfs_create_group", "sysfs_remove_group",
                 "sysfs_notify", "thermal_message_dev"} <= needed and
                "power_supply_get_by_name" not in needed, "thermal notification lifetime")
    owners = set()
    for sym, crc in imports.items():
        require(sym in symbols and symbols[sym][0] == crc, (name, sym, hex(crc)))
        provider = symbols[sym][1]
        if provider != "vmlinux":
            owners.add(internal(Path(provider).name))
    require(deps == owners, (name, "declared dependencies", deps, owners))
    exports = {s: v for s, (v, p) in symbols.items() if p + ".ko" == path}
    check_exports(obj, name, exports)
    touch = {s: f"0x{imports[s]:08x}" for s in sorted(needed)
             if s.startswith("xiaomitouch_")}
    return dict(path=path, depends=sorted(deps), pre=pre, aliases=sorted(aliases), magic=magic,
                touch_imports=touch,
                imports=len(imports), exports=len(exports))


def order(modules, requested):
    """Return the dependency closure in provider-first order, rejecting cycles."""
    visited, active, result = set(), set(), []

    def visit(name):
        if name in visited:
            return
        require(name in modules, ("unbuilt dependency", name))
        require(name not in active, ("cycle", name))
        active.add(name)
        for d in modules[name]["pre"] + modules[name]["depends"]:
            visit(d)
        active.remove(name)
        visited.add(name)
        result.append(name)

    for name in requested:
        visit(name)
    return result


def linked_tables(image, addresses, profile):
    """Inspect the initialized arm64 tables in this pinned, unrelocated Image."""
    base = addresses["_text"]

    def pointer(offset, size):
        require(0 <= offset <= len(image) - 8, ("pointer", offset))
        pos = struct.unpack_from("<Q", image, offset)[0] - base
        require(0 <= pos <= len(image) - size, ("image address", pos))
        return pos

    def points_to(offset, text):
        text = text.encode() + b"\0"
        return image.startswith(text, pointer(offset, len(text)))

    def check_of(offset, tag, terminated):
        # A nonempty name/type adds a filter even when compatible matches.
        entry = struct.pack("<64x128s8x", tag.encode())
        if terminated:
            entry += bytes(200)
        require(image.startswith(entry, pointer(offset, len(entry))), (tag, "OF table"))

    def check_probe(offset):
        # CFI can redirect probe to a trampoline in the text segment.
        pc = pointer(offset, 4) + base
        require(pc % 4 == 0 and addresses["_stext"] <= pc < addresses["_etext"],
                "probe address")

    # fs.h file_system_type.name and mod_devicetable.h input_device_id.
    require(points_to(addresses["exfat_fs_type"] - base, "exfat"), "fs-exfat")
    require(points_to(addresses["incfs_fs_type"] - base, "incremental-fs"), "incremental-fs")
    handler = addresses["qbt_touch_handler"] - base
    require(points_to(handler + 72, "qbt_touch"), "QBT handler name")
    ids = pointer(handler + 80, 400)
    require(ids == addresses["qbt_touch_ids"] - base, "QBT ID pointer")
    # Reject additional input bit requirements and a missing terminator.
    require(image.startswith(struct.pack("<QQQ376x", 0x10, 0, 1 << 3), ids),
            "QBT EV_ABS match")
    checked = ["fs-exfat", "incremental-fs", "qbt_touch_ids:EV_ABS"]
    # The GKI ramdisk has pinctrl_msm pre: qcom-pdc. In the built-in
    # configuration IRQCHIP_DECLARE is walked by init_IRQ before initcalls.
    pdc = addresses["__of_table_pdc_yupik"]
    start, end = addresses["__irqchip_of_table"], addresses["irqchip_of_match_end"]
    require(base <= start <= pdc < end and end + 200 <= base + len(image) and
            (end - start) % 200 == (pdc - start) % 200 == 0, "PDC early IRQ table")
    for pos in range(start - base, end - base, 200):
        require(any(image[pos + off] for off in (0, 32, 64)), "early IRQ table truncated")
    require(image.startswith(bytes(200), end - base), "IRQ table terminator")
    require(pdc >= base and image.startswith(struct.pack("<64x128s", b"qcom,yupik-pdc"),
                                            pdc - base), "PDC OF match")
    check_probe(pdc - base + 192)
    require(pointer(pdc - base + 192, 4) ==
            pointer(addresses["__of_table_qcom_pdc"] - base + 192, 4), "PDC initializer")
    checked.append("IRQCHIP_DECLARE:qcom,yupik-pdc")
    if profile == "builtin":
        # spi_driver.id_table points to a struct spi_device_id starting with name.
        driver, = [addr - base for name, addr in addresses.items()
                   if name.split(".")[0] == "syna_tcm_spi_driver"]
        spi_ids = struct.pack("<32s8x32s8x40x", b"synaptics_tcm_spi", b"k9e-spi")
        require(image.startswith(spi_ids, pointer(driver, len(spi_ids))), "SPI id table")
        require(points_to(driver + 32, "synaptics_tcm_spi"), "SPI driver name")
        check_of(driver + 72, "xiaomi,k9e-spi", False)
        check_probe(driver + 8)
        checked.append("spi:synaptics_tcm_spi")

    # All three QMP v4 translation units have the same static probe name.
    # Follow platform_driver.driver (5 pointers), then device_driver.name
    # and of_match_table. of_device_id.compatible follows name[32], type[32].
    drivers = [addr - base for name, addr in addresses.items()
               if name.split(".")[0] == "ufs_qcom_phy_qmp_v4_driver"]
    for soc in ("lahaina", "yupik", ""):
        label = "ufs_qcom_phy_qmp_v4" + ("_" + soc if soc else "")
        driver, = [d for d in drivers if points_to(d + 40, label)]
        tag = "qcom,ufs-phy-qmp-v4" + ("-" + soc if soc else "")
        check_of(driver + 80, tag, True)
        check_probe(driver)
        checked.append(tag)
    # The generic and QTI regulators share a static probe name, but each
    # OF row in the QTI table carries its own non-null driver data.
    regulator, = [addr - base for name, addr in addresses.items()
                  if name.split(".")[0] == "regulator_fixed_voltage_driver" and
                  points_to(addr - base + 40, "qti-reg-fixed-voltage")]
    check_probe(regulator)
    table = pointer(regulator + 80, 800)
    for tag in ("qti-regulator-fixed", "regulator-fixed", "regulator-fixed-clock"):
        require(image.startswith(struct.pack("<64x128s", tag.encode()), table), tag)
        data = pointer(table + 192, 1)
        require(image[data] == int(tag == "regulator-fixed-clock"), (tag, "enable clock"))
        table += 200
    require(image.startswith(bytes(200), table), "QTI regulator table terminator")
    checked.append("qti-reg-fixed-voltage")
    return checked


def match(rows, built, modules, image, layout, linked, radio="6750"):
    results = []
    # LLVM appends private symbol hashes or clone suffixes. Keep exact
    # matching for the original inventory and every exported symbol.
    canonical = {re.split(r"[.$]", s, maxsplit=1)[0] for s in linked}
    for r in rows:
        path = r["target_path"]
        name = internal(Path(path).stem)
        group = r["group"]
        techpack = group == "vendor_gki" and name in TECHPACK
        in_kernel = path in built or techpack
        require(in_kernel != (name in modules), (group, name, "missing or duplicate"))
        aliases = set(r["stock_aliases"].split("|")) - {""}
        # Built-ins do not necessarily emit MODULE_DEVICE_TABLE aliases.
        # These literal checks supplement modules.builtin, not a hardware test.
        evidence = "built-in+symbol"
        if in_kernel:
            anchor = r["builtin_symbol"]
            literal = group != "vendor_gki" or anchor.startswith("__ksymtab_")
            require(anchor and anchor in (linked if literal else canonical),
                    (path, "missing linked symbol", anchor))
            if techpack:
                symbol, initializer = TECHPACK[name]
                require(anchor == "__ksymtab_" + symbol and
                        any(s.startswith("__initcall_") and s.endswith("_" + initializer)
                            for s in linked), (path, "missing built-in initializer"))
                evidence = "built-in+export+initcall"
            compatibles = {a[len("of:N*T*C"):].removesuffix("C*")
                           for a in aliases if a.startswith("of:N*T*C") and a != "of:N*T*C*"}
            for tag in compatibles:
                require(tag and tag.encode() + b"\0" in image, (path, "compatible", tag))
            if name in ("phy_qcom_ufs_qmp_v4_lahaina", "phy_qcom_ufs_qmp_v4_yupik"):
                driver = "ufs_qcom_phy_qmp_v4_" + name.rsplit("_", 1)[1]
                require(driver.encode() + b"\0" in image, (name, "platform driver"))
            if compatibles:
                evidence += "+compatible"
        else:
            record = modules[name]
            require(record["path"] == path, (name, path, record["path"]))
            missing = aliases - set(record["aliases"])
            require(not missing, (path, "missing aliases", missing))
            evidence = "module+aliases" if aliases else "module"
        if group == "gki" or r["coverage"] in ("vendor-gki-builtin", "vendor-gki-kbuild"):
            require(in_kernel, (path, "early GKI dependency"))
        if name == "wlan":
            selected = "qca_cld3_qca6750.ko" if radio == "6750" else "qca_cld3_wlan.ko"
            if r["stock_file"] != selected:
                evidence = "other-radio-not-selected"
        results.append(dict(group=group, stock=r["stock_file"], target=path,
                            evidence=evidence, coverage=r["coverage"],
                            old_layout_matches=int(r["stock_layout"], 16) == layout))
    return results


def load_plan(modules, rows, recovery):
    """Describe the two separate graphs. This is not a file for init to run."""
    def targets(group):
        return [internal(Path(r["target"]).stem) for r in rows
                if r["group"] == group and r["evidence"].startswith("module")]

    early = targets("vendor_boot")
    require(not targets("gki") and early in ([], ["msm_drm"]), "ramdisk targets")
    first = order(modules, early)
    require(first == early, ("additional early files required", first))
    vendor = targets("vendor")
    require(len(vendor) == len(set(vendor)) and vendor.count("wlan") == 1,
            "duplicate or absent vendor driver")
    # The factory batch skips the stress driver and defers CNSS2. The
    # comparison-only QCA6490 transport and consumer are paired separately.
    deferred = ["cnss2"]
    if "cnss2" in modules["wlan"]["depends"]:
        deferred.append("wlan")
    require("fragmentize" in vendor and all(n in vendor for n in deferred), "vendor subset")
    batch = [n for n in vendor if n not in deferred and n != "fragmentize"]
    normal = order(modules, early + batch + deferred)
    require("fragmentize" not in normal, "stress module is not an automatic boot target")
    require(normal[-len(deferred):] == deferred, "unexpected early radio dependency")
    require(normal[:len(first)] == first, "early order")
    extra = sorted(set(normal) - set(vendor) - set(first))
    require(extra == ["mmhardware_sysfs_dlkm"], ("changed provider set", extra))
    require(set(recovery) == set(targets("boot")) | set(extra), "recovery closure")
    require(set(recovery) <= set(normal), "missing recovery provider")
    # A consumer can drop its imports while the stock list still puts its provider first.
    for consumer, provider in (
        ("leds_qti_flash", "qti_battery_charger_main"),
        ("camera", "leds_qti_flash"),
        ("wlan", "mi_cnss_statistic"),
        ("wcd938x_dlkm", "mmhardware_sysfs_dlkm"),
    ):
        require(consumer in normal and provider in modules[consumer]["depends"],
                (consumer, "missing direct dependency", provider))
    for sequence in (normal, recovery):
        done = set()
        for name in sequence:
            record = modules[name]
            require(name not in done and set(record["depends"] + record["pre"]) <= done,
                    ("order violation", name))
            done.add(name)
    require(normal.index("bt_fm_slim") < normal.index("machine_dlkm"), "machine softdep")
    return dict(early=first, vendor_after_early=normal[len(first):], deferred=deferred,
                recovery=recovery, added=extra, not_requested=sorted(set(modules) - set(normal)))


def touch_links(profile, symbols, modules):
    owner = "vmlinux" if profile == "builtin" else "drivers/input/touchscreen/xiaomi/xiaomi_touch"
    modes = {"xiaomitouch_register_modedata", "xiaomitouch_unregister_modedata"}
    controls = {"xiaomitouch_register_test_device", "xiaomitouch_unregister_test_device"}
    for sym in modes | controls:
        require(sym in symbols and symbols[sym][1] == owner, (sym, "touch provider"))
    require(modes | controls <= modules["goodix_core"]["touch_imports"].keys(),
            "GT9916 must import the lifetime-managed interface")
    if profile == "modular":
        require(modes <= modules["synaptics_tcm_core_module"]["touch_imports"].keys(),
                "K9E must bind and unbind its modes")


def verify_bakasu(out, built, modules, linked, image):
    require("drivers/kernelsu/kernelsu.ko" in built and "kernelsu" not in modules,
            "BakaSU must be built in")
    require(any(name.startswith("__initcall_") and name.endswith("_kernelsu_init6")
                for name in linked), "missing BakaSU initcall")
    version = "v1.0.0-5a0e8dd6"
    require(version.encode() + b"\0" in image, "unexpected BakaSU version")

    # Check actual call sites before ThinLTO inlines them. The native and
    # compat stat paths share a handler, so an undefined symbol is insufficient.
    hooks = {
        "fs/exec.o": {"__do_execve_file": ["execveat", "post_execveat"]},
        "fs/open.o": {"__arm64_sys_faccessat": ["faccessat"]},
        "fs/stat.o": {"__arm64_sys_newfstatat": ["stat"], "__arm64_sys_fstatat64": ["stat"],
                      "__arm64_sys_newfstat": ["newfstat_ret"], "__arm64_sys_fstat64": ["fstat64_ret"]},
        "kernel/reboot.o": {"__arm64_sys_reboot": ["sys_reboot"]},
    }
    for obj, callers in hooks.items():
        bitcode = subprocess.check_output(["llvm-modextract", "-n", "0", "-o", "-", out / obj])
        ir = subprocess.check_output(["llvm-dis", "-o", "-"], input=bitcode).decode()
        functions = dict(re.findall(r"^define [^@\n]*@(\w+)\((.*?)^}", ir, re.M | re.S))
        for caller, expected in callers.items():
            calls = re.findall(r"\bcall \w+ @ksu_handle_(\w+)\(", functions.get(caller, ""))
            require(calls == expected, (caller, "BakaSU hooks", calls, expected))

    runner = out / "drivers/kernelsu/preinit/runner.elf"
    with runner.open("rb") as stream:
        require(ELFFile(stream)["e_machine"] == "EM_AARCH64", "BakaSU preinit arch")
    require(runner.read_bytes() in image, "BakaSU preinit missing from Image")
    return dict(version=version, hooks=hooks, preinit="arm64", built_in=True)


def verify(out, profile, radio):
    require(radio in ("6750", "6490"), radio)
    release = (out / "include/config/kernel.release").read_text().strip()
    require(release.startswith("5.4.302-qgki-" + profile + "-"), release)
    image = (out / "arch/arm64/boot/Image").read_bytes()
    require(image[56:60] == b"ARMd", "ARM64 Image")
    built = set((out / "modules.builtin").read_text().splitlines())
    symbols = {}
    for line in (out / "Module.symvers").read_text().splitlines():
        crc, sym, owner, *_ = line.split()
        require(sym not in symbols, ("duplicate export", sym))
        symbols[sym] = (int(crc, 16), owner)
    modules = {}
    for file in sorted(out.rglob("*.ko")):
        path = file.relative_to(out).as_posix()
        name = internal(file.stem)
        require(name not in modules and path not in built, ("duplicate driver", name))
        with file.open("rb") as stream:
            modules[name] = inspect(stream, path, symbols, release)
    require(len({m["magic"] for m in modules.values()}) == 1, "mixed kernels")
    touch_links(profile, symbols, modules)
    products = {m["path"] for m in modules.values()}
    for _, owner in symbols.values():
        require(owner == "vmlinux" or owner + ".ko" in products, ("absent exporter", owner))
    load_order = order(modules, sorted(modules))
    require("bt_fm_slim" in modules["machine_dlkm"]["pre"] and
            load_order.index("bt_fm_slim") < load_order.index("machine_dlkm"),
            "audio soft dependency")
    recovery = order(modules, RECOVERY)
    require("mmhardware_sysfs_dlkm" in modules["apr_dlkm"]["depends"],
            "the recovery audio path changed")
    require(recovery.index("mmhardware_sysfs_dlkm") < recovery.index("apr_dlkm"),
            "recovery provider order")
    with (out / "System.map").open() as stream:
        linked = {fields[2]: int(fields[0], 16) for line in stream
                  if len(fields := line.split()) >= 3}
    banner = linked["linux_banner"] - linked["_text"]
    require(banner >= 0 and image.startswith(("Linux version " + release + " ").encode(), banner),
            "Image and module release differ")
    tables = linked_tables(image, linked, profile)
    bakasu = verify_bakasu(out, built, modules, linked, image)
    results = match(stock(), built, modules, image, symbols["module_layout"][0], linked, radio)
    for symbol, _ in TECHPACK.values():
        require(symbol in symbols and symbols[symbol][1] == "vmlinux",
                (symbol, "wrong techpack owner"))
    plan = load_plan(modules, results, recovery)
    # Never treat the two mutually exclusive radio variants as two working drivers.
    transports = {"icnss2", "cnss2"} & set(modules["wlan"]["depends"])
    require(transports == ({"icnss2"} if radio == "6750" else {"cnss2"}), "wrong radio transport")
    return dict(profile=profile, radio=radio, release=release, inventory=results, modules=modules,
                builtin_tables=tables, bakasu=bakasu, load_plan=plan,
                dependency_order=load_order, recovery_dependency_order=recovery,
                modules_checked=len(modules), imports_checked=sum(m["imports"] for m in modules.values()),
                exports_checked=sum(m["exports"] for m in modules.values()))


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]), sys.argv[2], sys.argv[3]), indent=2))
