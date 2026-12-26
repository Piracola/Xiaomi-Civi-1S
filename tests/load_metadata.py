# SPDX-License-Identifier: GPL-2.0-only
"""Check real kmod metadata for isolated K9E module sets. Dry runs only."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def closure(mods, name, soft):
    """Walk the independent .modinfo graph recorded by verify_inventory."""
    todo, seen = [name], set()
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        todo.extend(mods[key]["depends"])
        if soft:
            todo.extend(mods[key]["pre"])
    return seen


def check_order(mods, target, sequence, soft):
    expected = closure(mods, target, soft)
    require(sequence and sequence[-1] == target, (target, "wrong last entry", sequence))
    require(set(sequence) == expected and len(sequence) == len(expected),
            (target, "dependency mismatch", sequence, sorted(expected)))
    seen = set()
    for name in sequence:
        providers = set(mods[name]["depends"])
        if soft:
            providers.update(mods[name]["pre"])
        require(providers <= seen, (target, name, "late providers", sorted(providers - seen)))
        seen.add(name)


def check_index(folder, mods, paths):
    lines = (folder / "modules.dep").read_text().splitlines()
    found = set()
    for line in lines:
        path, deps = line.split(":", 1)
        require(path in paths and path not in found, ("unexpected or duplicate", path))
        found.add(path)
        # Text modules.dep lists dependents before their providers.
        key = paths[path]
        check_order(mods, key, [paths[s] for s in reversed(deps.split())] + [key], False)
    require(found == set(paths), ("missing dependency records", sorted(set(paths) - found)))
    aliases = set()
    for line in (folder / "modules.alias").read_text().splitlines():
        if line.startswith("alias "):
            _, pattern, key = line.split()
            aliases.add((pattern, key.replace("-", "_")))
    expected = {(pattern, key) for key in paths.values() for pattern in mods[key]["aliases"]}
    require(aliases == expected, ("alias mismatch", sorted(aliases ^ expected)[:8]))
    return len(aliases)


def run(cmd):
    # Do not inherit modprobe options or config paths from the host.
    env = {"PATH": os.environ["PATH"], "LC_ALL": "C"}
    result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
    require(result.returncode == 0 and not result.stderr.strip(),
            (cmd[0], cmd[-1], result.returncode, result.stderr[:1024]))
    return result.stdout


def dry_order(base, folder, conf, release, paths, key):
    text = run(["modprobe", "--dry-run", "--show-depends", "--dirname", base,
                "--set-version", release, "--config", conf, key])
    sequence = []
    for line in text.splitlines():
        # kmod can append kernel command-line options even with an empty config.
        action, path, *_ = line.split(maxsplit=2)
        require(action == "insmod", (key, "unexpected dry-run action", line))
        staged = Path(path).resolve(strict=True).relative_to(folder)
        sequence.append(paths[staged.as_posix()])
    return sequence


def check_set(out, info, requested):
    mods = info["modules"]
    release = info["release"]
    require(requested and len(set(requested)) == len(requested), "empty or repeated module")
    require("fragmentize" not in requested, "stress driver in boot list")
    with tempfile.TemporaryDirectory(prefix="zijin-depmod-") as tmp:
        base = Path(tmp).resolve()
        folder = base / "lib/modules" / release
        folder.mkdir(parents=True)
        conf = base / "empty.d"
        conf.mkdir()
        paths = {}
        for key in requested:
            rel = Path(mods[key]["path"])
            require(not rel.is_absolute() and ".." not in rel.parts and rel.suffix == ".ko", rel)
            require(rel.stem.replace("-", "_") == key, (key, rel))
            src = (out / rel).resolve(strict=True)
            require(src.is_relative_to(out), src)
            dest = folder / "kernel" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            paths[dest.relative_to(folder).as_posix()] = key
        (folder / "modules.order").write_text("".join(p + "\n" for p in paths))
        shutil.copyfile(out / "modules.builtin", folder / "modules.builtin")
        if (out / "modules.builtin.modinfo").is_file():
            shutil.copyfile(out / "modules.builtin.modinfo", folder / "modules.builtin.modinfo")
        run(["depmod", "-a", "-b", base, "-C", conf, "-e", "-F", out / "System.map", release])
        aliases = check_index(folder, mods, paths)
        dry = {}
        provided = set()
        for key in requested:
            seq = dry_order(base, folder, conf, release, paths, key)
            check_order(mods, key, seq, True)
            require(set(seq[:-1]) <= provided, (key, "missing earlier module", seq))
            provided.add(key)
            dry[key] = seq
        return {"checked": len(dry), "aliases": aliases, "dry_run": dry,
                "sha256": {f: digest(folder / f) for f in
                           ("modules.dep", "modules.alias", "modules.softdep", "modules.order")}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("inventory", type=Path)
    args = parser.parse_args()
    out = args.out.resolve(strict=True)
    info = json.loads(args.inventory.read_text())
    release = (out / "include/config/kernel.release").read_text().strip()
    require(re.fullmatch(r"5\.4\.302-[A-Za-z0-9._+-]+", release) and info["release"] == release,
            "kernel release")
    plan = info["load_plan"]
    normal = plan["early"] + plan["vendor_after_early"]
    require(set(normal).isdisjoint(plan["not_requested"]), "excluded driver in normal set")
    require(set(normal) | set(plan["not_requested"]) == set(info["modules"]), "inventory gap")
    require(set(plan["recovery"]) <= set(normal), "recovery dependency outside normal graph")
    report = {"release": release, "inventory_sha256": digest(args.inventory),
              "normal": check_set(out, info, normal),
              "recovery": check_set(out, info, plan["recovery"])}
    if plan["early"]:
        report["early"] = check_set(out, info, plan["early"])
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
