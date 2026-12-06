#!/usr/bin/env python3
"""Adapt the known SUSFS kallsyms host-tool loop in isolated OS4 sources."""
import argparse
import re
from pathlib import Path

LOOP = re.compile(r"(?m)^([ \t]*)for \(p = ksu_susfs_prefixes; \*p; p\+\+\)[ \t]*$")
BODY = re.compile(r"\n[ \t]+if \(!strncmp\(name, \*p, strlen\(\*p\)\)\)")


def transform(source: str) -> tuple[str, str]:
    matches = list(LOOP.finditer(source))
    if not matches:
        return source, "UNCHANGED"
    if len(matches) != 1 or not BODY.match(source, matches[0].end()):
        raise ValueError("Unexpected SUSFS kallsyms prefix loop layout")
    match = matches[0]
    fixed = match.group(1) + "for (const char * const *p = ksu_susfs_prefixes; *p; p++)"
    return source[:match.start()] + fixed + source[match.end():], "SCOPED_PREFIX_ITERATOR"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    before = args.source.read_text()
    after, status = transform(before)
    if after != before:
        args.source.write_text(after)
    print(f"[OS4 SUSFS] kallsyms compatibility: {status}")


if __name__ == "__main__":
    main()
