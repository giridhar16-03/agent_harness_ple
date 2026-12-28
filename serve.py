# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""A minimal harness: one model, three tools, one loop.

The model gets the task and three tools that act in the task container. Each
tool call runs there and its result goes back to the model, until the model
answers without calling a tool. That answer is the final message.
"""

import asyncio
import json
import os
import re

import openai
import taskbridge

from exit_gate import ExitGate
from indexer import build_workspace_index
from critic import format_critic_feedback, run_critic

MODEL = os.environ["MODEL_NAME"]
# The model's highest reasoning level: max for Claude, GLM, GPT-6 and
# DeepSeek-V4, high for the others (Gemini refuses max). REASONING_EFFORT
# overrides it.
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
EFFORT = os.environ.get("REASONING_EFFORT") or (
    "max" if any(m in MODEL.lower() for m in MAX_EFFORT_MODELS) else "high"
)
WRAP_UP_SEC = 240  # ask for the summary this long before the time limit
WRAP_UP = {
    "role": "user",
    "content": "Time is almost up. Stop and reply with your summary.",
}
RESULT_CHARS = 20_000  # a longer tool result loses its middle
# Seconds between retries once the SDK's own quick retries are exhausted.
RETRY_WAITS = (5, 15, 30, 60, 120)
# How endpoints word a 400 saying the conversation no longer fits the context
# window: Claude, OpenAI and vLLM, Gemini, xAI.
CONTEXT_FULL = re.compile(
    r"context.?(length|window)|prompt is too long|maximum prompt length"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
CUT_KEEP = 1_500  # characters a tool result keeps once the context is full
# times in a row an empty or cut-off reply gets a "continue" before the run
# stops
KEEP_RECENT_TOOLS = 8
COMPACT_TRIGGER = 100_000
CHARS_PER_TOKEN = 3.5
TOOL_SCHEMA_TOKENS = 500
MAX_NUDGES = 3
# lower it for a small context window
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
# Claude caches a prompt prefix only when marked with cache_control. Each call
# marks the system prompt and the latest message (using 2 of Claude's 4 cache
# breakpoints) so each turn reads the prior conversation from cache. Other
# providers cache automatically without markers.
CACHE_MARK = "claude" in MODEL.lower()

# The evaluator sets OPENAI_BASE_URL and OPENAI_API_KEY for every model.
# The SDK handles quick retries; recover() handles longer backoffs. Because
# calls are non-streaming, a max-effort response can take over 15 minutes
# before any bytes arrive, so the timeout matches the egress proxy's 30-minute
# idle limit.
client = openai.AsyncOpenAI(max_retries=5, timeout=1800)

SYSTEM = """You are a principal engineering specialist in an isolated Linux container (no internet). Bash starts in {workdir}.

Follow this 5-phase workflow while keeping bash stdout compact (filter/aggregate in Python; never dump raw files):

1. EXHAUSTIVE DISCOVERY & CONSTRAINT REGISTER:
   - Recursively list EVERY file in {workdir}. Write a Python script in /tmp/work/discover.py to inspect EVERY document (PDFs, spreadsheets, CAD/DXF, drawings, text, addenda, RFIs, emails, errata, local amendments)—never stop at files explicitly named in the prompt.
   - Identify document precedence: later addenda, RFIs, errata, and local/client amendments supersede base codes.
   - Extract EVERY hard and soft requirement (limits, environmental/boundary values, formulas, caps, exclusions, unit prices, formatting rules) into /tmp/work/constraints.json with exact source_file, clause/section, value, and hard/soft flag.

2. CONSTRAINT-FIRST SOLVER (/tmp/work/solve.py):
   - Load all inputs and limits from source files and /tmp/work/constraints.json—never rely on memory across turns.
   - Enforce 100% of item-level AND package-level hard constraints (global caps, distinct-item limits, cumulative bounds, minimum ratings, mutual/coupled effects) in Python before optimizing cost/objective.
   - Save the verified engineering solution to /tmp/work/solution.json as the single source of truth.

3. EXACT DELIVERABLE BUILD (/tmp/work/build.py):
   - Generate all deliverables from /tmp/work/solution.json so every table, drawing, workbook, and narrative agrees 100%.
   - Match every required path, archive layout, sheet name, CSV header, JSON schema, and unit verbatim.
   - For .xlsx files, ensure zero formula errors (#REF!, #DIV/0!, #VALUE!, #NAME?, #N/A) and verify concrete cached values with openpyxl(..., data_only=True) (recalculate via LibreOffice if available or write evaluated values).

4. RIGOROUS TECHNICAL PROVENANCE IN NARRATIVES:
  - In any design basis, report, or memo deliverable, include a dedicated 'Key Engineering Decisions & Override Resolutions' section covering every non-standard, overridden, or coupled rule from /tmp/work/constraints.json.
  - For EACH decision explicitly state: (a) governing rule and source file/clause, (b) what textbook/naive default was rejected and why, (c) how coupled physical effects were modeled, and (d) the exact final numeric value matching your tables/workbooks verbatim.

5. INDEPENDENT PROGRAMMATIC AUDIT (/tmp/work/audit.py):
   - Re-open every final deliverable from disk (and unzip any archive) and programmatically ASSERT every hard constraint in /tmp/work/constraints.json—both per-item AND package-wide—plus 100% cross-file consistency and zero null/NaN/error cells.
   - If ANY assertion fails, fix solve.py/build.py and re-run audit.py until zero failures remain.

6. OVERRIDE & CHAIN INTEGRITY:
   - Never hardcode a base-standard default (soil/ambient/factor/limit) if an addendum, RFI, geotech report, or local amendment overrides it; tag every overridden parameter in /tmp/work/constraints.json with "overrides": "<base_value>" and assert in audit.py that solution.json uses the override everywhere it applies.
   - For coupled/chained calculations (cumulative drops, series paths, multi-stage loads), compute the full upstream-to-downstream chain programmatically from the topology graph and assert chain conservation in audit.py.

7. TURN & TOKEN EFFICIENCY (Target <= 25 turns):
   - Batch related file reads into ONE Python discovery script instead of opening files one by one.
   - When multiple independent inspections or edits are needed, emit parallel tool calls in a single turn.
   - Never print raw files or long tables to stdout (cap script prints to <= 60 lines); save full data to /tmp/work/ files.
Put all scratch scripts in /tmp/work/ (never in output folders). Keep build scripts data-driven from /tmp/work/solution.json; NEVER rewrite a script over 120 lines from scratch with write_file—always patch it with edit_file. Only reply without calling a tool after audit.py passes with zero errors."""

AUDIT_PROMPT = """[MANDATORY PRE-SUBMISSION ENGINEERING AUDIT]
Your files exist on disk, but before finalizing you must run /tmp/work/audit.py to catch silent engineering failures:
1. FILE COVERAGE: Compare all files in the workspace against the ones you actually parsed. If ANY addendum, RFI, email, drawing note, or amendment was skipped, parse it now and update your design and constraint register.
2. HARD CONSTRAINT ASSERTIONS: Re-open every final deliverable from disk (unzipping any archive) and programmatically assert EVERY item-level AND package-level hard constraint (global caps, distinct-item count limits, cumulative bounds, fill/capacity limits, minimum ratings, precedence overrides). Print PASS/FAIL for each constraint.
3. CROSS-FILE & SPREADSHEET INTEGRITY: Verify 100% agreement across all tables, drawings, workbooks, and narrative JSON/prose; open every .xlsx with data_only=True and confirm zero None/NaN/#REF!/#VALUE!/#DIV/0! cells.
4. NARRATIVE PROVENANCE & OVERRIDE BINDING: For every overridden or coupled rule in /tmp/work/constraints.json, assert that (a) your solver/tables actually applied the override (not the textbook default) AND (b) your narrative report explicitly states the rule, the rejected default, and the exact derived numeric value matching your tables/workbooks.

If even ONE check fails, fix the root cause in your scripts, regenerate the deliverables, and re-run audit.py until every check prints PASS. Only then write your final summary."""

def tool(name, description, **params):
  """Builds an OpenAI function-tool definition dictionary.

  Args:
    name: Tool function name.
    description: Human-readable tool description.
    **params: Parameter names mapped to their JSON Schema type strings.

  Returns:
    An OpenAI function-tool specification dictionary.
  """
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": {k: {"type": v} for k, v in params.items()},
              "required": list(params),
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command (120 s limit) and return its exit code and output.",
        command="string",
    ),
    tool("read_file", "Read a text file.", path="string"),
    tool(
        "write_file",
        "Create or overwrite a file; parent folders are created.",
        path="string",
        content="string",
    ),
    tool(
        "edit_file",
        "Replace the first exact occurrence of old_text with new_text in a file.",
        path="string",
        old_text="string",
        new_text="string",
    ),
]


def clip(text, tail_heavy=False):
  """Clips text over RESULT_CHARS; keeps more tail only on errors."""
  if len(text) <= RESULT_CHARS:
    return text
  head = int(RESULT_CHARS * (0.3 if tail_heavy else 0.5))
  tail = RESULT_CHARS - head
  omitted = len(text) - RESULT_CHARS
  return (
      f"{text[:head]}\n"
      f"[... {omitted} chars omitted; filter/slice in Python if needed ...]\n"
      f"{text[-tail:]}"
  )


def marked(messages):
  """Returns the messages a model call sends.

  For Claude, this is a copy whose system prompt and newest message carry
  `cache_control`. The stored conversation stays as it is, so each turn marks
  its own newest message.

  Args:
    messages: The conversation so far, in OpenAI chat format.

  Returns:
    `messages` itself for other models, or the marked copy for Claude.
  """
  if not CACHE_MARK:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


async def run_tool(session, fn):
  """Executes a single tool call in the task container and returns its output.

  Rewrites `fn["arguments"]` as canonical JSON (or `"{}"` if invalid) so the
  conversation history remains valid for strict endpoints. Any tool failure is
  returned as an error string for the model.

  Args:
    session: Active `taskbridge.Session` connected to the task container.
    fn: Function-call dictionary containing `name` and `arguments`.

  Returns:
    The clipped tool output or error string to send back to the model.
  """
  name = fn["name"]
  try:
    args = json.loads(fn["arguments"] or "{}")
    if not isinstance(args, dict):
      raise TypeError("not a JSON object")
    fn["arguments"] = json.dumps(args, allow_nan=False)
  except (TypeError, ValueError) as exc:
    fn["arguments"] = "{}"
    return (
        f"error: the arguments are not a JSON object ({exc}); send the call"
        " again"
    )
  try:
    if name == "bash":
      result = await session.exec(args["command"])
      is_err = result["exit_code"] != 0 or "Traceback" in result["output"]
      return clip(
        f"exit code {result['exit_code']}\n{result['output']}",
        tail_heavy=is_err,
    )
    if name == "read_file":
      return clip(
          (await session.read_file(args["path"])).decode("utf-8", "replace")
      )
    if name == "write_file":
      return (
          f"wrote {await session.write_file(args['path'], args['content'])}"
          f" bytes to {args['path']}"
      )
    if name == "edit_file":
      raw = (await session.read_file(args["path"])).decode("utf-8", "replace")
      if not args["old_text"] or args["old_text"] not in raw:
        return f"error: old_text not found in {args['path']}"
      updated = raw.replace(args["old_text"], args["new_text"], 1)
      nbytes = await session.write_file(args["path"], updated)
      return f"edited {args['path']} ({nbytes} bytes)"
    return f"error: there is no tool named {name}"
  # ValueError: content with an unpaired surrogate
  except (taskbridge.TaskError, KeyError, ValueError) as exc:
    return f"error: {type(exc).__name__}: {exc}"

RETRY_AFTER_RE = re.compile(
    r"(?:retry in|retryDelay['\"]?\s*[:=]\s*['\"]?)\s*([0-9]+(?:\.[0-9]+)?)\s*s",
    re.I,
)

async def recover(session, messages, exc, waits, until):
  """Handles a failed model call and returns whether to retry.

  On a 400 context-overflow error, shortens the oldest tool results. On a rate
  limit, server error, or connection drop, sleeps for the next interval in
  `RETRY_WAITS` (or the server's retry-after hint on 429, capped at the wrap-up
  deadline). Errors are logged rather than added to the conversation.

  Args:
    session: Active `taskbridge.Session` for the task.
    messages: The conversation, shortened in place when the context is full.
    exc: The `openai.APIError` the call raised.
    waits: Iterator over the remaining intervals in `RETRY_WAITS`.
    until: Seconds before the time limit at which the wrap-up starts.

  Returns:
    `True` to retry the call, `False` to re-raise.
  """
  status = getattr(exc, "status_code", None)  # None: no HTTP answer
  if status == 400 and CONTEXT_FULL.search(str(exc)):
    return await compact(session, messages, force=True)
  wait = next(waits, None)
  if wait is None or not (
      status is None or status in (408, 409, 429) or status >= 500
  ):
    return False
  if status == 429:
    raw = str(exc)
    match = RETRY_AFTER_RE.search(raw)
    if match:
      wait = min(65.0, float(match.group(1)) + 1.0)
    else:
      resp = getattr(exc, "response", None)
      hdr = resp.headers.get("retry-after") if resp is not None else None
      try:
        wait = min(65.0, float(hdr) + 1.0) if hdr else max(wait, 15.0)
      except ValueError:
        wait = max(wait, 15.0)
  left = session.time_left()
  if left is not None and left > until:
    wait = min(wait, left - until)
  await session.log(
      f"model call failed ({str(exc)[:700]}); again in {wait:.0f} s"
  )
  await asyncio.sleep(wait)
  return True


def estimate_context_tokens(messages):
  """Estimates prompt tokens locally without an extra API call."""
  chars = 0
  for m in messages:
    content = m.get("content") or ""
    if isinstance(content, str):
      chars += len(content)
    elif isinstance(content, list):
      for block in content:
        if isinstance(block, dict):
          chars += len(block.get("text") or "")
    for tc in m.get("tool_calls") or []:
      fn = tc.get("function") or {}
      chars += len(fn.get("name") or "") + len(fn.get("arguments") or "")
  return TOOL_SCHEMA_TOKENS + int(chars / CHARS_PER_TOKEN)


async def compact(session, messages, force=False):
  """Batch-masks old tool outputs; preserves system prompt and assistant turns."""
  est = estimate_context_tokens(messages)
  if not force and est < COMPACT_TRIGGER:
    return False
  tool_idxs = [n for n, m in enumerate(messages) if m["role"] == "tool"]
  eligible = (
      tool_idxs
      if force or KEEP_RECENT_TOOLS <= 0
      else tool_idxs[:-KEEP_RECENT_TOOLS]
  )
  targets = [
      n
      for n in eligible
      if isinstance(messages[n].get("content"), str)
      and len(messages[n]["content"]) > CUT_KEEP + 120
  ]
  if not targets:
    return False
  for n in targets:
    text = messages[n]["content"]
    masked = len(text) - CUT_KEEP
    messages[n]["content"] = (
        f"{text[:CUT_KEEP]}\n"
        f"[... {masked} chars masked from older turn; re-run command if needed ...]"
    )
  after = estimate_context_tokens(messages)
  await session.log(
      f"compact force={force} masked={len(targets)} est_tokens={est}->{after}"
  )
  return True


async def solve(session):
  """Runs the minimal tool-calling loop on `session` until completion.

  Args:
    session: Active `taskbridge.Session` for the task.

  Returns:
    The final summary message from the model.
  """
  #-----EXIT GATE: baseline snapshot before turn 1----------
  #-----EXIT GATE: baseline snapshot before turn 1----------
  gate = ExitGate(
      instruction=session.instruction,
      workdir=session.workdir,
      max_retries=3,
      min_time_left_sec=WRAP_UP_SEC + 30,
  )
  audit_done = False
  critic_rounds = 0
  MAX_CRITIC_ROUNDS = 2
  try:
    await gate.take_baseline(session)
  except Exception as exc:
    await session.log(f"exit_gate baseline skipped: {exc}")
  #--------------------------------------------------------
  #-----WORKSPACE INDEX: deterministic discovery before turn 1-----
  manifest = ""
  try:
    manifest = await build_workspace_index(session, session.workdir)
    if manifest:
      await session.log(f"workspace_index ready ({len(manifest)} chars)")
  except Exception as exc:
    await session.log(f"workspace_index skipped: {exc}")
  #----------------------------------------------------------------
  user_prompt = (
      f"{session.instruction}\n\n{manifest}" if manifest else session.instruction
  )
  messages = [
      {"role": "system", "content": SYSTEM.format(workdir=session.workdir)},
      {"role": "user", "content": user_prompt},
  ]
  # head: the start of an answer cut off at the output limit
  nudges, head, waits = 0, "", iter(RETRY_WAITS)
  while True:
    left = session.time_left()  # None when the task has no time limit
    wrap_up = left is not None and left < WRAP_UP_SEC
    if wrap_up and messages[-1:] != [WRAP_UP]:  # asked once, also on a retry
      messages.append(dict(WRAP_UP))
    try:  # a call still running when the wrap-up starts is stopped
      reply = await asyncio.wait_for(
          client.chat.completions.create(
              model=MODEL,
              messages=marked(messages),
              tools=TOOLS,
              tool_choice="none" if wrap_up else "auto",
              reasoning_effort=EFFORT,
              max_completion_tokens=MAX_OUTPUT_TOKENS,
          ),
          None if left is None or wrap_up else left - WRAP_UP_SEC,
      )
    except asyncio.TimeoutError:
      continue
    except openai.APIError as exc:
      if await recover(session, messages, exc, waits, WRAP_UP_SEC):
        continue
      raise
    waits = iter(RETRY_WAITS)
    if reply.usage:
      details = getattr(reply.usage, "prompt_tokens_details", None)
      await session.usage(
          MODEL,
          reply.usage.prompt_tokens,
          reply.usage.completion_tokens,
          getattr(details, "cached_tokens", 0) or 0,
      )
    message, cut = (
        reply.choices[0].message,
        reply.choices[0].finish_reason == "length",
    )
    text = head + (message.content or "")
    if text:
      # what taskbridge sends if the time runs out first
      session.final_message = text
    # Send the message back as the endpoint returned it: Gemini refuses a tool
    # call that comes back without its thought signature, which is one of the
    # endpoint's own fields.
    turn = message.model_dump(exclude_none=True)
    if wrap_up or not message.tool_calls:
      if wrap_up or (message.content and not cut) or nudges == MAX_NUDGES:
        #--------EXITGATE : verify deliverable before exiting --------
        if not wrap_up:
          try:
            gate_result = await gate.check(session.final_message or text,session)
          except taskbridge.TaskError as exc:
            await session.log(f"exit_gate check error (allowing exit): {exc}")
            return session.final_message
          await session.log(
            f"exit_gate passed={gate_result.passed} "
            f"files={len(gate_result.deliverables_found)} "
            f"errors={gate_result.errors}"
          )
          if gate.should_block_exit(gate_result, time_left=session.time_left()):
            nudges, head = 0, ""
            if message.content:
              messages.append(turn)
            messages.append({
                "role": "user",
                "content": gate_result.format_feedback(
                    gate.retries_used, gate.max_retries
                ),
            })
            continue
          rem = session.time_left()
          if critic_rounds < MAX_CRITIC_ROUNDS and (rem is None or rem > WRAP_UP_SEC + 240):
            critic_rounds += 1
            verdict = await run_critic(
                client,
                MODEL,
                EFFORT,
                session,
                session.instruction,
                gate_result.deliverables_found,
                retry_after_re=RETRY_AFTER_RE,
            )
            if verdict is not None:
              defects = verdict.get("defects") or []
              await session.log(
                  f"critic_gate round={critic_rounds} pass={verdict['pass']} defects={len(defects)}"
              )
              if defects:
                nudges, head = 0, ""
                if message.content:
                  messages.append(turn)
                messages.append({
                    "role": "user",
                    "content": format_critic_feedback(
                        defects, critic_rounds, MAX_CRITIC_ROUNDS
                    ),
                })
                continue
              audit_done = True
            elif not audit_done:
              audit_done = True
              await session.log("audit_gate: critic unavailable, forcing 1-turn self-audit")
              nudges, head = 0, ""
              if message.content:
                messages.append(turn)
              messages.append({"role": "user", "content": AUDIT_PROMPT})
              continue
          #--------------------------------------------------------
        return session.final_message
      nudges, head = nudges + 1, text
      if message.content:  # cut off at the output limit
        messages.append(turn)
      messages.append({
          "role": "user",
          "content": (
              "Your reply was cut off; continue where it stopped."
              if cut
              else "Continue the task, and finish with your summary."
          ),
      })
      continue
    nudges, head = 0, ""
    messages.append(turn)
    for call in turn["tool_calls"]:
      await session.log(
          f"{call['function']['name']} {call['function']['arguments'][:200]}"
      )
      content = await run_tool(session, call["function"])
      messages.append(
          {"role": "tool", "tool_call_id": call["id"], "content": content}
      )
    if left is not None:
      messages[-1][
          "content"
      ] += f"\n[{int(session.time_left() // 60)} minutes left]"
    await compact(session, messages, force=False)


if __name__ == "__main__":
  taskbridge.run(solve)
