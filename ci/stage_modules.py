#!/usr/bin/env python3
"""Stage built .ko files under their stock module filenames.

The Android build installs qcacld/audio modules under names taken from
Android.mk's LOCAL_MODULE while the kernel module itself is built with the
LOCAL_MODULE_KBUILD_NAME object name.  Replicate that mapping so the staged
directory matches /vendor/lib/modules of the stock ROM.

Usage: stage_modules.py <out-dir> <stage-dir> <expected-list>
"""
import glob
import os
import re
import shutil
import sys


def build_audio_map():
    mapping = {}
    for path in glob.glob("techpack/audio/**/Android.mk", recursive=True):
        text = open(path, errors="ignore").read()
        pairs = re.findall(
            r"^\s*(LOCAL_MODULE|LOCAL_MODULE_KBUILD_NAME)\s*:=\s*(\S+)",
            text,
            re.M,
        )
        local_module = None
        for key, value in pairs:
            if key == "LOCAL_MODULE":
                local_module = value
            elif local_module:
                expand = lambda v: v.replace("$(AUDIO_CHIPSET)", "audio").replace(
                    "$(TARGET)", "kona"
                )
                mapping[expand(value)] = expand(local_module)
                local_module = None
    return mapping


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    src, dst, expected_path = sys.argv[1:4]
    mapping = build_audio_map()
    shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(dst)
    staged = {}
    ko_paths = []
    for root, dirs, files in os.walk(src, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for name in files:
            if name.endswith(".ko"):
                ko_paths.append(os.path.join(root, name))
    for path in sorted(ko_paths):
        base = os.path.basename(path)
        name = mapping.get(base, base)
        if name in staged:
            sys.exit("duplicate module %s: %s and %s" % (name, staged[name], path))
        staged[name] = path
        shutil.copy2(path, os.path.join(dst, name))
    expected = {
        line.strip()
        for line in open(expected_path)
        if line.strip() and not line.startswith("#")
    }
    got = {name[:-3] if name.endswith(".ko") else name for name in staged}
    missing = sorted(expected - got)
    extra = sorted(got - expected)
    print("staged %d modules; expected %d" % (len(got), len(expected)))
    if missing:
        print("MISSING: %s" % " ".join(missing))
    if extra:
        print("EXTRA: %s" % " ".join(extra))
    if missing or extra:
        sys.exit(1)


if __name__ == "__main__":
    main()
