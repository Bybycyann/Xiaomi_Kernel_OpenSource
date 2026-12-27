#!/usr/bin/env python3
"""Offline verification of the elish 4.19.157 build artifacts (Step 6D).

Usage:
  python3 ci/check_artifacts.py <out-dir> <staged-modules-dir> <build-log> <expected-modules.txt>

Checks:
  * final .config: RANDOMIZE_BASE / RELOCATABLE / RANDOMIZE_MODULE_REGION_FULL
    enabled (stock PIE/KASLR), CC_IS_CLANG / LD_IS_LLD=y, MODULE_SIG off,
    STATIC_USERMODEHELPER(_PATH) intact, DEBUG_FS off
  * Image contains the "Linux version <kernelrelease>" banner
  * staged .ko set equals expected-modules.txt (names and count)
  * every .ko is a little-endian AArch64 ELF64 module
  * every .ko vermagic starts with <kernelrelease> and all vermagics agree
  * every undefined symbol in each .ko is exported in Module.symvers
  * every entry of each module's __versions section matches the CRC in
    Module.symvers (MODVERSIONS ABI check)
  * build.log has no modpost undefined-symbol / missing Symvers warnings
"""

import os
import re
import struct
import sys

VERSION_ENTRY_SIZE = 64  # struct modversion_info { u64 crc; char name[56]; }


def parse_config(path):
    cfg = {}
    for raw in open(path, encoding="utf-8", errors="replace"):
        line = raw.strip()
        if line.startswith("CONFIG_"):
            key, _, _ = line.partition("=")
            cfg[key[len("CONFIG_"):]] = line
        elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
            cfg[line[len("# CONFIG_"):-len(" is not set")]] = line
    return cfg


def parse_symvers(path):
    syms = {}
    for raw in open(path, encoding="utf-8", errors="replace"):
        parts = raw.rstrip("\n").split("\t")
        if len(parts) < 3:
            continue
        try:
            crc = int(parts[0], 16)
        except ValueError:
            continue
        syms[parts[1]] = crc
    return syms


def parse_ko(path):
    data = open(path, "rb").read()
    if len(data) < 64 or data[:4] != b"\x7fELF":
        raise ValueError("not an ELF file")
    if data[4] != 2 or data[5] != 1:
        raise ValueError("not a little-endian ELF64 file")
    machine = struct.unpack_from("<H", data, 18)[0]
    if machine != 183:
        raise ValueError("e_machine=%d is not AArch64 (183)" % machine)

    shoff = struct.unpack_from("<Q", data, 40)[0]
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 58)
    if not shoff or not shnum or shentsize < 64:
        raise ValueError("missing/invalid section table")

    secs = []
    for i in range(shnum):
        off = shoff + i * shentsize
        name, typ, flags, addr, soff, size, link, info, align, entsize = \
            struct.unpack_from("<IIQQQQIIQQ", data, off)
        secs.append({"name": name, "type": typ, "off": soff, "size": size,
                     "link": link, "entsize": entsize})

    shstr = secs[shstrndx]

    def sname(noff):
        end = data.find(b"\0", shstr["off"] + noff)
        return data[shstr["off"] + noff:end].decode("utf-8", "replace")

    byname = {}
    for s in secs:
        s["sname"] = sname(s["name"])
        byname[s["sname"]] = s

    vermagic = None
    modinfo = byname.get(".modinfo")
    if modinfo:
        for item in data[modinfo["off"]:modinfo["off"] + modinfo["size"]].split(b"\0"):
            if item.startswith(b"vermagic="):
                vermagic = item[len(b"vermagic="):].decode("utf-8", "replace")
                break

    undef = []
    weak_undef = []
    symtab = byname.get(".symtab")
    if symtab:
        strtab = secs[symtab["link"]]
        for j in range(symtab["size"] // 24):
            st_name, st_info, st_other, st_shndx, st_value, st_size = \
                struct.unpack_from("<IBBHQQ", data, symtab["off"] + j * 24)
            if st_shndx != 0 or st_name == 0:
                continue
            end = data.find(b"\0", strtab["off"] + st_name)
            name = data[strtab["off"] + st_name:end].decode("utf-8", "replace")
            if not name:
                continue
            bind = st_info >> 4
            if bind == 2:  # STB_WEAK
                weak_undef.append(name)
            else:
                undef.append(name)

    versions = []
    vers = byname.get("__versions")
    if vers:
        raw = data[vers["off"]:vers["off"] + vers["size"]]
        for j in range(len(raw) // VERSION_ENTRY_SIZE):
            crc = struct.unpack_from("<Q", raw, j * VERSION_ENTRY_SIZE)[0]
            name = raw[j * VERSION_ENTRY_SIZE + 8:
                       (j + 1) * VERSION_ENTRY_SIZE].split(b"\0")[0].decode("utf-8", "replace")
            versions.append((name, crc))

    return {"vermagic": vermagic, "undef": sorted(set(undef)),
            "weak_undef": sorted(set(weak_undef)), "versions": versions}


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    out_dir, staged_dir, log_path, expected_path = sys.argv[1:5]
    errors = []
    notes = []

    release = open(os.path.join(out_dir, "include/config/kernel.release")).read().strip()
    print("kernel release: %s" % release)

    # --- final .config guards (check_config.py does the full fragment check) ---
    cfg = parse_config(os.path.join(out_dir, ".config"))
    for sym in ("RANDOMIZE_BASE", "RELOCATABLE", "RANDOMIZE_MODULE_REGION_FULL",
                "CC_IS_CLANG", "LD_IS_LLD"):
        if cfg.get(sym) != "CONFIG_%s=y" % sym:
            errors.append("config: %s must be y (got %s)" % (sym, cfg.get(sym, "ABSENT")))
    for sym in ("MODULE_SIG", "DEBUG_FS"):
        val = cfg.get(sym, "ABSENT")
        if val.startswith("CONFIG_%s=" % sym) and val.split("=", 1)[1] in ("y", "m"):
            errors.append("config: %s must be disabled (got %s)" % (sym, val))
    if cfg.get("STATIC_USERMODEHELPER") != "CONFIG_STATIC_USERMODEHELPER=y":
        errors.append("config: STATIC_USERMODEHELPER must be y")
    if cfg.get("STATIC_USERMODEHELPER_PATH") != 'CONFIG_STATIC_USERMODEHELPER_PATH="/system/bin/micd"':
        errors.append("config: STATIC_USERMODEHELPER_PATH must be /system/bin/micd")
    print("config guards: RANDOMIZE_BASE/RELOCATABLE/RANDOMIZE_MODULE_REGION_FULL on, "
          "CC_IS_CLANG/LD_IS_LLD=y, MODULE_SIG/DEBUG_FS off, "
          "STATIC_USERMODEHELPER=/system/bin/micd")

    # --- Image banner ---
    image = os.path.join(out_dir, "arch/arm64/boot/Image")
    img = open(image, "rb").read()
    banner = b"Linux version " + release.encode()
    if banner not in img:
        errors.append("Image: banner 'Linux version %s' not found" % release)
    else:
        notes.append("Image contains Linux version %s" % release)

    # --- expected vs staged modules ---
    expected = [l.strip() for l in open(expected_path, encoding="utf-8") if l.strip()]
    staged = sorted(f for f in os.listdir(staged_dir) if f.endswith(".ko"))
    staged_syms = set(f[:-3] for f in staged)
    if staged_syms != set(expected):
        missing = sorted(set(expected) - staged_syms)
        extra = sorted(staged_syms - set(expected))
        errors.append("staged modules mismatch: missing=%s extra=%s" % (missing, extra))
    if len(staged) != len(expected):
        errors.append("staged module count %d != expected %d" % (len(staged), len(expected)))

    # --- log guard: modpost undefined symbols ---
    log = open(log_path, encoding="utf-8", errors="replace").read()
    for pat in (r'WARNING: .*undefined!', r'WARNING: Symbol version dump', r'ERROR: modpost'):
        for m in re.finditer(pat, log):
            line_no = log[:m.start()].count("\n") + 1
            line = log[m.start():log.find("\n", m.start())].strip()
            errors.append("build.log:%d: %s" % (line_no, line[:200]))

    # --- per-module checks ---
    syms = parse_symvers(os.path.join(out_dir, "Module.symvers"))
    print("Module.symvers entries: %d" % len(syms))
    vermagics = set()
    total_undef = 0
    total_versions = 0
    total_weak = 0
    for name in staged:
        path = os.path.join(staged_dir, name)
        try:
            info = parse_ko(path)
        except Exception as e:
            errors.append("%s: %s" % (name, e))
            continue
        vm = info["vermagic"]
        if not vm:
            errors.append("%s: no vermagic in .modinfo" % name)
        else:
            vermagics.add(vm)
            if not vm.startswith(release + " "):
                errors.append("%s: vermagic %r does not match kernel release %r" % (name, vm, release))
        total_weak += len(info["weak_undef"])
        for sym in info["undef"]:
            total_undef += 1
            if sym not in syms:
                errors.append("%s: undefined symbol %s is not exported in Module.symvers" % (name, sym))
        for sym, crc in info["versions"]:
            total_versions += 1
            if sym not in syms:
                errors.append("%s: __versions symbol %s not in Module.symvers" % (name, sym))
            elif syms[sym] != crc:
                errors.append("%s: __versions CRC mismatch for %s (module 0x%08x, symvers 0x%08x)"
                              % (name, sym, crc, syms[sym]))
    if len(vermagics) != 1:
        errors.append("modules have %d distinct vermagic strings: %s" % (len(vermagics), sorted(vermagics)))
    elif vermagics:
        vm = next(iter(vermagics))
        print("module vermagic: %s" % vm)
        if "modversions" not in vm.split() or "aarch64" not in vm.split():
            errors.append("unexpected vermagic options: %r" % vm)

    print("modules checked: %d (expected %d)" % (len(staged), len(expected)))
    print("undefined symbols checked: %d (weak: %d)" % (total_undef, total_weak))
    print("__versions entries CRC-checked: %d" % total_versions)
    for n in notes:
        print("note: " + n)

    if errors:
        print("FAILED: %d error(s)" % len(errors))
        for e in errors[:80]:
            print("  - " + e)
        if len(errors) > 80:
            print("  ... and %d more" % (len(errors) - 80))
        sys.exit(1)
    print("artifact check OK")


if __name__ == "__main__":
    main()
