#!/usr/bin/env python3
"""Check the native BDK libraries packaged in the Maven release AAR."""

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

PAGE_SIZE = 16 * 1024
ABIS = ("arm64-v8a", "armeabi-v7a", "x86_64")
LIBRARY = "libbdkffi.so"


def check_aar(aar, readelf):
    expected = {f"jni/{abi}/{LIBRARY}" for abi in ABIS}
    with zipfile.ZipFile(aar) as archive, tempfile.TemporaryDirectory() as scratch:
        entries = [
            name for name in archive.namelist() if name.rsplit("/", 1)[-1] == LIBRARY
        ]
        actual = set(entries)
        if actual != expected or len(entries) != len(expected):
            print(
                f"Unexpected {LIBRARY} entries (including possible duplicates): "
                f"expected {sorted(expected)}, got {sorted(entries)}",
                file=sys.stderr,
            )
            return False

        passed = True
        library = Path(scratch) / LIBRARY
        for abi in ABIS:
            with archive.open(f"jni/{abi}/{LIBRARY}") as source, library.open("wb") as target:
                shutil.copyfileobj(source, target)
            headers = subprocess.run(
                [readelf, "--program-headers", "--wide", str(library)],
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            ).stdout
            loads = [
                (int(row[1], 16), int(row[2], 16), int(row[-1], 16))
                for row in map(str.split, headers.splitlines())
                if row and row[0] == "LOAD"
            ]
            # Check the packaged ELF, not the alignment of ZIP entries in a final APK.
            valid = bool(loads) and all(
                alignment >= PAGE_SIZE and (offset - address) % PAGE_SIZE == 0
                for offset, address, alignment in loads
            )
            alignments = ", ".join(hex(alignment) for _, _, alignment in loads) or "no LOAD headers"
            print(f"{abi}: {alignments} ({'pass' if valid else 'fail'})")
            passed = valid and passed

    return passed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aar", type=Path)
    parser.add_argument("--readelf", default="llvm-readelf")
    args = parser.parse_args()
    try:
        sys.exit(0 if check_aar(args.aar, args.readelf) else 1)
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        sys.exit(f"{args.aar}: native alignment check failed: {error}")
