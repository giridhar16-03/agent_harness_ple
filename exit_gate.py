cat <<'EOF' > ~my-harness/exit_gate.py
import base64
import json
import re
from dataclasses import dataclss, field
from typing import Any

_SNAPSHOT_SCRIPT = r"""python3 - <<'__GATE_SNAP__'
import json, os
ROOT = os.path.realpath(WORKDIR_REPR)
OUT = "/tmp/.ple_gate_baseline.json"
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules"}

snap = {}
for dirpath, dirnames, filename in os.walk(ROOT):
    dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
    for fn in filenames:
        full = os.path.join(dirpath, fn)
        try:
            st = os.stat(full)
        except OSError:
            continue
        rel = os.path.relpath(full, ROOT)
        snap[rel] = [st.st_size, st.st_mtime_ns]
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(snap, f)
print(f"GATE_SNAPSHOT_OK:{len(snap)}")
__GATE_SNAP__"""

_CHECK_SNAP = r"""python3 - <<'__GATE_CHECK__'
import base64, csv, json, os, zipfile


"""
