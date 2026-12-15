"""Catalog and editable previews for the upstream bracket families."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import shutil
from tempfile import TemporaryDirectory

import geometry_preview as geometry
import upstream_manufacturing as project

ROOT = geometry.ROOT
CATALOG = ROOT / "webapp" / "concepts" / "catalog.json"
COMMON = ("base_width_mm", "base_length_mm", "height_mm", "thickness_mm",
          "inside_bend_radius_mm", "top_flange_length_mm", "floor_hole_dia_mm", "track_hole_dia_mm")
EXTRAS = {
    "flanged-l": (),
    "gusseted-l": ("side_flange_height_mm",),
    "ribbed-hat": ("rib_depth_mm", "rib_width_mm", "locating_hole_dia_mm"),
    "u-channel": ("locating_hole_dia_mm",),
}
LABELS = {
    "base_width_mm": "Width", "base_length_mm": "Base length", "height_mm": "Height",
    "thickness_mm": "Sheet thickness", "inside_bend_radius_mm": "Inside bend radius",
    "top_flange_length_mm": "Top flange length", "floor_hole_dia_mm": "Floor hole diameter",
    "track_hole_dia_mm": "Track hole diameter", "locating_hole_dia_mm": "Locating hole diameter",
    "side_flange_height_mm": "Side flange height", "rib_depth_mm": "Rib depth", "rib_width_mm": "Rib width",
}


def catalog():
    data = json.loads(CATALOG.read_text(encoding="utf-8-sig"))
    for concept in data["concepts"]:
        concept["editable_fields"] = {key: LABELS[key] for key in COMMON + EXTRAS[concept["id"]]}
        concept["manufacturing"] = project.manufacturing(concept, data.get("manufacturing"))
    return data


def active_concept(concept_id, preview_id=None):
    default = next((item for item in catalog()["concepts"] if item["id"] == concept_id), None)
    if default is None:
        raise ValueError("Select a valid CAD concept.")
    if preview_id is None:
        return default
    path = geometry.get_asset(preview_id, "dimensions.json")
    if not path or not path.with_name("summary.json").is_file():
        raise ValueError("This concept preview could not be found.")
    result = json.loads(path.with_name("summary.json").read_text())
    if result["concept_id"] != concept_id:
        raise ValueError("This preview belongs to a different concept.")
    # Old previews predate manufacturing evidence and regenerated interface tags.
    edited = {**default, "dfm": None, "tagged_regions": [], "step_geometry_sha256": None,
              **result, "parameters": json.loads(path.read_text())}
    edited["manufacturing"] = project.manufacturing(edited, default["manufacturing"]["basis"])
    return edited


def edit_concept(concept_id, changes, preview_id=None):
    concept = active_concept(concept_id, preview_id)
    if not isinstance(changes, dict) or not changes or not set(changes) <= set(concept["editable_fields"]):
        raise ValueError("Choose one or more editable dimensions for the selected concept.")
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in changes.values()):
        raise ValueError("Concept dimensions must be finite positive numbers in millimeters.")
    parameters = {**concept["parameters"], **changes}
    payload = json.dumps(parameters, sort_keys=True)
    worker = ROOT / "build_concept_preview.py"
    fingerprint = hashlib.sha256((concept_id + payload).encode() + worker.read_bytes()).hexdigest()[:24]
    destination = geometry.PREVIEWS / fingerprint
    with geometry.BUILD:
        if not (destination / "summary.json").is_file():
            geometry.PREVIEWS.mkdir(parents=True, exist_ok=True)
            user_temp = Path.home() / "AppData" / "Local" / "Temp"
            runtime = os.environ.get("VAIPER_CONCEPT_PYTHON", str(user_temp / "vaiper-concept-build123d/Scripts/python.exe"))
            source = os.environ.get("VAIPER_CONCEPT_SOURCE", str(user_temp / "vaiper-concept-source-e5b49be"))
            if not Path(runtime).is_file() or not (Path(source) / "modules/m4_concepts/templates.py").is_file():
                raise RuntimeError("The upstream CAD runtime is unavailable. Set VAIPER_CONCEPT_PYTHON and VAIPER_CONCEPT_SOURCE.")
            with TemporaryDirectory(dir=geometry.PREVIEWS, prefix="concept-") as temp:
                stage = Path(temp) / fingerprint
                stage.mkdir()
                (stage / "dimensions.json").write_text(payload, encoding="utf-8")
                try:
                    result = subprocess.run([runtime, str(worker), str(stage)], cwd=source,
                                            env={**os.environ, "VAIPER_CONCEPT_SOURCE": source},
                                            stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
                except (OSError, subprocess.SubprocessError) as exc:
                    raise RuntimeError("The concept CAD generator could not finish.") from exc
                if result.returncode or not all((stage / name).is_file() for name in geometry.ASSETS):
                    raise ValueError("These dimensions did not generate a valid concept. Check flange, bend, and hole clearances.")
                summary_path = stage / "summary.json"
                summary = json.loads(summary_path.read_text())
                summary["concept_id"] = concept_id
                summary["step_geometry_sha256"] = project.step_geometry_sha256(stage / "bracket.step")
                summary_path.write_text(json.dumps(summary), encoding="utf-8")
                destination.mkdir(exist_ok=True)
                for name in geometry.ASSETS:
                    shutil.copyfile(stage / name, destination / name)
                shutil.copyfile(summary_path, destination / "summary.json")
    summary = json.loads((destination / "summary.json").read_text())
    summary["manufacturing"] = project.manufacturing(
        {**summary, "parameters": parameters}, concept["manufacturing"]["basis"])
    prefix = f"/geometry/{fingerprint}"
    return {**summary, "id": fingerprint, "parameters": parameters,
            "mesh_url": prefix + "/bracket.stl", "step_url": prefix + "/bracket.step"}
