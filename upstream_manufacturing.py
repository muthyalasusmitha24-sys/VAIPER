"""Bridge upstream M4 manufacturing evidence and M5 should-cost to VAIPER."""

import argparse
import json
from pathlib import Path

from upstream_dvp import json_from, step_geometry_sha256


CATALOG = Path(__file__).resolve().parent / "webapp/concepts/catalog.json"


def import_screening(catalog_path, m4_dir, requirements_path):
    catalog = json_from(catalog_path)
    requirements = json_from(requirements_path)
    outputs = {row["artifact"]["parameters"]["concept_id"]: row
               for row in json_from(m4_dir / "m4_summary.json")}
    catalog["manufacturing"] = {
        "document_id": requirements["document_id"],
        "revision": requirements["revision"],
        "mass_limit_g": requirements["assumptions"]["A23"]["max_mass_g_per_foot"],
        "cost_limit_inr": requirements["assumptions"]["A24"]["max_inr_per_foot"],
    }
    for concept in catalog["concepts"]:
        upstream_id = concept["upstream_id"]
        row = outputs[upstream_id]
        artifact = row["artifact"]
        upstream_hash = step_geometry_sha256(m4_dir / f"{upstream_id}.step")
        local_hash = step_geometry_sha256(catalog_path.parent / f'{concept["id"]}.step')
        if upstream_hash != local_hash or artifact["parameters"] != concept["parameters"]:
            raise ValueError(f"Upstream manufacturing evidence does not match {concept['id']}.")
        concept.update(dfm=row["dfm"], step_geometry_sha256=local_hash)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")


def cost_breakdown(mass_g, template):
    """Use the pinned upstream M5 assumptions, expressed in INR per foot."""
    net_kg = mass_g / 1000
    gross_kg = net_kg / 0.70
    material = gross_kg * 85 - (gross_kg - net_kg) * 28
    die_capex = {"hat_with_rib": 2200000, "u_channel": 2000000,
                 "gusseted_L": 1700000, "flanged_L": 1400000}[template]
    tooling = die_capex / (80000 * 12 * 3)
    operations = {"stamping_inr": 4.5, "weld_nut_inr": 6.2, "ecoat_inr": 4.8, "overhead_inr": 3.0}
    conversion = sum(operations.values())
    return {
        "material_inr": round(material, 2),
        "tooling_amort_inr": round(tooling, 2),
        **operations,
        "conversion_inr": round(conversion, 2),
        "total_inr": round(material + tooling + conversion, 2),
    }


def manufacturing(concept, limits):
    mass_g = concept["mass_g"] if concept.get("dfm") is None else concept["dfm"]["metrics"]["mass_g"]
    return {"dfm": concept.get("dfm"),
            "cost": cost_breakdown(mass_g, concept["parameters"]["template_name"]),
            "basis": limits}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("m4_dir", type=Path)
    parser.add_argument("requirements", type=Path)
    args = parser.parse_args()
    import_screening(CATALOG, args.m4_dir, args.requirements)
