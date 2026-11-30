#!/usr/bin/env python3
"""Experimental Android 12 / 5.10 PIDs controller using the existing net_prio KMI identity.

Preserves the subsystem enum, static keys and CONFIG_CGROUP_NET_PRIO.
Changes the runtime controller semantics; net_prio functionality is lost.
Never use as a flash approval.
"""
import argparse
import re
from pathlib import Path

def replace_one(text, before, after, path):
    if text.count(before) != 1:
        raise ValueError(f"Missing or ambiguous source anchor: {path}: {before!r}")
    return text.replace(before, after, 1)

def patch(root):
    files = {}
    def read(name):
        path = root / name
        files[path] = path.read_text()
        return path, files[path]

    h = (root / "include/linux/cgroup_subsys.h").read_text()
    for name in ("net_prio", "pids"):
        if h.count(f"SUBSYS({name})") != 1:
            raise ValueError(f"Unexpected subsystem declaration: {name}")
    net = (root / "net/core/netprio_cgroup.c").read_text()
    if re.search(r"\bEXPORT_SYMBOL\w*\s*\(", net):
        raise ValueError("netprio implementation exports symbols; manual review required")

    path, text = read("kernel/cgroup/pids.c")
    if not re.search(r"\bpids_cgrp_id\b", text) or "struct cgroup_subsys pids_cgrp_subsys" not in text:
        raise ValueError("Unexpected PIDs implementation")
    if "net_prio_cgrp_id" in text or "net_prio_cgrp_subsys" in text:
        raise ValueError("Unexpected pre-existing net_prio reference")
    files[path] = re.sub(r"\bpids_cgrp_(id|subsys)\b", r"net_prio_cgrp_\1", text)

    path, text = read("kernel/cgroup/Makefile")
    files[path] = replace_one(text, "obj-$(CONFIG_CGROUP_PIDS) += pids.o",
                              "obj-$(CONFIG_CGROUP_NET_PRIO) += pids.o", path)
    path, text = read("net/core/Makefile")
    files[path] = replace_one(text, "obj-$(CONFIG_CGROUP_NET_PRIO) += netprio_cgroup.o",
                              "# K50 Pro experiment: net_prio KMI identity implements PIDs", path)
    path, text = read("kernel/cgroup/cgroup.c")
    anchor = "\tRCU_INIT_POINTER(init_task.cgroups, &init_css_set);\n\n\tfor_each_subsys(ss, i) {"
    files[path] = replace_one(text, anchor,
        "\tRCU_INIT_POINTER(init_task.cgroups, &init_css_set);\n\n"
        "\t/* Preserve the KMI identity while exposing the PIDs controller. */\n"
        '\tcgroup_subsys_name[net_prio_cgrp_id] = "pids";\n\n'
        "\tfor_each_subsys(ss, i) {", path)

    # Validate every anchor before writing any file.
    for path, text in files.items():
        path.write_text(text)
    print("K50PRO_PIDS_NETPRIO_REPURPOSE=APPLIED")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    try:
        patch(args.root)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"PIDs patch rejected: {exc}\n")
