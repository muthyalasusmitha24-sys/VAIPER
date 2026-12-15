"""Regenerate a selected upstream seat-riser concept from edited parameters."""
import json
import os
from pathlib import Path
import sys

from build123d import export_stl

source = Path(os.environ["VAIPER_CONCEPT_SOURCE"])
sys.path.insert(0, str(source))
from modules.m4_concepts.templates import _build_flanged_l, _build_hat_with_rib, _build_u_channel
from schemas.pipeline import ConceptParameters

folder = Path(sys.argv[1])
params = ConceptParameters.model_validate_json((folder / "dimensions.json").read_text())
builders = {
    "hat_with_rib": _build_hat_with_rib,
    "flanged_L": _build_flanged_l,
    "gusseted_L": lambda p: _build_flanged_l(p, add_gussets=True),
    "u_channel": _build_u_channel,
}
part, _, _ = builders[params.template_name](params)
shape = part.part
if not shape.is_valid or len(shape.solids()) != 1 or shape.volume <= 0:
    raise ValueError("The edited concept must be one valid solid.")
export_stl(shape, folder / "bracket.stl", tolerance=.075, angular_tolerance=.16)
from build123d import export_step
export_step(shape, folder / "bracket.step")
bounds = shape.bounding_box().size
(folder / "summary.json").write_text(json.dumps({
    "size_mm": [round(v, 2) for v in bounds],
    "mass_g": round(shape.volume * .00785, 1),
}))
