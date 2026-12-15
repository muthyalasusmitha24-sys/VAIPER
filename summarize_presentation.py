"""Summarize the presentation case, with clickable local engineering evidence."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
out = ROOT/"presentation_run"
results = json.loads((out/"results.json").read_text())
with (out/"RTM.csv").open(newline="") as f:
    check_rows = list(csv.DictReader(f))
variant_checks = {}
for row in check_rows:
    variant_checks.setdefault((row["profile"], row["variant"]), []).append(row["outcome"])
rows = []
for case in results:
    sec = case["static"]
    deflection = sec.get("displacement_mm")
    stress = sec.get("von_mises_mpa")
    frequency = case["modal"].get("frequency_hz")
    strain = case["strength"].get("plastic_strain")
    outcomes = variant_checks[(case["profile"], case["id"])]
    status = "BLOCKED" if "BLOCKED" in outcomes else ("FAIL" if "FAIL" in outcomes else "PASS")
    values = [f"{v:.3g}" if v is not None else "-" for v in (deflection, stress, frequency, strain)]
    rows.append("| " + " | ".join([case["profile"], case["id"], *values, status]) + " |")
lines = [
    "# VAIPER seat bracket demonstrator",
    "",
    "This package demonstrates M8–M13 with synthetic geometry, loads, material and mating parts. "
    "The engineer selects any project design and releases its drawing after review.",
    "",
    "## M8–M9 | Simulation and verification",
    "",
    "The demo meshes use quadratic solid elements. The base edge face is fixed and the top edge is pushed "
    "sideways. The reference and alternate loads are 500 N and 600 N, respectively. Strength cases "
    "use geometric nonlinearity and a documented synthetic plastic curve at 650 N and 780 N. "
    "Each passing execution records input deck identity, solver evidence and reaction balance. "
    "A trial mesh with invalid Jacobians is preserved in the logs. That variant was remeshed before scoring.",
    "",
    "| Profile | Variant | Movement (mm) | Equivalent stress (MPa) | First mode (Hz) | Peak plastic strain | CAE outcome |",
    "|---|---|---:|---:|---:|---:|---|",
    *rows, "",
    "See the [mesh and case checks](M08_quality.json) and [requirements traceability matrix](RTM.csv). "
    "The [solver summaries](results.json) include hotspot node coordinates and nonlinear load–displacement points. "
    "Stress can concentrate near the holes, the bend or the idealized restraints, depending on the case. "
    "The hotspot coordinates allow a reviewer to locate the peak on the corresponding model.",
    "",
    "## M10 | Weighted design ranking",
    "",
    "| Profile and preset | Highest-ranked feasible design | Weighted score |",
    "|---|---|---:|",
]
for file in sorted(out.glob("decisions/*/*/ranking.json")):
    ranking = json.loads(file.read_text())
    best = ranking["variants"][0]
    if "score" in best:
        lines.append(f"| [{file.parent.parent.name} / {file.parent.name}]({file.relative_to(out).as_posix()}) | {best['id']} | {best['score']:.3f} |")
package = "decisions/reference/performance_first"
lines += [
    "",
    "Edit the weights in presentation_inputs.json or pass three values with --weights to rank_presentation.py. "
    "Re-ranking reuses the existing simulations. The example fixes hole positions to preserve the mating pattern "
    "and studies thickness and flange height on an unribbed bracket. The small surrogate study is diagnostic. "
    "Candidate scoring uses the verified solver results.",
    "",
    "## M11–M13 | Handoff package",
    "",
    f"- [Flat-pattern DXF]({package}/M11_flat_pattern.dxf) and [forming rules]({package}/M11_DfM.json).",
    f"- [Native assembly]({package}/M12_assembly.FCStd) and [clearance and joining review]({package}/M12_DfA.json).",
    f"- [Draft drawing PDF]({package}/M13_bracket_draft.pdf), [drawing views DXF]({package}/M13_bracket_views.dxf), "
    f"[STEP]({package}/M13_bracket.step), and [sample fit analysis]({package}/M13_tolerance.json).",
    "",
    "The forming review uses the synthetic shop rules and a K-factor unfold for one circular bend. "
    "The assembly uses mating and fastener envelopes. The GD&T and orientation proposals need engineer "
    "and shop review before using them for the actual bracket.",
]
for name, description in (("confirmation", "Refined mesh confirmation"), ("lower_gauge", "Combined lower thickness and yield trial")):
    file = out/"models"/name/"verification.json"
    if file.exists():
        result = json.loads(file.read_text())
        outcome = "passed all demo criteria" if all(result["passes"].values()) else "failed at least one demo criterion"
        lines += ["", f"[{description}]({file.relative_to(out).as_posix()}) {outcome} at the higher load."]
(out/"README.md").write_text("\n".join(lines)+"\n", encoding="utf-8")

configs = json.loads((ROOT/"presentation_inputs.json").read_text(encoding="utf-8-sig"))
profiles = {}
for profile in configs["profiles"]:
    source = out/"decisions"/profile/"performance_first"/"ranking.json"
    ranking = json.loads(source.read_text())["variants"]
    for row in ranking:
        case = next(c for c in results if (c["profile"], c["id"]) == (profile, row["id"]))
        row["displacement_mm"] = case["static"].get("displacement_mm")
        row["frequency_hz"] = case["modal"].get("frequency_hz")
    profiles[profile] = ranking
payload = json.dumps({"preferences": configs["preferences"], "profiles": profiles}).replace("<", "\u003c")
template = (ROOT/"presentation_template.html").read_text(encoding="utf-8-sig")
(out/"index.html").write_text(template.replace("__VAIPER_RESULTS__", payload), encoding="utf-8")

