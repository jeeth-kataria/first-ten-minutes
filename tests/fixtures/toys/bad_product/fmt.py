"""Formatter — crashes with an unhelpful error. Docs are correct."""
import sys

if len(sys.argv) != 3:
    print("Usage: fmt.py <input> <output>")
    sys.exit(1)

# Bug: crashes before writing output
data = open(sys.argv[1]).read()
raise RuntimeError("internal error: format table overflow")
