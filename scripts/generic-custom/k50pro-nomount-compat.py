#!/usr/bin/env python3
"""Keep the module-only NoMount variable out of the built-in K50 Pro build."""
import argparse
import re
from pathlib import Path

DECL = "static struct kobject *mod_kobj_parent_backup;"
GUARDED = "#ifdef MODULE\n" + DECL + "\n#endif"
NAME = "mod_kobj_parent_backup"


def transform(source: str) -> tuple[str, str]:
    if NAME not in source:
        return source, "NOT_PRESENT"
    if source.count(DECL) != 1:
        raise ValueError("Unexpected NoMount module-parent declaration")
    if source.count(NAME) != 3:
        raise ValueError("Unexpected NoMount module-parent references")
    # The two references in the pinned failing source are module-only.
    assignment = re.search(
        r"(?m)^#ifdef MODULE\n[ \t]+mod_kobj_parent_backup = THIS_MODULE->mkobj.kobj.parent;\n"
        r"[ \t]+kobject_del\(&THIS_MODULE->mkobj.kobj\);\n#endif$", source)
    restoration = re.search(
        r"(?m)^#ifdef MODULE\n[ \t]+if \(!THIS_MODULE->mkobj.kobj.state_in_sysfs\) \{\n"
        r'[ \t]+int ret = kobject_add\(&THIS_MODULE->mkobj.kobj, mod_kobj_parent_backup, "%s", THIS_MODULE->name\);',
        source)
    if not assignment or not restoration:
        raise ValueError("Unexpected NoMount module-only references")
    if GUARDED in source:
        return source, "ALREADY_GUARDED"
    if not re.search(r"(?m)^" + re.escape(DECL) + r"$", source):
        raise ValueError("Unexpected NoMount declaration layout")
    return source.replace(DECL, GUARDED, 1), "GUARDED_MODULE_ONLY_DECLARATION"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    before = args.source.read_text()
    after, status = transform(before)
    if after != before:
        args.source.write_text(after)
    print(f"[K50 Pro NoMount] {status}")


if __name__ == "__main__":
    main()
