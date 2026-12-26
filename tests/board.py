# SPDX-License-Identifier: GPL-2.0-only
"""Validate the effective K9E hardware graph after a real libfdt overlay merge."""
import hashlib
import json
import struct
import sys
from pathlib import Path

from infrared import read_fdt, require


THERMAL_SHA256 = "02f79e7c982791c041c0a0241801d7c2e781d2d99ab8edf13f958875a0652a68"


def cell(value):
    return struct.unpack(">I", value)[0]


def check(tree):
    handles = {}
    for path, node in tree.items():
        if "phandle" in node:
            key = cell(node["phandle"])
            require(key not in (0, 0xffffffff) and key not in handles, (path, key))
            handles[key] = path

    def active(path, compatible=None):
        node = tree[path]
        if compatible:
            require(compatible.encode() in node["compatible"].split(b"\0"), (path, compatible))
        while path:
            require(tree[path].get("status", b"okay\0") in (b"okay\0", b"ok\0"),
                    ("disabled path", path))
            path = path.rsplit("/", 1)[0]
        return node

    def target(data):
        return handles[cell(data)]

    active("", "qcom,yupik")
    pdc = active("/soc/interrupt-controller@b220000", "qcom,yupik-pdc")
    tlmm = active("/soc/pinctrl@f000000")
    require("interrupt-controller" in pdc and cell(pdc["#interrupt-cells"]) == 2 and
            tlmm["wakeup-parent"] == pdc["phandle"], "TLMM wakeup controller")
    ufs = tree["/aliases"]["ufshc1"].rstrip(b"\0").decode()
    host = active(ufs, "qcom,ufshc")
    require(host["phy-names"] == b"ufsphy\0", "UFS PHY name")
    phy = target(host["phys"])
    active(phy, "qcom,ufs-phy-qmp-v4-yupik")

    for bus, child, compatible in (("a94000", "xiaomi_k9e_touch", "xiaomi,k9e-spi"),
                                   ("a9c000", "ir-spi", "ir-spi")):
        parent = "/soc/spi@" + bus
        active(parent, "qcom,spi-geni")
        require(cell(active(parent + "/" + child + "@0", compatible)["reg"]) == 0, parent)
    touch = tree["/soc/spi@a94000/xiaomi_k9e_touch@0"]
    gpio = tlmm["phandle"]
    require(touch["interrupt-parent"] == gpio and
            touch["interrupts"] == struct.pack(">II", 81, 0x2808) and
            touch["synaptics,irq-gpio"] == gpio + touch["interrupts"] and
            touch["synaptics,reset-gpio"] == gpio + struct.pack(">II", 105, 0),
            "touch interrupt and reset")
    require(cell(touch["spi-max-frequency"]) == 5000000 and
            cell(tree["/soc/spi@a9c000/ir-spi@0"]["spi-max-frequency"]) == 19200000,
            "SPI frequency")
    fp = active("/soc/fingerprint_goodix", "goodix,fingerprint")
    require(fp["goodix,gpio-irq"] == gpio + struct.pack(">II", 34, 0) and
            fp["goodix,gpio-reset"] == gpio + struct.pack(">II", 43, 0),
            "fingerprint interrupt and reset")
    active("/soc/xiaomi_touch", "xiaomi-touch")
    for ch in (0, 1):
        addr = 0x34 + ch
        path = f"/soc/i2c@98c000/aw882xx_smartpa@{addr:x}"
        amp = active(path, "awinic,aw882xx_smartpa")
        require(cell(amp["reg"]) == addr and cell(amp["sound-channel"]) == ch, path)
    active("/soc/qcom,spmi@c440000/qcom,pm8350c@2/qcom,flash_led@ee00",
           "qcom,pm8350c-flash-led")

    # The following constraints are from the exact stock DTB/DTBO pair.
    # Verify that the passive trip still resolves to the charger, and that
    # the 20 original thermal levels were retained byte for byte.
    charger = "/soc/qcom,pmic_glink/qcom,battery_charger"
    supply = active(charger, "qcom,battery-charger")
    mitigation = supply["qcom,thermal-mitigation"]
    require(hashlib.sha256(mitigation).hexdigest() == THERMAL_SHA256, "thermal levels")
    cooling = active("/soc/thermal-zones/pm7325b_tz/cooling-maps/battery_cdev")
    require(cell(supply["#cooling-cells"]) == 2 and
            cooling["cooling-device"] == supply["phandle"] + struct.pack(">II", 0xfffffffe, 0xfffffffe),
            "charger cooling map")
    require(target(cooling["trip"]) == "/soc/thermal-zones/pm7325b_tz/trips/trip0",
            "cooling trip belongs to the wrong zone")
    trip = active(target(cooling["trip"]))
    require(trip["type"] == b"passive\0" and cell(trip["temperature"]) == 95000 and
            cell(trip["hysteresis"]) == 0, "PM7325B passive trip")
    wlan = active("/soc/qcom,wcn6750", "qcom,wcn6750")
    bcl = tree["/soc/qcom,spmi@c440000/qcom,pm7325b@3/bcl-soc"]
    require(bcl["status"] == b"disabled\0" and "qcom,psf-supported" not in wlan,
            "battery consumers changed")

    panel, = [p for p, node in tree.items()
              if node.get("mi,panel-id") == bytes.fromhex("004b394500420200")]
    active(panel)
    display = active("/soc/qcom,dsi-display-primary")
    fallback = target(display["qcom,dsi-default-panel"])
    require(fallback.endswith("/qcom,mdss_dsi_prim_sim_video"), "DSI fallback changed")
    return dict(nodes=len(tree), phandles=len(handles), ufs=ufs, phy=phy,
                k9e_panel=panel, dsi_fallback=fallback, boot_panel_selection_verified=False,
                thermal_levels=len(mitigation) // 4, cooling_trip=target(cooling["trip"]),
                board_radio="WCN6750")


if __name__ == "__main__":
    print(json.dumps(check(read_fdt(Path(sys.argv[1]))), indent=2))
