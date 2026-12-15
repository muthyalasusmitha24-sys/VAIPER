"""Build the VAIPER demo bracket and its native FreeCAD FEM setup."""
import FreeCAD as App
import Part

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import subprocess
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, default=root / "module08")
parser.add_argument("--mesh-mm", type=float, default=2.5)
parser.add_argument("--thickness-mm", type=float)
parser.add_argument("--flange-mm", type=float)
parser.add_argument("--step", type=Path)
parser.add_argument("--concept", action="store_true")
parser.add_argument("--dimensions", type=Path)
parser.add_argument("--straight-midsides", action="store_true")
args = parser.parse_args()
output = args.output.resolve()
output.mkdir(parents=True, exist_ok=True)
bin_dir = Path(App.getHomePath()) / "bin"
os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ["PATH"]
sys.path.insert(0, str(Path(App.getHomePath()) / "Mod" / "Fem"))

import ObjectsFem
from femmesh.netgentools import NetgenTools
from femtools.ccxtools import FemToolsCcx

spec = json.loads((root / "demo.json").read_text(encoding="utf-8-sig"))
selected = json.loads((root / "demo_output" / "M10_selected.json").read_text())
if args.dimensions and not args.concept:
    spec.update(json.loads(args.dimensions.read_text()))
width, base = spec["width_mm"], spec["base_mm"]
height = args.flange_mm if args.flange_mm is not None else spec.get("flange_mm", selected["flange_mm"])
thickness = args.thickness_mm if args.thickness_mm is not None else spec.get("thickness_mm", selected["thickness_mm"])
sys.path.insert(0, str(root))
from bracket_geometry import make_bracket

solid = Part.read(str(args.step)) if args.step else make_bracket(spec, height, thickness)
assert solid.isValid() and len(solid.Solids) == 1

doc = App.newDocument("VAIPER_M08")
part = doc.addObject("Part::Feature", "Bracket")
part.Label = "Demo bracket with radiused bend and four holes"
part.Shape = solid


def face_at(axis, coordinate):
    matches = [f"Face{i}" for i, face in enumerate(solid.Faces, 1)
               if math.isclose(getattr(face.BoundBox, axis + "Min"), coordinate, abs_tol=1e-6)
               and math.isclose(getattr(face.BoundBox, axis + "Max"), coordinate, abs_tol=1e-6)]
    if not matches:
        raise ValueError(f"No planar faces at {axis}={coordinate}.")
    return matches


analysis = ObjectsFem.makeAnalysis(doc)
analysis.Label = "M08 - linear static demo load case"
material = ObjectsFem.makeMaterialSolid(doc, "DemoSteel")
material.Material = {
    "Name": "Synthetic steel",
    "YoungsModulus": f"{spec['youngs_modulus_mpa']} MPa",
    "PoissonRatio": "0.30",
    "Density": f"{spec['density_kg_mm3'] * 1e9:g} kg/m^3",
}
fixed = ObjectsFem.makeConstraintFixed(doc, "FixedBaseEdgeFace")
fixed_faces = face_at("Z", solid.BoundBox.ZMin) if args.concept else face_at("Y", base)
fixed.References = [(part, face) for face in fixed_faces]
load = ObjectsFem.makeConstraintForce(doc, "FlangeTipForce")
load_faces = face_at("Z", solid.BoundBox.ZMax if args.concept else height)
load.References = [(part, face) for face in load_faces]
load.Direction = (part, [load_faces[0] if args.concept else fixed_faces[0]])
load.Force = f"{spec['demo_load_n']} N"
solver = ObjectsFem.makeSolverCalculiXCcxTools(doc)
solver.AnalysisType = "static"
mesh = ObjectsFem.makeMeshNetgen(doc, "BracketMesh")
mesh.Shape = part
mesh.SecondOrder = True
mesh.SecondOrderLinear = args.straight_midsides
mesh.MaxSize = f"{args.mesh_mm:g} mm"
for member in (material, fixed, load, solver, mesh):
    analysis.addObject(member)
doc.recompute()
with TemporaryDirectory() as mesh_dir:
    mesh.WorkingDirectory = mesh_dir
    mesher = NetgenTools(mesh)
    mesh.Glue = False
    mesh.HealShape = False
    mesh.EndStep = "OptimizeVolume"
    mesher.prepare()
    step_file = str(Path(mesh_dir) / "bracket.step")
    solid.exportStep(step_file)
    worker = Path(mesher.model_file)
    code = worker.read_text()
    assert repr(mesher.brep_file) in code, code.splitlines()[-1]
    code = code.replace(repr(mesher.brep_file), repr(step_file))
    # Netgen 6.2.2608 no longer exposes the element point-count array field.
    for kind in ("faces", "volumes"):
        code = code.replace(f'{kind}["np"]', f'(nod_{kind} != 0).sum(axis=1)')
    for kind in ("face", "volume"):
        order = f"order_{kind}[np_{kind}s[i]]"
        code = code.replace(order, f"{order}[:nod_{kind}s.shape[1]]")
    worker.write_text(code)
    subprocess.run([sys.executable, mesher.model_file], check=True)
    mesher.update_properties()
if not mesh.FemMesh.VolumeCount:
    raise RuntimeError("Netgen returned no volume elements.")
mesh.WorkingDirectory = ""
doc.recompute()
doc.saveAs(str(output / "VAIPER_M08.FCStd"))
solid.exportStep(str(output / "VAIPER_M08.step"))

tools = FemToolsCcx(analysis=analysis, solver=solver)
tools.update_objects()
tools.setup_working_dir(str(output))
problem = tools.check_prerequisites()
if problem:
    raise RuntimeError(problem)
tools.write_inp_file()
deck = Path(tools.inp_file_name)
assert deck.is_file(), str(deck)
report = {
    "case": "Synthetic linear static",
    "valid_solid": solid.isValid(),
    "source_step_sha256": hashlib.sha256(args.step.read_bytes()).hexdigest() if args.step else None,
    "volume_mm3": solid.Volume,
    "mesh_nodes": mesh.FemMesh.NodeCount,
    "volume_elements": mesh.FemMesh.VolumeCount,
    "max_target_size_mm": args.mesh_mm,
    "fixture_face": fixed_faces if args.concept else fixed_faces[0],
    "force_face": load_faces if args.concept else load_faces[0],
    "force_n": spec["demo_load_n"],
    "force_direction": [0, 1, 0],
    "deck": deck.name,
}
(output / "mesh_report.json").write_text(json.dumps(report, indent=2) + "\n")


