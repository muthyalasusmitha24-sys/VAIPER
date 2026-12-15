"""Verify a VAIPER static solver run and save its result in the FreeCAD document."""
import FreeCAD as App

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from shutil import copyfile

sys.path.insert(0, str(Path(App.getHomePath()) / "Mod" / "Fem"))
from feminout.importCcxFrdResults import importFrd

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("case", type=Path)
args = parser.parse_args()
case = args.case.resolve()
report_file = case / "mesh_report.json"
report = json.loads(report_file.read_text())
doc = App.openDocument(str(case / "VAIPER_M08.FCStd"))
bounds = doc.Bracket.Shape.BoundBox

sections = defaultdict(list)
for line in (case / "BracketMesh.inp").read_text().splitlines():
    if not line.strip() or line.startswith("**"):
        continue
    if line.startswith("*"):
        keyword = line.upper()
    else:
        sections[keyword].append(line)

nodes = {int(fields[0]): tuple(map(float, fields[1:]))
         for fields in map(lambda row: row.split(","), sections["*NODE, NSET=NALL"])}
fixed = [int(row.split(",")[0]) for row in sections["*NSET,NSET=FIXEDBASEEDGEFACE"]]
loads = [(int(node), int(axis), float(force))
         for node, axis, force in (row.split(",") for row in sections["*CLOAD"])]
assert fixed and loads
assert all(math.isclose(nodes[node][1], bounds.YMax, abs_tol=1e-6) for node in fixed)
assert all(math.isclose(nodes[node][2], bounds.ZMax, abs_tol=1e-6)
           for node, _, force in loads if abs(force) > 1e-10)
resultant = [sum(force for _, axis, force in loads if axis == i) for i in (1, 2, 3)]
expected = [value * report["force_n"] for value in report["force_direction"]]
assert all(math.isclose(value, target, abs_tol=1e-6)
           for value, target in zip(resultant, expected))

reaction = list(map(float, (case / "BracketMesh.dat").read_text().splitlines()[-1].split()))
assert len(reaction) == 3
assert all(math.isclose(value, -target, abs_tol=1e-4)
           for value, target in zip(reaction, expected))

result = doc.getObject("Static_Results")
if result is None:
    importFrd(str(case / "BracketMesh.frd"), doc.Analysis, "Static_")
    result = doc.getObject("Static_Results")
    doc.recompute()
    with TemporaryDirectory() as temp:
        result_file = Path(temp) / "VAIPER_Static_Result.FCStd"
        doc.saveAs(str(result_file))
        copyfile(result_file, case / result_file.name)
assert len(result.DisplacementLengths) == len(result.vonMises) == len(nodes)
assert all(map(math.isfinite, result.DisplacementLengths))
assert all(map(math.isfinite, result.vonMises))
report.update({
    "mesh_type": "C3D10 quadratic tetrahedra",
    "validated_static_reaction_n": reaction,
    "static_solver_status": "Completed in CalculiX 2.23",
    "max_static_displacement_mm": max(result.DisplacementLengths),
    "max_nodal_von_mises_mpa": max(result.vonMises),
})
report_file.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))


