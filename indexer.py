"""Deterministic pre-turn workspace indexer for PLEBench tasks."""

import re
from typing import Any

_INDEX_SCRIPT = r"""python3 - <<'__WS_INDEX__'
import json, os, re

ROOT = os.path.realpath(WORKDIR_REPR)
os.makedirs("/tmp/work", exist_ok=True)
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules"}

OVERRIDE_RE = re.compile(
    r"\b(shall not|must not|do not|instead of|not based on|supersede[sd]?|"
    r"override[sn]?|amendment|addendum|errata|rfi\b|backfill|coupled|"
    r"without reset|not restart|cumulative|no more than|at most|at least|"
    r"distinct|prohibited|exception|precedence|adopted by|maximum|minimum)\b",
    re.I,
)

files = []
override_hits = []
scanned_pdfs = []


def add_hits(rel, loc, text, limit=20):
    added = 0
    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        if len(line) < 12 or len(line) > 320:
            continue
        if OVERRIDE_RE.search(line):
            override_hits.append({"file": rel, "loc": loc, "text": line[:220]})
            added += 1
            if added >= limit:
                break


for dirpath, dirnames, filenames in os.walk(ROOT):
    dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
    for fn in sorted(filenames):
        if fn.startswith("."):
            continue
        full = os.path.join(dirpath, fn)
        try:
            st = os.stat(full)
        except OSError:
            continue
        if st.st_size == 0:
            continue
        rel = os.path.relpath(full, ROOT)
        ext = os.path.splitext(fn)[1].lower()
        entry = {"path": rel, "size": st.st_size, "ext": ext}

        if ext in {".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".ini", ".cfg"}:
            try:
                with open(full, "r", encoding="utf-8", errors="replace") as f:
                    txt = f.read(300_000)
                lines = txt.splitlines()
                entry["lines"] = len(lines)
                if ext in {".csv", ".tsv"} and lines:
                    entry["header"] = lines[0][:200]
                add_hits(rel, "text", txt)
            except Exception as exc:
                entry["error"] = str(exc)

        elif ext == ".xlsx":
            try:
                import openpyxl
                wb = openpyxl.load_workbook(full, read_only=True, data_only=True)
                sheets = []
                for sname in wb.sheetnames:
                    ws = wb[sname]
                    sample_rows = []
                    text_chunks = []
                    for i, row in enumerate(ws.iter_rows(max_row=60, values_only=True)):
                        vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                        if vals:
                            line = " | ".join(vals[:12])
                            if len(sample_rows) < 2:
                                sample_rows.append(line[:180])
                            text_chunks.append(line)
                    sheets.append({"name": sname, "sample": sample_rows})
                    add_hits(rel, f"sheet:{sname}", "\n".join(text_chunks), limit=12)
                wb.close()
                entry["sheets"] = sheets
            except Exception as exc:
                entry["error"] = str(exc)

        elif ext == ".pdf":
            try:
                pages_text = []
                try:
                    try:
                        import pymupdf as fitz
                    except ImportError:
                        import fitz
                    doc = fitz.open(full)
                    for idx, page in enumerate(doc):
                        pages_text.append((idx + 1, page.get_text("text") or ""))
                    doc.close()
                except ImportError:
                    from pypdf import PdfReader
                    reader = PdfReader(full)
                    for idx, page in enumerate(reader.pages):
                        pages_text.append((idx + 1, page.extract_text() or ""))
                entry["pages"] = len(pages_text)
                empty_pages = [p for p, t in pages_text if len(t.strip()) < 30]
                if empty_pages:
                    entry["low_text_pages"] = empty_pages[:10]
                    scanned_pdfs.append(f"{rel} (pages {empty_pages[:5]})")
                for pno, ptxt in pages_text:
                    add_hits(rel, f"p{pno}", ptxt, limit=8)
            except Exception as exc:
                entry["error"] = str(exc)

        elif ext == ".dxf":
            try:
                import ezdxf
                doc = ezdxf.readfile(full)
                layers = [l.dxf.name for l in doc.layers][:25]
                texts = []
                for e in doc.modelspace():
                    t = e.dxftype()
                    if t == "TEXT":
                        texts.append(str(e.dxf.text))
                    elif t == "MTEXT":
                        try:
                            texts.append(e.plain_text())
                        except Exception:
                            texts.append(str(e.text))
                entry["layers"] = layers
                entry["text_entities"] = len(texts)
                add_hits(rel, "dxf_text", "\n".join(texts), limit=20)
            except Exception as exc:
                entry["error"] = str(exc)

        files.append(entry)

# Dedupe override hits while preserving order
seen_hits = set()
deduped_hits = []
for h in override_hits:
    key = (h["file"], h["text"])
    if key not in seen_hits:
        seen_hits.add(key)
        deduped_hits.append(h)

index_obj = {
    "workdir": ROOT,
    "file_count": len(files),
    "files": files,
    "scanned_pdfs": scanned_pdfs,
    "override_hit_count": len(deduped_hits),
}
with open("/tmp/work/workspace_index.json", "w", encoding="utf-8") as f:
    json.dump(index_obj, f, indent=2)

with open("/tmp/work/override_hits.txt", "w", encoding="utf-8") as f:
    for h in deduped_hits:
        f.write(f"[{h['file']} | {h['loc']}] {h['text']}\n")

lines = [
    "[AUTO-GENERATED WORKSPACE MANIFEST — saved to /tmp/work/workspace_index.json & /tmp/work/override_hits.txt]",
    f"Total non-empty files indexed: {len(files)} | Override/constraint keyword hits: {len(deduped_hits)}",
]
if scanned_pdfs:
    lines.append("Low-text/scanned PDFs needing careful inspection: " + ", ".join(scanned_pdfs[:8]))
lines.append("FILES:")
for e in files[:55]:
    extra = ""
    if "sheets" in e:
        extra = " sheets=" + ",".join(s["name"] for s in e["sheets"][:8])
    elif "pages" in e:
        extra = f" pages={e['pages']}"
    elif "text_entities" in e:
        extra = f" dxf_texts={e['text_entities']}"
    elif "header" in e:
        extra = f" header={e['header'][:70]}"
    lines.append(f"  - {e['path']} ({e['size']}B){extra}")
if len(files) > 55:
    lines.append(f"  ... (+{len(files) - 55} more in /tmp/work/workspace_index.json)")

# Prioritize override-bearing filenames and sample round-robin across ALL files
PRIO_RE = re.compile(r"(addend|rfi|errat|amend|supersed|memo|email|geotech|soil|site|local|eds|basis|rev\d|override|note|bulletin|clarif|corresp)", re.I)
by_file = {}
for h in deduped_hits:
    by_file.setdefault(h["file"], []).append(h)

ordered_files = sorted(by_file.keys(), key=lambda fn: (0 if PRIO_RE.search(fn) else 1, fn))
picked = []
for round_idx in range(4):
    for fn in ordered_files:
        if round_idx < len(by_file[fn]):
            picked.append(by_file[fn][round_idx])
        if len(picked) >= 34:
            break
    if len(picked) >= 34:
        break

lines.append("PRIORITY OVERRIDE / CONSTRAINT HITS (round-robin across files; FULL list MUST be read from /tmp/work/override_hits.txt):")
for h in picked:
    lines.append(f"  * [{h['file']} | {h['loc']}] {h['text'][:170]}")

summary = "\n".join(lines)[:6500]
print("WORKSPACE_INDEX_START")
print(summary)
print("WORKSPACE_INDEX_END")
__WS_INDEX__"""


def _exec_output(res: Any) -> str:
    if isinstance(res, dict):
        return str(res.get("output") or "")
    return str(getattr(res, "output", res) or "")


async def build_workspace_index(session: Any, workdir: str) -> str:
    """Runs deterministic pre-turn indexing and returns a compact manifest."""
    cmd = _INDEX_SCRIPT.replace("WORKDIR_REPR", repr(workdir or "/filesystem"), 1)
    res = await session.exec(cmd)
    out = _exec_output(res)
    m = re.search(
        r"WORKSPACE_INDEX_START\s*\n(.*?)\nWORKSPACE_INDEX_END", out, re.S
    )
    return m.group(1).strip() if m else ""
