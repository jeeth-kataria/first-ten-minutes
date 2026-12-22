"""Logger — works correctly, but needs LOG_FORMAT=json (documented in a warning)."""
import json
import os
import sys

if len(sys.argv) != 3:
    print("Usage: logger.py <message> <outfile>")
    sys.exit(1)

message = sys.argv[1]
outfile = sys.argv[2]

if os.environ.get("LOG_FORMAT") == "json":
    with open(outfile, "w") as f:
        json.dump({"level": "info", "message": message}, f)
    print(f"Logged to {outfile}")
else:
    # Plain text — the check expects JSON
    with open(outfile, "w") as f:
        f.write(f"INFO: {message}\n")
    print(f"Logged to {outfile} (plain text)")
