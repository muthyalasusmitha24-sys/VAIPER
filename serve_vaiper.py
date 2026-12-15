"""Local VAIPER workspace, including the OpenAI Responses tool bridge."""
import argparse
import csv
import gzip
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

import rank_presentation as engineering
import vaiper_codex_chat
import geometry_preview
import concept_preview
import cad_analysis
import result_surface
from vaiper_demo import write_dxf

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "presentation_run"
WEB = ROOT / "webapp"
MODEL = os.environ.get("OPENAI_MODEL", "gpt-6.2-sol")
CODEX_READY = False
APP_PORT = None
DEFAULT = "reference"
METRICS = ("mass", "performance", "cost")
ASSETS = {
    "drawing": ("Draft drawing", "M13_bracket_draft.pdf"),
    "step": ("Bracket STEP", "M13_bracket.step"),
    "flat": ("Flat pattern DXF", "M11_flat_pattern.dxf"),
    "views": ("Drawing views DXF", "M13_bracket_views.dxf"),
    "assembly": ("FreeCAD assembly", "M12_assembly.FCStd"),
    "dfm": ("Forming checks", "M11_DfM.json"),
    "dfa": ("Assembly checks", "M12_DfA.json"),
    "tolerance": ("Tolerance analysis", "M13_tolerance.json"),
}
BASE_PACKAGE = OUT / "decisions" / "reference" / "performance_first"
POOL = ThreadPoolExecutor(max_workers=1)
JOBS = {}
JOB_LOCK = Lock()


def json_from(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def upstream_dvp_evidence():
    catalog_file = OUT / "upstream_dvp.json"
    if not catalog_file.is_file():
        return None
    catalog = json_from(catalog_file)
    reports_file = OUT / "upstream_dvp_results.json"
    working_load_file = OUT / "upstream_working_load.json"
    reports = json_from(reports_file) if reports_file.is_file() else []
    if working_load_file.is_file():
        reports.append(json_from(working_load_file))
    expected_inputs = {"dvp_package.json": catalog["dvp_sha256"], **catalog["mesh_input_sha256"]}
    by_case = {report["load_case_id"]: report for report in reports
               if report["concept_id"] == catalog["concept_id"]
               and all(report["input_sha256"].get(name) == digest for name, digest in expected_inputs.items())}
    outcomes = {}
    for case in catalog["cases"]:
        result = by_case.get(case["load_case_id"])
        if result and result["dvp_id"] == case["dvp_id"]:
            case["result"] = result
            outcomes[case["load_case_id"]] = result["requirement_outcome"]
    catalog["requirement_outcomes"] = {}
    for requirement, cases in catalog["requirement_cases"].items():
        checks = {outcomes.get(case, "PENDING") for case in cases}
        catalog["requirement_outcomes"][requirement] = (
            "PILOT_FAIL" if "FAIL" in checks else "PILOT_PASS" if checks == {"PASS"} else "PENDING"
        )
    return catalog


def evidence(profile):
    if profile not in engineering.inputs["profiles"]:
        raise ValueError("Choose reference or alternate.")
    with (OUT / "RTM.csv").open(newline="", encoding="utf-8-sig") as stream:
        checks = [r for r in csv.DictReader(stream) if r["profile"] == profile]
    candidates = [c for c in json_from(OUT / "results.json") if c["profile"] == profile]
    return candidates, checks


def load_endpoints():
    return sorted((case["static_n"], name) for name, case in engineering.inputs["profiles"].items())


def resolve_load(profile, load_n):
    (low, first), (high, last) = load_endpoints()
    if load_n is None:
        if profile not in engineering.inputs["profiles"]:
            raise ValueError("Unknown load profile.")
        return profile, engineering.inputs["profiles"][profile]["static_n"]
    if type(load_n) not in (int, float) or not math.isfinite(load_n) or not low <= load_n <= high:
        raise ValueError(f"Choose a load between {low} and {high} N.")
    return (first if load_n < high else last), load_n


def interpolated_cases(load_n):
    (low, first), (high, last) = load_endpoints()
    by_case = engineering.inputs["profiles"]
    limits = ("displacement_limit_mm", "stress_limit_mpa", "frequency_min_hz", "plastic_strain_limit")
    if any(by_case[first][key] != by_case[last][key] for key in limits):
        raise ValueError("The saved load cases have different acceptance limits.")
    initial, _ = evidence(first)
    final, _ = evidence(last)
    upper = {c["id"]: c for c in final}
    fraction = (load_n - low) / (high - low)
    candidates, checks = [], []
    for a in initial:
        b = upper.get(a["id"])
        if b is None or a["cad_deck_sha256"] != b["cad_deck_sha256"]:
            continue
        static, strength, modal = {}, {}, {}
        for metric in ("displacement_mm", "von_mises_mpa"):
            x, y = (c["static"].get(metric) for c in (a, b))
            if x is not None and y is not None:
                static[metric] = x + (y - x) * fraction
        plastic = [c["strength"].get("plastic_strain") for c in (a, b)]
        if None not in plastic:
            strength["plastic_strain"] = max(plastic)
        if a["modal"].get("frequency_hz") == b["modal"].get("frequency_hz"):
            modal = a["modal"]
        candidate = {**a, "static": static, "strength": strength, "modal": modal}
        candidates.append(candidate)
        for ident, data, metric, limit, minimum in [
            ("STATIC-DISP", static, "displacement_mm", limits[0], False),
            ("STATIC-STRESS", static, "von_mises_mpa", limits[1], False),
            ("MODAL-F1", modal, "frequency_hz", limits[2], True),
            ("STRENGTH-PEEQ", strength, "plastic_strain", limits[3], False),
        ]:
            value, target = data.get(metric), by_case[first][limit]
            outcome = "BLOCKED" if value is None else (
                "PASS" if (value >= target if minimum else value <= target) else "FAIL")
            checks.append({"variant": a["id"], "requirement": ident, "outcome": outcome})
    return candidates, checks


def ranking(profile, preferences, load_n=None, design=None):
    if (not isinstance(preferences, dict) or set(preferences) != set(METRICS)
            or any(type(value) not in (int, float) or not math.isfinite(value)
                   or value < 0 or value > 1e6 for value in preferences.values())):
        raise ValueError("Enter nonnegative, finite mass, performance and cost weights.")
    weights = engineering.weights("performance_first", preferences)
    profile, load_n = resolve_load(profile, load_n)
    estimated = load_n != engineering.inputs["profiles"][profile]["static_n"]
    candidates, checks = interpolated_cases(load_n) if estimated else evidence(profile)
    raw = {case["id"]: case for case in candidates}
    rows = engineering.rank(candidates, checks, weights)
    for row in rows:
        case = raw[row["id"]]
        row.update(thickness_mm=case["thickness_mm"], flange_mm=case["flange_mm"],
                   displacement_mm=case["static"].get("displacement_mm"),
                   stress_mpa=case["static"].get("von_mises_mpa"),
                   frequency_hz=case["modal"].get("frequency_hz"))
    for concept_id, preview_id, name, result in cad_analysis.comparisons(load_n, design):
        ident = preview_id or concept_id
        candidate = {**result, "id": ident, "comparison_only": True}
        if concept_id:
            model = concept_preview.active_concept(concept_id, preview_id)
            candidate.update(manufacturing=model["manufacturing"], mass_kg=model["mass_g"] / 1000)
        good = {
            "STATIC-DISP": result["static"]["displacement_mm"] <= result["limits"]["displacement_limit_mm"],
            "STATIC-STRESS": result["static"]["von_mises_mpa"] <= result["limits"]["stress_limit_mpa"],
            "MODAL-F1": result["modal"]["frequency_hz"] >= result["limits"]["frequency_min_hz"],
            "STRENGTH-PEEQ": result["strength"]["plastic_strain"] <= result["limits"]["plastic_strain_limit"],
        }
        checks = [{"variant": ident, "requirement": key, "outcome": "PASS" if passed else "FAIL"}
                  for key, passed in good.items()]
        row = engineering.rank([candidate], checks, weights)[0]
        row.update(concept_id=concept_id, preview_id=preview_id, name=name, comparison_only=True,
                   displacement_mm=result["static"]["displacement_mm"],
                   stress_mpa=result["static"]["von_mises_mpa"],
                   frequency_hz=result["modal"]["frequency_hz"], fixture=result["fixture"])
        rows.append(row)
    existing = {row["id"] for row in rows}
    concepts = concept_preview.catalog()["concepts"]
    if design and design.get("concept_id") and design.get("preview_id"):
        concepts.append({**concept_preview.active_concept(design["concept_id"], design["preview_id"]),
                         "preview_id": design["preview_id"]})
    for model in concepts:
        preview_id = model.get("preview_id")
        ident = preview_id or model["id"]
        if ident in existing:
            continue
        candidate = {"id": ident, "comparison_only": True, "mass_kg": model["mass_g"] / 1000,
                     "manufacturing": model["manufacturing"]}
        row = engineering.rank([candidate], [{"variant": ident, "requirement": "Solve at selected demo load",
                                               "outcome": "PENDING"}], weights)[0]
        row.update(concept_id=model["id"], preview_id=preview_id, name=model["name"], comparison_only=True,
                   analysis_pending=True)
        rows.append(row)
    rows.sort(key=lambda row: (-row.get("score", -1), row["id"]))
    return {"profile": profile, "load_n": load_n, "estimated": estimated,
            "weights": weights, "variants": rows}


def artifact_list(job_id=None):
    prefix = f"/files/{job_id}" if job_id else "/files/base"
    artifacts = [{"label": label, "url": f"{prefix}/{name}"} for name, (label, _) in ASSETS.items()]
    if job_id is None and (OUT / "upstream_working_load.json").is_file():
        artifacts.append({"label": "Upstream working-load verification", "url": "/files/base/workingload"})
    if job_id is None and (OUT / "upstream_dvp_results.json").is_file():
        artifacts.append({"label": "Upstream DVP solver reports", "url": "/files/base/dvpresults"})
    return artifacts


def package(ident, candidate):
    folder = OUT / "web_jobs" / ident
    try:
        folder.mkdir(parents=True)
        engineering.write_json(folder / "candidate.json", candidate)
        forming = engineering.forming(candidate)
        engineering.write_json(folder / "M11_DfM.json", forming)
        write_dxf(folder / "M11_flat_pattern.dxf", [(0, 0)], *forming["blank_mm"],
                  forming["hole_centres_mm"], forming["diameter_mm"], forming["bend_reference_mm"])
        tolerance = engineering.tolerance(engineering.shop["hole_position_variation_mm"])
        tolerance["sensitivity_larger_position_scatter"] = engineering.tolerance(0.5)
        engineering.write_json(folder / "M13_tolerance.json", tolerance)
        freecad = os.environ.get("VAIPER_FREECAD_PYTHON", "C:/Program Files/FreeCAD 26.3/bin/python.exe")
        drawing = os.environ.get("VAIPER_DRAW_PYTHON", sys.executable)
        with (folder / "build.log").open("w", encoding="utf-8") as log:
            for interpreter, script in ((freecad, "build_presentation_assembly.py"),
                                        (drawing, "draw_presentation.py")):
                subprocess.run([interpreter, str(ROOT / script), str(folder)], cwd=ROOT, check=True,
                               stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=120)
        if not all((folder / name).is_file() for _, name in ASSETS.values()):
            raise RuntimeError("Expected package files were absent.")
    except (OSError, RuntimeError, subprocess.SubprocessError):
        with JOB_LOCK:
            JOBS[ident].update(status="failed", error="Package generation failed. Check build.log in the job folder.",
                               log=f"/files/{ident}/log")
    else:
        with JOB_LOCK:
            JOBS[ident].update(status="ready", artifacts=artifact_list(ident))


def start_package(profile, preferences, variant=None):
    ranked = ranking(profile, preferences)
    feasible = [r for r in ranked["variants"] if "score" in r and not r.get("comparison_only")]
    if variant is None:
        variant = feasible[0]["id"] if feasible else None
    if not any(row["id"] == variant for row in feasible):
        raise ValueError("The chosen variant must pass the demo constraints.")
    candidates, _ = evidence(profile)
    candidate = next(c for c in candidates if c["id"] == variant)
    candidate = {**candidate, "preference_weights": ranked["weights"]}
    with JOB_LOCK:
        if any(job["status"] == "building" for job in JOBS.values()):
            raise ValueError("A draft package is already building. Wait for it to finish.")
        ident = uuid4().hex
        job = {"id": ident, "status": "building", "profile": profile, "variant": variant}
        JOBS[ident] = job
        reply = dict(job)
    POOL.submit(package, ident, candidate)
    return reply


def get_job(ident):
    with JOB_LOCK:
        job = JOBS.get(ident)
        if job:
            return dict(job)
    # Jobs built by a different process (including MCP) share the artifact directory.
    if isinstance(ident, str) and re.fullmatch(r"[0-9a-f]{32}", ident):
        folder = OUT / "web_jobs" / ident
        if (folder / "candidate.json").is_file() and all(
                (folder / name).is_file() for _, name in ASSETS.values()):
            candidate = json_from(folder / "candidate.json")
            return {"id": ident, "status": "ready", "profile": candidate["profile"],
                    "variant": candidate["id"], "artifacts": artifact_list(ident)}
    raise ValueError("Unknown package job.")


def tool(name, description, properties):
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": properties,
                           "required": list(properties), "additionalProperties": False}}


PROFILE = {"type": "string", "enum": ["reference", "alternate"]}
WEIGHT = {"type": "number"}
VARIANT = {"type": ["string", "null"]}
TOOLS = [
    tool("inspect_results", "Read verified simulation evidence and acceptance checks. Null variant returns all variants.",
         {"profile": PROFILE, "variant": VARIANT}),
    tool("set_weights", "Apply user-requested design preference weights to the workspace and re-rank saved results.",
         {"profile": PROFILE, **{key: WEIGHT for key in METRICS}}),
    tool("edit_bracket_dimensions", "Change the active bracket CAD dimensions in mm. Leave dimensions the engineer did not request as null. Width changes adjust hole count at the existing diameter and pitch.",
         {key: {"type": ["integer" if key == "holes_per_row" else "number", "null"]}
          for key in geometry_preview.DIMENSIONS}),
    tool("edit_concept_dimensions", "Edit the selected imported CAD concept. Use only requested editable fields in mm.",
         {key: {"type": ["number", "null"]} for key in concept_preview.LABELS}),
    tool("run_cad_analysis", "Queue analysis using the active CAD revision at the chosen demo load.",
         {"load_n": {"type": "number"}}),
    tool("get_artifacts", "List the reference draft package and requirements evidence.", {}),
    tool("inspect_package", "Read forming, assembly and tolerance evidence. Use null for the reference draft package.",
         {"job_id": {"type": ["string", "null"]}}),
    tool("build_draft_package", "Generate a draft CAD and drawing package when requested. Null variant uses top feasible design.",
         {"profile": PROFILE, "variant": VARIANT}),
    tool("get_package_status", "Check a previously started package job.", {"job_id": {"type": "string"}}),
]
INSTRUCTIONS = """You assist an engineer reviewing VAIPER M8–M13. Distinguish demo simulations from upstream DVP pilots.
Use tools for numerical claims, weights, artifact links, and package status. Never claim a new simulation
ran or a design was released. State which profile and candidate your answer refers to. Intermediate slider loads are static estimates between saved runs. Use the saved endpoint profiles for verified evidence and draft package generation. If a package is requested at an intermediate load, ask which endpoint the engineer wants to use. A draft package
uses saved calculations for one feasible candidate and runs the local CAD preparation workflow.
Change weights, edit CAD, or start a package only when requested. Use edit_concept_dimensions for imported concepts and edit_bracket_dimensions for the primary bracket. The edited CAD is a geometry preview and has not been simulated. Always label a building job as building.
Compare weights within the primary-variant or seat-riser group. For seat-riser designs, use the manufacturing evidence and INR-per-foot cost fields. Demo load cases do not establish project DVP acceptance.
Use relative artifact links supplied by tools. Explain constraints in plain language. Keep answers brief."""


def perform(name, params, state, actions):
    if name == "inspect_results":
        variants, checks = evidence(params["profile"])
        selection = params["variant"]
        if selection is not None:
            variants = [c for c in variants if c["id"] == selection]
            checks = [r for r in checks if r["variant"] == selection]
            if not variants:
                raise ValueError("Unknown variant.")
        return {"profile": params["profile"], "variants": [
            {"id": c["id"], "mass_kg": c["mass_kg"], "static": c["static"],
             "first_mode_hz": c["modal"].get("frequency_hz"),
             "plastic_strain": c["strength"].get("plastic_strain")} for c in variants],
            "checks": checks, "traceability_url": "/files/base/rtm"}
    if name == "set_weights":
        profile = params["profile"]
        weights = {key: params[key] for key in METRICS}
        load_n = state["load_n"] if profile == state["profile"] else None
        result = ranking(profile, weights, load_n, state["design"])
        state.update({key: result[key] for key in ("profile", "load_n", "estimated", "weights")})
        actions.append({"type": "ranking", **state})
        return result
    if name == "edit_concept_dimensions":
        design = state["design"]
        preview = concept_preview.edit_concept(design.get("concept_id"),
            {key: value for key, value in params.items() if value is not None}, design.get("preview_id"))
        design.update(preview_id=preview["id"], parameters=preview["parameters"])
        actions.append({"type": "concept", **preview})
        return preview
    if name == "edit_bracket_dimensions":
        design = state["design"]
        preview = geometry_preview.edit_preview(
            {key: val for key, val in params.items() if val is not None},
            design["variant_id"], design["preview_id"])
        design.update(preview_id=preview["id"], dimensions_mm=preview["dimensions"])
        actions.append({"type": "geometry", **preview})
        return preview
    if name == "run_cad_analysis":
        design = state["design"]
        job = cad_analysis.start(params["load_n"], design.get("concept_id"), design.get("preview_id"))
        actions.append({"type": "analysis", **job})
        return job
    if name == "get_artifacts":
        return artifact_list() + [{"label": "Requirements traceability", "url": "/files/base/rtm"}]
    if name == "inspect_package":
        ident = params["job_id"]
        if ident is not None:
            job = get_job(ident)
            if job["status"] != "ready":
                return job
        folder = OUT / "web_jobs" / ident if ident else BASE_PACKAGE
        prefix = f"/files/{ident}" if ident else "/files/base"
        return {"variant": json_from(folder / "candidate.json")["id"],
                "reports": {kind: {"evidence": json_from(folder / ASSETS[kind][1]),
                                   "url": f"{prefix}/{kind}"} for kind in ("dfm", "dfa", "tolerance")}}
    if name == "build_draft_package":
        if state["estimated"] and params["profile"] == state["profile"]:
            raise ValueError("Select a verified endpoint load before building a package.")
        job = start_package(params["profile"], state["weights"], params["variant"])
        actions.append({"type": "package", **job})
        return job
    if name == "get_package_status":
        return get_job(params["job_id"])
    raise ValueError("Unknown engineering tool.")


def openai_request(body):
    request = Request("https://api.openai.com/v1/responses",
                      data=json.dumps(body).encode(), method="POST",
                      headers={"Content-Type": "application/json",
                               "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]})
    try:
        with urlopen(request, timeout=65) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise RuntimeError("OpenAI rejected the key or model access. Check the server configuration.") from exc
        if exc.code == 429:
            raise RuntimeError("The OpenAI project reached a quota or rate limit.") from exc
        raise RuntimeError(f"OpenAI returned HTTP {exc.code}.") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError("Could not reach the OpenAI API from this server.") from exc


def chat(body, send=openai_request, use_codex=False):
    history = body["messages"]
    if not isinstance(history, list) or not history or len(history) > 20:
        raise ValueError("Send a conversation with up to 20 messages.")
    if any(not isinstance(msg, dict) or msg.get("role") not in ("user", "assistant")
           or not isinstance(msg.get("content"), str) or not 0 < len(msg["content"].strip()) <= 4000
           for msg in history) or history[-1]["role"] != "user":
        raise ValueError("Send a valid user message of up to 4,000 characters.")
    current = ranking(body.get("profile"), body["weights"], body.get("load_n"))
    state = {key: current[key] for key in ("profile", "load_n", "estimated", "weights")}
    design = body.get("design") or {}
    if not isinstance(design, dict):
        raise ValueError("Invalid active bracket.")
    variant_id, preview_id = design.get("variant_id"), design.get("preview_id")
    concept_id = design.get("concept_id")
    if concept_id:
        concept = concept_preview.active_concept(concept_id, preview_id)
        state["design"] = {"concept_id": concept_id, "preview_id": preview_id,
                           "parameters": concept["parameters"], "editable_fields": concept["editable_fields"]}
    else:
        state["design"] = {"variant_id": variant_id, "preview_id": preview_id,
                           "dimensions_mm": geometry_preview.base_dimensions(variant_id, preview_id)}
    if use_codex:
        return vaiper_codex_chat.chat(history, state, MODEL, engineering.inputs["preferences"], APP_PORT)
    actions = []
    context = [{"role": "developer", "content": f"Current workspace: {json.dumps(state)}. Preference presets: {json.dumps(engineering.inputs['preferences'])}."}]
    context += [{"role": m["role"], "content": m["content"]} for m in history]
    for _ in range(6):
        response = send({"model": MODEL, "instructions": INSTRUCTIONS, "input": context, "tools": TOOLS,
                         "parallel_tool_calls": False, "reasoning": {"effort": "low"},
                         "max_output_tokens": 2000, "store": False, "include": ["reasoning.encrypted_content"]})
        items = response.get("output", [])
        calls = [item for item in items if item["type"] == "function_call"]
        if not calls:
            answer = "\n".join(piece.get("text") or piece.get("refusal", "")
                               for item in items if item["type"] == "message"
                               for piece in item.get("content", []))
            if answer:
                return {"answer": answer, "actions": actions}
            break
        context.extend(items)
        for call in calls:
            try:
                result = perform(call["name"], json.loads(call["arguments"]), state, actions)
            except (ValueError, KeyError, TypeError) as exc:
                result = {"error": str(exc)}
            context.append({"type": "function_call_output", "call_id": call["call_id"],
                            "output": json.dumps(result, ensure_ascii=False)})
    return {"answer": "The assistant did not return a complete answer. Check the workspace for any completed actions.",
            "actions": actions}


class Handler(BaseHTTPRequestHandler):
    def response(self, body, kind, status=200, filename=None, content_encoding=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        if content_encoding:
            self.send_header("Content-Encoding", content_encoding)
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, value, status=200):
        self.response(json.dumps(value, allow_nan=False).encode(), "application/json; charset=utf-8", status)

    def local_origin(self):
        port = self.server.server_port
        host = self.headers.get("Host")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        return self.headers.get("Origin") in (None, f"http://{host}")

    def do_GET(self):
        if not self.local_origin():
            return self.json_response({"error": "Use the local VAIPER address."}, 403)
        path = urlsplit(self.path).path
        page = {"/": "index.html", "/style.css": "style.css", "/app.js": "app.js"}.get(path)
        if page:
            return self.response((WEB / page).read_bytes(), mimetypes.guess_type(page)[0])
        viewer_assets = {
            "/bracket-viewer.js": WEB / "bracket-viewer.js",
            **{f"/vendor/three/{name}": WEB / "vendor" / "three" / name
               for name in ("three.module.min.js", "three.core.min.js", "OrbitControls.js", "STLLoader.js")},
        }
        if path == "/api/concepts":
            return self.json_response(concept_preview.catalog())
        project_asset = re.fullmatch(r"/api/dvp-viewer/(mesh|[A-Z][A-Z0-9_]+/(?:setup|field|mode/[1-9][0-9]{0,2}))", path)
        if project_asset:
            folder = OUT / "upstream_viewer"
            selection = project_asset[1]
            if selection == "mesh":
                asset = folder / "mesh.json.gz"
            else:
                case_id, kind = selection.split("/", 1)
                register = upstream_dvp_evidence()
                case = next((row for row in (register or {}).get("cases", []) if row["load_case_id"] == case_id), {})
                report = case.get("result")
                setup_path = folder / f"{case_id}-setup.json.gz"
                if not report or not setup_path.is_file():
                    return self.json_response({"error": "No saved project solver setup for this case."}, 404)
                setup = json.loads(gzip.decompress(setup_path.read_bytes()))
                mesh_name = f"{register['concept_id']}_mesh.inp"
                if (setup["deck_sha256"] != report["corrected_deck_sha256"]
                        or setup["dvp_sha256"] != register["dvp_sha256"]
                        or setup["mesh_sha256"] != register["mesh_input_sha256"][mesh_name]):
                    return self.json_response({"error": "Viewer evidence needs to be regenerated for this case."}, 409)
                asset = setup_path if kind == "setup" else folder / f"{case_id}.json.gz"
                if kind == "field" and setup["field_load_factor"] is None:
                    return self.json_response({"error": "No saved static stress or displacement field."}, 404)
                if kind.startswith("mode/"):
                    number = int(kind.split("/", 1)[1])
                    if case_id != "PER_MODAL" or not any(row["mode"] == number for row in setup.get("modes", [])):
                        return self.json_response({"error": "No saved shape for this mode."}, 404)
                    asset = folder / f"PER_MODAL-mode-{number}.json.gz"
            if asset.is_file():
                return self.response(asset.read_bytes(), "application/json", content_encoding="gzip")
            return self.json_response({"error": "Viewer evidence file is missing."}, 404)
        concept = re.fullmatch(r"/concepts/(flanged-l|gusseted-l|ribbed-hat|u-channel)\.(step|stl)", path)
        if concept:
            target = WEB / "concepts" / (concept[1] + "." + concept[2])
            if target.is_file():
                if concept[2] == "step":
                    return self.response(target.read_bytes(), "application/step", filename=target.name)
                return self.response(target.read_bytes(), "model/stl")
        model = re.fullmatch(r"/models/([a-zA-Z0-9_]+)\.stl", path)
        if model and any(row["id"] == model[1] for row in engineering.inputs["variants"]):
            target = WEB / "models" / (model[1] + ".stl")
            if target.is_file():
                return self.response(target.read_bytes(), "model/stl")
        asset = viewer_assets.get(path)
        if asset and asset.is_file():
            return self.response(asset.read_bytes(), "text/javascript; charset=utf-8")
        custom = re.fullmatch(r"/geometry/([0-9a-f]{24})/([a-z.]+)", path)
        if custom:
            asset = geometry_preview.get_asset(custom[1], custom[2])
            if asset:
                filename = None if custom[2] == "bracket.stl" else asset.name
                return self.response(asset.read_bytes(), geometry_preview.ASSETS[custom[2]], filename=filename)
        if path == "/api/workspace":
            return self.json_response({
                "profiles": engineering.inputs["profiles"], "preferences": engineering.inputs["preferences"],
                "geometry": engineering.geometry,
                "ranking": ranking(DEFAULT, engineering.inputs["preferences"]["performance_first"]),
                "chat_ready": CODEX_READY or bool(os.getenv("OPENAI_API_KEY")), "model": MODEL,
                "chat_provider": "codex_mcp" if CODEX_READY else "openai_api" if os.getenv("OPENAI_API_KEY") else None,
                "artifacts": artifact_list() + [{"label": "Requirements traceability", "url": "/files/base/rtm"}],
                "upstream_dvp": upstream_dvp_evidence(),
            })
        analysis = re.fullmatch(r"/api/analysis/([0-9a-f]{32})", path)
        if analysis:
            try:
                return self.json_response(cad_analysis.status(analysis[1]))
            except ValueError:
                return self.json_response({"error": "Unknown analysis job."}, 404)
        analysis_log = re.fullmatch(r"/analysis/([0-9a-f]{32})/log", path)
        if analysis_log:
            try:
                log = cad_analysis.log_file(analysis_log[1])
                if log:
                    return self.response(log.read_bytes(), "text/plain; charset=utf-8")
            except ValueError:
                pass
        job = re.fullmatch(r"/api/jobs/([0-9a-f]{32})", path)
        if job:
            try:
                return self.json_response(get_job(job[1]))
            except ValueError:
                return self.json_response({"error": "Unknown job."}, 404)
        file = re.fullmatch(r"/files/(base|[0-9a-f]{32})/([a-z]+)", path)
        if file:
            folder = BASE_PACKAGE if file[1] == "base" else OUT / "web_jobs" / file[1]
            asset = ASSETS.get(file[2])
            target = (folder / asset[1]) if asset else None
            if file[1] == "base" and file[2] == "rtm":
                target = OUT / "RTM.csv"
            if file[1] == "base" and file[2] == "workingload":
                target = OUT / "upstream_working_load.json"
            if file[1] == "base" and file[2] == "dvpresults":
                target = OUT / "upstream_dvp_results.json"
            if file[1] != "base" and file[2] == "log":
                target = folder / "build.log"
            if target and target.is_file() and target.resolve().is_relative_to(OUT.resolve()):
                kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                inline = file[2] == "drawing"
                return self.response(target.read_bytes(), kind, filename=None if inline else target.name)
        return self.json_response({"error": "Not found."}, 404)

    def do_POST(self):
        if not self.local_origin() or self.headers.get_content_type() != "application/json":
            return self.json_response({"error": "Expected a local JSON request."}, 403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 100_000:
                raise ValueError("Invalid request size.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            if self.path == "/api/surface":
                return self.json_response(result_surface.get_surface(body))
            if self.path == "/api/analysis":
                return self.json_response(cad_analysis.start(body["load_n"], body.get("concept_id"),
                                                              body.get("preview_id")), 202)
            if self.path == "/api/concept":
                return self.json_response(concept_preview.edit_concept(
                    body["concept_id"], body["changes"], body.get("preview_id")))
            if self.path == "/api/geometry":
                if "changes" in body:
                    return self.json_response(geometry_preview.edit_preview(
                        body["changes"], body.get("variant_id"), body.get("preview_id")))
                return self.json_response(geometry_preview.create_preview(body.get("dimensions")))
            if self.path == "/api/rank":
                return self.json_response(ranking(body.get("profile"), body["weights"], body.get("load_n"), body.get("design")))
            if self.path == "/api/package":
                profile, chosen_load = resolve_load(body.get("profile"), body.get("load_n"))
                if chosen_load != engineering.inputs["profiles"][profile]["static_n"]:
                    raise ValueError("Slide to a verified endpoint load before building a draft package.")
                job = start_package(profile, body["weights"], body.get("variant"))
                return self.json_response(job, 202)
            if self.path == "/api/chat":
                if not CODEX_READY and not os.getenv("OPENAI_API_KEY"):
                    return self.json_response({"error": "Sign in to the local Codex client with ChatGPT and restart this server."}, 503)
                return self.json_response(chat(body, use_codex=CODEX_READY))
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            return self.json_response({"error": str(exc)}, 400)
        except RuntimeError as exc:
            return self.json_response({"error": str(exc)}, 502)
        return self.json_response({"error": "Not found."}, 404)


def configure_drawing_python():
    if "VAIPER_DRAW_PYTHON" not in os.environ and os.name == "nt":
        try:
            import reportlab
        except ImportError:
            packages = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "WindowsApps"
            choices = sorted(packages.glob("OpenAI.CodexPrimaryRuntime.*/dependencies/python/python.exe"))
            if choices:
                os.environ["VAIPER_DRAW_PYTHON"] = str(choices[-1])


def main():
    global CODEX_READY, APP_PORT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    configure_drawing_python()
    CODEX_READY = vaiper_codex_chat.signed_in()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        APP_PORT = server.server_port
        print(f"VAIPER workspace http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()

