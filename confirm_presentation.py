"""Run full FEA on the refined performance-first candidate and the scatter case."""
import FreeCAD as App

import argparse
import json
import math
from run_presentation_cae import OUT, cfg, run_case

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("case", choices=("confirmation", "lower_gauge"))
which = parser.parse_args().case
profile = cfg["profiles"]["alternate"]
if which == "lower_gauge":
    cfg["material"]["plastic_curve_mpa_strain"] = [
        [0.9*value, strain] for value, strain in cfg["material"]["plastic_curve_mpa_strain"]]
model = OUT / "models" / which
base = (model/"BracketMesh.inp").read_text()
summary = {"variant": "t5p5_h40", "mesh": json.loads((model/"mesh_report.json").read_text()),
           "static_force_n": profile["static_n"], "strength_force_n": profile["strength_n"],
           "thickness_mm": 5.225 if which == "lower_gauge" else 5.5,
           "yield_reference_mpa": cfg["material"]["plastic_curve_mpa_strain"][0][0]}
for kind in ("static", "modal", "strength"):
    print(f"{which}: {kind}", flush=True)
    summary[kind] = run_case({"id": which}, "confirmation", kind, base, profile)
summary["passes"] = {
    "static_deflection": summary["static"]["displacement_mm"] <= profile["displacement_limit_mm"],
    "static_stress": summary["static"]["von_mises_mpa"] <= min(profile["stress_limit_mpa"], summary["yield_reference_mpa"]),
    "first_frequency": summary["modal"]["frequency_hz"] >= profile["frequency_min_hz"],
    "equivalent_plastic_strain": summary["strength"]["plastic_strain"] <= profile["plastic_strain_limit"],
}
(model/"verification.json").write_text(json.dumps(summary, indent=2))
print(summary["passes"])
