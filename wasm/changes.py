"""Dated fork notices for disposable build inputs and their matching source kit."""
from pathlib import Path
import sys

PIN = "7b133f0c1918ff55163b91d327ccfc0d2398e60d"
FIRST = {".gitignore", "buildaux/Makefile.am", "src/fiddle.c", "src/fiddle.h",
         "src/native-syslib.h"}
BOTH = {"src/abcessh.in", "src/array-pages.h", "src/cesspool.c", "src/feh.h",
        "src/feh2.c", "src/perpet.c"}


def marked(path, data):
    if path not in FIRST | BOTH:
        return data
    dates = "2026-12-05" + (", 2026-12-06" if path in BOTH else "")
    note = f"Arthexis C-INTERCAL fork changes from 0.30 ({dates})."
    # Preserve line numbers in C assertion strings.
    prefix = f"/* {note} */ " if path.startswith("src/") else f"# {note}\n"
    return prefix.encode() + data


def check_pin(revision):
    if revision != PIN:
        raise ValueError("review fork modification dates for this revision")


if __name__ == "__main__":
    check_pin(Path(__file__).with_name("compiler-revision").read_text().strip())
    for name in sorted(FIRST | BOTH):
        file = Path(sys.argv[1]) / name
        file.write_bytes(marked(name, file.read_bytes()))
