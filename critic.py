"""Fresh-context adversarial QA critic for PLEBench deliverables."""

import asyncio
import base64
import json
import re
from typing import Any

_EXTRACT_SCRIPT = r"""python3 - <<'__CRITIC_EXT__'
import base64, csv, io, json, os, tempfile, zipfile

cfg = json.loads(base64.b64decode(PAYLOAD_B64).decode("utf-8"))
ROOT = os.path.realpath(cfg.get("workdir") or "/filesystem")
DELIVS = cfg.get("deliverables") or []
ERR_TOKENS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!")

chunks = []


def add_block(title, text, cap=3800):
    text = (text or "").strip()
    if len(text) > cap:
        h = int(cap * 0.65)
        t = cap - h
        text = text[:h] + f"\n[...{len(text)-cap} chars omitted...]\n" + text[-t:]
    chunks.append(f"=== {title} ===\n{text}")


def summarize_csv_bytes(name, data):
    txt = data.decode("utf-8", "replace")
    rows = list(csv.reader(io.StringIO(txt)))
    if not rows:
        add_block(f"CSV {name}", "(empty)", 400)
        return
    header = rows[0]
    body = rows[1:]
    sample = body[:10] + ([["..."]] if len(body) > 14 else []) + (body[-4:] if len(body) > 10 else [])
    lines = [f"rows={len(body)} cols={len(header)}", "header: " + ", ".join(header)]
    for r in sample:
        lines.append(" | ".join(str(x)[:40] for x in r))
    add_block(f"CSV {name}", "\n".join(lines), 3200)


def summarize_xlsx_bytes(name, data):
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        out = []
        for sn in wb.sheetnames[:10]:
            ws = wb[sn]
            errs, non_empty, samples = 0, 0, []
            for row in ws.iter_rows(max_row=150, values_only=True):
                vals = [str(v).strip() for v in row if v is not None and str(v).strip() != ""]
                if not vals:
                    continue
                non_empty += 1
                joined = " | ".join(vals[:12])
                if any(tok in joined for tok in ERR_TOKENS):
                    errs += 1
                if len(samples) < 8:
                    samples.append(joined[:180])
            out.append(f"[Sheet '{sn}': non_empty_rows_scanned={non_empty}, formula_errors={errs}]")
            out.extend(samples)
        wb.close()
        add_block(f"XLSX {name}", "\n".join(out), 3500)
    except Exception as exc:
        add_block(f"XLSX {name}", f"read error: {exc}", 400)


def summarize_dxf_bytes(name, data):
    tmp_path = None
    try:
        import ezdxf
        fd, tmp_path = tempfile.mkstemp(suffix=".dxf")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        doc = ezdxf.readfile(tmp_path)
        layers = [l.dxf.name for l in doc.layers][:20]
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
        add_block(
            f"DXF {name}",
            f"layers={layers} text_entities={len(texts)}\nsample_texts=" + " || ".join(texts[:15]),
            1800,
        )
    except Exception as exc:
        add_block(f"DXF {name}", f"read error: {exc}", 400)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)


def inspect_bytes(name, data):
    ext = os.path.splitext(name)[1].lower()
    if ext in {".md", ".txt", ".json", ".yaml", ".yml"}:
        add_block(f"TEXT {name}", data.decode("utf-8", "replace"), 5500)
    elif ext == ".csv":
        summarize_csv_bytes(name, data)
    elif ext == ".xlsx":
        summarize_xlsx_bytes(name, data)
    elif ext == ".dxf":
        summarize_dxf_bytes(name, data)


for rel in DELIVS[:12]:
    fp = rel if os.path.isabs(rel) else os.path.join(ROOT, rel)
    if not os.path.isfile(fp):
        continue
    ext = os.path.splitext(fp)[1].lower()
    if ext == ".zip":
        try:
            with zipfile.ZipFile(fp, "r") as zf:
                names = [n for n in zf.namelist() if not n.endswith("/") and not os.path.basename(n).startswith(".")]
                add_block(f"ZIP {rel} MEMBERS", "\n".join(names), 800)
                for n in names[:10]:
                    if zf.getinfo(n).file_size <= 5_000_000:
                        inspect_bytes(f"{rel}:{n}", zf.read(n))
        except Exception as exc:
            add_block(f"ZIP {rel}", f"zip error: {exc}", 400)
    elif os.path.getsize(fp) <= 5_000_000:
        with open(fp, "rb") as f:
            inspect_bytes(rel, f.read())

for aux, cap in (
    ("/tmp/work/override_hits.txt", 4000),
    ("/tmp/work/constraints.json", 3800),
):
    if os.path.isfile(aux):
        with open(aux, "r", encoding="utf-8", errors="replace") as f:
            add_block(f"AUX {aux}", f.read(cap + 500), cap)

bundle = "\n\n".join(chunks)
if len(bundle) > 26000:
    bundle = bundle[:26000] + "\n[...bundle capped...]"
print("CRITIC_BUNDLE_START")
print(bundle)
print("CRITIC_BUNDLE_END")
__CRITIC_EXT__"""

_CRITIC_SYSTEM = """You are an independent, skeptical principal engineering QA auditor.
You have NOT worked on this design before. Your job is to catch real defects that would fail strict automated checks or expert engineering grading.

Audit the deliverable evidence against the task instruction, override hits, and constraint register for ALL five failure modes:
1. OVERRIDE VIOLATIONS: places where the solver used a textbook/base-code default even though an addendum, RFI, geotech/site doc, or local amendment overrode it (e.g., soil/backfill/ambient/rating-basis/precedence overrides).
2. HARD CONSTRAINT VIOLATIONS: violated global/package caps, distinct-item count limits, minimum ratings, capacity/fill limits, or missing required files/columns/sheets.
3. COUPLED / CHAIN ERRORS: cumulative or series calculations that appear restarted/decoupled, inconsistent totals across rows, or ignored mutual interactions.
4. CROSS-FILE / SPREADSHEET ERRORS: formula errors, mismatches between CSV/XLSX/DXF/narrative numbers, or blank/missing fields.
5. NARRATIVE PROVENANCE GAPS: narrative/design-basis docs that fail to state the exact governing rule + source/clause, what naive/standard default was rejected and why, how coupled effects were handled, and the exact derived numeric value matching the tables.

Return ONLY valid JSON (no markdown commentary outside JSON):
{
  "pass": true or false,
  "defects": [
    {
      "severity": "hard" or "soft",
      "category": "override|constraint|chain|consistency|narrative",
      "source": "exact file/clause/hit",
      "issue": "concrete mismatch observed in deliverable evidence",
      "fix": "specific repair action in solve.py / build.py / narrative"
    }
  ]
}
Only report concrete, evidence-backed defects (at most 8, highest severity first). If none are found, return {"pass": true, "defects": []}."""


def _exec_output(res: Any) -> str:
    if isinstance(res, dict):
        return str(res.get("output") or "")
    return str(getattr(res, "output", res) or "")


def _parse_json_obj(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    cleaned = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.S)
    if m:
        cleaned = m.group(1)
    else:
        s, e = cleaned.find("{"), cleaned.rfind("}")
        if s == -1 or e <= s:
            return None
        cleaned = cleaned[s : e + 1]
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        return None


async def gather_evidence(session: Any, workdir: str, deliverables: list[str]) -> str:
    payload = base64.b64encode(
        json.dumps({"workdir": workdir or "/filesystem", "deliverables": deliverables}).encode("utf-8")
    ).decode("ascii")
    cmd = _EXTRACT_SCRIPT.replace("PAYLOAD_B64", repr(payload), 1)
    res = await session.exec(cmd)
    out = _exec_output(res)
    m = re.search(r"CRITIC_BUNDLE_START\s*\n(.*?)\nCRITIC_BUNDLE_END", out, re.S)
    return m.group(1).strip() if m else ""


async def run_critic(
    client: Any,
    model: str,
    effort: str,
    session: Any,
    instruction: str,
    deliverables: list[str],
    retry_after_re: re.Pattern[str] | None = None,
) -> dict[str, Any] | None:
    """Runs one zero-history QA critic pass; returns parsed dict or None on failure."""
    bundle = await gather_evidence(session, session.workdir, deliverables)
    if not bundle:
        return None
    user_msg = (
        f"TASK INSTRUCTION:\n{instruction[:5000]}\n\n"
        f"DELIVERABLE & CONSTRAINT EVIDENCE:\n{bundle}"
    )
    for attempt in range(2):
        try:
            reply = await asyncio.wait_for(
                client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": _CRITIC_SYSTEM},
                        {"role": "user", "content": user_msg},
                    ],
                    reasoning_effort=effort,
                    max_completion_tokens=12000,
                ),
                timeout=120,
            )
            if reply.usage:
                details = getattr(reply.usage, "prompt_tokens_details", None)
                await session.usage(
                    model,
                    reply.usage.prompt_tokens,
                    reply.usage.completion_tokens,
                    getattr(details, "cached_tokens", 0) or 0,
                )
            content = reply.choices[0].message.content or ""
            parsed = _parse_json_obj(content)
            if parsed is not None:
                defects = parsed.get("defects")
                if not isinstance(defects, list):
                    defects = []
                parsed["defects"] = [d for d in defects if isinstance(d, dict)]
                parsed["pass"] = bool(parsed.get("pass", not parsed["defects"])) and not parsed["defects"]
                return parsed
            return None
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            if attempt == 0 and status == 429:
                wait = 20.0
                if retry_after_re:
                    m = retry_after_re.search(str(exc))
                    if m:
                        wait = min(65.0, float(m.group(1)) + 1.0)
                await session.log(f"critic 429; retrying in {wait:.0f} s")
                await asyncio.sleep(wait)
                continue
            await session.log(f"critic skipped: {type(exc).__name__}: {str(exc)[:200]}")
            return None
    return None


def format_critic_feedback(defects: list[dict[str, Any]], round_num: int, max_rounds: int) -> str:
    lines = [
        f"[INDEPENDENT QA CRITIC — REPAIR ROUND {round_num}/{max_rounds}]",
        "A separate zero-history reviewer inspected your actual files from disk and flagged these concrete defects:",
    ]
    for idx, d in enumerate(defects[:8], 1):
        lines.append(
            f"{idx}. [{str(d.get('severity', 'hard')).upper()} | {d.get('category', 'issue')}] "
            f"Source: {d.get('source', 'unspecified')} — {d.get('issue', '')} "
            f"-> FIX: {d.get('fix', '')}"
        )
    lines.append(
        "\nRe-check the cited source documents, fix every valid defect in /tmp/work/solve.py and/or build.py "
        "(use edit_file instead of rewriting whole scripts), regenerate deliverables, re-run /tmp/work/audit.py, "
        "and confirm zero remaining issues before replying with your final summary."
    )
    return "\n".join(lines)
