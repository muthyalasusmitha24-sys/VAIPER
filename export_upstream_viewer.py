"""Export the saved upstream solver mesh, boundary conditions, and surface fields."""

import FreeCAD

import argparse
import gzip
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from export_result_surface import surface_triangles
from run_presentation_cae import read_frd_result, von_mises
from run_upstream_working_load import DIRECT_SUPPORT, FLOOR_HOLE, increment_history, node_set, track_nodes
from upstream_dvp import json_from, sha256


def write_gzip(path, data):
    path.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), mtime=0))


def coordinates(text):
    block = re.search(r"(?im)^\*NODE\b[^\n]*\n([^*]+)", text)
    return {int(node): [float(x), float(y), float(z)]
            for node, x, y, z in (line.split(",") for line in block[1].splitlines() if line.strip())}


def boundary_conditions(deck, sets, nodes, report):
    track, rotation = track_nodes(deck)
    references = coordinates(deck)
    floor = re.search(r"(?im)^\*RIGID BODY, NSET=NSET_FLOOR_MOUNT_HOLE, REF NODE=(\d+), ROT NODE=(\d+)", deck)
    support_block = re.search(r"(?im)^\*BOUNDARY\s*\n([^*]+)", deck)
    supports = {tuple(cell.strip() for cell in line.split(","))
                for line in support_block[1].splitlines() if line.strip()}
    required = {(node, "1", "3", "0.0") for node in floor.groups()} | {(DIRECT_SUPPORT, "3", "3", "0.0")}
    if supports != required:
        raise ValueError("The deck uses an unsupported fixture definition.")
    vectors = {track: [0.0] * 3, rotation: [0.0] * 3}
    loads = re.search(r"(?im)^\*CLOAD[^\n]*\n([^*]+)", deck)
    if loads:
        for line in loads[1].splitlines():
            if line.strip():
                node, axis, value = line.split(",")
                vectors[int(node)][int(axis)-1] += float(value)
    moments = [value / 1000 for value in vectors[rotation]]
    for actual, expected in ((vectors[track], report["force_vector_N"]),
                             (moments, report.get("moment_vector_Nm", [0, 0, 0]))):
        if not all(math.isclose(x, y, abs_tol=0.005) for x, y in zip(actual, expected, strict=True)):
            raise ValueError("Deck loads differ from the saved case report.")
    points = lambda name: [nodes[node] for node in sorted(node_set(sets, name))]
    return {"track_reference_mm": references[track], "force_N": vectors[track], "moment_Nm": moments,
            "track_nodes_mm": points("NSET_TRACK_MOUNT_HOLE"),
            "floor_bolt_nodes_mm": points(FLOOR_HOLE), "floor_pad_nodes_mm": points(DIRECT_SUPPORT)}


def read_saved_frame(frd, factors):
    # Read the mesh and only a complete DISP/STRESS pair at a converged increment.
    # A timed-out FRD can end inside its last output block.
    with TemporaryDirectory() as tmp:
        header = Path(tmp) / "header.frd"
        frames = Path(tmp) / "frames.frd"
        best = None
        blocks = {}
        with frd.open("rb") as stream, header.open("wb") as mesh:
            for line in stream:
                if b"PSTEP" in line[:12] or line.startswith(b"  100C"):
                    break
                mesh.write(line)
            pstep = b""
            while line:
                if b"PSTEP" in line[:12]:
                    pstep = line
                if not line.startswith(b"  100C"):
                    line = stream.readline()
                    continue
                stamp = line
                columns = line.split()
                factor = float(columns[2])
                expected = int(columns[3])
                descriptor = stream.readline()
                key = descriptor.split()[1] if descriptor.startswith(b" -4") else None
                target = next((v for v in factors if math.isclose(v, factor, abs_tol=1e-6)), None)
                keep = target is not None and key in (b"DISP", b"STRESS") and (best is None or target >= best)
                buffer = [pstep, stamp, descriptor] if keep else None
                count = 0
                for line in stream:
                    if line.startswith(b"  100C"):
                        break
                    count += line.startswith(b" -1")
                    if keep:
                        buffer.append(line)
                    if line.startswith(b" -3"):
                        if keep and count == expected:
                            if target != best:
                                blocks.clear()
                            blocks[key] = b"".join(buffer)
                            best = target
                            if len(blocks) == 2:
                                frames.write_bytes(b"".join(blocks.values()))
                                last_factor = best
                        line = stream.readline()
                        break
                else:
                    break
        if not frames.is_file():
            raise ValueError(f"No complete saved displacement/stress pair in {frd.name}.")
        with header.open("ab") as mesh:
            mesh.write(frames.read_bytes() + b" 9999\n")
        state, = read_frd_result(str(header))["Results"]
        if not math.isclose(state["time"], last_factor, abs_tol=1e-6):
            raise ValueError("Saved field increment does not match solver status.")
        return last_factor, state


def export_modes(folder, stem, report, node_ids, output):
    modes = read_frd_result(str(folder / f"{stem}.frd"))["Results"]
    expected = report["frequencies_hz"]
    indexed = {state["number"]: state for state in modes}
    if len(modes) != len(expected) or set(indexed) != set(range(1, len(expected) + 1)):
        raise ValueError("Saved eigenvectors and reported modal frequencies have different mode IDs.")
    metadata = []
    for number, frequency in enumerate(expected, 1):
        state = indexed[number]
        if not math.isclose(state["time"], frequency, rel_tol=1e-6, abs_tol=0.0005):
            raise ValueError(f"Saved eigenvector frequency differs from the report for mode {number}.")
        nodal = [state["disp"][node] for node in node_ids]
        peak = max(math.hypot(*vector) for vector in nodal)
        if not math.isfinite(peak) or peak <= 0:
            raise ValueError(f"Mode {number} has no valid surface motion.")
        entry = {"mode": number, "frequency_hz": frequency}
        metadata.append(entry)
        write_gzip(output / f"PER_MODAL-mode-{number}.json.gz", {
            **entry, "peak_vector_magnitude": peak, "vectors": [v for vector in nodal for v in vector],
        })
    return metadata


def export_case(catalog, report, folder, output):
    case_id = report["load_case_id"]
    stem = "working_load" if case_id == "PER_WORK" else case_id.lower()
    deck_file = folder / f"{stem}.inp"
    concept = catalog["concept_id"]
    mesh_file = folder / f"{concept}_mesh.inp"
    sets_file = folder / f"{concept}_sets.inp"
    if (report["concept_id"] != concept or report["input_sha256"]["dvp_package.json"] != catalog["dvp_sha256"]
            or sha256(mesh_file) != catalog["mesh_input_sha256"][mesh_file.name]
            or sha256(deck_file) != report["corrected_deck_sha256"]
            or sha256(sets_file) != report["corrected_sets_sha256"]):
        raise ValueError(f"{case_id} solver inputs do not match the published evidence.")
    output.mkdir(parents=True, exist_ok=True)
    mesh = coordinates(mesh_file.read_text())
    boundary = surface_triangles(mesh_file)
    node_ids = sorted(set(boundary))
    index = {node: i for i, node in enumerate(node_ids)}
    mesh_hash = catalog["mesh_input_sha256"][mesh_file.name]
    write_gzip(output / "mesh.json.gz", {"mesh_sha256": mesh_hash,
                                       "positions": [v for node in node_ids for v in mesh[node]],
                                       "triangles": [index[node] for node in boundary]})
    asset = {"case_id": case_id, "dvp_sha256": catalog["dvp_sha256"],
             "mesh_sha256": mesh_hash, "deck_sha256": report["corrected_deck_sha256"],
             "setup": boundary_conditions(deck_file.read_text(), sets_file.read_text(), mesh, report),
             "field_load_factor": None}
    if case_id == "PER_MODAL":
        asset["modes"] = export_modes(folder, stem, report, node_ids, output)
    else:
        accepted = [row["step_load_factor"] for row in increment_history(folder / f"{stem}.sta") if row["converged"]]
        if report.get("solver_status") == "COMPLETE" or "solver_status" not in report:
            if not accepted or not math.isclose(accepted[-1], 1, abs_tol=1e-6):
                raise ValueError("Full-load field requested without a full-load converged increment.")
            accepted = [1.0]
        factor, state = read_saved_frame(folder / f"{stem}.frd", accepted)
        stress = [von_mises(state["stress"][node]) for node in node_ids]
        movement = [math.hypot(*state["disp"][node]) for node in node_ids]
        asset["field_load_factor"] = factor
        write_gzip(output / f"{case_id}.json.gz", {
            "vectors": [v for node in node_ids for v in state["disp"][node]], "stress": stress,
            "displacement": movement, "surface_peak_stress_mpa": max(stress),
            "surface_peak_displacement_mm": max(movement),
        })
    write_gzip(output / f"{case_id}-setup.json.gz", asset)
    return asset["field_load_factor"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case")
    parser.add_argument("case_folder", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent / "presentation_run"
    reports = [json_from(root / "upstream_working_load.json"), *json_from(root / "upstream_dvp_results.json")]
    report, = (row for row in reports if row["load_case_id"] == args.case)
    print(args.case, export_case(json_from(root / "upstream_dvp.json"), report, args.case_folder,
                                 root / "upstream_viewer"))
