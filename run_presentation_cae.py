"""Run and check the three synthetic CAE cases on each prepared FreeCAD mesh."""
import FreeCAD as App

import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "presentation_run"
BIN = Path(App.getHomePath()) / "bin"
sys.path.insert(0, str(Path(App.getHomePath()) / "Mod" / "Fem"))
from feminout.importCcxFrdResults import read_frd_result

cfg = json.loads((ROOT / "presentation_inputs.json").read_text(encoding="utf-8-sig"))


def section(deck, keyword):
    return re.search(rf"(?im)^\*{keyword}[^\n]*\n((?:[^*\n].*\n)*)", deck)


def with_load(deck, target):
    match = re.search(r"(?ims)^\*CLOAD[^\n]*\n(.*?)(?=^\*[^*])", deck)
    lines = match[1].splitlines()
    rows = [line.strip().split(",") for line in lines
            if line.strip() and not line.lstrip().startswith("**")]
    total = sum(float(value) for _, direction, value in rows if int(direction) == 2)
    assert math.isclose(total, 500, abs_tol=1e-6)
    scaled = "\n".join(f"{node},{axis},{float(value) * target / total:.12g}"
                       for node, axis, value in rows)
    return deck[:match.start(1)] + scaled + "\n" + deck[match.end(1):]


def make_deck(base, kind, profile):
    if kind == "static":
        return with_load(base, profile["static_n"])
    if kind == "modal":
        mesh = base[:re.search(r"(?im)^\*STEP", base).start()]
        mesh = re.sub(r"(?im)^(\*ELASTIC[^\n]*\n[^\n]+)",
                      lambda m: f"{m[0]}\n*DENSITY\n{cfg['material']['density_tonne_mm3']}", mesh)
        return mesh + section(base, "BOUNDARY")[0] + "*STEP\n*FREQUENCY\n6\n*END STEP\n"
    deck = with_load(base, profile["strength_n"])
    curve = "\n".join(f"{stress},{strain}" for stress, strain in cfg["material"]["plastic_curve_mpa_strain"])
    deck = re.sub(r"(?im)^(\*ELASTIC[^\n]*\n[^\n]+)", lambda m: m[0] + "\n*PLASTIC\n" + curve, deck)
    deck = deck.replace("*STEP, INC=2000", "*STEP, NLGEOM, INC=100")
    deck = re.sub(r"(?im)^(\*STATIC[^\n]*\n)[^\n]+", r"\g<1>0.2,1.0,0.001,0.25", deck)
    return deck.replace("\nS, E\n", "\nS, E, PEEQ\n")


def von_mises(values):
    x, y, z, xy, xz, yz = values
    return math.sqrt(((x-y)**2 + (x-z)**2 + (y-z)**2)/2 + 3*(xy**2 + xz**2 + yz**2))


def evaluate(case, kind, profile):
    if kind == "modal":
        freq = []
        for line in (case / "case.dat").read_text().splitlines():
            fields = line.split()
            if len(fields) == 5 and fields[0].isdigit():
                freq.append(float(fields[3]))
        assert len(freq) == 6 and all(f > 0 for f in freq)
        return {"frequency_hz": freq[0], "frequencies_hz": freq}
    data = read_frd_result(str(case / "case.frd"))
    rows = data["Results"]
    last = rows[-1]
    assert math.isclose(last["time"], 1, abs_tol=1e-5), last["time"]
    reaction = tuple(map(float, (case / "case.dat").read_text().splitlines()[-1].split()))
    target = profile["strength_n" if kind == "strength" else "static_n"]
    assert len(reaction) == 3 and math.isclose(reaction[1], -target, rel_tol=.01), reaction
    displacement = max(math.sqrt(sum(c*c for c in vec)) for vec in last["disp"].values())
    hotspot = max(last["stress"], key=lambda node: von_mises(last["stress"][node]))
    result = {"displacement_mm": displacement,
              "von_mises_mpa": von_mises(last["stress"][hotspot]),
              "hotspot_node": hotspot, "hotspot_xyz_mm": list(data["Nodes"][hotspot]),
              "reaction_n": reaction}
    if kind == "strength":
        result["plastic_strain"] = max(last["peeq"].values())
        result["load_displacement"] = [
            {"force_n": state["time"] * target,
             "max_displacement_mm": max(math.sqrt(sum(c*c for c in v)) for v in state["disp"].values())}
            for state in rows]
    return result


def run_case(variant, name, kind, base, profile):
    case = OUT / "cases" / name / variant["id"] / kind
    case.mkdir(parents=True, exist_ok=True)
    deck = make_deck(base, kind, profile)
    deck_path = case / "case.inp"
    fingerprint = hashlib.sha256(deck.encode()).hexdigest()
    metrics_path = case / "metrics.json"
    if metrics_path.exists():
        result = json.loads(metrics_path.read_text())
        if result["deck_sha256"] == fingerprint:
            return result
    deck_path.write_text(deck, encoding="ascii")
    with (case / "solver.log").open("w") as log:
        proc = subprocess.run([str(BIN / "ccx.exe"), "-i", "case"], cwd=case,
                              stdout=log, stderr=subprocess.STDOUT, timeout=240,
                              env={**os.environ, "OMP_NUM_THREADS": "4"})
    log = (case / "solver.log").read_text(errors="replace")
    if proc.returncode or "Job finished" not in log or "*ERROR" in log:
        raise RuntimeError(f"Solver failed. See {case / 'solver.log'}")
    result = evaluate(case, kind, profile)
    result.update(deck_sha256=fingerprint, evidence=str(case.relative_to(ROOT)), solver="CalculiX 2.23")
    metrics_path.write_text(json.dumps(result, indent=2))
    return result


def main():
    checks = []
    candidates = []
    only_variant = sys.argv[1] if len(sys.argv) == 2 else None
    for variant in cfg["variants"]:
        if only_variant and variant["id"] != only_variant:
            continue
        folder = ROOT / variant["model"]
        base = (folder / "BracketMesh.inp").read_text()
        mesh = json.loads((folder / "mesh_report.json").read_text())
        variant = {**variant, "mass_kg": mesh["volume_mm3"] * 7.85e-6,
                   "mesh_elements": mesh["volume_elements"], "mesh_target_mm": mesh["max_target_size_mm"],
                   "mesh_nodes": mesh["mesh_nodes"], "cad_deck_sha256": hashlib.sha256(base.encode()).hexdigest()}
        for name, profile in cfg["profiles"].items():
            result = {"profile": name, **variant}
            for kind in ("static", "modal", "strength"):
                print(f"{name} {variant['id']} {kind}", flush=True)
                try:
                    result[kind] = run_case(variant, "shared" if kind == "modal" else name, kind, base, profile)
                except (RuntimeError, OSError, AssertionError, ValueError, KeyError, IndexError,
                        subprocess.TimeoutExpired) as exc:
                    result[kind] = {"blocked": str(exc) or "Output failed a validation check"}
                    print(result[kind], flush=True)
            for ident, kind, metric, limit, lower in [
                ("STATIC-DISP", "static", "displacement_mm", "displacement_limit_mm", True),
                ("STATIC-STRESS", "static", "von_mises_mpa", "stress_limit_mpa", True),
                ("MODAL-F1", "modal", "frequency_hz", "frequency_min_hz", False),
                ("STRENGTH-PEEQ", "strength", "plastic_strain", "plastic_strain_limit", True),
            ]:
                value = result[kind].get(metric)
                threshold = profile[limit]
                outcome = "BLOCKED" if value is None else (
                    "PASS" if (value <= threshold if lower else value >= threshold) else "FAIL")
                checks.append({"profile": name, "variant": variant["id"], "requirement": ident,
                               "limit": threshold, "value": value, "outcome": outcome,
                               "evidence": result[kind].get("evidence", result[kind].get("blocked"))})
            candidates.append(result)
    if only_variant:
        if not candidates:
            raise ValueError(f"Unknown variant: {only_variant}")
        return
    (OUT / "results.json").write_text(json.dumps(candidates, indent=2))
    with (OUT / "RTM.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, checks[0])
        writer.writeheader()
        writer.writerows(checks)


if __name__ == "__main__":
    main()

