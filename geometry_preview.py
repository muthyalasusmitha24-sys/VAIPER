"""Validate dimensions and create headless FreeCAD previews for the web app."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock

ROOT = Path(__file__).resolve().parent
PREVIEWS = ROOT / "presentation_run" / "geometry_previews"
DIMENSIONS = ("width_mm", "base_mm", "flange_mm", "thickness_mm", "inside_radius_mm",
              "hole_diameter_mm", "hole_pitch_mm", "hole_height_mm", "base_hole_height_mm", "holes_per_row")
ASSETS = {"bracket.stl": "model/stl", "bracket.step": "application/step",
          "dimensions.json": "application/json"}
BUILD = Lock()


def validate(values):
    if not isinstance(values, dict):
        raise ValueError("Supply bracket dimensions in millimeters.")
    values = {**values}
    values.setdefault("holes_per_row", 2)
    if "hole_height_mm" in values:
        values.setdefault("base_hole_height_mm", values["hole_height_mm"])
    if set(values) != set(DIMENSIONS):
        raise ValueError("Supply the complete set of bracket dimensions in millimeters.")
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in values.values()):
        raise ValueError("All dimensions must be finite positive numbers.")
    d = {key: float(values[key]) for key in DIMENSIONS}
    dia, pitch = d["hole_diameter_mm"], d["hole_pitch_mm"]
    if not d["holes_per_row"].is_integer():
        raise ValueError("Holes per row must be a whole number.")
    count = int(d["holes_per_row"])
    d["holes_per_row"] = count
    tangent = d["inside_radius_mm"] + d["thickness_mm"]
    if (count > 1 and pitch <= dia) or dia + (count - 1) * pitch >= d["width_mm"]:
        raise ValueError("Keep the holes separate and inside the bracket width.")
    for offset, length in (("hole_height_mm", "flange_mm"), ("base_hole_height_mm", "base_mm")):
        if d[offset] - dia/2 <= tangent or d[offset] + dia/2 >= d[length]:
            raise ValueError("Keep each hole between the bend tangent and the end of its leg.")
    return d


def get_asset(ident, filename):
    if not re.fullmatch(r"[a-f0-9]{24}", ident) or filename not in ASSETS:
        return None
    path = PREVIEWS / ident / filename
    return path if path.is_file() and path.resolve().is_relative_to(PREVIEWS.resolve()) else None


def base_dimensions(variant_id=None, preview_id=None):
    if preview_id is not None:
        path = get_asset(preview_id, "dimensions.json") if isinstance(preview_id, str) else None
        if path is None:
            raise ValueError("This edited bracket preview could not be found.")
        return validate(json.loads(path.read_text()))
    spec = json.loads((ROOT / "demo.json").read_text(encoding="utf-8-sig"))
    settings = json.loads((ROOT / "presentation_inputs.json").read_text(encoding="utf-8-sig"))
    name = variant_id if variant_id is not None else settings["variants"][-1]["id"]
    variant = next((row for row in settings["variants"] if row["id"] == name), None)
    if variant is None:
        raise ValueError("This saved bracket variant could not be found.")
    return validate({key: variant[key] if key in variant else spec[key]
                     for key in DIMENSIONS if key in variant or key in spec})


def proportional_dimensions(base, changes):
    if not isinstance(changes, dict) or not changes or not set(changes) <= set(DIMENSIONS):
        raise ValueError("Specify at least one valid bracket dimension to change.")
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in changes.values()):
        raise ValueError("All dimensions must be finite positive numbers.")
    d = {**base, **changes}
    width, pitch, dia = (d[key] for key in ("width_mm", "hole_pitch_mm", "hole_diameter_mm"))
    if "holes_per_row" not in changes and any(
            d[key] != base[key] for key in ("width_mm", "hole_pitch_mm", "hole_diameter_mm")):
        # Round to the nearest count at the existing pitch, then limit it to holes that fit.
        preferred = math.floor(width / pitch + .5)
        capacity = math.ceil((width - dia) / pitch) if pitch > dia else 1
        d["holes_per_row"] = max(1, min(preferred, capacity))
    old_radius, new_radius = base["hole_diameter_mm"] / 2, dia / 2
    old_min = base["inside_radius_mm"] + base["thickness_mm"] + old_radius
    new_min = d["inside_radius_mm"] + d["thickness_mm"] + new_radius
    for offset_key, length_key in (("hole_height_mm", "flange_mm"), ("base_hole_height_mm", "base_mm")):
        if offset_key in changes:
            continue
        old_max = base[length_key] - old_radius
        new_max = d[length_key] - new_radius
        if new_min >= new_max:
            raise ValueError("A leg has no room for the holes at these dimensions.")
        position = (base[offset_key] - old_min) / (old_max - old_min)
        d[offset_key] = round(new_min + position * (new_max - new_min), 6)
    return validate(d)


def edit_preview(changes, variant_id=None, preview_id=None):
    base = base_dimensions(variant_id, preview_id)
    dimensions = proportional_dimensions(base, changes)
    preview = create_preview(dimensions)
    preview["proportional_updates"] = {
        key: dimensions[key] for key in ("holes_per_row", "hole_height_mm", "base_hole_height_mm")
        if key not in changes and not math.isclose(dimensions[key], base[key], abs_tol=1e-6)
    }
    return preview


def create_preview(values):
    dimensions = validate(values)
    encoded = json.dumps(dimensions, sort_keys=True)
    revision = hashlib.sha256(encoded.encode())
    for name in ("build_geometry_preview.py", "bracket_geometry.py"):
        revision.update((ROOT / name).read_bytes())
    ident = revision.hexdigest()[:24]
    destination = PREVIEWS / ident
    with BUILD:
        if not destination.is_dir():
            PREVIEWS.mkdir(parents=True, exist_ok=True)
            freecad = os.environ.get("VAIPER_FREECAD_PYTHON", "C:/Program Files/FreeCAD 26.3/bin/python.exe")
            with TemporaryDirectory(dir=PREVIEWS, prefix="build-") as temp:
                stage = Path(temp) / ident
                stage.mkdir()
                (stage / "dimensions.json").write_text(encoded + "\n", encoding="utf-8")
                command = [freecad, str(ROOT / "build_geometry_preview.py"), str(stage)]
                try:
                    result = subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                                            capture_output=True, timeout=35)
                except (OSError, subprocess.SubprocessError) as exc:
                    raise RuntimeError("FreeCAD could not generate this preview.") from exc
                if result.returncode or not all((stage / name).is_file() for name in ASSETS):
                    raise RuntimeError("FreeCAD could not create a valid bracket from these dimensions.")
                stage.rename(destination)
    prefix = f"/geometry/{ident}"
    return {"id": ident, "dimensions": dimensions, "mesh_url": prefix + "/bracket.stl",
            "step_url": prefix + "/bracket.step", "dimensions_url": prefix + "/dimensions.json"}
