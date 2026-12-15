# M4–M8 handoff into VAIPER

The upstream [M4–M8 pipeline](https://github.com/jackfarrell1221/M4-M8-Pipeline/tree/e5b49bee4ee00dd840021c2dd9167fb01927626b) generates the seat-riser concepts, DVP, traceability links, and solver decks. VAIPER's working-load pilot uses the selected concept and the generated upstream deck. The 500–600 N demo uses separate fixtures and limits.

## Verified working-load pilot

The upstream run selected `C5_gusseted_L_2p5` and produced nine decks. The original `PER_WORK` deck failed in CalculiX because node 68's Z degree of freedom was both rigidly coupled and directly restrained. The floor-hole and floor-pad sets shared 78 nodes.

The pilot retains the grounded floor-hole coupling and restrains Z only on the remaining floor-pad nodes. It preserves the upstream mesh, load vector, and case IDs. The solution compares peak nodal von Mises stress with the DVP limit. Loaded movement and residual set after unloading are separate measurements. The requirement stays pending when the stress check passes and residual-set evidence is unavailable.

Run the upstream orchestrator first. From VAIPER, pass the upstream run directory and a new evidence directory to the pilot using FreeCAD's bundled Python.

```powershell
$upstream = 'C:/path/to/M4-M8-Pipeline/runs/full_m4_m8_demo'
$evidence = 'C:/path/to/new-working-load-evidence'
& 'C:/Program Files/FreeCAD 26.3/bin/python.exe' run_upstream_working_load.py $upstream $evidence
```

The runner saves the corrected inputs, solver log, raw fields, and JSON result with input fingerprints. The committed [pilot result](../presentation_run/upstream_working_load.json) is also linked in the app's Engineering evidence section.

## Corrections still open

| Owner | Correction | Completion evidence |
|---|---|---|
| Upstream M4–M6 | Regenerate interface tags after edits. Require geometry and DfM gates before ranking. Keep analytical estimates distinct from solved results. Record DFMEA review and engineer selection against the exact revision. | Selected concept identity, current tags and artifacts, screening disposition, and engineer approval. |
| Upstream M7 | Generate case coverage from the requirements. Resolve missing LC3, the misuse moment, residual-set unloading or physical testing, and quantitative acceptance rules. | Reviewed requirement-to-DVP mapping and explicit load vectors, moments, fixtures, units, and extraction rules. |
| Upstream M8 | Apply the fixture correction in the shared deck generator and verify all referenced sets and solver runs. Review local mesh checks, bolt/preload and weld-nut models, and material curves with engineering. | Validated solver decks and mesh evidence for each approved case, with deviations recorded. |
| VAIPER M9 | Generalize the pilot to an approved, versioned DVP and M8 package. Validate static, modal, and nonlinear extraction, including units, evaluation regions, and pending physical tests. | Case selector and RTM results linked to immutable CAD, DVP, deck, and solver evidence. |
| VAIPER M10 | Compare candidates on the same applicable cases and enforce eligibility before applying weights. Use reviewed INR-per-foot assumptions for production ranking. | Comparable checks and reproducible ranking with recorded weights and cost inputs. |
| VAIPER M11–M13 | Generate the selected concept's forming, assembly, and drawing package using reviewed shop rules, mating geometry, hardware, tolerances, and DFMEA special characteristics. | Concept-specific manufacturing and assembly evidence and an engineer-reviewed drawing package. |
