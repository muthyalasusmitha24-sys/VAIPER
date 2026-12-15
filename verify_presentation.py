"""Independently verify case identity, mesh edge quality, and load face assignment."""
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re

root = Path(__file__).resolve().parent
out = root/"presentation_run"
rows = json.loads((out/"results.json").read_text())
base = json.loads((root/"demo.json").read_text(encoding="utf-8-sig"))
cfg = json.loads((root/"presentation_inputs.json").read_text(encoding="utf-8-sig"))
meshes = []
for candidate in rows:
    variant = candidate["id"]
    profile = candidate["profile"]
    for kind in ("static", "modal", "strength"):
        result = candidate[kind]
        assert "blocked" not in result, (profile, variant, kind, result)
        folder = root/result["evidence"]
        assert hashlib.sha256((folder/"case.inp").read_text(encoding="ascii").encode("ascii")).hexdigest() == result["deck_sha256"]
        assert "Job finished" in (folder/"solver.log").read_text(errors="replace")
    if profile != "reference":
        continue
    static_deck = root/candidate["static"]["evidence"]/"case.inp"
    entries = defaultdict(list)
    for line in static_deck.read_text().splitlines():
        if not line.strip() or line.startswith("**"):
            continue
        if line.startswith("*"):
            section = line.upper()
        else:
            entries[section].append(line.split(","))
    nodes = {int(fields[0]): tuple(map(float, fields[1:])) for fields in entries["*NODE, NSET=NALL"]}
    fixed = [int(fields[0]) for fields in entries["*NSET,NSET=FIXEDBASEEDGEFACE"]]
    force = [(int(node), int(direction), float(value)) for node, direction, value in entries["*CLOAD"]]
    assert fixed and len(nodes) == candidate["mesh_nodes"]
    assert all(math.isclose(nodes[n][1], base["base_mm"], abs_tol=1e-6) for n in fixed)
    assert all(math.isclose(nodes[n][2], candidate["flange_mm"], abs_tol=1e-6)
               for n, _, f in force if abs(f) > 1e-10)
    assert math.isclose(sum(f for _, d, f in force if d == 2), cfg["profiles"][profile]["static_n"], rel_tol=1e-8)
    ratios = []
    for element in entries["*ELEMENT, TYPE=C3D10, ELSET=EVOLUMES"]:
        corner = [nodes[int(n)] for n in element[1:5]]
        edges = [math.dist(point, other) for i, point in enumerate(corner) for other in corner[i+1:]]
        assert min(edges) > 0
        ratios.append(max(edges)/min(edges))
    assert len(ratios) == candidate["mesh_elements"]
    ratios.sort()
    meshes.append({"variant": variant, "tetrahedra": len(ratios), "nodes": len(nodes),
                   "corner_edge_ratio_p95": ratios[int(.95*len(ratios))],
                   "corner_edge_ratio_max": ratios[-1],
                   "solver_jacobian_check": "All corresponding static/modal/strength jobs completed without a Jacobian error",
                   "support_nodes": len(fixed), "nonzero_load_nodes": sum(abs(f)>1e-10 for _,_,f in force)})
report = {
    "scope": "Synthetic configuration checks",
    "mesh_control": "FreeCAD / Netgen quadratic solid tetrahedra, 2–2.5 mm target",
    "cases": len(set(c[k]["evidence"] for c in rows for k in ("static", "modal", "strength"))),
    "meshes": meshes,
    "deviations": [
        "Netgen substituted for bundled Gmsh after the latter failed to start.",
        "One trial mesh had nonpositive Jacobians. The replacement uses straight midsides and a finer target.",
        "The CAE load acts on the flange tip. A fixed base-edge face substitutes for detailed bolts, weld nuts and mating fixtures in the synthetic DVP.",
        "No project-specific thresholds for the edge ratio, mesh refinement or connection fidelity have been supplied."
    ],
}
(out/"M08_quality.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(f"Verified {report['cases']} distinct cases and {len(meshes)} solid meshes")

