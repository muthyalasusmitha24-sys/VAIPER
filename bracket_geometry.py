"""Build the radiused VAIPER bracket in FreeCAD."""
import FreeCAD as App
import Part
import math


def make_bracket(spec, height, thickness):
    width, base = spec["width_mm"], spec["base_mm"]
    radius = spec["inside_radius_mm"]
    outer = radius + thickness
    fillet_factor = 1 - math.sqrt(0.5)


    def point(y, z):
        return App.Vector(0, y, z)


    def line(start, end):
        return Part.makeLine(point(*start), point(*end))


    def arc(start, middle, end):
        return Part.Arc(point(*start), point(*middle), point(*end)).toShape()


    profile = Part.Wire([
        line((base, 0), (outer, 0)),
        arc((outer, 0), (outer * fillet_factor, outer * fillet_factor), (0, outer)),
        line((0, outer), (0, height)),
        line((0, height), (thickness, height)),
        line((thickness, height), (thickness, outer)),
        arc((thickness, outer), (thickness + radius * fillet_factor,) * 2, (outer, thickness)),
        line((outer, thickness), (base, thickness)),
        line((base, thickness), (base, 0)),
    ])
    solid = Part.Face(profile).extrude(App.Vector(width, 0, 0))
    hole_radius = spec["hole_diameter_mm"] / 2
    pitch = spec["hole_pitch_mm"]
    count = int(spec.get("holes_per_row", 2))
    start = (width - (count - 1) * pitch) / 2
    for position in range(count):
        x = start + position * pitch
        hole = spec["hole_height_mm"]
        solid = solid.cut(Part.makeCylinder(hole_radius, thickness + 2,
                                           App.Vector(x, spec.get("base_hole_height_mm", hole), -1), App.Vector(0, 0, 1)))
        solid = solid.cut(Part.makeCylinder(hole_radius, thickness + 2,
                                           App.Vector(x, -1, hole), App.Vector(0, 1, 0)))
    solid = solid.removeSplitter()
    if not solid.isValid() or len(solid.Solids) != 1:
        raise ValueError("The dimensions did not produce one valid bracket solid.")
    return solid
