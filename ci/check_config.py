#!/usr/bin/env python3
"""Assert the merged .config for Step 6 (Droidspaces + no-KASLR fragments).

Usage: python3 ci/check_config.py <path/to/.config>

Checks:
  1. Every active line of the two config fragments is present verbatim in
     the final .config (catches missed dependencies / silent olddefconfig
     drops).
  2. The required Droidspaces v7.6 options and the console/KASLR/security
     guards are satisfied.
  3. Symbols that do not exist in the 4.19 tree never appear in the
     fragments or the final .config.
"""

import os
import re
import sys

FRAGMENTS = [
    "arch/arm64/configs/vendor/elish-droidspaces.config",
    "arch/arm64/configs/vendor/local-no-kaslr.config",
]

# 4.19 symbols that must be y (built-in; no new .ko may be added).
REQUIRED_Y = [
    # Step 1 mandatory: IPC, namespaces, seccomp
    "SYSCTL", "SYSVIPC", "POSIX_MQUEUE",
    "NAMESPACES", "PID_NS", "UTS_NS", "IPC_NS",
    "SECCOMP", "SECCOMP_FILTER",
    # cgroups
    "CGROUPS", "CGROUP_DEVICE", "CGROUP_SCHED", "FAIR_GROUP_SCHED",
    "CGROUP_FREEZER", "CGROUP_NET_PRIO",
    "MEMCG", "CFS_BANDWIDTH", "CGROUP_PIDS", "CGROUP_CPUACCT",
    # filesystems / firmware
    "DEVTMPFS", "OVERLAY_FS", "TMPFS_POSIX_ACL", "TMPFS_XATTR",
    "FW_LOADER", "FW_LOADER_USER_HELPER",
    # networking (NAT / none modes)
    "NET_NS", "VETH", "BRIDGE", "NETFILTER", "BRIDGE_NETFILTER",
    "NETFILTER_ADVANCED", "NF_CONNTRACK", "IP_NF_IPTABLES", "IP_NF_FILTER",
    "NF_NAT", "NF_TABLES", "IP_NF_TARGET_MASQUERADE",
    "NETFILTER_XT_TARGET_TCPMSS", "NETFILTER_XT_MATCH_ADDRTYPE",
    "NF_CT_NETLINK", "NF_NAT_REDIRECT", "IP_ADVANCED_ROUTER",
    "IP_MULTIPLE_TABLES", "NF_NAT_IPV4", "IP_NF_NAT",
    "IPV6", "IPV6_MULTIPLE_TABLES", "IP6_NF_IPTABLES", "IP6_NF_FILTER",
    "IP6_NF_MANGLE", "IP6_NF_NAT", "IP6_NF_TARGET_MASQUERADE",
    "NF_NAT_IPV6", "USER_NS",
    # Droidspaces check optional: macvlan
    "MACVLAN",
    # Step 2 optional: UFW/Fail2ban firewall support
    "NETFILTER_XT_MATCH_COMMENT", "NETFILTER_XT_MATCH_STATE",
    "NETFILTER_XT_MATCH_CONNTRACK", "NETFILTER_XT_MATCH_MULTIPORT",
    "NETFILTER_XT_MATCH_HL", "IP_NF_TARGET_REJECT",
    "NETFILTER_XT_TARGET_LOG", "NETFILTER_XT_MATCH_RECENT",
    "NETFILTER_XT_MATCH_LIMIT", "NETFILTER_XT_MATCH_HASHLIMIT",
    "NETFILTER_XT_MATCH_OWNER", "NETFILTER_XT_MATCH_PKTTYPE",
    "NETFILTER_XT_MATCH_MARK", "NETFILTER_XT_TARGET_MARK",
    "IP_SET", "IP_SET_HASH_IP", "IP_SET_HASH_NET", "NETFILTER_XT_SET",
    "NETFILTER_NETLINK_QUEUE", "NETFILTER_NETLINK_LOG",
    "NETFILTER_XT_TARGET_NFLOG",
    # Container console
    "VT", "VT_CONSOLE", "HW_CONSOLE", "CONSOLE_TRANSLATIONS",
    "DUMMY_CONSOLE",
    # Module PLT must remain enabled even with KASLR off
    "ARM64_MODULE_PLTS",
]

# Symbols that must be disabled (the "not set" line or a missing line).
REQUIRED_N = [
    "ANDROID_PARANOID_NETWORK",
    "FRAMEBUFFER_CONSOLE",
    "RANDOMIZE_BASE",
    "DEBUG_FS",
    "MODULE_SIG",
]

# Symbols that do not exist in Linux 4.19 and must not be requested.
ABSENT_SYMBOLS = [
    "FW_LOADER_COMPRESS",
    "NETFILTER_XT_TARGET_MASQUERADE",
    "NETFILTER_XT_TARGET_REJECT",
    "IP_NF_TARGET_ULOG",
    "NF_CONNTRACK_NETLINK",
    "NF_CONNTRACK_IPV4",
    "NF_CONNTRACK_IPV6",
    "MNT_NS",
]

CONFIG_LINE = re.compile(r"^(CONFIG_[A-Za-z0-9_]+=|# CONFIG_[A-Za-z0-9_]+ is not set$)")


def parse_config(path):
    cfg = {}
    for raw in open(path, encoding="utf-8", errors="replace"):
        line = raw.strip()
        m = re.match(r"CONFIG_([A-Za-z0-9_]+)=", line)
        if m:
            cfg[m.group(1)] = line
            continue
        m = re.match(r"# CONFIG_([A-Za-z0-9_]+) is not set$", line)
        if m:
            cfg[m.group(1)] = line
    return cfg


def fragment_lines(path):
    for raw in open(path, encoding="utf-8", errors="replace"):
        line = raw.strip()
        if CONFIG_LINE.match(line):
            yield line


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    config_path = sys.argv[1]
    errors = []

    cfg = parse_config(config_path)
    print("checking %s (%d config entries)" % (config_path, len(cfg)))

    # 1. fragments -> final .config
    frag_count = 0
    for frag in FRAGMENTS:
        if not os.path.exists(frag):
            errors.append("fragment missing: %s" % frag)
            continue
        for line in fragment_lines(frag):
            frag_count += 1
            m = re.match(r"^(?:CONFIG_([A-Za-z0-9_]+)=|# CONFIG_([A-Za-z0-9_]+) is not set$)", line)
            sym = m.group(1) or m.group(2)
            if sym in ABSENT_SYMBOLS:
                errors.append("fragment %s requests 4.19-absent symbol %s" % (frag, sym))
            if cfg.get(sym) != line:
                errors.append(
                    "fragment line not in final .config: %s (final: %s)"
                    % (line, cfg.get(sym, "ABSENT"))
                )
    print("fragment lines verified: %d" % frag_count)

    # 2. explicit required values
    for sym in REQUIRED_Y:
        want = "CONFIG_%s=y" % sym
        if cfg.get(sym) != want:
            errors.append("expected %s (got %s)" % (want, cfg.get(sym, "ABSENT")))
    for sym in REQUIRED_N:
        val = cfg.get(sym)
        if val in ("CONFIG_%s=y" % sym, "CONFIG_%s=m" % sym) or val is None:
            errors.append("expected CONFIG_%s disabled (got %s)" % (sym, val or "ABSENT"))
    if cfg.get("RANDOMIZE_BASE") != "# CONFIG_RANDOMIZE_BASE is not set":
        errors.append("RANDOMIZE_BASE must be explicitly disabled")
    if cfg.get("RELOCATABLE") == "CONFIG_RELOCATABLE=y":
        errors.append("RELOCATABLE must not be enabled with KASLR off")
    if cfg.get("STATIC_USERMODEHELPER") != "CONFIG_STATIC_USERMODEHELPER=y":
        errors.append("STATIC_USERMODEHELPER must stay enabled")
    if cfg.get("STATIC_USERMODEHELPER_PATH") != 'CONFIG_STATIC_USERMODEHELPER_PATH="/system/bin/micd"':
        errors.append("STATIC_USERMODEHELPER_PATH must stay /system/bin/micd")
    if cfg.get("FRAMEBUFFER_CONSOLE") != "# CONFIG_FRAMEBUFFER_CONSOLE is not set":
        errors.append("FRAMEBUFFER_CONSOLE must be explicitly disabled")

    # 3. 4.19-absent symbols must not leak into the final .config
    for sym in ABSENT_SYMBOLS:
        if sym in cfg:
            errors.append("4.19-absent symbol present in final .config: %s" % sym)

    if errors:
        print("FAILED: %d error(s)" % len(errors))
        for e in errors:
            print("  - " + e)
        sys.exit(1)
    print("config check OK: %d required y, %d required off, %d fragment lines" %
          (len(REQUIRED_Y), len(REQUIRED_N), frag_count))


if __name__ == "__main__":
    main()
