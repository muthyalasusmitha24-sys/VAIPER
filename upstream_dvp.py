"""Build a project-case register from upstream requirements and the generated DVP."""

import argparse
import hashlib
import json
from pathlib import Path
import re


CASE_ALIASES = {
    "PER_STIFF": ("PER_STIFF_Z", "PER_STIFF_X"),
    "PER_FATIGUE": ("PHYS_FATIGUE",),
}
NONLINEAR_PILOTS = ("LC1", "LC2", "LC4", "LC7")
RUNNABLE_CASES = ("PER_WORK", "PER_MISUSE", "PER_STIFF_Z", "PER_STIFF_X", "PER_MODAL", *NONLINEAR_PILOTS)
LC3_INPUTS = (
    "Approved seat and rear-inboard-foot geometry revisions, with R-point XYZ in mm and a reference drawing or CAD datum.",
    "Vehicle coordinate axes, moment axis and sign, and confirmation of the 530 N·m load history and application point.",
    "Approved seat-to-foot load transfer, expressed as force and moment components at the track interface, or a seat and track assembly model that resolves them.",
    "Floor and track fixture definitions, including fastener, weld-nut, contact and preload assumptions where applicable.",
    "Acceptance criteria for SRB-SAF-001 and SRB-SAF-002, including evaluation locations and the evidence required for a pass.",
)
REVIEW_REASONS = {
    "LC1": "Review the pulse-to-foot load mapping, joint model, and unloaded permanent set.",
    "LC2": "Review the rearward pulse load mapping and anchorage separation model.",
    "LC3": "Define the R-point coordinate frame, moment transfer to the foot, and acceptance evidence.",
    "LC4": "Review the belt load path, joint capacities, coupon curve, and fracture assessment.",
    "LC7": "Review whether the static proxy can represent the intended dynamic envelope.",
}


def json_from(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def step_geometry_sha256(path):
    # build123d writes an export timestamp in the STEP header.
    _, separator, data = path.read_text(encoding="ascii").partition("\nDATA;\n")
    if not separator:
        raise ValueError(f"Missing STEP data section in {path.name}.")
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def case_register(requirements_path, run_dir):
    requirements = json_from(requirements_path)
    dvp_path = run_dir / "m7_dvp/dvp_package.json"
    dvp = json_from(dvp_path)
    screening = json_from(run_dir / "m5_screening/screening_result.json")
    if requirements["document_id"] != dvp["document_id"]:
        raise ValueError("Requirements and DVP must reference the same document.")
    concept_id = screening["selected_concept_id"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", concept_id):
        raise ValueError("Invalid selected concept ID.")
    m8 = run_dir / "m8_cae"
    mesh_inputs = [m8 / f"{concept_id}_{kind}.inp" for kind in ("mesh", "sets")]
    step = run_dir / "m4_concepts" / f"{concept_id}.step"

    document_cases = {}
    declared_cases = {}
    for source in requirements["load_cases"]:
        source_id = source["id"]
        if source_id in declared_cases:
            raise ValueError(f"Duplicate requirements case {source_id}.")
        declared_cases[source_id] = source
        for case_id in CASE_ALIASES.get(source_id, (source_id,)):
            document_cases[case_id] = source

    cases = []
    seen_case_ids, seen_dvp_ids = set(), set()
    for case in dvp["cae_load_cases"] + dvp["physical_tests"]:
        case_id, dvp_id = case["load_case_id"], case["dvp_id"]
        if case_id in seen_case_ids or dvp_id in seen_dvp_ids:
            raise ValueError(f"Duplicate DVP case {case_id} / {dvp_id}.")
        seen_case_ids.add(case_id)
        seen_dvp_ids.add(dvp_id)
        source = document_cases.get(case_id)
        missing_links = sorted(set(source["req_ids"] if source else ()) - set(case["req_ids"]))
        if case["verification_type"] == "PHYSICAL_TEST":
            status, detail = "PHYSICAL_TEST_PENDING", "Record results from the physical test procedure."
        elif case_id in NONLINEAR_PILOTS:
            status = "PILOT_READY"
            detail = "Runnable as a nonlinear static pilot. " + REVIEW_REASONS[case_id]
        elif case_id in RUNNABLE_CASES:
            status, detail = "PILOT_READY", "Runnable with the corrected fixture for engineering assessment."
        else:
            status = "ENGINEERING_REVIEW"
            detail = REVIEW_REASONS.get(case_id, "Review the load definition and evidence needed for acceptance.")
        if missing_links:
            status = "ENGINEERING_REVIEW"
            detail += f" Upstream DVP lacks links to {', '.join(missing_links)}."
        cases.append({**case, "requirements_case": source, "status": status, "detail": detail,
                      "missing_dvp_requirement_ids": missing_links})

    for case_id, source in document_cases.items():
        if case_id not in seen_case_ids:
            cases.append({
                "load_case_id": case_id,
                "dvp_id": None,
                "name": source["name"],
                "analysis_type": source["analysis_type"],
                "req_ids": source["req_ids"],
                "requirements_case": source,
                "status": "MISSING_DVP_CASE",
                "detail": REVIEW_REASONS.get(case_id, "Define and approve the missing DVP case."),
                **({"required_inputs": list(LC3_INPUTS)} if case_id == "LC3" else {}),
            })

    rtm = {}
    for case in cases:
        for req_id in sorted(set(case["req_ids"]) | set(case.get("missing_dvp_requirement_ids", ()))):
            rtm.setdefault(req_id, []).append(case["load_case_id"])
    return {
        "document_id": dvp["document_id"],
        "document_revision": requirements.get("revision"),
        "concept_id": concept_id,
        "step_sha256": sha256(step),
        "step_geometry_sha256": step_geometry_sha256(step),
        "mesh_input_sha256": {path.name: sha256(path) for path in mesh_inputs},
        "requirements_sha256": sha256(requirements_path),
        "dvp_sha256": sha256(dvp_path),
        "cases": cases,
        "requirement_cases": rtm,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requirements", type=Path)
    parser.add_argument("upstream_run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    catalog = case_register(args.requirements, args.upstream_run)
    args.output.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
