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

## DVP case register and solver pilots

**Engineering evidence → Upstream verification cases** lists the generated CAE cases and physical procedures with their DVP IDs, force and moment vectors, fixtures, acceptance criteria, and result status. It also shows gaps in the handoff. LC3 appears with the 530 N·m source moment and its missing DVP status. The R-point transfer and acceptance setup still need engineering input. LC4 retains the source requirement links that are missing from its generated DVP entry. The case register maps both stiffness directions and keeps fatigue linked to its physical procedure.

Generate the register from the same pinned requirements and run. Use the case option to reproduce the additional solver pilots. Each case needs a fresh evidence directory.

```powershell
python upstream_dvp.py 'C:/path/to/M4-M8-Pipeline/inputs/srb_req_001.json' $upstream presentation_run/upstream_dvp.json
& 'C:/Program Files/FreeCAD 26.3/bin/python.exe' run_upstream_working_load.py $upstream $evidence --case PER_MISUSE
```

The runner supports `PER_WORK`, `PER_MISUSE`, `PER_STIFF_Z`, `PER_STIFF_X`, and `PER_MODAL`, along with the nonlinear pilots described below. It checks the deck force against the DVP and applies the misuse moment about the track rotation node in N·mm. The stiffness checks use directional displacement at the track reference node. The modal report extracts only the eigenvalue table and leaves directional acceptance pending review. The misuse result describes the linear-elastic response and leaves permanent deformation pending. [CalculiX rigid-body load convention](https://feacluster.com/CalculiX/ccx_2.18/doc/ccx/node320.html)

Committed [DVP cases](../presentation_run/upstream_dvp.json) and [solver reports](../presentation_run/upstream_dvp_results.json) are linked by concept, case ID, and DVP, mesh, and node-set fingerprints. Requirement outcomes combine all linked cases and procedures. Engineering release requires reviewed project evidence.

The gusseted L pilot achieved **10.56 kN/mm vertical** against a **5.0 kN/mm** minimum and **21.77 kN/mm fore-aft** against a **2.0 kN/mm** minimum. The misuse solve includes the 150 N·m moment and still needs residual-set evidence. The first two computed modes are **15.70 Hz** and **19.54 Hz**. The DVP applies the 20 Hz limit by direction, so the modal disposition remains pending.

## Nonlinear DVP pilots

Use `--case LC1`, `LC2`, `LC4`, or `LC7` with the same runner, upstream run directory, and a fresh evidence directory for each case. The runner preserves the upstream force vector, geometric nonlinearity, and placeholder plastic law. For a completed solve it extracts the load history, loaded displacement, stress, and equivalent plastic strain. For an incomplete solve it records the last converged load increment when available and leaves full-load metrics empty. The CLI saves the actual CalculiX deck, log, and field files in the evidence directory.

The default run preserves the upstream increment controls. For diagnostic retries, `--initial-increment` changes the starting increment and allows increments up to the full step with solver cutbacks. The report records the override and hashes the modified deck. Use `--timeout` to set the solver runtime in seconds. [CalculiX static-step controls](https://www.dhondt.de/ccx_2.15.pdf#page=483)

| Case | Evidence required for DVP disposition |
|---|---|
| LC1 frontal pulse | Approved equivalent load mapping, fracture evidence, and unload or physical-test data for the 5 mm permanent set limit. |
| LC2 rearward pulse | Approved rearward load mapping and evidence of fracture resistance and anchorage integrity. |
| LC4 belt anchorage | Approved belt load path, coupon material curve, bracket and weld-nut/fastener failure assessment, and verification at the required capacity margin. |
| LC7 dynamic envelope | Engineer-approved dynamic verification or a justified static equivalent with appropriate fracture evidence. |

LC1, LC2, and LC7 reached full nominal load with the recorded increment override. Peak loaded displacements were 0.228, 0.226, and 0.345 mm, respectively.

### LC4 convergence and timing

The first LC4 run reached 20% of nominal load in two increments before its 600-second runtime limit. In the second run, the solver attempted the full load in one increment and reported divergence after the fifth iteration. It cut the increment to 25%, converged in six iterations, and was still solving the next increment at the 480-second limit. The timeout came from the VAIPER runner. The rejected full-load increment indicates numerical nonconvergence for that attempt.

The rerun starts at 25% and retains adaptive cutbacks. It uses the same mesh, DVP force vector, corrected support, and upstream plastic curve. At the converged 40.625% increment, the diagnostic nodal equivalent plastic strain peaked at 0.210 while the placeholder curve's final tabulated strain is 0.160. Review the material curve and the local strain field before using this model to assess capacity.

```powershell
$env:OMP_NUM_THREADS = '8'
& 'C:/Program Files/FreeCAD 26.3/bin/python.exe' run_upstream_working_load.py $upstream $evidence --case LC4 --initial-increment 0.25 --timeout 2400
```

The alternative run uses the PaStiX-enabled `ccx_static.exe` from the [official CalculiX 2.23 Windows archive](https://www.dhondt.de/calculix_2.23_4win.zip). Pass its path with `--ccx`, set `--linear-solver PASTIX`, and use a new evidence directory. This changes the equation solver and preserves the upstream mechanical inputs. Both solver runs reproduced the 40.625% snapshot metrics and rejected the 1.5625-percentage-point increment starting at 42.1875% of nominal load. They reduced it to about 0.3906 percentage points.

SPOOLES converged through **44.53%** in 40 minutes and PaStiX through **47.66%** in 35 minutes. Both runs reached their time limits. The PaStiX history records a further cutback to about 0.0977 percentage points near 47% load. The last accepted load was about **6.20 kN** of the 13 kN nominal vector. The report preserves all four attempts and leaves full-load fields, fracture, joint failure, and the 1.2× capacity check pending.

## Inputs needed to define LC3

The source defines a rearward **530 N·m** seat-back moment about the seat R-point. The DVP needs the input geometry and load transfer from the seat to the bracket.

1. The approved seat and rear-inboard bracket CAD revisions, plus the **R-point X, Y, Z** in millimetres and the drawing or CAD datum locating it.
2. The vehicle coordinate axes, the moment axis and sign, and the load application point and history.
3. The force and moment components at the seat-track interface, with the assumed distribution across the feet. An approved seat-and-track assembly model can supply these reactions instead.
4. The floor and seat-track fixture, bolt, and weld-nut definitions, including applicable contact and preload assumptions.
5. The acceptance measures, evaluation locations, and evidence needed for **SRB-SAF-001** and **SRB-SAF-002**.

## Corrections still open

| Owner | Correction | Completion evidence |
|---|---|---|
| Upstream M4–M6 | Regenerate interface tags after edits. Require geometry and DfM gates before ranking. Keep analytical estimates distinct from solved results. Record DFMEA review and engineer selection against the exact revision. | Selected concept identity, current tags and artifacts, screening disposition, and engineer approval. |
| Upstream M7 | Generate complete case coverage in the source pipeline. Approve LC3 load transfer, nonlinear load definitions, residual-set unloading or physical testing, and quantitative acceptance rules. | Reviewed requirement-to-DVP mapping and explicit load vectors, moments, fixtures, units, and extraction rules. |
| Upstream M8 | Apply the fixture correction in the shared deck generator and verify all referenced sets and solver runs. Review local mesh checks, bolt/preload and weld-nut models, and material curves with engineering. | Validated solver decks and mesh evidence for each approved case, with deviations recorded. |
| VAIPER M9 | Extend the case register and pilots to the full approved DVP. Confirm directional modal acceptance, nonlinear extraction, result locations, and physical evidence. | Full RTM results linked to reviewed CAD, DVP, deck, solver, and test evidence. |
| VAIPER M10 | Compare candidates on the same applicable cases and enforce eligibility before applying weights. Use reviewed INR-per-foot assumptions for production ranking. | Comparable checks and reproducible ranking with recorded weights and cost inputs. |
| VAIPER M11–M13 | Generate the selected concept's forming, assembly, and drawing package using reviewed shop rules, mating geometry, hardware, tolerances, and DFMEA special characteristics. | Concept-specific manufacturing and assembly evidence and an engineer-reviewed drawing package. |
