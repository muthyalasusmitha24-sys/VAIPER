"""Export viewer meshes from the same STEP models used by the VAIPER demo."""
import FreeCAD
import MeshPart
import Part

import json
from pathlib import Path

root = Path(__file__).resolve().parent
config = json.loads((root/"presentation_inputs.json").read_text(encoding="utf-8-sig"))
out = root/"webapp"/"models"
out.mkdir(exist_ok=True)
for variant in config["variants"]:
    source = root/variant["model"]/"VAIPER_M08.step"
    shape = Part.read(str(source))
    bounds = shape.BoundBox
    assert shape.isValid() and len(shape.Solids) == 1
    assert abs(bounds.ZLength-variant["flange_mm"]) < 1e-5
    mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=.075,
                                  AngularDeflection=.16, Relative=False)
    mesh.write(str(out/(variant["id"]+".stl")))
    print(variant["id"], mesh.CountFacets, "triangles")
