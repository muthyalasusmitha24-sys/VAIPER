"""Build the selected synthetic assembly and validate mating geometry in FreeCAD."""
import FreeCAD as App
import Part

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("decision", type=Path)
args = parser.parse_args()
out = args.decision.resolve()
cad = json.loads((out/"candidate.json").read_text())
geometry = json.loads((ROOT/"demo.json").read_text(encoding="utf-8-sig"))
shop = json.loads((ROOT/"presentation_inputs.json").read_text(encoding="utf-8-sig"))["shop"]
source = ROOT/cad["model"]/"VAIPER_M08.step"
bracket = Part.read(str(source))
assert len(bracket.Solids) == 1 and bracket.isValid()
box = bracket.BoundBox
t = cad["thickness_mm"]
w, b, h = box.XLength, box.YLength, box.ZLength
pitch, offset = geometry["hole_pitch_mm"], geometry["hole_height_mm"]
hole_r = geometry["hole_diameter_mm"]/2
bolt_r = shop["bolt_diameter_mm"]/2
x_positions = [(w-pitch)/2, (w+pitch)/2]
assert abs(h-cad["flange_mm"]) < 1e-6

doc = App.newDocument("VAIPER_Demo_Assembly")


def feature(name, label, shape):
    obj = doc.addObject("Part::Feature", name)
    obj.Label = label
    obj.Shape = shape
    return obj


feature("Bracket", "Selected synthetic bracket", bracket)
v = App.Vector
base_plate = Part.makeBox(w, b-12, 4, v(0,12,-4))
track_plate = Part.makeBox(w, 4, h-12, v(0,-4,12))
bolts, nuts, access = [], [], []
for x in x_positions:
    base_axis, track_axis = v(0,0,1), v(0,1,0)
    base_start, track_start = v(x,offset,-4), v(x,-4,offset)
    base_plate = base_plate.cut(Part.makeCylinder(hole_r, 4, base_start, base_axis))
    track_plate = track_plate.cut(Part.makeCylinder(hole_r, 4, track_start, track_axis))
    for name, start, axis in (("floor", base_start, base_axis), ("seat track", track_start, track_axis)):
        bolt = Part.makeCylinder(bolt_r, t+8, start, axis)
        nut_start = start + axis*(4+t)
        nut = Part.makeCylinder(7, 4, nut_start, axis).cut(Part.makeCylinder(bolt_r, 4, nut_start, axis))
        envelope = Part.makeCylinder(shop["tool_radius_mm"], 16, start-axis*16, axis)
        bolts.append(bolt)
        nuts.append(nut)
        access.append({"interface": name, "x_mm": x, "tool_envelope": envelope,
                       "bolt_bracket_interference_mm3": bolt.common(bracket).Volume})
feature("FloorInterface", "Sample floor interface", base_plate)
feature("TrackInterface", "Sample seat-track interface", track_plate)
feature("BoltEnvelopes", "Nominal bolt cylinders", Part.makeCompound(bolts))
feature("WeldNutEnvelopes", "Nominal weld-nut envelopes", Part.makeCompound(nuts))
doc.recompute()
doc.saveAs(str(out/"M12_assembly.FCStd"))
bracket.exportStep(str(out/"M13_bracket.step"))
reopened = Part.read(str(out/"M13_bracket.step"))
assert abs(reopened.Volume-bracket.Volume) < 1e-4 and reopened.isValid()
for check in access:
    envelope = check.pop("tool_envelope")
    check["approach_interference_mm3"] = sum(envelope.common(p).Volume for p in (bracket, base_plate, track_plate))
    check["outcome"] = "PASS" if max(check["approach_interference_mm3"],
                                      check["bolt_bracket_interference_mm3"]) < 1e-5 else "FAIL"
data = {"status": "DEMONSTRATOR - SYNTHETIC ASSUMPTIONS", "candidate": cad["id"],
        "step_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "nominal_bracket_plate_interference_mm3": [bracket.common(p).Volume for p in (base_plate, track_plate)],
        "fasteners": access,
        "weld_nut_envelope_interference_mm3": [n.common(bracket).Volume for n in nuts],
        "orientation": {
            "floor_reversed_180_degrees": {
                "hole_row_mismatch_mm": abs(b - 2*offset),
                "max_rigid_alignment_radial_clearance_mm": hole_r-bolt_r,
                "fits_at_fixed_demo_datums": abs(b - 2*offset) <= hole_r-bolt_r,
            },
            "left_right_mirror": "Symmetric hole pairs provide no left-right key.",
            "disposition": "Confirm the permitted orientations and add a locating feature or assembly fixture if required.",
        },
        "assembly_sequence": ["Position the floor and seat-track mating interfaces.",
                              "Align the bracket hole pairs with the mating features.",
                              "Check weld-nut position before inserting each bolt.",
                              "Insert bolts along the demonstrated tool axes and use the approved joining specification."],
        "hardware_note": "Solids represent sample envelopes. Threads, weld projections and clamp load are outside this demo assembly."}
(out/"M12_DfA.json").write_text(json.dumps(data, indent=2))
print(json.dumps(data, indent=2))

