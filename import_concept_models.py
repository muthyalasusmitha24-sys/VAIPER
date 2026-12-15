"""Convert the upstream concept STEP exports into viewer meshes and a catalog."""
import FreeCAD
import MeshPart
import Part

import argparse
import json
from pathlib import Path
import shutil

OUTPUT = Path(__file__).resolve().parent / "webapp" / "concepts"
SOURCE = "https://github.com/jackfarrell1221/M4-M8-Pipeline/tree/e5b49bee4ee00dd840021c2dd9167fb01927626b"
CONCEPTS = (
    ("flanged-l", "C3_flanged_L_2p5", "Flanged L", "Offset floor and seat-track mounting pads joined by a bent web."),
    ("gusseted-l", "C5_gusseted_L_2p5", "Gusseted L", "Flanged L geometry with side reinforcement along both mounting pads."),
    ("ribbed-hat", "C1_hat_rib_2p5", "Ribbed hat", "Raised track pad, two floor pads, and reinforced side webs."),
    ("u-channel", "C4_u_channel_2p5", "U-channel", "Two channel walls support a raised track saddle over the floor plate."),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path, help="Directory containing upstream STEP and metadata files")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    catalog = []
    for ident, upstream, name, description in CONCEPTS:
        source = args.source_directory / (upstream + ".step")
        metadata = json.loads((args.source_directory / (upstream + "_metadata.json")).read_text(encoding="utf-8"))
        shape = Part.read(str(source))
        if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1 or shape.Volume <= 0:
            raise ValueError(f"{upstream} must be a single valid solid.")
        mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=.075, AngularDeflection=.16, Relative=False)
        if mesh.CountFacets == 0:
            raise ValueError(f"{upstream} did not produce a display mesh.")
        bounds = shape.BoundBox
        target = OUTPUT / (ident + ".step")
        if source.resolve() != target.resolve():
            shutil.copyfile(source, target)
        mesh.write(str(OUTPUT / (ident + ".stl")))
        catalog.append({"id": ident, "name": name, "description": description, "upstream_id": upstream,
                        "parameters": metadata["parameters"], "tagged_regions": metadata["tagged_regions"],
                        "size_mm": [round(v, 2) for v in (bounds.XLength, bounds.YLength, bounds.ZLength)],
                        "mass_g": round(shape.Volume*.00785, 1), "triangles": mesh.CountFacets})
        print(f"{name}: {mesh.CountFacets} triangles, {catalog[-1]['mass_g']} g")
    (OUTPUT / "catalog.json").write_text(
        json.dumps({"source": SOURCE, "concepts": catalog}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
