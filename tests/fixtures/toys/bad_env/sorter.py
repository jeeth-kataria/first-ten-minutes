"""Sorter — uses a Python 3.12 feature (type statement). Fails on 3.11."""
import sys

# This is valid Python 3.12+ syntax only
# On 3.11 it raises SyntaxError
type SortKey = str | int

def sort_file(inpath: str, outpath: str) -> None:
    lines = open(inpath).readlines()
    lines.sort()
    with open(outpath, "w") as f:
        f.writelines(lines)

if __name__ == "__main__":
    sort_file(sys.argv[1], sys.argv[2])
