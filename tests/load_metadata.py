# SPDX-License-Identifier: GPL-2.0-only
"""Check real kmod metadata for isolated K9E module sets. Dry runs only."""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from elftools.elf.elffile import ELFFile
from hyperos_init import schedule
from verify_inventory import inspect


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


def module_sections(path, *, stripped=False):
    # Preserve loadable section contents, including code and version records.
    with path.open("rb") as f:
        marker = b"~Module signature appended~\n"
        f.seek(-len(marker), os.SEEK_END)
        require(f.read() != marker, ("unexpected signed input", path.name))
        obj = ELFFile(f)
        sections = []
        for s in obj.iter_sections():
            if stripped:
                require(not s.name.startswith((".debug_", ".zdebug_")),
                        (path.name, "remaining debug section", s.name))
            if s["sh_flags"] & 2 or s.name in (".modinfo", "__versions"):
                sections.append((s.name, s["sh_type"], s["sh_flags"], s["sh_addralign"],
                                 s["sh_size"], hashlib.sha256(s.data()).digest()))
        require(sections, path.name)
        return sorted(sections)


def install_copies(out, info, root):
    """Model INSTALL_MOD_STRIP=1 on unsigned build outputs, before any signing."""
    symbols = {}
    for line in (out / "Module.symvers").read_text().splitlines():
        crc, name, owner, *_ = line.split()
        require(name not in symbols, ("duplicate export", name))
        symbols[name] = (int(crc, 16), owner)
    installed = {}
    for key, mod in info["modules"].items():
        rel = Path(mod["path"])
        require(not rel.is_absolute() and ".." not in rel.parts and rel.suffix == ".ko" and
                rel.stem.replace("-", "_") == key, (key, rel))
        src = (out / rel).resolve(strict=True)
        require(src.is_relative_to(out), src)
        before = module_sections(src)
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        run(["llvm-strip", "--strip-debug", "-o", dst, src])
        require(module_sections(dst, stripped=True) == before, (key, "loadable sections changed"))
        with dst.open("rb") as stream:
            require(inspect(stream, mod["path"], symbols, info["release"]) == mod,
                    (key, "installed module no longer matches inventory"))
        installed[key] = {"build_bytes": src.stat().st_size, "bytes": dst.stat().st_size,
                          "sha256": digest(dst)}
    return installed


def erofs_size(root):
    # Only lib/modules plus its four text indexes. Never package the vendor OS.
    image = root.parent / "modules.erofs"
    for cmd in (["mkfs.erofs", "-zlz4hc", image, root / "vendor"],
                ["fsck.erofs", "--extract", image]):
        result = subprocess.run(cmd, cwd=root.parent, capture_output=True, timeout=120)
        require(result.returncode == 0, (cmd[0], result.stderr[-1024:], result.stdout[-512:]))
    size = image.stat().st_size
    require(size > 0 and size % 4096 == 0, ("EROFS size", size))
    return size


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


def partition_view(folder, info, paths, group):
    """Verify a self-contained Android path projection. No device images leave CI."""
    mods = info["modules"]
    plan = info["load_plan"]
    prefix = "/lib/modules/" if group == "early" else "/vendor/lib/modules/"
    # The normal vendor view mirrors the early display file. Separate init
    # processes may still need a readable file before treating EEXIST as success.
    names = {path: prefix + Path(path).name for path in paths}
    reverse = {name: paths[path] for path, name in names.items()}
    require(len(names) == len(reverse), "duplicate flattened module name")
    root = folder.parents[2] / "partition"
    dest = root / prefix.strip("/")
    dest.mkdir(parents=True)
    sizes = {}
    for path, key in paths.items():
        src = folder / path
        dst = root / names[path].lstrip("/")
        # Avoid incomplete hard-link sets in newc ramdisk fragments.
        if group == "normal":
            os.link(src, dst)
        else:
            shutil.copyfile(src, dst)
        sizes[key] = dst.stat().st_size
        require(sizes[key] > 0, (group, key))
    index = []
    for line in (folder / "modules.dep").read_text().splitlines():
        path, deps = line.split(":", 1)
        index.append(names[path] + ":" + "".join(" " + names[dep] for dep in deps.split()))
    targets = list(paths.values())
    if group == "normal":
        if info["radio"] == "6750":
            targets = schedule(info, (folder / "modules.builtin").read_text().splitlines())
        else:
            targets = [key for key in plan["vendor_after_early"] if key not in plan["deferred"]]
    if group != "recovery":
        (dest / "modules.dep").write_text("\n".join(index) + "\n")
        for file in ("modules.alias", "modules.softdep"):
            shutil.copyfile(folder / file, dest / file)
        (dest / "modules.load").write_text("".join(
            Path(mods[key]["path"]).name + "\n" for key in targets))
        for line in (dest / "modules.dep").read_text().splitlines():
            path, deps = line.split(":", 1)
            key = reverse[path]
            seq = [reverse[d] for d in reversed(deps.split())] + [key]
            check_order(mods, key, seq, False)
            for full in [path, *deps.split()]:
                require(full.startswith(prefix) and (root / full[1:]).is_file(),
                        (group, key, full))
        require([(dest / x).resolve(strict=True).stem.replace("-", "_")
                 for x in (dest / "modules.load").read_text().splitlines()] == targets,
                (group, "load list"))
    else:
        # Recovery's rc uses explicit paths, without consulting modules.dep.
        seen = set()
        for key in targets:
            require((dest / Path(mods[key]["path"]).name).is_file() and
                    closure(mods, key, True) - {key} <= seen, ("recovery", key))
            seen.add(key)

    result = {"directory": prefix, "bytes_by_module": sizes,
              "module_bytes": sum(sizes.values()), "listed": targets,
              "metadata": {p.name: digest(p) for p in dest.glob("modules.*")}}
    if group == "normal":
        early = set(plan["early"])
        missing = {key: sorted(closure(mods, key, True) & early)
                   for key in plan["vendor_after_early"] if closure(mods, key, True) & early}
        late = set(plan["deferred"])
        if info["radio"] == "6750":
            late.update(("icnss2", "wlan", "sla"))
        result["separate_requests"] = sorted(late)
        require(set(paths.values()) == early | set(targets) | late and late.isdisjoint(targets),
                "unaccounted vendor entry")
        result.update(erofs_bytes=erofs_size(root), missing_without_early_copy=missing,
                      mirror={key: digest(dest / Path(mods[key]["path"]).name) for key in early})
        return result

    # Measure only the module subtree. A complete ramdisk includes other
    # content, ownership, security labels, compression and alignment constraints.
    entries = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    cp = subprocess.run(["cpio", "--quiet", "-o", "-H", "newc", "--reproducible", "-0"],
                        cwd=root, input=("\0".join(entries) + "\0").encode(),
                        capture_output=True, timeout=120, check=True)
    require(cp.stdout.startswith(b"070701") and not cp.stderr, cp.stderr[:300])
    listing = subprocess.run(["cpio", "--quiet", "-it"], cwd=root, input=cp.stdout,
                             capture_output=True, timeout=120, check=True)
    require(sorted(listing.stdout.decode().splitlines()) == entries and not listing.stderr,
            "ramdisk subtree did not round trip")
    result.update(cpio_bytes=len(cp.stdout), gzip_bytes=len(gzip.compress(cp.stdout, mtime=0)),
                  file_hashes={key: digest(root / name[1:]) for name, key in reverse.items()})
    return result


def check_set(out, info, requested, group, installed_root, staging=None):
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
            src = (installed_root / rel).resolve(strict=True)
            require(src.is_relative_to(installed_root), src)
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
        android = partition_view(folder, info, paths, group)
        if staging is not None:
            # Copy only the flat Android trees after all dependency checks.
            # Nothing is installed into the host's module directories.
            dest = staging / group
            shutil.copytree(base / "partition", dest)
            flat = dest / android["directory"].strip("/")
            expected = {Path(rel).name: digest(folder / rel) for rel in paths}
            expected.update(android["metadata"])
            require({p.name: digest(p) for p in flat.iterdir()} == expected,
                    (group, "staged files differ from checked layout"))
        return {"android_paths": android,
                "checked": len(dry), "aliases": aliases, "dry_run": dry,
                "sha256": {f: digest(folder / f) for f in
                           ("modules.dep", "modules.alias", "modules.softdep", "modules.order")}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--stage", type=Path,
                        help="export checked module subtrees into a new local directory")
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
    if args.stage:
        require(not args.stage.exists() and not args.stage.is_symlink(), "stage exists")
        require(not args.stage.resolve().is_relative_to(out), "stage inside build tree")
    with tempfile.TemporaryDirectory(prefix="zijin-install-") as tmp, \
            tempfile.TemporaryDirectory(prefix="zijin-layout-",
                                        dir=args.stage.parent if args.stage else None) as export:
        stage = Path(export) / "checked" if args.stage else None
        root = Path(tmp).resolve()
        report = {"release": release, "inventory_sha256": digest(args.inventory),
                  "installed": install_copies(out, info, root),
                  "normal": check_set(out, info, normal, "normal", root, stage),
                  "recovery": check_set(out, info, plan["recovery"], "recovery", root, stage)}
        if plan["early"]:
            report["early"] = check_set(out, info, plan["early"], "early", root, stage)
            require(report["normal"]["android_paths"]["mirror"] ==
                    report["early"]["android_paths"]["file_hashes"], "early copy mismatch")
        boot = out / "arch/arm64/boot"
        report["components"] = {path.name: {"bytes": path.stat().st_size, "sha256": digest(path)}
                                for path in (boot / "Image", boot / "dts/vendor/qcom/yupik.dtb",
                                             boot / "dts/vendor/qcom/zijin-sm7325-overlay.dtbo")}
        if stage is not None:
            stage.rename(args.stage)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
