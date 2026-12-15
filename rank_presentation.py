"""Rank checked demo designs and write forming and tolerance evidence."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import random

from vaiper_demo import write_dxf

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "presentation_run"
inputs = json.loads((ROOT / "presentation_inputs.json").read_text(encoding="utf-8-sig"))
geometry = json.loads((ROOT / "demo.json").read_text(encoding="utf-8-sig"))
shop = inputs["shop"]


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def forming(candidate):
    t, h = candidate["thickness_mm"], candidate["flange_mm"]
    width, base = geometry["width_mm"], geometry["base_mm"]
    radius, pitch = geometry["inside_radius_mm"], geometry["hole_pitch_mm"]
    offset, diameter = geometry["hole_height_mm"], geometry["hole_diameter_mm"]
    setback = radius + t
    allowance = math.pi/2 * (radius + shop["k_factor"] * t)
    length = base + h - 2 * setback + allowance
    x = (width-pitch)/2
    hole_centres = [(col, base-offset) for col in (x, width-x)]
    hole_centres += [(col, length-h+offset) for col in (x, width-x)]
    edge = diameter/2
    minimum = shop["minimum_ligament_thickness_multiple"] * t
    checks = {
        "inside_radius": [radius, shop["minimum_radius_thickness_multiple"] * t],
        "flange_straight": [h-setback, shop["min_flange_mm"]],
        "hole_to_side_edge": [x-edge, minimum],
        "hole_to_bend_tangent": [offset-setback-edge, minimum],
        "hole_to_flange_tip": [h-offset-edge, minimum],
        "hole_to_base_tip": [base-offset-edge, minimum],
        "blank_width_margins": [shop["sheet_mm"][0]-width, 0],
        "blank_length_margins": [shop["sheet_mm"][1]-length, 0],
        "planar_tool_access": [min(x, h-offset, offset-setback)-shop["tool_radius_mm"], 0],
    }
    return {"blank_mm": [width, length], "diameter_mm": diameter,
            "hole_centres_mm": hole_centres, "bend_reference_mm": base-setback+allowance/2,
            "bend_allowance_mm": allowance, "checks_mm": [
                {"check": key, "measured": value, "minimum": limit,
                 "outcome": "PASS" if value >= limit else "FAIL"}
                for key, (value, limit) in checks.items()],
            "springback": "Use a bend trial to establish the angle correction.",
            "feature_scope": "Single bend and four holes. No embosses, ribs or reliefs on this demo geometry."}


def weights(name, override):
    amounts = override or inputs["preferences"][name]
    if set(amounts) != {"mass", "performance", "cost"} or any(
            not math.isfinite(v) or v < 0 for v in amounts.values()) or sum(amounts.values()) <= 0:
        raise ValueError("Use finite nonnegative weights for mass, performance and cost.")
    total = sum(amounts.values())
    return {k: v/total for k, v in amounts.items()}


def rank(candidates, checks, effective):
    output = []
    scale = inputs["scoring"]
    for c in candidates:
        failing = [r["requirement"] for r in checks if r["variant"] == c["id"] and r["outcome"] != "PASS"]
        if not c.get("comparison_only"):
            failing += [r["check"] for r in forming(c)["checks_mm"] if r["outcome"] != "PASS"]
        project = c.get("manufacturing")
        row = {"id": c["id"], "mass_kg": c["mass_kg"], "excluded_by": failing}
        if project:
            cost = project["cost"]["total_inr"]
            row.update(manufacturing=project, cost_inr_per_foot=cost)
            basis = project["basis"]
            if basis is None:
                row["excluded_by"].append("Upstream cost and mass limits pending")
                output.append(row)
                continue
            cost_limit = basis["cost_limit_inr"]
            mass_limit = basis["mass_limit_g"] / 1000
            if not project["dfm"]:
                failing.append("Upstream manufacturing checks pending")
            elif not project["dfm"]["passed"]:
                failing.extend(project["dfm"]["violations"])
            if cost > cost_limit:
                failing.append(f"Should-cost exceeds INR {cost_limit:g}/foot")
        else:
            cost = shop["fixed_operation_cost"] + c["mass_kg"] * shop["material_cost_per_kg"]
            cost_limit, mass_limit = scale["cost_scale_demo_units"], scale["mass_scale_kg"]
            row["cost_demo_units"] = cost
        if not failing:
            limits = c.get("limits") or inputs["profiles"][c["profile"]]
            utilization = max(c["static"]["displacement_mm"]/limits["displacement_limit_mm"],
                              c["static"]["von_mises_mpa"]/limits["stress_limit_mpa"],
                              limits["frequency_min_hz"]/c["modal"]["frequency_hz"],
                              c["strength"]["plastic_strain"]/limits["plastic_strain_limit"])
            scores = {"mass": 1-c["mass_kg"]/mass_limit,
                      "cost": 1-cost/cost_limit,
                      "performance": (1-utilization)/scale["performance_slack"]}
            scores = {metric: min(1, max(0, value)) for metric, value in scores.items()}
            contribution = {metric: scores[metric]*effective[metric] for metric in scores}
            row.update(score=sum(contribution.values()), normalized=scores, contributions=contribution)
        output.append(row)
    return sorted(output, key=lambda row: (-row.get("score", -1), row["id"]))


def surrogate(candidates):
    """Local inverse-distance model, validated by leaving out each measured point."""
    domain = (max(c["thickness_mm"] for c in candidates)-min(c["thickness_mm"] for c in candidates),
              max(c["flange_mm"] for c in candidates)-min(c["flange_mm"] for c in candidates))
    cases = [c for c in candidates if "displacement_mm" in c["static"]]
    errors = []
    for target in cases:
        neighbors = [c for c in cases if c["id"] != target["id"]]
        kernel = [1/(((c["thickness_mm"]-target["thickness_mm"])/domain[0])**2
                     + ((c["flange_mm"]-target["flange_mm"])/domain[1])**2) for c in neighbors]
        predicted = sum(w*c["static"]["displacement_mm"] for w, c in zip(kernel, neighbors))/sum(kernel)
        observed = target["static"]["displacement_mm"]
        errors.append({"id": target["id"], "predicted_mm": predicted, "actual_mm": observed,
                       "absolute_error_mm": abs(predicted-observed)})
    return {"method": "Inverse squared distance on thickness and flange height",
            "domain_range_mm": domain, "validation": "Leave one variant out",
            "training_points": [{"thickness_mm": c["thickness_mm"], "flange_mm": c["flange_mm"],
                                 "displacement_mm": c["static"]["displacement_mm"]} for c in cases],
            "mae_mm": sum(row["absolute_error_mm"] for row in errors)/len(errors),
            "max_error_mm": max(row["absolute_error_mm"] for row in errors), "held_out": errors,
            "use": "Demonstration only. Ranking and feasibility use actual solver outputs."}


def tolerance(variation):
    rng = random.Random(42)
    trials = 100_000
    clearance = (geometry["hole_diameter_mm"]-shop["bolt_diameter_mm"])/2
    passes = 0
    for _ in range(trials):
        offsets = [math.hypot(*(rng.uniform(-variation, variation)-rng.uniform(-variation, variation)
                               for _ in range(2))) for _ in range(4)]
        passes += max(offsets) <= clearance
    fraction = passes/trials
    z = 1.96
    denom = 1+z*z/trials
    center = (fraction+z*z/(2*trials))/denom
    half = z*math.sqrt(fraction*(1-fraction)/trials+z*z/(4*trials**2))/denom
    return {"trials": trials, "seed": 42, "fraction": fraction, "wilson_95": [center-half, center+half],
            "radial_clearance_mm": clearance,
            "uniform_variation_mm_per_axis_per_part": variation,
            "alignment": "Fixed at nominal. Four independent hole pairs, fixed nominal diameters."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=inputs["profiles"], default="reference")
    parser.add_argument("--preset", choices=inputs["preferences"], default="performance_first")
    parser.add_argument("--weights", nargs=3, type=float, metavar=("MASS", "PERFORMANCE", "COST"))
    args = parser.parse_args()
    override = dict(zip(("mass", "performance", "cost"), args.weights)) if args.weights else None
    effective = weights(args.preset, override)
    cases = [c for c in json.loads((OUT/"results.json").read_text()) if c["profile"] == args.profile]
    with (OUT/"RTM.csv").open(newline="") as file:
        checks = [r for r in csv.DictReader(file) if r["profile"] == args.profile]
    ranked = rank(cases, checks, effective)
    label = args.preset if override is None else "custom"
    folder = OUT/"decisions"/args.profile/label
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder/"ranking.json", {"profile": args.profile, "weights": effective, "variants": ranked})
    write_json(folder/"surrogate.json", surrogate(cases))
    if "score" not in ranked[0]:
        raise RuntimeError(f"No feasible demo candidate. See {folder/'ranking.json'}")
    selected = next(c for c in cases if c["id"] == ranked[0]["id"])
    selected["inputs_sha256"] = hashlib.sha256((ROOT/"presentation_inputs.json").read_bytes()).hexdigest()
    write_json(folder/"candidate.json", selected)
    rule = forming(selected)
    write_json(folder/"M11_DfM.json", rule)
    write_dxf(folder/"M11_flat_pattern.dxf", [(0, 0)], *rule["blank_mm"], rule["hole_centres_mm"],
              rule["diameter_mm"], rule["bend_reference_mm"])
    tolerance_report = tolerance(shop["hole_position_variation_mm"])
    tolerance_report["sensitivity_larger_position_scatter"] = tolerance(0.5)
    write_json(folder/"M13_tolerance.json", tolerance_report)
    print(f"{args.profile} {label}: {selected['id']} ({ranked[0]['score']:.3f})")


if __name__ == "__main__":
    main()

