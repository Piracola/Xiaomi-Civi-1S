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

    def regulator(consumer, name, resource, microvolts):
        path = target(consumer[name + "-supply"])
        rail = active(path)
        rpmh = active(path.rsplit("/", 1)[0], "qcom,rpmh-vrm-regulator")
        require(rpmh["qcom,resource-name"] == resource.encode() + b"\0" and
                cell(rail["regulator-min-microvolt"]) <= microvolts <=
                cell(rail["regulator-max-microvolt"]), (name, path, microvolts))
        return rail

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
    for name, resource, uv in (("avdd", "ldoc7", 3200000), ("iovdd", "ldoc2", 1800000)):
        require(touch[f"synaptics,{name}-name"] == name.encode() + b"\0", name)
        regulator(touch, name, resource, uv)
    fp = active("/soc/fingerprint_goodix", "goodix,fingerprint")
    require(fp["goodix,gpio-irq"] == gpio + struct.pack(">II", 34, 0) and
            fp["goodix,gpio-reset"] == gpio + struct.pack(">II", 43, 0),
            "fingerprint interrupt and reset")
    # The Goodix consumer name is l11c_vdd, but K9E wires it to L3C.
    vdd = regulator(fp, "l11c_vdd", "ldoc3", 3200000)
    require("regulator-always-on" in vdd and "regulator-boot-on" in vdd and
            cell(vdd["regulator-min-microvolt"]) == cell(vdd["regulator-max-microvolt"]),
            "fingerprint fixed supply")
    active("/soc/xiaomi_touch", "xiaomi-touch")
    for ch in (0, 1):
        addr = 0x34 + ch
        path = f"/soc/i2c@98c000/aw882xx_smartpa@{addr:x}"
        amp = active(path, "awinic,aw882xx_smartpa")
        require(cell(amp["reg"]) == addr and cell(amp["sound-channel"]) == ch, path)
    active("/soc/qcom,spmi@c440000/qcom,pm8350c@2/qcom,flash_led@ee00",
           "qcom,pm8350c-flash-led")

    # Follow the zone to the die sensor. A valid cooling map alone does
    # not ensure that the thermal core can obtain a PM7325B reading.
    spmi = "/soc/qcom,spmi@c440000"
    zone_path = "/soc/thermal-zones/pm7325b_tz"
    zone = active(zone_path)
    sensor_path = spmi + "/qcom,pm7325b@3/qcom,temp-alarm@a00"
    sensor = active(sensor_path, "qcom,spmi-temp-alarm")
    require(zone["thermal-sensors"] == sensor["phandle"] and
            cell(sensor["#thermal-sensor-cells"]) == 0 and
            zone["thermal-governor"] == b"step_wise\0" and
            cell(zone["polling-delay-passive"]) == 100 and cell(zone["polling-delay"]) == 0,
            "PM7325B thermal zone")
    adc_path = spmi + "/qcom,pmk8350@0/vadc@3100"
    adc = active(adc_path, "qcom,spmi-adc7")
    die = active(adc_path + "/pm7325b_die_temp")
    require(cell(adc["#io-channel-cells"]) == 1 and cell(die["reg"]) == 0x303 and
            sensor["io-channel-names"] == b"thermal\0" and
            sensor["io-channels"] == adc["phandle"] + die["reg"], "PM7325B ADC channel")

    # Preserve the stock passive trip, charger mapping and 20 mitigation levels.
    charger = "/soc/qcom,pmic_glink/qcom,battery_charger"
    supply = active(charger, "qcom,battery-charger")
    mitigation = supply["qcom,thermal-mitigation"]
    require(hashlib.sha256(mitigation).hexdigest() == THERMAL_SHA256, "thermal levels")
    cooling = active(zone_path + "/cooling-maps/battery_cdev")
    require(cell(supply["#cooling-cells"]) == 2 and
            cooling["cooling-device"] == supply["phandle"] + struct.pack(">II", 0xfffffffe, 0xfffffffe),
            "charger cooling map")
    require(target(cooling["trip"]) == zone_path + "/trips/trip0",
            "cooling trip belongs to the wrong zone")
    trip = active(target(cooling["trip"]))
    require(trip["type"] == b"passive\0" and cell(trip["temperature"]) == 95000 and
            cell(trip["hysteresis"]) == 0, "PM7325B passive trip")
    wlan = active("/soc/qcom,wcn6750", "qcom,wcn6750")
    bcl = tree[spmi + "/qcom,pm7325b@3/bcl-soc"]
    require(bcl["status"] == b"disabled\0" and "qcom,psf-supported" not in wlan,
            "battery consumers changed")

    # The bootloader selects a node by name. The panel ID alone cannot
    # identify a usable primary display or its power supplies.
    display = active("/soc/qcom,dsi-display-primary", "qcom,dsi-display")
    mdp_path = "/soc/qcom,mdss_mdp@ae00000"
    mdp = active(mdp_path, "qcom,sde-kms")
    require(display["label"] == b"primary\0" and display["qcom,mdp"] == mdp["phandle"] and
            cell(mdp["#cooling-cells"]) == 2, "primary display MDP")
    panel, = [p for p, node in tree.items()
              if node.get("mi,panel-id") == bytes.fromhex("004b394500420200")]
    require(panel == mdp_path + "/qcom,mdss_dsi_k9e_42_02_0a_dsc_cmd", panel)
    config = active(panel)
    require(cell(config["mi,max-brightness-clone"]) == 4095 and
            config["mi,thermal-dimming-flag"] == b"" and "mi,step-hbm-flag" not in config,
            "K9E brightness and thermal dimming")
    require(config["mi,aod-bl-51ctl-flag"] == config["mi,bl-51ctl-32bit-flag"] == b"" and
            config["mi,aod-brightness"] == struct.pack(">II", 341, 4095),
            "K9E 0x51 AOD format and levels")
    for kind, path, compat in (("ctrl", "/soc/qcom,mdss_dsi_ctrl0@ae94000", "qcom,dsi-ctrl-hw-v2.5"),
                               ("phy", "/soc/qcom,mdss_dsi_phy0@ae94900", "qcom,dsi-phy-v4.1")):
        require(cell(config[f"qcom,dsi-{kind}-num"]) == 0 and
                display[f"qcom,dsi-{kind}"] == active(path, compat)["phandle"], path)
    fallback = target(display["qcom,dsi-default-panel"])
    require(fallback == mdp_path + "/qcom,mdss_dsi_prim_sim_video", "DSI fallback changed")
    active(fallback)

    entries = target(config["qcom,panel-supply-entries"])
    require(entries == "/soc/dsi_panel_pwr_supply_k9e", entries)
    rails = (("vddio", "ldoc12", 1800000), ("dvdd", "ldob16", 1230000), ("vdd", "ldoc13", 3000000))
    require(sum(p.rsplit("/", 1)[0] == entries for p in tree) == len(rails), "panel supply count")
    for i, (name, resource, uv) in enumerate(rails):
        entry = active(f"{entries}/qcom,panel-supply-entry@{i}")
        require(cell(entry["reg"]) == i and entry["qcom,supply-name"] == name.encode() + b"\0" and
                cell(entry["qcom,supply-min-voltage"]) == cell(entry["qcom,supply-max-voltage"]) == uv,
                ("K9E panel supply", name))
        regulator(display, name, resource, uv)
    return dict(nodes=len(tree), phandles=len(handles), ufs=ufs, phy=phy,
                k9e_panel=panel, dsi_fallback=fallback, boot_panel_selection_verified=False,
                thermal_sensor=sensor_path, thermal_levels=len(mitigation) // 4,
                cooling_trip=target(cooling["trip"]), panel_supplies=entries,
                board_radio="WCN6750")


if __name__ == "__main__":
    print(json.dumps(check(read_fdt(Path(sys.argv[1]))), indent=2))
