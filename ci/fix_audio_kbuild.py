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

# elish uses the cs35l41_k81 speaker amp (stock has no audio_aw882xx.ko). The
# aw882xx codec needs Xiaomi's out-of-tree <linux/mmhardware_sysfs.h> and would
# also add an unexpected module to the staged set; do not descend into it.
p2 = "techpack/audio/asoc/codecs/Kbuild"
s = open(p2).read()
s = re.sub(r"^[ \t]*obj-y[ \t]*\+=[ \t]*aw882xx/[ \t]*\n", "", s, flags=re.M)
open(p2, "w").write(s)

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
