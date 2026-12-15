"""Export the boundary of a solved C3D10 mesh with nodal stress and displacement."""
import FreeCAD

import argparse
from collections import Counter
import json
import math
from pathlib import Path

from run_presentation_cae import read_frd_result, von_mises

# Corner and midside indices for each quadratic tetrahedron face.
FACES = ((0, 1, 2, 4, 5, 6), (0, 1, 3, 4, 8, 7),
         (0, 2, 3, 6, 9, 7), (1, 2, 3, 5, 9, 8))


def surface_triangles(deck):
    counts = Counter()
    faces = {}
    reading = False
    for line in deck.read_text().splitlines():
        if not line.strip() or line.startswith("**"):
            continue
        if line.startswith("*"):
            reading = line.upper().startswith("*ELEMENT, TYPE=C3D10,")
        elif reading:
            row = [int(field) for field in line.split(",")]
            _, *nodes = row
            if len(nodes) != 10:
                raise ValueError("Expected quadratic tetrahedra.")
            for face in FACES:
                values = tuple(nodes[index] for index in face)
                key = tuple(sorted(values[:3]))
                counts[key] += 1
                faces[key] = values
    triangles = []
    for key, count in counts.items():
        if count == 1:
            a, b, c, ab, bc, ca = faces[key]
            triangles.extend((a, ab, ca, ab, b, bc, ca, bc, c, ab, bc, ca))
    if not triangles:
        raise ValueError("Empty solver surface.")
    return triangles


def build(case):
    boundary = surface_triangles(case / "case.inp")
    data = read_frd_result(str(case / "case.frd"))
    result = data["Results"][-1]
    if not math.isclose(result["time"], 1, abs_tol=1e-5):
        raise ValueError("Solver result has no complete static step.")
    node_ids = sorted(set(boundary))
    ids = {node: index for index, node in enumerate(node_ids)}
    coordinates = [component for node in node_ids for component in data["Nodes"][node]]
    vectors = [component for node in node_ids for component in result["disp"][node]]
    stress = [von_mises(result["stress"][node]) for node in node_ids]
    displacement = [math.hypot(*result["disp"][node]) for node in node_ids]
    return {"positions": coordinates, "vectors": vectors, "stress": stress,
            "displacement": displacement, "triangles": [ids[node] for node in boundary],
            "surface_peak_stress_mpa": max(stress), "surface_peak_displacement_mm": max(displacement)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(build(args.case), separators=(",", ":"), allow_nan=False))
