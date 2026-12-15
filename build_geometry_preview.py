"""Generate an editable-dimensions preview without remeshing or running CAE."""
import FreeCAD
import MeshPart

import json
from pathlib import Path
import sys

from bracket_geometry import make_bracket

folder = Path(sys.argv[1])
dimensions = json.loads((folder / "dimensions.json").read_text())
shape = make_bracket(dimensions, dimensions["flange_mm"], dimensions["thickness_mm"])
shape.exportStep(str(folder / "bracket.step"))
mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=.075,
                              AngularDeflection=.16, Relative=False)
if mesh.CountFacets == 0:
    raise ValueError("No display mesh could be generated.")
mesh.write(str(folder / "bracket.stl"))
