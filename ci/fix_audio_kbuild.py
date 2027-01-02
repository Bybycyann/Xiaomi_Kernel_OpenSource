#!/usr/bin/env python3
"""Adapt the pipa-t-oss audio-kernel tree for an in-tree kernel build.

* techpack/audio/Makefile lists dsp/elliptic (and dsp/mius) without a trailing
  slash although dsp/Kbuild already builds them into q6_dlkm; in-tree kbuild
  would try to treat them as flat object files. Drop those duplicate entries.
* Relax -Werror to -Wno-error in every audio Kbuild/Makefile so AOSP clang-10
  warnings do not stop the build.
"""
import os, re, shutil

# pipa's audio tree links these headers into an Android-tree layout
# (../../../../../kernel/msm-4.19/...) which does not exist in our kernel
# tree. Replace the symlinks with the real in-tree headers.
for dst, src in [
    ("techpack/audio/include/soc/internal.h", "drivers/base/regmap/internal.h"),
    ("techpack/audio/soc/core.h", "drivers/pinctrl/core.h"),
    ("techpack/audio/soc/pinctrl-utils.h", "drivers/pinctrl/pinctrl-utils.h"),
]:
    if os.path.islink(dst) or not os.path.exists(dst):
        os.remove(dst) if os.path.islink(dst) else None
        shutil.copyfile(src, dst)

# pipa's kona.c references newer Xiaomi platforms than our ELISH-era socinfo.h;
# add the official values (MiCode kernel pipa-t-oss include/soc/qcom/socinfo.h).
p = "include/soc/qcom/socinfo.h"
s = open(p).read()
if "HARDWARE_PLATFORM_PIPA" not in s:
    extra = ("#define HARDWARE_PLATFORM_PIPA  4\n"
             "#define HARDWARE_PLATFORM_PSYCHE  13\n"
             "#define HARDWARE_PLATFORM_MUNCH  15\n"
             "#define HARDWARE_PLATFORM_DAGU  16\n")
    s = re.sub(r"(#define\s+HARDWARE_PLATFORM_ELISH\s+12\s*\n)", r"\1" + extra, s, count=1)
    open(p, "w").write(s)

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
