"""Run static, modal and strength checks on the exact saved STEP revision."""
import FreeCAD as App

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

import run_presentation_cae as cae

ROOT = Path(__file__).resolve().parent


def lateral_deck(base):
    match = re.search(r"(?ims)^\*CLOAD[^\n]*\n(.*?)(?=^\*[^*])", base)
    node_block = cae.section(base, "NODE")
    nodes = [(int(n), float(z)) for n, _, _, z in
             (line.split(",") for line in node_block[1].splitlines())]
    low, high = min(z for _, z in nodes), max(z for _, z in nodes)
    top = [node for node, z in nodes if math.isclose(z, high, abs_tol=1e-5)]
    fixed_set = cae.section(base, "NSET,NSET=FIXEDBASEEDGEFACE")
    if fixed_set is None:
        raise ValueError("The fixed floor node set is missing.")
    fixed = {int(node) for node in re.findall(r"\d+", fixed_set[1])}
    if len(top) < 3 or len(fixed) < 3 or fixed.intersection(top):
        raise ValueError("The floor and track load regions were not resolved.")
    if any(not math.isclose(z, low, abs_tol=1e-5) for node, z in nodes if node in fixed):
        raise ValueError("Fixed nodes are outside the underside mounting faces.")
    lines = "".join(f"{node},2,{500/len(top):.12g}\n" for node in top)
    return base[:match.start(1)] + lines + base[match.end(1):]


def solve(args):
    args.out = args.out.resolve()
    cae.OUT = args.out
    mesh_path = args.out / "mesh_report.json"
    deck_path = args.out / "BracketMesh.inp"
    fingerprint = hashlib.sha256(args.step.read_bytes()).hexdigest()
    prior_mesh = json.loads(mesh_path.read_text()) if mesh_path.is_file() else {}
    if not deck_path.is_file() or prior_mesh.get("source_step_sha256") != fingerprint:
        cmd = [sys.executable, str(ROOT / "module08/build_freecad.py"), "--output", str(args.out),
               "--step", str(args.step), "--mesh-mm", "3", "--straight-midsides"]
        if args.concept:
            cmd.append("--concept")
        elif args.dimensions:
            cmd.extend(["--dimensions", str(args.dimensions)])
        subprocess.run(cmd, check=True, cwd=ROOT)
    mesh = json.loads(mesh_path.read_text())
    deck = deck_path.read_text()
    if args.concept:
        deck = lateral_deck(deck)
    fraction = (args.load - 500) / 100
    profile = {**cae.cfg["profiles"]["reference"], "static_n": args.load, "strength_n": 650 + 130*fraction}
    results = {"load_n": args.load, "strength_n": profile["strength_n"],
               "mesh": mesh, "cad_sha256": fingerprint,
               "mass_kg": mesh["volume_mm3"]*7.85e-6,
               "fixture": "Fixed bottom mounting faces, lateral load on top track face" if args.concept
                          else "Fixed base edge, lateral load on flange tip"}
    for kind in ("static", "modal", "strength"):
        print(f"Running {kind} at {args.load:g} N", flush=True)
        name = "shared" if kind == "modal" else f"{args.load:g}N"
        results[kind] = cae.run_case({"id":"cad"}, name, kind, deck, profile)
    results["limits"] = {key: profile[key] for key in (
        "displacement_limit_mm", "stress_limit_mpa", "frequency_min_hz", "plastic_strain_limit")}
    target = args.out / f"{args.load:g}N.json"
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(results, indent=2), encoding="utf-8")
    temp.replace(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--load", type=float, required=True)
    parser.add_argument("--concept", action="store_true")
    parser.add_argument("--dimensions", type=Path)
    solve(parser.parse_args())

