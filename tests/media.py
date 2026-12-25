# SPDX-License-Identifier: GPL-2.0-only
"""Check actual K9E audio, sensor, flash and charger bindings in a build."""
import csv
import hashlib
import json
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile


def need(ok, label):
    if not ok:
        raise ValueError(label)


def dtree(data):
    magic, size, offset, strings = struct.unpack_from(">4I", data)
    need(magic == 0xD00DFEED and size <= len(data), "invalid DTB")
    result, path = {}, []

    def text(pos):
        return data[pos:data.index(b"\0", pos, size)].decode("ascii")

    while offset < size:
        token, = struct.unpack_from(">I", data, offset)
        offset += 4
        if token == 1:
            name = text(offset)
            offset = (offset + len(name) + 4) & ~3
            path.append(name)
            result["/".join(path)] = {}
        elif token == 2:
            path.pop()
        elif token == 3:
            length, key = struct.unpack_from(">II", data, offset)
            offset += 8
            need(offset + length <= size, "invalid DT property")
            result["/".join(path)][text(strings + key)] = data[offset:offset + length]
            offset = (offset + length + 3) & ~3
        elif token == 9:
            need(not path, "unclosed DT nodes")
            return result
        else:
            need(token == 4, "invalid DT token")
    raise ValueError("missing DT end")


def cells(value):
    return tuple(v for v, in struct.iter_unpack(">I", value))


def number(node, key):
    value, = cells(node[key])
    return value


def references(tree):
    refs = [n for p, n in tree.items() if not p.startswith("/__") and "phandle" in n]
    result = {number(n, "phandle"): n for n in refs}
    need(len(result) == len(refs), "duplicate DT handles")
    return result


def audio(base, overlay):
    # Original 5.4.274 Yupik DTB 7 combines RX/TX on six separate interfaces.
    expected = ((3, 0), (1, 0), (0, 3), (1, 2), (1, 2), (0, 3))
    nodes = [n for n in base.values() if n.get("compatible") == b"qcom,msm-dai-q6-mi2s\0"]
    split = {number(n, "qcom,msm-dai-q6-mi2s-dev-id"): number(n, "qcom,msm-mi2s-lines")
             for n in nodes}
    need(len(nodes) == len(split) == 12 and all((split[i*2], split[i*2+1]) == pair
         for i, pair in enumerate(expected)), "MI2S line mapping")
    sound_path = base["/__symbols__"]["yupik_snd"].rstrip(b"\0").decode()
    sound = base[sound_path]
    sw = references(base)[number(sound, "fsa4480-i2c-handle")]
    need(sw["compatible"] == b"qcom,fsa4480-i2c\0" and
         sw.get("status", b"okay\0") in (b"ok\0", b"okay\0"), "FSA4480")
    targets = overlay["/__fixups__"]["yupik_snd"].rstrip(b"\0").decode().split("\0")
    device = dict(sound)
    for target in targets:
        device.update(overlay[target.split(":")[0] + "/__overlay__"])
    need(number(device, "qcom,msm-mbhc-usbc-audio-supported") == 1 and
         "qcom,uart-audio-sw-gpio" not in device, "USB-C MBHC wiring")
    names = device["asoc-codec-names"].rstrip(b"\0").split(b"\0")
    handles = cells(device["asoc-codec"])
    codec = references(overlay)[handles[names.index(b"wcd938x_codec")]]
    need(len(names) == len(handles) and codec["compatible"] == b"qcom,wcd938x-codec\0"
         and codec["status"] == b"okay\0", "WCD938x codec")
    amps = {(number(n, "reg"), number(n, "sound-channel")) for n in overlay.values()
            if n.get("compatible") == b"awinic,aw882xx_smartpa\0" and
            n.get("status") in (b"ok\0", b"okay\0")}
    need(amps == {(0x34, 0), (0x35, 1)}, "AW882xx pair")


def camera(overlay):
    refs = references(overlay)
    # Sensor index -> CSI PHY, CCI master, flash index, torch/flash IDs, switch.
    expected = {0: (1, 1, 0, (0,), 0), 1: (0, 0, 3, (1, 2), 1),
                2: (2, 0, 2, (0,), 0), 3: (3, 1, 1, (0,), 0)}
    sensors = [n for n in overlay.values() if n.get("compatible") == b"qcom,cam-sensor\0"]
    need(len(sensors) == 4 and {number(n, "cell-index") for n in sensors} == set(expected),
         "sensor index table")
    for sensor in sensors:
        index = number(sensor, "cell-index")
        flash = refs[number(sensor, "led-flash-src")]
        phy, bus, idx, ids, switch = expected[index]
        need(number(sensor, "csiphy-sd-index") == phy and number(sensor, "cci-master") == bus
             and flash["compatible"] == b"qcom,camera-flash\0" and
             number(flash, "cell-index") == idx, ("sensor", index))
        for label in ("torch", "flash"):
            channels = [refs[h] for h in cells(flash[label + "-source"])]
            need(tuple(number(n, "qcom,id") for n in channels) == ids and
                 all(n["label"] == label.encode() + b"\0" for n in channels), (idx, label))
        sw = refs[number(flash, "switch-source")]
        need(sw["qcom,led-name"] == f"led:switch_{switch}\0".encode() and
             number(sw, "qcom,led-mask") == sum(1 << i for i in ids), ("switch", index))
    pmic, = [p for p, n in overlay.items() if n.get("compatible") == b"qcom,pm8350c-flash-led\0"]
    nodes = {n["qcom,led-name"].rstrip(b"\0").decode(): n for p, n in overlay.items()
             if p.startswith(pmic + "/") and "qcom,led-name" in n}
    virtual, sw, torch = nodes["flashlight"], nodes["led:switch_2"], nodes["led:torch_1"]
    need(number(virtual, "qcom,id") == 4 and virtual["qcom,default-led-trigger"] ==
         b"flashlight_trigger\0" and number(sw, "qcom,led-mask") == 2 and
         number(torch, "qcom,id") == 1 and number(torch, "qcom,ires-ua") == 12500 and
         number(virtual, "qcom,flashlight-current-ma") == number(torch, "qcom,max-current-ma")
         == 300, "virtual LED route and limit")


def inspect_module(stream):
    obj = ELFFile(stream)
    info = obj.get_section_by_name(".modinfo").data().split(b"\0")
    deps, = [field[8:].decode() for field in info if field.startswith(b"depends=")]
    imports = {sym.split(b"\0", 1)[0].decode()
               for _, sym in struct.iter_unpack("<Q56s", obj.get_section_by_name("__versions").data())}
    data = b"\0".join(s.data() for s in obj.iter_sections() if s.name.startswith(".rodata"))
    functions = {s.name.split("$", 1)[0].split(".", 1)[0]
                 for s in obj.get_section_by_name(".symtab").iter_symbols()
                 if s["st_info"]["type"] == "STT_FUNC" and s["st_shndx"] != "SHN_UNDEF"}
    return imports, set(deps.split(",")), data, functions


def modules(out):
    manifest = Path(__file__).resolve().parents[1] / "docs/stock-manifest.csv"
    with manifest.open(encoding="utf-8") as src:
        paths = {row["stock_file"][:-3]: row["target_path"] for row in csv.DictReader(src)
                 if row["group"] == "vendor" and
                 (row["target_path"].startswith(("techpack/audio/", "techpack/camera/"))
                  or row["stock_file"] == "leds-qti-flash.ko")}
    need(len(paths) == 34, "media manifest")
    owners = {parts[1]: parts[2] + ".ko" for parts in
              (l.split() for l in (out / "Module.symvers").read_text().splitlines())}
    names = {p: name for name, p in paths.items()}
    exports = sorted(names[p] + ":" + s for s, p in owners.items() if p in names)
    # Same complete set of media provider names as pinned 3ef7949 (both profiles).
    digest = hashlib.sha256("\n".join(exports).encode()).hexdigest()
    need(digest == "2154f6feb00953ab118de603709dba2ac06f6feec9e9b7db7c9e159744da1033",
         ("media exports changed", digest))
    required = {
        "camera": {"qti_flash_led_set_param", "qti_flash_led_prepare"},
        "leds-qti-flash": {"qti_battery_charger_get_prop"},
        "mbhc_dlkm": {"fsa4480_reg_notifier", "fsa4480_unreg_notifier"},
        "machine_dlkm": {"fsa4480_switch_event", "wcd938x_mbhc_hs_detect"},
        "apr_dlkm": {"register_kobj_under_mmsysfs"},
        "wcd938x_dlkm": {"register_kobj_under_mmsysfs", "wcd_mbhc_start"},
        "platform_dlkm": set(),
    }
    for name, imports in required.items():
        with (out / paths[name]).open("rb") as module:
            actual, deps, data, functions = inspect_module(module)
        need(imports <= actual, (name, imports - actual))
        for sym in imports:
            owner = Path(owners[sym]).stem
            need(owner == "vmlinux" or owner in deps, (name, sym, owner))
        if name == "mbhc_dlkm":
            need("is_early_cons_enabled" not in actual, "unavailable UART debug export")
        if name == "leds-qti-flash":
            need(b"qcom,flashlight-current-ma\0" in data and
                 {"qti_flashlight_get", "qti_flashlight_set"} <= functions,
                 "missing flashlight routing")
        if name == "platform_dlkm":
            need(b"qcom,msm-mi2s-lines\0" in data, "split MI2S driver")
    return len(paths), len(exports)


def verify(out):
    dt = out / "arch/arm64/boot/dts/vendor/qcom"
    base = dtree((dt / "yupik.dtb").read_bytes())
    overlay = dtree((dt / "zijin-sm7325-overlay.dtbo").read_bytes())
    need(overlay[""]["model"].startswith(b"zijin "), "wrong overlay")
    audio(base, overlay)
    camera(overlay)
    count, exports = modules(out)
    return dict(media_modules=count, export_names=exports, mi2s_pairs=6,
                amplifiers=2, camera_routes=4, virtual_torch_channel=1)


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), indent=2))
