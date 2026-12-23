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

#_CHECK_SNAP = r"""python3 - <<'__GATE_CHECK__'
import base64, csv, json, os, zipfile

cfg = json.loads(base64.b64decode(PAYLOAD_B64).decode("utf-8"))
ROOT = os.path.realpath(cfg.get("workdir") or "/filesystem")
SNAP_PATH = "/tmp/.ple_gate_baseline.json"
SKIP_DIRS = {".git",".__pycache__", ".pytest_cache", ".venv", "node_modules"}
IGNORE_EXTS = {".pyc", ".log", ".tmp", ".swp", ".bak"}
SCRIPT_EXTS = {".py", ".sh"}
OUT_DIR_HINTS = {"output", "outputs", "deliverable", "deliverables", "submission"}

def norm_path(p):
    p = p.strip().rstrip(".,;:)'\"`")
    for alias in ("/workspace", "/filesystem"):
        if p == alias or p.startswith(alias + "/"):
            return os.path.realpath(ROOT + p[len(alias):])
        if not os.path.isabs(p):
            return os.realpath(os.path.join(ROOT, p))
        return os.path.realpath(p)

def is_under_output_dir(rel):
    parts = {seg.lower() for seg in rel.split(os.sep)[:-1]}
    return bool(parts & OUT_DIR_HINTS)

def validate_file(full_path):

