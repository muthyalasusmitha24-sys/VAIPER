"""Solve and report supported upstream M8 cases as M9 engineering pilots."""

import FreeCAD

import argparse
import json
import math
from pathlib import Path
import re
import shutil
import subprocess

from run_presentation_cae import read_frd_result, von_mises
from upstream_dvp import NONLINEAR_PILOTS, RUNNABLE_CASES, sha256


CASE_ID = "PER_WORK"
FLOOR_HOLE = "NSET_FLOOR_MOUNT_HOLE"
FLOOR_PAD = "NSET_FLOOR_PAD_BOTTOM"
DIRECT_SUPPORT = "NSET_FLOOR_PAD_DIRECT"
NONLINEAR_PENDING = {
    "LC1": (
        ("Fracture assessment", "The upstream plastic curve does not model fracture."),
        ("Permanent track-face displacement", "The upstream load step does not unload the bracket."),
    ),
    "LC2": (
        ("Fracture assessment", "The upstream plastic curve does not model fracture."),
        ("Anchorage separation", "Rigid couplings cannot predict separation of the joint."),
    ),
    "LC4": (
        ("Fracture assessment", "The upstream plastic curve does not model fracture."),
        ("Bracket yield before joint failure", "The upstream deck uses rigid couplings without joint failure."),
        ("Capacity at 1.2× governing load", "The deck ends at the nominal DVP load."),
    ),
    "LC7": (
        ("Dynamic envelope and fracture", "The upstream deck is a static equivalent without fracture modelling."),
    ),
}


def node_set(text, name):
    match = re.search(rf"(?im)^\*NSET,\s*NSET={name}[ \t]*\n([^*]+)", text)
    if not match:
        raise ValueError(f"Missing node set {name}.")
    return {int(node) for node in re.findall(r"\d+", match[1])}


def correct_support(sets, deck):
    coupled = node_set(sets, FLOOR_HOLE)
    pad = node_set(sets, FLOOR_PAD)
    track = node_set(sets, "NSET_TRACK_MOUNT_HOLE")
    if track & (coupled | pad):
        raise ValueError("The loaded track region overlaps a supported region.")
    overlap = coupled & pad
    direct = sorted(pad - coupled)
    if not direct:
        raise ValueError("No floor-pad nodes remain for direct support.")
    pattern = rf"(?im)^{FLOOR_PAD},\s*3,\s*3,\s*0(?:\.0)?[ \t]*$"
    deck, count = re.subn(pattern, f"{DIRECT_SUPPORT}, 3, 3, 0.0", deck)
    if count != 1:
        raise ValueError("Expected one direct floor-pad Z boundary in the working-load deck.")
    rows = [", ".join(map(str, direct[i:i + 16])) for i in range(0, len(direct), 16)]
    return sets + f"\n*NSET, NSET={DIRECT_SUPPORT}\n" + "\n".join(rows) + "\n", deck, len(overlap)


def track_nodes(deck):
    match = re.search(
        r"(?im)^\*RIGID BODY, NSET=NSET_TRACK_MOUNT_HOLE, REF NODE=(\d+), ROT NODE=(\d+)[ \t]*$",
        deck,
    )
    if not match:
        raise ValueError("Expected track mount reference and rotation nodes.")
    return tuple(map(int, match.groups()))


def with_dvp_load(deck, case, track_ref, track_rot):
    load = re.search(r"(?im)^\*CLOAD[ \t]*\n([^*]+)", deck)
    if not load:
        raise ValueError("Expected the upstream concentrated load block.")
    rows = [line.split(",") for line in load[1].splitlines() if line.strip()]
    forces = {}
    for node, axis, value in rows:
        axis = int(axis)
        if int(node) != track_ref or axis in forces or axis not in (1, 2, 3):
            raise ValueError("Unexpected force distribution in the upstream deck.")
        forces[axis] = float(value)
    if any(not math.isclose(forces.get(axis, 0), value, abs_tol=0.005)
           for axis, value in enumerate(case["force_vector_N"], 1)):
        raise ValueError("The upstream deck force does not match its DVP case.")
    moments = "".join(f"{track_rot}, {axis}, {value * 1000:g}\n"
                      for axis, value in enumerate(case["moment_vector_Nm"], 1) if value)
    return deck[:load.end()] + moments + deck[load.end():]


def evaluate(case, deck_path, track_ref):
    case_id = case["load_case_id"]
    criterion = case["acceptance_criterion"]
    if case_id == "PER_MODAL":
        data = deck_path.with_suffix(".dat").read_text()
        frequencies = []
        in_table = False
        for line in data.splitlines():
            cells = line.split()
            heading = "".join(cells)
            if heading == "EIGENVALUEOUTPUT":
                in_table = True
            elif heading == "PARTICIPATIONFACTORS":
                break
            elif in_table and len(cells) == 5 and cells[0].isdigit():
                frequencies.append(float(cells[3]))
        if not frequencies or not all(math.isfinite(value) and value > 0 for value in frequencies):
            raise ValueError("Expected a table of positive modal frequencies.")
        limit = re.search(r">= ([0-9.]+) Hz", criterion)
        if not limit:
            raise ValueError("Review the modal acceptance criterion.")
        return {"frequencies_hz": frequencies}, [
            {"metric": "First lateral and fore-aft modes", "value": None, "limit": float(limit[1]),
             "operator": ">=", "unit": "Hz", "outcome": "PENDING",
             "reason": "Review modal directions or participation before applying the directional limit."}
        ]

    fields = read_frd_result(str(deck_path.with_suffix(".frd")))["Results"]
    field = fields[-1]
    if not math.isclose(field["time"], 1, abs_tol=1e-6):
        raise ValueError("The result does not reach the full DVP load.")
    stress = max(map(von_mises, field["stress"].values()))
    movement = max(math.hypot(*vector) for vector in field["disp"].values())
    measures = {"peak_loaded_displacement_mm": movement, "peak_nodal_von_mises_mpa": stress}
    if case_id in NONLINEAR_PILOTS:
        measures["peak_equivalent_plastic_strain"] = max(field["peeq"].values())
        measures["load_history"] = [
            {"load_factor": state["time"], "peak_displacement_mm": max(math.hypot(*v) for v in state["disp"].values())}
            for state in fields
        ]
        return measures, nonlinear_pending(case_id)
    checks = []
    if case_id in ("PER_STIFF_X", "PER_STIFF_Z"):
        axis = 0 if case_id.endswith("_X") else 2
        data = deck_path.with_suffix(".dat").read_text()
        row = re.search(rf"(?m)^\s*{track_ref}\s+([^\s]+)\s+([^\s]+)\s+([^\s]+)[ \t]*$", data)
        limit = re.search(r">= ([0-9.]+) kN/mm", criterion)
        if not row or not limit:
            raise ValueError("Expected the track-node displacement and directional stiffness criterion.")
        displacement = abs(float(row[axis + 1]))
        force = abs(case["force_vector_N"][axis])
        if not displacement or not force:
            raise ValueError("Directional stiffness requires a nonzero force and displacement.")
        stiffness, threshold = force / displacement / 1000, float(limit[1])
        measures["track_displacement_mm"] = displacement
        checks.append({"metric": "Fore-aft stiffness" if axis == 0 else "Vertical stiffness",
                       "value": stiffness, "limit": threshold, "operator": ">=", "unit": "kN/mm",
                       "outcome": "PASS" if stiffness >= threshold else "FAIL"})
    else:
        residual = re.search(r"residual set <= ([0-9.]+) mm", criterion, re.IGNORECASE)
        if not residual:
            raise ValueError("Review the residual-set acceptance criterion.")
        if case_id == "PER_WORK":
            limit = re.search(r"Max von Mises < ([0-9.]+) MPa", criterion)
            if not limit:
                raise ValueError("Review the working-load stress criterion.")
            threshold = float(limit[1])
            checks.append({"metric": "Peak nodal von Mises stress", "value": stress, "limit": threshold,
                           "operator": "<", "unit": "MPa", "outcome": "PASS" if stress < threshold else "FAIL"})
        checks.append({"metric": "Residual set after unloading", "value": None, "limit": float(residual[1]),
                       "operator": "<=", "unit": "mm", "outcome": "PENDING",
                       "reason": "The linear-static deck has no unloading or physical test evidence."})
    return measures, checks


def nonlinear_pending(case_id):
    return [{"metric": metric, "value": None, "outcome": "PENDING", "reason": reason}
            for metric, reason in NONLINEAR_PENDING[case_id]]


def increment_history(status_file):
    if not status_file.is_file():
        return []
    increments = []
    for line in status_file.read_text(errors="replace").splitlines():
        cells = line.split()
        if len(cells) != 7:
            continue
        step, increment, attempt, iterations, _, step_time, attempted_size = cells
        attempt_number = attempt.removesuffix("U")
        if not all(cell.isdigit() for cell in (step, increment, attempt_number, iterations)):
            continue
        increments.append({
            "step": int(step),
            "increment": int(increment),
            "attempt": int(attempt_number),
            "iterations": int(iterations),
            "converged": attempt == attempt_number,
            "step_load_factor": float(step_time),
            "attempted_increment": float(attempted_size),
        })
    return increments


def run(upstream_run, out, ccx, case_id=CASE_ID, timeout=600, initial_increment=None, linear_solver=None):
    screening = json.loads((upstream_run / "m5_screening/screening_result.json").read_text(encoding="utf-8"))
    concept = screening["selected_concept_id"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", concept):
        raise ValueError("Invalid selected concept ID.")
    dvp_path = upstream_run / "m7_dvp/dvp_package.json"
    dvp = json.loads(dvp_path.read_text(encoding="utf-8"))
    if case_id not in RUNNABLE_CASES:
        raise ValueError("This case requires engineering review before VAIPER can solve it.")
    case, = (item for item in dvp["cae_load_cases"] if item["load_case_id"] == case_id)
    nonlinear = case_id in NONLINEAR_PILOTS
    if initial_increment is not None and (not nonlinear or not 0 < initial_increment <= 1):
        raise ValueError("An initial increment override from 0 to 1 is supported only for nonlinear pilots.")
    if linear_solver is not None and (not nonlinear or linear_solver != "PASTIX"):
        raise ValueError("The PaStiX solver override is supported only for nonlinear pilots.")
    expected_type = "nonlinear_static" if nonlinear else "modal" if case_id == "PER_MODAL" else "linear_static"
    if case["analysis_type"] != expected_type:
        raise ValueError("The upstream analysis type has changed.")
    if set(case["fixture_tags"]) != {"floor_mount_hole", "floor_pad_bottom"} or case["load_target_tag"] != "track_mount_hole":
        raise ValueError("The DVP fixture or load target does not match the supported upstream deck.")

    m8 = upstream_run / "m8_cae"
    source_deck = m8 / f"{concept}_{case_id}.inp"
    source_sets = m8 / f"{concept}_sets.inp"
    mesh = m8 / f"{concept}_mesh.inp"
    original = source_deck.read_text(encoding="utf-8")
    includes = re.findall(r"(?im)^\*INCLUDE, INPUT=(.+)$", original)
    if includes != [mesh.name, source_sets.name]:
        raise ValueError("The deck must reference the selected concept mesh and sets.")
    sets, deck, removed = correct_support(source_sets.read_text(encoding="utf-8"), original)
    track_ref, track_rot = track_nodes(deck)
    if expected_type != "modal":
        deck = with_dvp_load(deck, case, track_ref, track_rot)
    if nonlinear:
        steps = re.findall(r"(?im)^\*STEP\b[^\n]*", deck)
        if len(steps) != 1 or "NLGEOM" not in steps[0].upper() or "*PLASTIC" not in deck or "S, PEEQ" not in deck:
            raise ValueError("Expected one geometrically nonlinear load step with a plastic curve and PEEQ output.")
    if initial_increment is not None:
        step = re.search(r"(?im)^\*STATIC[ \t]*\n([^*\n]+)", deck)
        if not step:
            raise ValueError("The nonlinear deck has no static increment controls.")
        controls = step[1].split(",")
        if len(controls) != 4 or float(controls[1]) != 1 or initial_increment < float(controls[2]):
            raise ValueError("Initial increment override requires a unit-length step and the upstream minimum increment.")
        controls[0] = f"{initial_increment:g}"
        controls[3] = "1"
        deck = deck[:step.start(1)] + ", ".join(controls) + deck[step.end(1):]
    if linear_solver:
        deck, matched = re.subn(r"(?im)^\*STATIC[ \t]*$", f"*STATIC, SOLVER={linear_solver}", deck)
        if matched != 1:
            raise ValueError("Expected one unqualified static procedure for the solver override.")
    if case_id in ("PER_STIFF_X", "PER_STIFF_Z"):
        deck = deck.replace("*STEP", f"*NSET, NSET=NSET_VAIPER_TRACK_REF\n{track_ref}\n*STEP", 1)
        deck = deck.replace("*END STEP", "*NODE PRINT, NSET=NSET_VAIPER_TRACK_REF\nU\n*END STEP")

    out.mkdir(parents=True)
    shutil.copyfile(mesh, out / mesh.name)
    (out / source_sets.name).write_text(sets, encoding="ascii")
    stem = "working_load" if case_id == CASE_ID else case_id.lower()
    corrected_deck = out / f"{stem}.inp"
    corrected_deck.write_text(deck, encoding="ascii")
    log_path = out / "solver.log"
    with log_path.open("w", encoding="utf-8") as log:
        try:
            result = subprocess.run([str(ccx), "-i", corrected_deck.stem], cwd=out, stdout=log,
                                    stderr=subprocess.STDOUT, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            if not nonlinear:
                raise
            result = None
    log = log_path.read_text(errors="replace")
    completed = result is not None and not result.returncode and "Job finished" in log and "*ERROR" not in log
    solver_status = "COMPLETE" if completed else "TIMED_OUT" if result is None else "INCOMPLETE"
    solver_note = "The full-load solution is unavailable. Review the deck, solver log and increment history."
    increments = increment_history(corrected_deck.with_suffix(".sta")) if nonlinear else []
    last_converged = next((row for row in reversed(increments) if row["converged"]), None)
    if completed:
        try:
            if nonlinear and (last_converged is None or not math.isclose(last_converged["step_load_factor"], 1, abs_tol=1e-6)):
                raise ValueError("The CalculiX increment history does not confirm full nominal load.")
            measures, checks = evaluate(case, corrected_deck, track_ref)
        except (OSError, ValueError, KeyError, IndexError) as exc:
            if not nonlinear:
                raise
            solver_status = "RESULT_UNAVAILABLE"
            solver_note = f"CalculiX finished but field verification failed. {exc}"
            measures, checks = {}, nonlinear_pending(case_id)
    elif nonlinear:
        measures = {"last_completed_load_factor": last_converged["step_load_factor"] if last_converged else None}
        checks = nonlinear_pending(case_id)
    else:
        raise RuntimeError(f"CalculiX failed. See {log_path}.")
    outcomes = {check["outcome"] for check in checks}
    report = {
        "scope": "M9 pilot using the upstream DVP and corrected fixture",
        "document_id": dvp["document_id"],
        "concept_id": concept,
        "dvp_id": case["dvp_id"],
        "load_case_id": case["load_case_id"],
        "requirement_ids": case["req_ids"],
        "force_vector_N": case["force_vector_N"],
        "moment_vector_Nm": case["moment_vector_Nm"],
        "fixture_overlap_removed_nodes": removed,
        "input_sha256": {path.name: sha256(path) for path in (dvp_path, source_deck, source_sets, mesh)},
        "corrected_deck_sha256": sha256(corrected_deck),
        "corrected_sets_sha256": sha256(out / source_sets.name),
        **measures,
        "checks": checks,
        "requirement_outcome": "FAIL" if "FAIL" in outcomes else "PENDING" if "PENDING" in outcomes else "PASS",
    }
    if nonlinear:
        report["solver_status"] = solver_status
        report["solver_timeout_seconds"] = timeout
        report["solver_increments"] = increments
        if initial_increment is not None:
            report["numerical_settings"] = {"initial_increment": initial_increment, "maximum_increment": 1.0}
        if linear_solver:
            report.setdefault("numerical_settings", {})["linear_solver"] = linear_solver
        report["solver_binary_sha256"] = sha256(ccx)
        report["model_limits"] = [
            "Upstream placeholder material curve and idealized rigid joint couplings.",
            "Diagnostic nonlinear-static response under the specified equivalent static vector.",
        ]
        if solver_status != "COMPLETE":
            report["solver_note"] = solver_note
    (out / f"{stem}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream_run", type=Path, help="Full M4–M8 run folder containing M5, M7 and M8 outputs")
    parser.add_argument("out", type=Path, help="New directory for corrected deck and result evidence")
    parser.add_argument("--case", choices=RUNNABLE_CASES, default=CASE_ID)
    parser.add_argument("--ccx", type=Path, default=Path(FreeCAD.getHomePath()) / "bin" / "ccx.exe")
    parser.add_argument("--timeout", type=int, default=600, help="Maximum solver runtime in seconds")
    parser.add_argument("--initial-increment", type=float, help="Try a different starting increment for a nonlinear pilot")
    parser.add_argument("--linear-solver", choices=("PASTIX",), help="Use a PaStiX-enabled CalculiX binary")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    report = run(args.upstream_run.resolve(), args.out.resolve(), args.ccx.resolve(),
                 args.case, args.timeout, args.initial_increment, args.linear_solver)
    print(json.dumps(report, indent=2))
