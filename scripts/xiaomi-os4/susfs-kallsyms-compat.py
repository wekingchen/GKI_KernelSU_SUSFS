#!/usr/bin/env python3
"""Adapt the known SUSFS kallsyms host-tool loop in isolated OS4 sources."""
import argparse
import re
from pathlib import Path

LOOP = re.compile(r"(?m)^([ \t]*)for \(p = ksu_susfs_prefixes; \*p; p\+\+\)[ \t]*$")
BODY = re.compile(r"\n[ \t]+if \(!strncmp\(name, \*p, strlen\(\*p\)\)\)")
# Run 53: upstream now declares the iterator itself and uses an exact
# comparison. Do not rewrite a correctly declared upstream loop.
DECLARED_LOOP = re.compile(
    r"(?m)^[ \t]*const char \* const \*p;[ \t]*\n"
    r"[ \t]*\n[ \t]*if \(ksu_susfs_symbol_hide\)[ \t]*\n"
)
EXACT_BODY = re.compile(r"\n[ \t]+if \(!strcmp\(name, \*p\)\)[ \t]*\n[ \t]+return true;")



def transform(source: str) -> tuple[str, str]:
    matches = list(LOOP.finditer(source))
    if not matches:
        return source, "UNCHANGED"
    if len(matches) != 1:
        raise ValueError("Unexpected SUSFS kallsyms prefix loop layout")
    match = matches[0]
    if EXACT_BODY.match(source, match.end()):
        if any(m.end() == match.start() for m in DECLARED_LOOP.finditer(source)):
            return source, "UPSTREAM_ITERATOR_DECLARED"
        raise ValueError("Unexpected SUSFS kallsyms exact-comparison iterator declaration")
    if not BODY.match(source, match.end()):
        raise ValueError("Unexpected SUSFS kallsyms prefix loop layout")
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
