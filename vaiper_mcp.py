"""VAIPER engineering tools over local MCP stdio."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

import serve_vaiper as app
import geometry_preview
import concept_preview
import cad_analysis

mcp = FastMCP("VAIPER", instructions=(
    "Use these local tools for the VAIPER synthetic seat bracket demo. "
    "Inspect saved solver results, rank variants with weights, and generate draft packages. "
    "Loads between 500 and 600 N are estimates. Generate draft packages at a solved endpoint "
    "and only when requested. Final engineering approval remains with the engineer."
))
read_only = ToolAnnotations(readOnlyHint=True)
write_draft = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


@mcp.tool(annotations=read_only)
def rank_designs(load_n: float = 500, mass: float = .1,
                 performance: float = .8, cost: float = .1) -> dict:
    """Rank demo candidates. Compare scores within each group identified by whether concept_id is present."""
    return app.ranking(None, {"mass": mass, "performance": performance, "cost": cost}, load_n)


@mcp.tool(annotations=read_only)
def inspect_case(load_n: int = 500, variant: str | None = None) -> dict:
    """Read saved solver results and pass/fail checks. Use an endpoint load, 500 or 600 N."""
    profile = solved_profile(load_n)
    return app.perform("inspect_results", {"profile": profile, "variant": variant}, {}, [])


@mcp.tool(annotations=read_only)
def list_artifacts() -> dict:
    """List the existing draft drawing, FreeCAD assembly, STEP, DXF and requirements record."""
    paths = {key: app.BASE_PACKAGE / filename for key, (_, filename) in app.ASSETS.items()}
    paths.update(workingload=app.OUT / "upstream_working_load.json",
                 dvpresults=app.OUT / "upstream_dvp_results.json")
    return {"artifacts": [{**item, "path": str(paths[item["url"].rsplit("/", 1)[1]])}
                          for item in app.artifact_list()],
            "requirements": str(app.OUT / "RTM.csv")}


@mcp.tool(annotations=read_only)
def inspect_upstream_case(case_id: str) -> dict:
    """Inspect an upstream DVP case such as PER_WORK or LC4 and its saved project evidence."""
    register = app.upstream_dvp_evidence()
    case = next((case for case in (register or {}).get("cases", []) if case["load_case_id"] == case_id), None)
    if case is None:
        raise ValueError("Choose a case from Engineering evidence → Upstream verification cases.")
    return {"concept_id": register["concept_id"], "document_id": register["document_id"],
            "case": case, "evidence_url": "/files/base/dvpresults"}


@mcp.tool(annotations=read_only)
def inspect_package(job_id: str | None = None) -> dict:
    """Read forming, joining and tolerance reports. Omit job_id for the baseline draft package."""
    if job_id is None:
        return app.perform("inspect_package", {"job_id": None}, {}, [])
    validate_job_id(job_id)
    job = app.get_job(job_id)
    if job["status"] != "ready":
        return job
    folder = app.OUT / "web_jobs" / job_id
    return {"variant": job["variant"], "reports": {
        kind: {"evidence": app.json_from(folder / app.ASSETS[kind][1]), "url": f"/files/{job_id}/{kind}"}
        for kind in ("dfm", "dfa", "tolerance")}}


def solved_profile(load_n):
    profile, load = app.resolve_load(None, load_n)
    if app.engineering.inputs["profiles"][profile]["static_n"] != load:
        raise ValueError("Choose a solved endpoint load before requesting saved evidence or building a package.")
    return profile


def validate_job_id(job_id):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ValueError("Invalid package ID.")


def local_app_json(port, path, body=None):
    request = Request(f"http://127.0.0.1:{port}{path}",
                      data=json.dumps(body).encode() if body is not None else None,
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=45) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ValueError(json.load(exc).get("error", "The local VAIPER request failed.")) from exc


def request_package(port, body=None, job_id=None):
    path = "/api/package" if job_id is None else "/api/jobs/" + job_id
    return local_app_json(port, path, body)


@mcp.tool(annotations=write_draft)
async def edit_bracket_dimensions(
    variant_id: str | None = None, preview_id: str | None = None,
    width_mm: float | None = None, base_mm: float | None = None,
    flange_mm: float | None = None, thickness_mm: float | None = None,
    inside_radius_mm: float | None = None, hole_diameter_mm: float | None = None,
    hole_pitch_mm: float | None = None, hole_height_mm: float | None = None,
    base_hole_height_mm: float | None = None, holes_per_row: int | None = None,
) -> dict:
    """Edit the active bracket and export a new 3D preview and STEP file. Pass the active preview_id when present, otherwise the saved variant_id. Use millimeters. Pass only requested changes. Width changes add or remove centered holes per row at the existing diameter and pitch. Supply an explicit count, diameter or pitch only when requested. The two offsets from the outside bend corner are hole_height_mm on the flange and base_hole_height_mm on the base. This tool does not run CAE."""
    values = locals()
    changes = {key: values[key] for key in geometry_preview.DIMENSIONS if values[key] is not None}
    port = os.getenv("VAIPER_MCP_LOCAL_PORT")
    if port is not None:
        return await asyncio.to_thread(local_app_json, int(port), "/api/geometry",
                                       {"changes": changes, "variant_id": variant_id, "preview_id": preview_id})
    return await asyncio.to_thread(geometry_preview.edit_preview, changes, variant_id, preview_id)


@mcp.tool(annotations=write_draft)
async def edit_concept_dimensions(concept_id: str, changes: dict[str, float], preview_id: str | None = None) -> dict:
    """Rebuild the selected imported CAD concept. Use its current preview ID and only requested editable fields in mm. Width is base_width_mm. Height is height_mm. This generates a CAD preview and STEP without solving."""
    port = os.getenv("VAIPER_MCP_LOCAL_PORT")
    if port is not None:
        return await asyncio.to_thread(local_app_json, int(port), "/api/concept",
            {"concept_id": concept_id, "changes": changes, "preview_id": preview_id})
    return await asyncio.to_thread(concept_preview.edit_concept, concept_id, changes, preview_id)


@mcp.tool(annotations=write_draft)
async def run_cad_analysis(load_n: float, concept_id: str | None = None, preview_id: str | None = None) -> dict:
    """Queue static, modal and nonlinear CalculiX cases. Pass the current concept ID and preview ID (if edited), or an edited primary bracket preview ID. The web app polls the queued job."""
    port = os.getenv("VAIPER_MCP_LOCAL_PORT")
    if not port:
        raise ValueError("Start a CAD analysis from the VAIPER app chat to track its background job.")
    return await asyncio.to_thread(local_app_json, int(port), "/api/analysis",
        {"load_n": load_n, "concept_id": concept_id, "preview_id": preview_id})


@mcp.tool(annotations=write_draft)
async def build_draft_package(load_n: int = 500, mass: float = .1, performance: float = .8,
                              cost: float = .1, variant: str | None = None) -> dict:
    """Generate a new draft CAD package for an eligible variant at 500 or 600 N. Waits for completion."""
    profile = solved_profile(load_n)
    weights = {"mass": mass, "performance": performance, "cost": cost}
    port = os.getenv("VAIPER_MCP_LOCAL_PORT")
    if port:
        port = int(port)
        if not 1024 <= port <= 65535:
            raise ValueError("Invalid local VAIPER port.")
        job = await asyncio.to_thread(request_package, port, {"profile": profile, "weights": weights, "variant": variant})
        for _ in range(150):
            if job["status"] != "building":
                break
            await asyncio.sleep(1)
            job = await asyncio.to_thread(request_package, port, job_id=job["id"])
    else:
        job = app.start_package(profile, weights, variant)
        while job["status"] == "building":
            await asyncio.sleep(.3)
            job = app.get_job(job["id"])

    return {**job, "path": str(app.OUT / "web_jobs" / job["id"])}


if __name__ == "__main__":
    # Keep stdout reserved for JSON-RPC frames.
    with contextlib.redirect_stdout(sys.stderr):
        app.configure_drawing_python()
    mcp.run(transport="stdio")
