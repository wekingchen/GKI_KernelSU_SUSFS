#!/usr/bin/env python3
"""Verify raw ARM64 candidate kernel formats and checksums. Not a boot image."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def decode_kernel_lz4(data, expected_size):
    # Linux 5.10 cmd_lz4: legacy framing (-l) plus size_append.
    if len(data) < 12 or data[:4] != b"\x02\x21\x4c\x18":
        raise ValueError("Expected Linux legacy LZ4 kernel framing")
    if int.from_bytes(data[-4:], "little") != expected_size:
        raise ValueError("Linux LZ4 size trailer mismatch")
    return subprocess.run(["lz4", "-d", "-c"], input=data[:-4],
                          check=True, stdout=subprocess.PIPE).stdout

def verify(root):
    raw = (root / "Image").read_bytes()
    if len(raw) < 64 or raw[56:60] != b"ARM\x64":
        raise ValueError("Invalid ARM64 Image header")
    release = (root / "kernel.release").read_text().strip()
    if not re.fullmatch(r"5\.10\.209[-+.\w]*", release) or release.encode() not in raw:
        raise ValueError("Unexpected kernel release")
    if gzip.decompress((root / "Image.gz").read_bytes()) != raw:
        raise ValueError("gzip kernel differs from Image")
    packed = decode_kernel_lz4((root / "Image.lz4").read_bytes(), len(raw))
    if packed != raw:
        raise ValueError("LZ4 kernel differs from Image")
    return {"release": release, "sha256": {n: digest(root / n) for n in ("Image", "Image.gz", "Image.lz4", "kernel.release")},
            "use": "LOCAL BOOT TEMPLATE REPACK FOR FASTBOOT BOOT ONLY; NOT A FLASH PACKAGE"}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--record", action="store_true")
    args = p.parse_args()
    report = verify(args.root)
    target = args.root / "kernel-manifest.json"
    if args.record:
        target.write_text(json.dumps(report, indent=2) + "\n")
    elif json.loads(target.read_text()) != report:
        raise ValueError("Manifest mismatch")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
