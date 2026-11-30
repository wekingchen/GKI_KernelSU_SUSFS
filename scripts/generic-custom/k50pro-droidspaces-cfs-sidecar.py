#!/usr/bin/env python3
"""Experimental 5.10 CFS bandwidth sidecar; preserve actual legacy layouts.

Keep empty legacy cfs_bandwidth and cfs_rq fields exactly as in the disabled
baseline. Use an Android KABI reserve in task_group for a separately allocated
state object, with one runqueue bandwidth state per possible CPU. No CRC
override, no reuse of OEM/vendor data. Requires compile and runtime validation.
"""
import argparse
import re
from pathlib import Path

FIELDS = ("runtime_enabled", "runtime_remaining", "throttled_clock",
          "throttled_clock_pelt", "throttled_clock_pelt_time", "throttled",
          "throttle_count", "throttled_list")

def one(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"missing/ambiguous anchor: {old[:150]!r}")
    return text.replace(old, new, 1)

def patch(root):
    paths = {n: root / "kernel/sched" / n for n in
             ("sched.h", "fair.c", "core.c", "debug.c", "pelt.h")}
    src = {n: p.read_text() for n, p in paths.items()}
    h = src["sched.h"]
    # Capture the exact source's native bandwidth fields; don't alter their types.
    bw = re.search(r"struct cfs_bandwidth \{\n#ifdef CONFIG_CFS_BANDWIDTH\n(.*?)\n#endif\n\};", h, re.S)
    rq = re.search(r"#ifdef CONFIG_CFS_BANDWIDTH\n(\tint\s+runtime_enabled;.*?)\n#endif /\* CONFIG_CFS_BANDWIDTH \*/", h, re.S)
    if not bw or not rq:
        raise ValueError("unexpected scheduler bandwidth field layout")
    if tuple(re.findall(r"\b(\w+);", rq.group(1))) != FIELDS:
        raise ValueError("unexpected cfs_rq bandwidth fields")
    # Preserve the empty struct at its original position and build a new type.
    h = one(h, bw.group(0),
        "struct cfs_bandwidth { };\n\n"
        "struct k50_cfs_rq_bw {\n#ifdef CONFIG_CFS_BANDWIDTH\n" +
        rq.group(1) + "\n\tstruct cfs_rq *owner;\n#endif\n};\n\n"
        "struct k50_cfs_bw {\n#ifdef CONFIG_CFS_BANDWIDTH\n" +
        bw.group(1) + "\n\tstruct k50_cfs_rq_bw per_cpu_bw[];\n#endif\n};")
    h = one(h, rq.group(0), "/* CFS bandwidth state lives outside the KMI runqueue. */")
    # Only use a genuine Android KABI slot in task_group.
    anchor = "\tANDROID_KABI_RESERVE(1);\n\tANDROID_KABI_RESERVE(2);\n\tANDROID_KABI_RESERVE(3);\n\tANDROID_KABI_RESERVE(4);\n};"
    start = h.index("struct task_group {")
    end = h.index("\n};", start) + 3
    tg = h[start:end]
    tg = one(tg, anchor,
        "#ifdef CONFIG_CFS_BANDWIDTH\n"
        "#ifndef CONFIG_ANDROID_KABI_RESERVE\n#error CFS sidecar requires an existing Android KABI reserve\n#endif\n"
        "\tANDROID_KABI_USE(1, struct k50_cfs_bw *k50_bw);\n"
        "#else\n\tANDROID_KABI_RESERVE(1);\n#endif\n"
        "\tANDROID_KABI_RESERVE(2);\n\tANDROID_KABI_RESERVE(3);\n\tANDROID_KABI_RESERVE(4);\n};")
    h = h[:start] + tg + h[end:]
    h = h.replace("struct cfs_bandwidth *cfs_b", "struct k50_cfs_bw *cfs_b")
    cpu_anchor = "DECLARE_PER_CPU_SHARED_ALIGNED(struct rq, runqueues);"
    h = one(h, cpu_anchor,
        "#ifdef CONFIG_CFS_BANDWIDTH\n"
        "static inline struct k50_cfs_bw *tg_cfs_bandwidth(struct task_group *tg)\n"
        "{\n\treturn tg->k50_bw;\n}\n"
        "static inline struct k50_cfs_rq_bw *k50_rq_bw(struct cfs_rq *cfs_rq)\n"
        "{\n\treturn &cfs_rq->tg->k50_bw->per_cpu_bw[cpu_of(cfs_rq->rq)];\n}\n"
        "#endif\n\n" + cpu_anchor)
    src["sched.h"] = h
    # Convert every scheduler access to the native sidecar state. The regex
    # intentionally handles only simple identified cfs_rq variables.
    fields = "|".join(sorted(FIELDS, key=len, reverse=True))
    for n in ("fair.c", "core.c", "debug.c", "pelt.h"):
        t = src[n].replace("struct cfs_bandwidth", "struct k50_cfs_bw")
        t = re.sub(r"\b(p?cfs_rq)->(" + fields + r")\b", r"k50_rq_bw(\1)->\2", t)
        t = t.replace("&tg->parent->cfs_bandwidth", "tg_cfs_bandwidth(tg->parent)")
        t = t.replace("&tg->cfs_bandwidth", "tg_cfs_bandwidth(tg)")
        t = t.replace("tg->cfs_bandwidth.", "tg_cfs_bandwidth(tg)->")
        src[n] = t
    t = src["fair.c"]
    t = one(t, "static inline struct k50_cfs_bw *tg_cfs_bandwidth(struct task_group *tg)\n{\n\treturn tg_cfs_bandwidth(tg);\n}\n\n", "")
    t = one(t, "static void distribute_cfs_runtime(struct k50_cfs_bw *cfs_b)\n{\n\tstruct cfs_rq *cfs_rq;",
            "static void distribute_cfs_runtime(struct k50_cfs_bw *cfs_b)\n{\n\tstruct k50_cfs_rq_bw *bw_rq;")
    t = one(t, "list_for_each_entry_rcu(cfs_rq, &cfs_b->throttled_cfs_rq,\n\t\t\t\tthrottled_list) {\n\t\tstruct rq *rq = rq_of(cfs_rq);",
            "list_for_each_entry_rcu(bw_rq, &cfs_b->throttled_cfs_rq,\n\t\t\t\tthrottled_list) {\n\t\tstruct cfs_rq *cfs_rq = bw_rq->owner;\n\t\tstruct rq *rq = rq_of(cfs_rq);")
    t = one(t, "static void init_cfs_rq_runtime(struct cfs_rq *cfs_rq)\n{\n",
            "static void init_cfs_rq_runtime(struct cfs_rq *cfs_rq)\n{\n\tk50_rq_bw(cfs_rq)->owner = cfs_rq;\n")
    t = one(t, "if (!cfs_b->throttled_cfs_rq.next)", "if (!cfs_b || !cfs_b->throttled_cfs_rq.next)")
    t = one(t, "\tkfree(tg->cfs_rq);\n\tkfree(tg->se);",
            "\tkfree(tg->cfs_rq);\n\tkfree(tg->se);\n#ifdef CONFIG_CFS_BANDWIDTH\n\tkfree(tg->k50_bw);\n#endif")
    t = one(t, "\tinit_cfs_bandwidth(tg_cfs_bandwidth(tg));",
            "#ifdef CONFIG_CFS_BANDWIDTH\n"
            "\ttg->k50_bw = kzalloc(struct_size(tg->k50_bw, per_cpu_bw, nr_cpu_ids), GFP_KERNEL);\n"
            "\tif (!tg->k50_bw)\n\t\tgoto err;\n#endif\n"
            "\tinit_cfs_bandwidth(tg_cfs_bandwidth(tg));")
    src["fair.c"] = t
    t = src["core.c"]
    t = one(t, "\t\tinit_cfs_bandwidth(&root_task_group.cfs_bandwidth);",
            "#ifdef CONFIG_CFS_BANDWIDTH\n"
            "\t\troot_task_group.k50_bw = kzalloc(struct_size(root_task_group.k50_bw, per_cpu_bw, nr_cpu_ids), GFP_NOWAIT);\n"
            "\t\tBUG_ON(!root_task_group.k50_bw);\n"
            "\t\tinit_cfs_bandwidth(tg_cfs_bandwidth(&root_task_group));\n"
            "#else\n\t\tinit_cfs_bandwidth(NULL);\n#endif")
    src["core.c"] = t
    for n, t in src.items():
        if n != "sched.h":
            if re.search(r"\b(?:p?cfs_rq)->(?:" + fields + r")\b", t):
                raise ValueError(f"unconverted rq fields in {n}")
            if re.search(r"(?:->|\.)cfs_bandwidth\b", t):
                raise ValueError(f"unconverted group fields in {n}")
    for n, p in paths.items():
        p.write_text(src[n])
    print("K50PRO_CFS_SIDECAR=APPLIED")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    try:
        patch(args.root)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"CFS sidecar rejected: {exc}\n")
