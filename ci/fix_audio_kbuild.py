#!/usr/bin/env python3
"""Adapt the pipa-t-oss audio-kernel tree for an in-tree kernel build.

* techpack/audio/Makefile lists dsp/elliptic (and dsp/mius) without a trailing
  slash although dsp/Kbuild already builds them into q6_dlkm; in-tree kbuild
  would try to treat them as flat object files. Drop those duplicate entries.
* Relax -Werror to -Wno-error in every audio Kbuild/Makefile so AOSP clang-10
  warnings do not stop the build.
"""
import os, re

p = "techpack/audio/Makefile"
s = open(p).read()
s = s.replace("obj-y += dsp/elliptic\n", "")
s = re.sub(r"#for mius start\nifeq \(\$\(CONFIG_US_PROXIMITY\), y\)\nobj-y \+= dsp/mius\nendif\n#for mius end\n", "", s)
open(p, "w").write(s)

n = 0
for root, _, files in os.walk("techpack/audio"):
    for f in files:
        if f in ("Kbuild", "Makefile"):
            fp = os.path.join(root, f)
            t = open(fp, errors="ignore").read()
            if "-Werror" in t:
                open(fp, "w").write(t.replace("-Werror", "-Wno-error"))
                n += 1
print("relaxed", n, "audio Kbuild/Makefile files")
