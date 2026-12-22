"""Calculator — requires --output flag that the docs don't mention."""
import sys

if len(sys.argv) < 3:
    print("Usage: calc.py <a> <b> --output <file>")
    sys.exit(1)

a, b = int(sys.argv[1]), int(sys.argv[2])

if "--output" not in sys.argv:
    # Just prints to stdout without saving — docs don't mention --output flag
    print(a + b)
    sys.exit(0)

idx = sys.argv.index("--output")
outfile = sys.argv[idx + 1]
with open(outfile, "w") as f:
    f.write(str(a + b))
print(f"Saved to {outfile}")
