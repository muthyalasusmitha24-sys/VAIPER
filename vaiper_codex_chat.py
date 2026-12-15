"""Use the signed-in local Codex client as the web app's keyless assistant."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from threading import Lock

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".freecad-mcp-venv" / "Scripts" / "python.exe"
MCP = ROOT / "vaiper_mcp.py"
TURN = Lock()


def environment():
    return {k: v for k, v in os.environ.items() if k.upper() not in ("OPENAI_API_KEY", "CODEX_API_KEY")}


def codex_executable():
    return shutil.which("codex.exe") or shutil.which("codex")


def signed_in():
    exe = codex_executable()
    if not exe or not PYTHON.is_file():
        return False
    try:
        status = subprocess.run([exe, "login", "status"], cwd=ROOT, capture_output=True,
                                text=True, timeout=12, env=environment(), encoding="utf-8", errors="replace")
        return status.returncode == 0 and "Logged in using ChatGPT" in status.stdout + status.stderr
    except (OSError, subprocess.SubprocessError):
        return False


def tool_result(item):
    result = item.get("result") or {}
    if isinstance(result.get("structured_content"), dict):
        return result["structured_content"]
    for part in result.get("content", []):
        if part.get("type") == "text":
            try:
                value = json.loads(part["text"])
            except (ValueError, KeyError):
                continue
            if isinstance(value, dict):
                return value
    return {}


def parse_turn(stdout):
    answer, actions, failed = "", [], False
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "turn.failed":
            failed = True
        if event.get("type") != "item.completed":
            continue
        item = event.get("item", {})
        if item.get("type") == "agent_message":
            answer = item.get("text", "")
        if item.get("type") != "mcp_tool_call" or item.get("server") != "vaiper" or item.get("error"):
            continue
        result = tool_result(item)
        if item.get("tool") == "rank_designs" and "variants" in result:
            actions.append({"type": "ranking", **{key: result[key] for key in ("profile", "load_n", "weights")}})
        if item.get("tool") == "run_cad_analysis" and result.get("id"):
            actions.append({"type": "analysis", **result})
        if item.get("tool") == "edit_concept_dimensions" and result.get("concept_id") and result.get("mesh_url"):
            actions.append({"type": "concept", **result})
        if item.get("tool") == "edit_bracket_dimensions" and result.get("mesh_url") and result.get("dimensions"):
            actions.append({"type": "geometry", **result})
        if item.get("tool") == "build_draft_package" and result.get("id") and result.get("status") == "ready":
            actions.append({"type": "package", **result})
    return answer, actions, failed


def chat(history, state, model, presets, port):
    exe = codex_executable()
    if not exe or not PYTHON.is_file():
        raise RuntimeError("The local Codex or VAIPER MCP runtime is unavailable.")
    cfg = "mcp_servers.vaiper={command=" + json.dumps(PYTHON.as_posix()) + ",args=["
    cfg += json.dumps(MCP.as_posix()) + "],tool_timeout_sec=190"
    if port is not None:
        cfg += f',env={{VAIPER_MCP_LOCAL_PORT="{int(port)}"}}'
    cfg += "}"
    briefing = (
        "You are the VAIPER engineering assistant inside the local web app. "
        "Use the VAIPER MCP tools for project facts and engineering actions. Work on synthetic data only. "
        "Always distinguish estimates from solved endpoint cases. Use the current load and weights below "
        "unless the engineer requests a change. Call rank_designs when asked to change the ranking. "
        "Compare scores within the primary bracket or seat-riser group. The seat-riser group uses DfM checks and INR per foot. "
        "For project DVP evidence, call inspect_upstream_case and identify the concept and pilot disposition. "
        "For requested CAD dimension changes, if workspace.design has concept_id, call edit_concept_dimensions with that concept_id, its preview_id, and only requested editable fields. Otherwise call edit_bracket_dimensions. "
        "Use the preview_id from workspace.design when present, otherwise use its variant_id. "
        "For a second edit in the same request use the new preview ID from the first result. "
        "Primary bracket width changes adjust hole count while keeping diameter and pitch. Imported concept edits use that family’s mounting layout. Report the count per row and describe the preview as unsimulated. "
        "If asked to run a simulation, call run_cad_analysis with the workspace load and selected concept or edited primary preview. "
        "After a geometry edit in the same request, pass the new preview ID returned by the edit tool. Say the analysis is queued or running until results exist. "
        "Build a draft only when requested and only at 500 N or 600 N. Do not claim a release or new FEA run. "
        "Use artifact URLs from the tools for links using Markdown with relative /files/ or /geometry/ URLs. "
        "Give a concise final answer. The following JSON contains the current workspace and conversation.\n"
    )
    prompt = briefing + json.dumps({"workspace": state, "presets": presets, "messages": history}, ensure_ascii=False)
    if not TURN.acquire(blocking=False):
        raise ValueError("The local assistant is handling another request. Try again when it finishes.")
    try:
        try:
            proc = subprocess.run(
                [exe, "-a", "never", "exec", "--ignore-user-config", "--ephemeral", "--sandbox", "read-only",
                 "--disable", "shell_tool", "--disable", "unified_exec", "-m", model, "-c", cfg, "--json", "-"],
                input=prompt, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                env=environment(), timeout=230)
        except subprocess.TimeoutExpired as exc:
            partial = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else exc.stdout or ""
            _, actions, _ = parse_turn(partial)
            return {"answer": "The local Codex request timed out. Check the workspace for any completed actions.",
                    "actions": actions}
        except OSError as exc:
            raise RuntimeError("The local Codex client could not start.") from exc
        answer, actions, failed = parse_turn(proc.stdout)
        if failed or proc.returncode or not answer:
            if actions:
                return {"answer": "Codex completed the indicated actions before the chat request ended.", "actions": actions}
            raise RuntimeError("The signed-in Codex request did not complete. Check Codex sign-in and model access.")
        return {"answer": answer, "actions": actions}
    finally:
        TURN.release()
