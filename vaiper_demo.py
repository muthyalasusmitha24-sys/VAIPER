"""Generate review artifacts for a synthetic, single-bend seat bracket."""
import csv
import itertools
import json
import math
import random
from pathlib import Path


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def write_dxf(path, placements, width, length, hole_centers, diameter, bend=None):
    pairs = [(0, "SECTION"), (2, "HEADER"), (9, "$INSUNITS"), (70, 4),
             (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES")]
    for x, y in placements:
        corners = [(x, y), (x + width, y), (x + width, y + length), (x, y + length)]
        lines = list(zip(corners, corners[1:] + corners[:1]))
        if bend is not None:
            lines.append(((x, y + bend), (x + width, y + bend)))
        for index, ((x1, y1), (x2, y2)) in enumerate(lines):
            layer = "BEND_REFERENCE" if index == 4 else "CUT"
            pairs.extend([(0, "LINE"), (8, layer), (10, x1), (20, y1),
                          (11, x2), (21, y2)])
        for hx, hy in hole_centers:
            pairs.extend([(0, "CIRCLE"), (8, "CUT"), (10, x + hx),
                          (20, y + hy), (40, diameter / 2)])
    pairs.extend([(0, "ENDSEC"), (0, "EOF")])
    path.write_text("".join(f"{code}\n{value}\n" for code, value in pairs),
                    encoding="ascii")


def screen(spec, thickness, flange, load_factor=1, yield_factor=1):
    width = spec["width_mm"]
    force = spec["demo_load_n"] * load_factor
    # Gross-section cantilever estimate with an assumed tip load.
    inertia = width * thickness**3 / 12
    stress = force * flange * thickness / (2 * inertia)
    deflection = force * flange**3 / (3 * spec["youngs_modulus_mpa"] * inertia)
    radius = spec["inside_radius_mm"]
    straight = spec["base_mm"] + flange - 2 * (radius + thickness)
    length = straight + math.pi / 2 * (radius + spec["k_factor"] * thickness)
    hole_area = 4 * math.pi * (spec["hole_diameter_mm"] / 2)**2
    mass = (width * length - hole_area) * thickness * spec["density_kg_mm3"]
    return dict(thickness_mm=thickness, flange_mm=flange, mass_kg=mass,
                blank_length_mm=length, stress_mpa=stress, deflection_mm=deflection,
                stress_pass=stress <= spec["yield_mpa"] * yield_factor,
                deflection_pass=deflection <= spec["demo_max_deflection_mm"])


def write_solver_decks(output, spec, flange, thickness):
    # A sharp-corner shell idealization. Each leg uses a regular S4 mesh.
    nodes = []
    nx = 8
    base_rows = 6
    flange_rows = 4
    for row in range(base_rows + flange_rows + 1):
        y = min(row, base_rows) * spec["base_mm"] / base_rows
        z = max(row - base_rows, 0) * flange / flange_rows
        for col in range(nx + 1):
            nodes.append(f"{len(nodes)+1}, {col * spec['width_mm'] / nx:g}, {y:g}, {z:g}")
    elements = []
    for row in range(base_rows + flange_rows):
        for col in range(nx):
            first = row * (nx + 1) + col + 1
            elements.append(f"{len(elements)+1}, {first}, {first+1}, {first+nx+2}, {first+nx+1}")
    tip = range(len(nodes) - nx, len(nodes) + 1)
    fixed = ", ".join(map(str, range(1, nx + 2)))
    common = [
        "*HEADING", "VAIPER synthetic shell model, sharp corner and idealized supports",
        "*NODE", *nodes, "*ELEMENT, TYPE=S4, ELSET=BRACKET", *elements,
        "*MATERIAL, NAME=DEMO_STEEL", "*ELASTIC", f"{spec['youngs_modulus_mpa']}, 0.3",
        "*DENSITY", f"{spec['density_kg_mm3'] / 1000:.9g}",
        "*SHELL SECTION, ELSET=BRACKET, MATERIAL=DEMO_STEEL", str(thickness),
        "*NSET, NSET=FIXED", fixed, "*BOUNDARY", "FIXED, 1, 6"
    ]
    steps = {
        "static": ["*STEP", "*STATIC", "*CLOAD",
                   *(f"{node}, 2, {spec['demo_load_n'] / len(tip):.10g}" for node in tip),
                   "*NODE FILE", "U", "*EL FILE", "S", "*END STEP"],
        "modal": ["*STEP", "*FREQUENCY", "6", "*END STEP"],
    }
    for case, step in steps.items():
        (output / f"M08_{case}.inp").write_text("\n".join(common + step) + "\n")
    return {
        "nodes": len(nodes), "elements": len(elements),
        "max_element_aspect_ratio": max(
            max(dx / dy, dy / dx) for dx, dy in
            [(spec["width_mm"] / nx, spec["base_mm"] / base_rows),
             (spec["width_mm"] / nx, flange / flange_rows)]),
        "omitted_features": ["bend radius", "holes", "bolt joints", "weld nuts"],
        "solver_status": "Generated for review. Solver execution and nonlinear strength case pending.",
    }


def run(spec, output):
    output.mkdir(parents=True, exist_ok=True)
    variants = [screen(spec, t, h) for t, h in
                itertools.product(spec["thicknesses_mm"], spec["flanges_mm"])]
    diameter = spec["hole_diameter_mm"]
    x_margin = (spec["width_mm"] - spec["hole_pitch_mm"]) / 2
    for result in variants:
        t, h = result["thickness_mm"], result["flange_mm"]
        # Perturb thickness and yield strength independently in the conservative direction.
        robust = screen(spec, t * 0.95, h, yield_factor=0.9)
        minimum_ligament = 2 * t
        bend_ligament = spec["hole_height_mm"] - spec["inside_radius_mm"] - t - diameter / 2
        edge_ligament = h - spec["hole_height_mm"] - diameter / 2
        result["dfm_pass"] = min(bend_ligament, edge_ligament, x_margin - diameter / 2) >= minimum_ligament
        result["robust_pass"] = robust["stress_pass"] and robust["deflection_pass"]
    with (output / "M10_tradeoffs.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=variants[0].keys())
        writer.writeheader()
        writer.writerows(variants)
    candidates = [v for v in variants if all(v[key] for key in
                  ("stress_pass", "deflection_pass", "dfm_pass", "robust_pass"))]
    if not candidates:
        raise ValueError("No design passes the demo screening criteria.")
    chosen = min(candidates, key=lambda item: item["mass_kg"])
    t, h = chosen["thickness_mm"], chosen["flange_mm"]
    width, length = spec["width_mm"], chosen["blank_length_mm"]
    radius = spec["inside_radius_mm"]
    setback = radius + t
    allowance = math.pi / 2 * (radius + t * spec["k_factor"])
    bend = spec["base_mm"] - setback + allowance / 2
    hole_height = spec["hole_height_mm"]
    holes = [(x, spec["base_mm"] - hole_height) for x in (x_margin, width-x_margin)]
    holes += [(x, length - h + hole_height) for x in (x_margin, width-x_margin)]
    write_json(output / "M08_model_report.json", write_solver_decks(output, spec, h, t))
    write_json(output / "M09_screening.json", {
        "method": "Linear gross-section cantilever hand calculation",
        "checks": {"DEMO-STRESS": chosen["stress_pass"],
                   "DEMO-DEFLECTION": chosen["deflection_pass"]},
        "result": chosen, "solver_verification": "Pending",
    })
    write_json(output / "M10_selected.json", chosen)
    write_dxf(output / "M11_flat_pattern.dxf", [(0, 0)], width, length, holes, diameter, bend)
    write_json(output / "M11_dfm.json", {
        "bend_allowance_mm": allowance, "bend_deduction_mm": 2 * setback - allowance,
        "minimum_ligament_mm": 2 * t, "flange_bend_ligament_mm": hole_height - setback - diameter / 2,
        "flange_edge_ligament_mm": h - hole_height - diameter / 2,
        "side_edge_ligament_mm": x_margin - diameter / 2,
        "material_formability_and_springback": "Await shop data",
    })
    tool_radius = spec["tool_clearance_radius_mm"]
    write_json(output / "M12_assembly.json", {
        "tool_envelope_radius_mm": tool_radius,
        "minimum_in_plane_flange_clearance_mm": min(x_margin, h - hole_height, hole_height - setback) - tool_radius,
        "sequence": ["Position bracket at floor interface", "Align seat-track interface",
                     "Install fasteners and tighten per approved specification"],
        "open_checks": ["Mating CAD and 3D tool access", "Weld-nut catalog and placement",
                        "Orientation and handedness"],
    })
    rng = random.Random(42)
    tolerance = spec["hole_position_tolerance_mm"]
    radial_clearance = (diameter - spec["mating_bolt_diameter_mm"]) / 2
    trials = 10000
    matched = 0
    for _ in range(trials):
        offsets = [math.hypot(*(rng.uniform(-tolerance, tolerance) -
                               rng.uniform(-tolerance, tolerance) for _ in range(2)))
                   for _ in holes]
        matched += max(offsets) <= radial_clearance
    write_json(output / "M13_tolerance.json", {
        "assumptions": "Fixed assembly alignment and independent uniform per-axis errors on both parts.",
        "trials": trials, "all_holes_fit_fraction": matched / trials,
        "radial_clearance_mm": radial_clearance,
        "registration_and_geometric_tolerances": "Pending actual mating geometry and engineer review",
    })
    (output / "M13_drawing_review.md").write_text(
        f"# Synthetic bracket drawing data\n\n"
        f"- Outside dimensions in mm: {width:g} wide, {spec['base_mm']:g} base, {h:g} flange.\n"
        f"- Thickness {t:g} mm, 90 degree bend, internal radius {radius:g} mm.\n"
        f"- Two diameter {diameter:g} mm holes per leg, pitch {spec['hole_pitch_mm']:g} mm.\n"
        f"- Hole centers {hole_height:g} mm from the virtual outside corner on each leg.\n"
        "- Datum proposal: mounting face primary, first mounting hole secondary, second hole for clocking.\n"
        "- Material, coating, GD&T, special characteristics and release pending approval.\n",
        encoding="utf-8")
    (output / "M14_process_plan.md").write_text(
        "# Draft process plan\n\n"
        "- Prototype: verify material lot, laser cut, deburr, press-brake bend, weld nuts, inspect.\n"
        "- Production concept: blank and pierce, form, restrike, projection-weld nuts, e-coat.\n\n"
        "| Operation | PFMEA failure mode | Effect | Proposed control |\n"
        "|---|---|---|---|\n"
        "| Cutting | Hole pattern shifted | Interface mismatch | Check pitch and edge location on first piece |\n"
        "| Bending | Angle or direction wrong | Poor fit | Check bend orientation and angle against approved drawing |\n"
        "| Welding | Nut misplaced or weak | Fastener cannot engage or hold | Verify nut presence, position and approved weld test |\n\n"
        "Shop work instructions, local-language revision, strip layout and press tonnage await machine, tooling and material data.\n",
        encoding="utf-8")
    sheet_x, sheet_y = spec["sheet_mm"]
    gap = spec["nest_gap_mm"]
    nx = math.floor((sheet_x - gap) / (width + gap))
    ny = math.floor((sheet_y - gap) / (length + gap))
    if min(nx, ny) < 1:
        raise ValueError("The demo blank does not fit the configured sheet and margins.")
    placements = [(gap + i * (width + gap), gap + j * (length + gap))
                  for i, j in itertools.product(range(nx), range(ny))]
    write_dxf(output / "M15_nest_cut_geometry.dxf", placements, width, length, holes, diameter)
    write_json(output / "M15_setup_review.json", {
        "sheet_mm": spec["sheet_mm"], "parts_per_sheet": len(placements),
        "gross_blank_utilization": len(placements) * width * length / (sheet_x * sheet_y),
        "bend_order": ["Single 90-degree bend"], "bend_allowance_mm": allowance,
        "bend_center_from_base_edge_mm": bend,
        "backgauge": "Validate theoretical bend/reference distance against machine convention",
        "collision_check": "Pending machine and tooling geometry",
        "cut_program": "DXF geometry for CAM import; shop postprocessing pending",
    })


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, default=Path("demo.json"))
    parser.add_argument("--out", type=Path, default=Path("demo_output"))
    args = parser.parse_args()
    run(json.loads(args.spec.read_text(encoding="utf-8-sig")), args.out)
