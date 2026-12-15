"""Serve exact-load static FEA surface data for the active model."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
from threading import Lock

import cad_analysis

ROOT = cad_analysis.ROOT
OUT = ROOT / "presentation_run"
EXPORT = ROOT / "export_result_surface.py"
LOCK = Lock()


def find_result(load_n, variant_id=None, concept_id=None, preview_id=None):
    if type(load_n) not in (int, float) or not math.isfinite(load_n) or not 500 <= load_n <= 600:
        raise ValueError("Choose a demo load between 500 and 600 N.")
    if concept_id or preview_id:
        source, directory, label = cad_analysis.design_files(concept_id, preview_id)
        solved = cad_analysis.read_result(source, directory, load_n)
        return (solved["static"], label) if solved else None
    profile = {500: "reference", 600: "alternate"}.get(load_n)
    if profile is None:
        return None
    rows = json.loads((OUT / "results.json").read_text())
    for row in rows:
        if (row["id"], row["profile"]) == (variant_id, profile):
            return row["static"], variant_id
    return None


def get_surface(body):
    match = find_result(body["load_n"], body.get("variant_id"), body.get("concept_id"), body.get("preview_id"))
    if not match:
        return {"available": False, "message": "No solved stress field at this exact load. Choose a solved load or run analysis."}
    result, label = match
    case = (ROOT / result["evidence"]).resolve()
    deck, frd = case / "case.inp", case / "case.frd"
    if not case.is_relative_to(OUT.resolve()) or not deck.is_file() or not frd.is_file():
        raise RuntimeError("The saved solver field files could not be found.")
    key = hashlib.sha256(EXPORT.read_bytes() + result["deck_sha256"].encode() +
                         str(frd.stat().st_mtime_ns).encode()).hexdigest()[:20]
    cache = case / f"surface-{key}.json"
    with LOCK:
        if not cache.is_file():
            with NamedTemporaryFile(dir=case, suffix=".tmp", delete=False) as file:
                pending = Path(file.name)
            try:
                executable = os.environ.get("VAIPER_FREECAD_PYTHON", "C:/Program Files/FreeCAD 26.3/bin/python.exe")
                command = [executable, str(EXPORT), str(case), str(pending)]
                subprocess.run(command, check=True, cwd=ROOT, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=45)
                pending.replace(cache)
            except (OSError, subprocess.SubprocessError) as exc:
                raise RuntimeError("The saved solver surface could not be extracted.") from exc
            finally:
                pending.unlink(missing_ok=True)
    return {"available": True, "label": label, "load_n": body["load_n"],
            "peak_stress_mpa": result["von_mises_mpa"], "peak_displacement_mm": result["displacement_mm"],
            **json.loads(cache.read_text())}
