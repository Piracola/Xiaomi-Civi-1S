# SPDX-License-Identifier: GPL-2.0-only
"""Validate K9E wiring after a libfdt merge and, when supplied, an AOSP libufdt merge."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from infrared import read_fdt, require


THERMAL_SHA256 = "02f79e7c982791c041c0a0241801d7c2e781d2d99ab8edf13f958875a0652a68"


def cell(value):
    return struct.unpack(">I", value)[0]


def available(tree, path):
    while path:
        if tree[path].get("status", b"okay\0") not in (b"okay\0", b"ok\0"):
            return False
        path = path.rsplit("/", 1)[0]
    return True


def children(tree, path):
    return [p for p in tree if p.rpartition("/")[0] == path]


def check_power(tree, active, pdc, order):
    # The matched board has PSCI, but no qcom,pshold device. Compiling
    # msm-poweroff alone does not establish a power-off handler.
    psci = active("/soc/psci", "arm,psci-1.0")
    psci_ids = {b"arm,psci", b"arm,psci-0.2", b"arm,psci-1.0"}
    matches = [p for p, node in tree.items()
               if psci_ids.intersection(node.get("compatible", b"").split(b"\0"))]
    require(matches == ["/soc/psci"] and psci["compatible"].startswith(b"arm,psci-1.0\0") and
            psci["method"] == b"smc\0", "PSCI provider and conduit")
    require(not any(b"qcom,pshold" in node.get("compatible", b"").split(b"\0") and
                    available(tree, p) for p, node in tree.items()), "unexpected power-off provider")
    gic = active("/soc/interrupt-controller@17a00000", "arm,gic-v3")
    ranges = pdc["qcom,pdc-ranges"]
    require("interrupt-controller" in gic and cell(gic["#interrupt-cells"]) == 3 and
            pdc["interrupt-parent"] == gic["phandle"] and
            len(ranges) % 12 == 0 and ranges[:12] == struct.pack(">3I", 0, 480, 40),
            "PDC parent and first interrupt range")
    spmi = "/soc/qcom,spmi@c440000"
    bus = active(spmi, "qcom,spmi-pmic-arb")
    require("interrupt-controller" in bus and cell(bus["#interrupt-cells"]) == 4 and
            bus["interrupt-names"] == b"periph_irq\0" and
            bus["interrupts-extended"] == pdc["phandle"] + struct.pack(">II", 1, 4) and
            cell(bus["qcom,channel"]) == cell(bus["qcom,ee"]) == 0,
            "SPMI interrupt controller")

    def pmic_path(name, sid):
        path = f"{spmi}/qcom,{name}@{sid}"
        node = active(path, "qcom,spmi-pmic")
        require(node["reg"] == struct.pack(">II", sid, 0) and
                node.get("interrupt-parent", bus["phandle"]) == bus["phandle"] and
                "#interrupt-cells" not in node,
                (name, "SPMI address or interrupt routing"))
        return path

    pmk = pmic_path("pmk8350", 0)
    reset = pmk + "/pon_pbs@800"
    require(cell(active(reset, "qcom,qpnp-power-on")["reg"]) == 0x800 and
            [p for p, node in tree.items() if "qcom,system-reset" in node] == [reset],
            "primary PMIC reset provider")

    def irq(node, sid, peripheral, trigger):
        require("interrupts-extended" not in node and
                node.get("interrupt-parent", bus["phandle"]) == bus["phandle"] and
                node["interrupts"] == struct.pack(">4I", sid, peripheral, 0, trigger),
                ("SPMI interrupt", sid, peripheral))

    adc_path = pmk + "/vadc@3100"
    adc = active(adc_path, "qcom,spmi-adc7")
    require(cell(adc["reg"]) == 0x3100 and cell(adc["#io-channel-cells"]) == 1 and
            adc["interrupt-names"] == b"eoc-int-en-set\0", "ADC7")
    irq(adc, 0, 0x31, 1)
    channels = [tree[p]["reg"] for p in children(tree, adc_path) if available(tree, p)]
    sensors = {}
    for sid, name in enumerate(("pm7325", "pm8350c", "pm7325b", "pmr735a"), 1):
        path = pmic_path(name, sid) + "/qcom,temp-alarm@a00"
        sensors[name] = path
        sensor = active(path, "qcom,spmi-temp-alarm")
        irq(sensor, sid, 0xa, 3)
        zone_path = f"/soc/thermal-zones/{name}_tz"
        zone = active(zone_path)
        require(cell(sensor["reg"]) == 0xa00 and cell(sensor["#thermal-sensor-cells"]) == 0 and
                zone["thermal-sensors"] == sensor["phandle"] and
                zone["thermal-governor"] == b"step_wise\0" and
                cell(zone["polling-delay-passive"]) == 100 and cell(zone["polling-delay"]) == 0,
                (name, "thermal zone"))
        if name == "pm8350c":
            require("io-channels" not in sensor and "io-channel-names" not in sensor,
                    "PM8350C uses alarm stages without a die ADC")
        else:
            die = active(f"{adc_path}/{name}_die_temp")
            require(cell(die["reg"]) == ((sid << 8) | 3) and
                    channels.count(die["reg"]) == 1 and
                    die["qcom,pre-scaling"] == struct.pack(">II", 1, 1) and
                    {"qcom,scale-fn-type", "qcom,no-cal", "qcom,ratiometric"}.isdisjoint(die) and
                    sensor["io-channel-names"] == b"thermal\0" and
                    sensor["io-channels"] == adc["phandle"] + die["reg"],
                    (name, "die ADC"))

        # The SPMI driver takes the first valid critical trip in FDT order.
        # Compare against the stock merge from the same library, without sorting.
        trips = zone_path + "/trips"
        require(children(tree, trips) == [f"{trips}/trip{i}" for i in order],
                (name, "trip order"))
        for i, temp in enumerate((95000, 115000, 145000)):
            kind = b"critical\0" if i else b"passive\0"
            child = f"{trips}/trip{i}"
            trip = active(child)
            require(trip["type"] == kind and cell(trip["temperature"]) == temp and
                    cell(trip["hysteresis"]) == 0, (child, "thermal trip"))
    return sensors


def check(tree, *, merger="libfdt"):
    order = {"libfdt": (2, 1, 0), "libufdt": (0, 1, 2)}[merger]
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
        require(available(tree, path), ("disabled path", path))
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

    sensors = check_power(tree, active, pdc, order)
    spmi = "/soc/qcom,spmi@c440000"
    zone_path = "/soc/thermal-zones/pm7325b_tz"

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
    require(children(tree, entries) == [f"{entries}/qcom,panel-supply-entry@{i}" for i in order],
            "K9E panel supply order")
    timings = panel + "/qcom,mdss-dsi-display-timings"
    require(children(tree, timings) == [f"{timings}/timing@{i}" for i in order if i < 2],
            "K9E panel timing order")
    for i, (name, resource, uv) in enumerate(rails):
        entry = active(f"{entries}/qcom,panel-supply-entry@{i}")
        require(cell(entry["reg"]) == i and entry["qcom,supply-name"] == name.encode() + b"\0" and
                cell(entry["qcom,supply-min-voltage"]) == cell(entry["qcom,supply-max-voltage"]) == uv,
                ("K9E panel supply", name))
        regulator(display, name, resource, uv)
    return dict(nodes=len(tree), phandles=len(handles), ufs=ufs, phy=phy,
                k9e_panel=panel, dsi_fallback=fallback, boot_panel_selection_verified=False,
                thermal_sensor=sensors["pm7325b"], pmic_alarm_sources=sensors,
                thermal_levels=len(mitigation) // 4,
                cooling_trip=target(cooling["trip"]), panel_supplies=entries,
                board_radio="WCN6750")


def check_pair(native, android):
    report = check(native)
    require(report == check(android, merger="libufdt"), "board summary mismatch")
    require(native.keys() == android.keys(), "overlay node paths differ")
    for path in native:
        # Android's merger does not export all overlay source labels. Check
        # the materialized nodes, phandles and references, including pinctrl.
        if path != "/__symbols__":
            require(native[path] == android[path], ("overlay properties differ", path))
    report["mergers"] = ["libfdt", "libufdt"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("merged", type=Path)
    parser.add_argument("--ufdt", type=Path)
    args = parser.parse_args()
    native = read_fdt(args.merged)
    if args.ufdt:
        report = check_pair(native, read_fdt(args.ufdt))
        report["ufdt_sha256"] = hashlib.sha256(args.ufdt.read_bytes()).hexdigest()
    else:
        report = check(native)
    print(json.dumps(report, indent=2))
