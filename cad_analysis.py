"""Queue and collect reproducible CalculiX runs for CAD previews."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
from threading import Lock
from uuid import uuid4

import concept_preview
import geometry_preview

ROOT = geometry_preview.ROOT
OUTPUT = ROOT / "presentation_run" / "cad_analysis"
POOL = ThreadPoolExecutor(max_workers=2)
LOCK = Lock()
JOBS = {}


def design_files(concept_id, preview_id):
    if concept_id:
        model = concept_preview.active_concept(concept_id, preview_id)
        source = (geometry_preview.get_asset(preview_id, "bracket.step") if preview_id
                  else ROOT / "webapp" / "concepts" / (concept_id + ".step"))
        label = model["name"]
    elif preview_id:
        geometry_preview.base_dimensions(preview_id=preview_id)
        source = geometry_preview.get_asset(preview_id, "bracket.step")
        label = "Edited primary bracket"
    else:
        raise ValueError("Choose an imported concept or edit the primary bracket before running a new analysis.")
    if source is None or not source.is_file():
        raise ValueError("The STEP geometry could not be found.")
    directory = OUTPUT / ("edited" if preview_id else "concept") / (preview_id or concept_id)
    return source, directory, label


def start(load_n, concept_id=None, preview_id=None):
    if type(load_n) not in (int, float) or not math.isfinite(load_n) or not 500 <= load_n <= 600:
        raise ValueError("Choose a demo load between 500 and 600 N.")
    source, directory, label = design_files(concept_id, preview_id)
    identity = (str(directory), load_n)
    with LOCK:
        for job in JOBS.values():
            if job["identity"][0] == identity[0] and job["status"] in ("queued", "running"):
                if job["identity"] == identity:
                    return public_job(job)
                raise ValueError("An analysis is already in progress for this CAD revision.")
        if sum(job["status"] in ("queued", "running") for job in JOBS.values()) >= 8:
            raise ValueError("The local analysis queue is full.")
        ident = uuid4().hex
        job = {"id": ident, "identity": identity, "status": "queued", "label": label,
               "concept_id": concept_id, "preview_id": preview_id, "load_n": load_n}
        JOBS[ident] = job
    POOL.submit(execute, ident, source, directory, load_n, concept_id, preview_id)
    return status(ident)


def public_job(job):
    return {key: value for key, value in job.items() if key != "identity"}


def status(ident):
    with LOCK:
        if ident not in JOBS:
            raise ValueError("Unknown analysis job.")
        return public_job(JOBS[ident])


def execute(ident, source, directory, load_n, concept_id, preview_id):
    with LOCK:
        JOBS[ident]["status"] = "running"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        python = os.environ.get("VAIPER_FREECAD_PYTHON", "C:/Program Files/FreeCAD 26.3/bin/python.exe")
        env = os.environ.copy()
        netgen = Path.home() / "AppData/Local/Temp/vaiper-m08-python"
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(netgen), env.get("PYTHONPATH"))))
        command = [python, str(ROOT / "run_cad_case.py"), "--step", str(source),
                   "--out", str(directory), "--load", str(load_n)]
        if concept_id:
            command.append("--concept")
        elif preview_id:
            command.extend(["--dimensions", str(source.with_name("dimensions.json"))])
        with (directory / f"{load_n:g}N.log").open("w", encoding="utf-8") as log:
            subprocess.run(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                           stdout=log, stderr=subprocess.STDOUT, timeout=450, check=True)
        result = read_result(source, directory, load_n)
        if result is None:
            raise RuntimeError("No matching solver output was produced.")
        update = {"status": "ready", "result": result}
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        update = {"status": "failed", "error": "Analysis failed. See the solver log.",
                  "log_url": f"/analysis/{ident}/log"}
    with LOCK:
        JOBS[ident].update(update)


def log_file(ident):
    job = status(ident)
    _, directory, _ = design_files(job["concept_id"], job["preview_id"])
    file = directory / f'{job["load_n"]:g}N.log'
    return file if file.is_file() else None


def read_result(source, directory, load_n):
    file = directory / f"{load_n:g}N.json"
    if file.is_file():
        result = json.loads(file.read_text())
        if result["cad_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest():
            return result
    return None


def comparisons(load_n, active_design=None):
    designs = [(row["id"], None) for row in concept_preview.catalog()["concepts"]]
    if active_design and active_design.get("preview_id"):
        designs.append((active_design.get("concept_id"), active_design["preview_id"]))
    for concept_id, preview_id in designs:
        source, path, name = design_files(concept_id, preview_id)
        result = read_result(source, path, load_n)
        if result:
            yield concept_id, preview_id, name, result
