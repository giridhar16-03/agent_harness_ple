
import base64
import json
import re
from dataclasses import dataclass, field
from typing import Any

_SNAPSHOT_SCRIPT = r"""python3 - <<'__GATE_SNAP__'
import json, os
ROOT = os.path.realpath(WORKDIR_REPR)
OUT = "/tmp/.ple_gate_baseline.json"
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules"}

snap = {}
for dirpath, dirnames, filenames in os.walk(ROOT):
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

_CHECK_SCRIPT = r"""python3 - <<'__GATE_CHECK__'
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
    errors, warnings, zip_members = [], [], []
    ext = os.path.splitext(full_path)[1].lower()
    try:
        size = os.path.getsize(full_path)
    except OSError as exc:
        return [f"unreadable: {exc}"], [], []
    if size == 0:
        return ["file is 0 bytes (empty)"], [], []
    if ext == ".zip":
        if not zipfile.is_zipfile(full_path):
            errors.append("corrupt or invalid .zip archive")
        else:
            with zipfile.ZipFile(full_path, "r") as zf:
                bad = zf.testzip()
                if bad is not None:
                    errors.append(f"corrupt zip member (CRC failure): {bad}")
                for info in zf.infolist():
                    if info.is_dir() or info.filename.startswith("__MACOSX/"):
                        continue
                    zip_members.append(os.path.basename(info.filename))
                    if info.file_size == 0:
                        warnings.append(f"zip member is 0 bytes: {info.filename}")
                if not zip_members:
                    errors.append(".zip archive contains no files")
    elif ext == ".xlsx":
        if not zipfile.is_zipfile(full_path):
            errors.append("corrupt .xlsx (not a valid zip container)")
        else:
            try:
                import openpyxl
                wb = openpyxl.load_workbook(full_path, read_only=True, data_only=True)
                sheets = list(wb.sheetnames)
                wb.close()
                if not sheets:
                    errors.append(".xlsx workbook has 0 sheets")
            except ImportError:
                pass
            except Exception as exc:
                errors.append(f"openpyxl failed to read .xlsx: {exc}")
    elif ext == ".csv":
        try:
            with open(full_path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
                rows = [r for r in csv.reader(f) if any(cell.strip() for cell in r)]
            if len(rows) == 0:
                errors.append(".csv has no non-empty rows")
            elif len(rows) == 1:
                warnings.append(".csv has only 1 row (header only)")
        except Exception as exc:
            errors.append(f"failed to parse .csv: {exc}")
    elif ext == ".json":
        try:
            with open(full_path, "r" , encoding="utf-8") as f:
                json.load(f)
        except Exception as exc:
            errors.append(f"invalid JSON: {exc}")
    elif ext == ".dxf":
        try:
            import ezdxf
            doc = ezdxf.readfile(full_path)
            if len(doc.modelspace()) == 0:
                warnings.append(".dxf modelspace has 0 entities")
        except ImportError:
            pass
        except Exception as exc:
            errors.append(f"ezdxf failed to read .dxf : {exc}")
    elif ext == ".pdf":
        try:
            with open(full_path, "rb") as f:
                head = f.read(5)
            if head != b"%PDF-":
                errors.append("invalid .pdf header")
            else:
                try:
                    import fitz
                    doc = fitz.open(full_path)
                    pages = len(doc)
                    doc.close()
                    if pages == 0:
                        errors.append(".pdf has 0 pages")
                except ImportError:
                    pass
        except Exception as exc:
            errors.append(f"failed to read .pdf: {exc}")
    elif ext in {".md", ".txt"}:
        try:
            with open(full_path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read().strip()
            if not text:
                errors.append("text/markdown file contains only whitespace")
            elif len(text) < 50:
                warnings.append(f"short text file ({len(text)} chars)")
        except Exception as exc:
            errors.append(f"failed to read text file: {exc}")
    return errors, warnings, zip_members

baseline = None
warnings = []
if os.path.exists(SNAP_PATH):
    with open(SNAP_PATH, "r", encoding="utf-8") as f:
        baseline = json.load(f)
else:
    warnings.append("baseline snapshot missing; skipping diff check")

current = {}
all_basenames = set()
for dirpath, dirnames, filenames in os.walk(ROOT):
    dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
    for fn in filenames:
        full = os.path.join(dirpath, fn)
        try:
            st = os.stat(full)
        except OSError:
            continue
        rel = os.path.relpath(full, ROOT)
        current[rel] = [st.st_size, st.st_mtime_ns]
        all_basenames.add(fn)

errors = []
if baseline is not None:
    changed = [rel for rel, meta in current.items() if rel not in baseline or baseline[rel] != meta]
else:
    changed = [rel for rel in current if is_under_output_dir(rel)]

deliverables = []
for rel in sorted(changed):
    if os.path.basename(rel).startswith("."):
        continue
    ext = os.path.splitext(rel)[1].lower()
    if ext in IGNORE_EXTS:
        continue
    if ext in SCRIPT_EXTS and not is_under_output_dir(rel):
        continue
    deliverables.append(rel)

if cfg.get("expects_files", True) and not deliverables:
    errors.append(
        f"No new or modified deliverables found under {ROOT} "
        "(ignoring scratch .py/ .sh/ .log/ .tmp files outside output folders)."
    )
zip_member_names = set()
checked_paths = set()
for rel in deliverables:
    full = os.path.join(ROOT, rel)
    checked_paths.add(os.path.realpath(full))
    f_errs, f_warns, z_members = validate_file(full)
    zip_member_names.update(z_members)
    errors.extend(f"{rel}: {e}" for e in f_errs)
    warnings.extend(f"{rel}: {w}" for w in f_warns)

for raw_p in cfg.get("claimed_paths", []):
    np = norm_path(raw_p)
    if not os.path.isfile(np):
        errors.append(f"Claimed deliverable does not exist on disk: {raw_p}")
    elif np not in checked_paths:
        f_errs, f_warns, z_members = validate_file(np)
        zip_member_names.update(z_members)
        errors.extend(f"{raw_p}: {e}" for e in f_errs)
        warnings.extend(f"{raw_p}: {w}" for w in f_warns)

for raw_p in cfg.get("expected_output_paths", []):
    np = norm_path(raw_p)
    if not os.path.isfile(np):
        errors.append(f"Required output path from instructions not found: {raw_p}")

known_names = all_basenames |  zip_member_names
for name in cfg.get("expected_names", []):
    if name not in known_names:
        warnings.append(f"Filename mentioned in instruction not found on disk or in zip: {name}")

result = {
    "passed" : len(errors) == 0,
    "deliverables_found" : deliverables,
    "zip_members" : sorted(zip_member_names),
    "errors" : errors,
    "warnings" : warnings,
}
print("GATE_RESULT_JSON:" + json.dumps(result))
__GATE_CHECK__"""

_DELIV_EXTS = (
    r"zip|xlsx|xls|csv|dxf|pdf|docx|doc|md|json|txt|inp|epw|ifc|rvt|dwg|png|jpg"
)

_ABS_PATH_RE = re.compile(
    rf"(/(?:filesystem|workspace)/[A-Za-z0-9_.\-/]+\.(?:{_DELIV_EXTS}))\b",
    re.IGNORECASE,
)
_BARE_NAME_RE = re.compile(
    rf"\b([A-Za-z0-9][A-Za-z0-9_.\-]*\.(?:{_DELIV_EXTS}))\b",
    re.IGNORECASE,
)
_OUT_HINT_RE = re.compile(r"/(output|outputs|deliverable|deliverables|submission)/",re.I)
_FILE_INTENT_RE = re.compile(
    r"\b(output|deliverable|submit|submission|produce|write|generate|save|package|zip|file|report|workbook|spreadsheet|drawing)\b",
    re.IGNORECASE,
)

@dataclass 
class GateResult:
    passed: bool
    deliverables_found: list[str] = field(default_factory=list)
    zip_members: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def format_feedback(self, attempt: int, max_retries: int)->str:
        lines = [
            f"[PRE-EXIT VERIFICATION FAILED - attempt {attempt}/{max_retries}]",
            "Do not finish yet. The deterministic check against the workspace found issues:",
        ]
        for err in self.errors:
            lines.append(f"- ERROR:{err}")
        for warn in self.warnings[:8]:
            lines.append(f"- WARNINGS: {warn}")
        if self.deliverables_found:
            lines.append(f"Detected new/ modified files: {','.join(self.deliverables_found[:15])}")
        lines.append(
            "Fix every ERROR above, verify the exact files exist on disk with `ls -la`, "
            "and only then write your final summary."
        )
        return "\n".join(lines)

def _extract_paths(text: str) -> list[str]:
    seen, out = set(), []
    for m in _ABS_PATH_RE.findall(text or ""):
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out

def _extract_expected(instruction: str) -> tuple[list[str], list[str], bool]:
    abs_paths = _extract_paths(instruction)
    explicit_outputs = [p for p in abs_paths if _OUT_HINT_RE.search(p)]
    names, seen = [], set()
    for line in (instruction or "").splitlines():
        if _FILE_INTENT_RE.search(line):
            for fn in _BARE_NAME_RE.findall(line):
                if fn.lower() not in ("instruction.md", "task.md", "readme.md") and fn not in seen:
                    seen.add(fn)
                    names.append(fn)
    expects_files = bool(explicit_outputs or names or _FILE_INTENT_RE.search(instruction or ""))
    return explicit_outputs, names, expects_files

def _exec_output(res: Any) ->str:
    if isinstance(res, dict):
        return str(res.get("output") or "")
    return str(getattr(res, "output", res) or "")

def _parse_gate_output(stdout: str) -> GateResult:
    for line in reversed((stdout or "").splitlines()):
        if line.startswith("GATE_RESULT_JSON:"):
            data = json.loads(line[len("GATE_RESULT_JSON:"):])
            return GateResult(
                passed = bool(data.get("passed")),
                deliverables_found = data.get("deliverables_found", []),
                zip_members = data.get("zip_members", []),
                errors = data.get("errors", []),
                warnings = data.get("warnings", []),
            )
    return GateResult(
        passed = False,
        errors = [f"Gate check returned no JSON. Output tail : {(stdout or '')[-400:]}"],
    )

class ExitGate:
    """Async pre-exit deliverable verification gate for taskbridge.Session."""

    def __init__(
            self, instruction:str, workdir: str = "/filesystem",
            max_retries: int = 3, min_time_left_sec : float = 30.0,
    ):
        self.workdir = workdir or "/filesystem"
        self.expected_output_paths, self.expected_names, self.expects_files = _extract_expected(instruction)
        self.max_retries = max_retries
        self.min_time_left_sec = min_time_left_sec
        self.retries_used = 0

    async def take_baseline(self, session: Any) -> None:
        """Call once inside solve(session) before the agent loop starts."""
        cmd = _SNAPSHOT_SCRIPT.replace("WORKDIR_REPR", repr(self.workdir), 1)
        await session.exec(cmd)
    async def check(self, final_message:str, session:Any) -> GateResult:
        """Call when the model returns a reply with no tool calls."""
        payload = {
            "workdir" : self.workdir,
            "expects_files": self.expects_files,
            "claimed_paths": _extract_paths(final_message),
            "expected_output_paths" : self.expected_output_paths,
            "expected_names" : self.expected_names,
        }
        b64 = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
        cmd = _CHECK_SCRIPT.replace("PAYLOAD_B64", repr(b64), 1)
        res = await session.exec(cmd)
        return _parse_gate_output(_exec_output(res))

    def should_block_exit(self, result : GateResult, time_left: float | None = None) -> bool:
        if result.passed:
            return False
        if self.retries_used >= self.max_retries:
            return False
        if time_left is not None and time_left < self.min_time_left_sec:
            return False
        self.retries_used += 1
        return True
#EOF