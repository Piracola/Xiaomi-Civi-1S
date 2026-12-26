# SPDX-License-Identifier: GPL-2.0-only
"""Offline K9E init adapter. Only accepts the reviewed 0.12.0 script contents."""

import hashlib
from pathlib import Path
import re
import shlex


TARGET = "etc/init/hw/init.target.rc"
BATCH = "bin/vendor_modprobe.sh"
NET = "etc/init/netmgrd.rc"
SLA = "etc/init/slad.rc"
EXFAT = "etc/init/exfat.rc"
RECOVERY = "init.recovery.qcom.rc"

DIGESTS = {
    TARGET: "227bf154a751d2c77a085b7b494457c6b707464082c1d569db58f24fc257eaa0",
    BATCH: "92d40f9514afe2b1a7c97bad06b1c1655e554dbcfc959d07b6cbdcd50f9c47a9",
    NET: "568143f3edf386dda7a13503cea2df6cc03904cfa798e14dfab5487aa8e6403b",
    SLA: "27f274beb02b403e40277ea553fd08a3f51f4cebd16fc4f63ce473596fe6aac7",
    EXFAT: "03dd228d8973528c69889f77334533657c34c22aee8535a2b1866a4250071827",
    RECOVERY: "1ca318bdd465626ef97c49fa5b83a416160669ee596f21f99d2084c96dc7d6c6",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def key(path):
    return Path(path).stem.replace("-", "_")


def read_stock(files):
    for name, expected in DIGESTS.items():
        require(hashlib.sha256(files[name]).hexdigest() == expected, ("input drift", name))
    return {n: files[n].decode().splitlines(keepends=True) for n in DIGESTS}


def schedule(inventory, builtins):
    require(inventory["radio"] == "6750" and inventory["profile"] in ("modular", "builtin"),
            "only WCN6750 profiles are supported")
    mods = inventory["modules"]
    plan = inventory["load_plan"]
    require(plan["early"] == (["msm_drm"] if inventory["profile"] == "modular" else []),
            "unexpected first-stage provider")
    require(plan["deferred"] == ["cnss2"], "unreviewed deferred group")
    linked = {key(p) for p in builtins}
    require({"exfat", "cdsprm"} <= linked, "missing built-ins")
    switchable = {"msm_drm", "xiaomi_touch", "synaptics_tcm_spi",
                  "synaptics_tcm_core_module", "goodix_fod"}
    expected = switchable if inventory["profile"] == "builtin" else set()
    require(linked & switchable == expected and set(mods) & switchable == switchable - expected,
            "profile and built-ins disagree")
    require({"exfat", "cdsprm", "tfa98xx_dlkm", "rmnet_perf"}.isdisjoint(mods),
            "re-evaluate stock requests")
    require(set(mods["wlan"]["depends"]) == {"icnss2", "mi_cnss_statistic"},
            "wrong WLAN transport")
    # Keep the stock explicit triggers for the two transports and SLA. Request
    # the sole WLAN implementation at boot, after the firmware mount phase.
    late = {"cnss2", "icnss2", "sla", "wlan"}
    batch = [n for n in plan["vendor_after_early"] if n not in late]
    require(len(plan["vendor_after_early"]) == len(set(plan["vendor_after_early"])) and
            len(batch) == len(set(batch)) and
            set(plan["vendor_after_early"]) == set(batch) | late, "schedule gap")
    excluded = {"fragmentize", "g_webcam", "mmhardware_others", "qcom_edac"}
    require(set(plan["not_requested"]) == excluded, "unreviewed exclusions")
    groups = [set(batch), set(plan["early"]), late, excluded]
    require(set.union(*groups) == set(mods) and sum(map(len, groups)) == len(mods),
            "overlap or missing driver")
    require({"rmnet_ctl", "rmnet_core", "rmnet_shs", "rmnet_offload",
             "qti_battery_charger_main", "mi_thermal_interface", "camera"} <= set(batch),
            "missing service provider")
    seen = set(plan["early"])
    for name in batch + ["cnss2", "icnss2", "sla", "wlan"]:
        require(re.fullmatch(r"[a-z0-9_]+", name), ("unsafe module name", name))
        mod = mods[name]
        require(key(mod["path"]) == name and set(mod["depends"] + mod["pre"]) <= seen,
                ("unsatisfied request", name))
        seen.add(name)
    require(not mods["sla"]["depends"] and not mods["sla"]["pre"], "SLA needs modprobe")
    require(Path(mods["sla"]["path"]).name == "sla.ko", "SLA insmod filename")
    return batch


def adapt(files, inventory, builtins):
    """Return only intentional replacements. None denotes an obsolete rc file."""
    stock = read_stock(files)
    batch = schedule(inventory, builtins)
    target = stock[TARGET]
    args = shlex.split(target[39])
    audio = {n.replace("-", "_") for n in args[args.index("-d") + 2:]}
    require(len(audio) == 30 and audio - set(batch) == {"cdsprm", "tfa98xx_dlkm"},
            "missing sound or platform driver")
    require("insmod /vendor/lib/modules/sla.ko" in stock[SLA][13], "SLA path")
    require(len(stock[EXFAT]) == 2 and stock[EXFAT][1].strip().endswith("/exfat.ko"),
            "exfat.rc contains another action")
    rc = []
    for number, line in enumerate(target, 1):
        if number == 40 or "/vendor/lib/modules/5.4-gki" in line:
            continue
        if number == 270:
            old = "qca_cld3_wlan qca_cld3_qca6390"
            require(old in line, "WLAN request")
            line = line.replace(old, "wlan")
        rc.append(line)
    require(sum("modprobe " in line for line in rc) == 2 and
            any("cnss2 icnss2" in line for line in rc), "wireless triggers")
    # Do not depend on the ordering of -l, or on support for --all=FILE.
    # Exec propagates the actual modprobe exit code to the existing init action.
    invocation = "exec /vendor/bin/modprobe -a -b -d /vendor/lib/modules " + " ".join(batch)
    shell = stock[BATCH][0] + invocation + "\n"
    require(shlex.split(shell.splitlines()[1])[6:] == batch, "invalid batch")
    net = [line for line in stock[NET] if "/vendor/lib/modules/5.4-gki" not in line]
    require(len(stock[NET]) - len(net) == 10 and
            sum(" rmnet_perf" in line for line in net) == 4, "network triggers")
    recovery = "".join(stock[RECOVERY]).replace("/mmhardware_dlkm.ko",
                                                 "/mmhardware_sysfs_dlkm.ko")
    files_in_order = re.findall(r"^\s*insmod /vendor/lib/modules/(\S+)$", recovery, re.M)
    require(files_in_order == [Path(inventory["modules"][n]["path"]).name
                               for n in inventory["load_plan"]["recovery"]],
            "recovery script and module order disagree")
    return {TARGET: "".join(rc).encode(), BATCH: shell.encode(), NET: "".join(net).encode(),
            EXFAT: None, RECOVERY: recovery.encode()}
