"""Solve and report the upstream M8 working-load case as an M9 pilot."""

import FreeCAD

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess

from run_presentation_cae import read_frd_result, von_mises


CASE_ID = "PER_WORK"
FLOOR_HOLE = "NSET_FLOOR_MOUNT_HOLE"
FLOOR_PAD = "NSET_FLOOR_PAD_BOTTOM"
DIRECT_SUPPORT = "NSET_FLOOR_PAD_DIRECT"


def node_set(text, name):
    match = re.search(rf"(?im)^\*NSET,\s*NSET={name}[ \t]*\n([^*]+)", text)
    if not match:
        raise ValueError(f"Missing node set {name}.")
    return {int(node) for node in re.findall(r"\d+", match[1])}


def correct_support(sets, deck):
    coupled = node_set(sets, FLOOR_HOLE)
    pad = node_set(sets, FLOOR_PAD)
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


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(upstream_run, out, ccx):
    screening = json.loads((upstream_run / "m5_screening/screening_result.json").read_text(encoding="utf-8"))
    concept = screening["selected_concept_id"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", concept):
        raise ValueError("Invalid selected concept ID.")
    dvp_path = upstream_run / "m7_dvp/dvp_package.json"
    dvp = json.loads(dvp_path.read_text(encoding="utf-8"))
    case, = (item for item in dvp["cae_load_cases"] if item["load_case_id"] == CASE_ID)
    criterion = re.fullmatch(
        r"Max von Mises < ([0-9.]+) MPa \(no yield\); residual set <= ([0-9.]+) mm",
        case["acceptance_criterion"],
    )
    if not criterion or case["analysis_type"] != "linear_static":
        raise ValueError("The upstream working-load case has changed. Review its acceptance criteria.")

    m8 = upstream_run / "m8_cae"
    source_deck = m8 / f"{concept}_{CASE_ID}.inp"
    source_sets = m8 / f"{concept}_sets.inp"
    mesh = m8 / f"{concept}_mesh.inp"
    original = source_deck.read_text(encoding="utf-8")
    includes = re.findall(r"(?im)^\*INCLUDE, INPUT=(.+)$", original)
    if includes != [mesh.name, source_sets.name]:
        raise ValueError("The deck must reference the selected concept mesh and sets.")
    sets, deck, removed = correct_support(source_sets.read_text(encoding="utf-8"), original)

    out.mkdir(parents=True)
    shutil.copyfile(mesh, out / mesh.name)
    (out / source_sets.name).write_text(sets, encoding="ascii")
    corrected_deck = out / "working_load.inp"
    corrected_deck.write_text(deck, encoding="ascii")
    log_path = out / "solver.log"
    with log_path.open("w", encoding="utf-8") as log:
        result = subprocess.run([str(ccx), "-i", corrected_deck.stem], cwd=out, stdout=log,
                                stderr=subprocess.STDOUT, timeout=600, check=False)
    log = log_path.read_text(errors="replace")
    if result.returncode or "Job finished" not in log or "*ERROR" in log:
        raise RuntimeError(f"CalculiX failed. See {log_path}.")

    field = read_frd_result(str(corrected_deck.with_suffix(".frd")))["Results"][-1]
    if not math.isclose(field["time"], 1, abs_tol=1e-6):
        raise ValueError("The result does not reach the full working load.")
    stress = max(map(von_mises, field["stress"].values()))
    movement = max(math.hypot(*vector) for vector in field["disp"].values())
    stress_limit, residual_limit = map(float, criterion.groups())
    stress_outcome = "PASS" if stress < stress_limit else "FAIL"
    report = {
        "scope": "M9 pilot using upstream linear-static working-load evidence",
        "document_id": dvp["document_id"],
        "concept_id": concept,
        "dvp_id": case["dvp_id"],
        "load_case_id": case["load_case_id"],
        "requirement_ids": case["req_ids"],
        "force_vector_N": case["force_vector_N"],
        "fixture_overlap_removed_nodes": removed,
        "input_sha256": {path.name: sha256(path) for path in (dvp_path, source_deck, source_sets, mesh)},
        "corrected_deck_sha256": sha256(corrected_deck),
        "corrected_sets_sha256": sha256(out / source_sets.name),
        "peak_loaded_displacement_mm": movement,
        "checks": [
            {"metric": "Peak nodal von Mises stress", "value": stress, "limit": stress_limit,
             "operator": "<", "unit": "MPa", "outcome": stress_outcome},
            {"metric": "Residual set after unloading", "value": None, "limit": residual_limit,
             "operator": "<=", "unit": "mm", "outcome": "PENDING",
             "reason": "The linear-static deck has no unloading or physical test evidence."},
        ],
        "requirement_outcome": "FAIL" if stress_outcome == "FAIL" else "PENDING",
    }
    (out / "working_load.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream_run", type=Path, help="Full M4–M8 run folder containing M5, M7 and M8 outputs")
    parser.add_argument("out", type=Path, help="New directory for corrected deck and result evidence")
    parser.add_argument("--ccx", type=Path, default=Path(FreeCAD.getHomePath()) / "bin" / "ccx.exe")
    args = parser.parse_args()
    print(json.dumps(run(args.upstream_run.resolve(), args.out.resolve(), args.ccx.resolve()), indent=2))
