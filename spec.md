# VAIPER seat-bracket engineering specification

## Scope and completion

The current delivery is a **presentation-ready M8–M13 demonstrator and reusable engineering tool**. Run the workflow from sample CAD and a sample verification plan through simulation, weighted design ranking, manufacturing and assembly checks, tolerancing, and a draft drawing package. Engineers own input approval, design selection, and any future production release.

The current synthetic bracket is the development fixture for this work. Keep its evidence usable while building out the workflow. Project completion requires project inputs, project runs, and the engineering gates described below. Use the accepted M13 package as the handoff to M14 process planning. M14 manufacturing process planning and M15 machine programming are outside this specification.

Two run types share the same workflow.

| Run type | Purpose | Completion evidence |
|---|---|---|
| Demonstrator | Exercise the workflow with explicit sample geometry, loading, material, mating parts, and shop assumptions. | Reproducible outputs, traceable checks, and labeled assumptions. A draft drawing can demonstrate the release format. |
| Project | Evaluate the approved bracket using authoritative interfaces, material, DVP, and shop capability. | Reviewed M8–M12 evidence and the signed M13 release package. |

All modules use millimeters, newtons, MPa, and seconds for engineering exchange unless an input explicitly declares a different unit. Convert solver density to a consistent mass unit. Record document revisions and unit conversions in the run manifest.

## Existing baseline

The implemented presentation run and its remaining limits are recorded in the [demonstrator evidence](presentation_run/README.md). Open the [interactive trade-off tool](presentation_run/index.html) to change weights and compare the two synthetic load profiles. The table below records the development baseline that preceded this run.

| Module | Available in this workspace | Work remaining |
|---|---|---|
| M8 | [FreeCAD model](module08/VAIPER_M08.FCStd) with a radiused bend, four holes, solid mesh, synthetic steel, static fixture and load. Static and modal CalculiX decks and solver artifacts. [Build script](module08/build_freecad.py). | Approved part and DVP inputs, CAD parameter schema, connection models, nonlinear strength deck, and formal mesh and CAE procedure checks for each applicable case. |
| M9 | Static and modal demo runs, reaction check, two-mesh comparison for the original design, and imported static results. [Verification record](module09/README.md). | DVP-based static, modal, and nonlinear assessments, hotspot evidence, and requirements traceability matrix (RTM) updates. |
| M10 | Analytical design grid and one full-FEA geometry trial. The 4.5 mm trial passed the synthetic static checks. | Full experiment, validated surrogate, robustness checks, full-FEA confirmation, and engineer selection. |
| M11 | Sample rule checks, bend calculations, and flat-pattern DXF from the Python demonstrator. | Check and unfold the chosen CAD revision against the applicable material and shop rules. |
| M12 | Demo tool-envelope estimate and draft assembly sequence. | Mating CAD, hardware and tool geometry, interference and orientation checks, and approval. |
| M13 | Draft dimensions and a synthetic hole-fit Monte Carlo simulation. | Approved datum and tolerance scheme, mating-part stack-up, CAD-derived drawing, checked exports, and release. |

The original 3 mm demo bracket reached 1.281 mm displacement and 285.1 MPa peak nodal equivalent stress on the 2.0 mm target mesh. The 4.5 mm trial reached 0.383 mm and 130.5 MPa under the same nominal 500 N load. These figures apply to an idealized fixture and linear-elastic steel. A trial that passes static screening still needs the modal, strength, manufacturing, and assembly checks applicable to its release.

## Input register

Use the [upstream handoff review](docs/upstream-handoff.md) to track integration with `SRB-REQ-001`. The gusseted L working-load pilot consumes one upstream DVP and deck. Project verification requires approval of the complete input set, fixture model, load cases, and acceptance criteria.

Request missing project inputs by owner. Record each as received, under review, approved, or missing, with its revision and the module it blocks. Continue available demonstrator work using visibly labeled assumptions.

| Input | Required content | Expected source | Used by |
|---|---|---|---|
| Bracket and interface CAD | Native parametric CAD or approved source geometry, parameter IDs, reference coordinate system, mounting faces and holes, vehicle keep-outs, and mating seat-track and floor parts. | Design engineer or customer | M8, M10–M13 |
| DVP and RTM | Requirement and case IDs, force or displacement history, magnitude, direction, application region, fixture, allowable limits, result location and reduction method, and static/modal/strength case applicability. | Verification engineer, M7 | M8–M10, M13 |
| Material definition | Grade, thickness range, elastic modulus, Poisson ratio, density, yield data, and traceable plastic stress–strain data spanning the expected strain range. Include curve convention and any approved extrapolation. | Materials engineer or supplier | M8–M11, M13 |
| CAE procedure | Solver and element choices, mesh sizing controls and acceptance criteria, refinement rules, connection fidelity, model checks, and deviation approval. | CAE engineer | M8–M10 |
| Hardware and installation | Bolt and weld-nut identifiers, geometry, installation direction, contact or preload assumptions as applicable, welding position limits, and tool and fixture envelopes. | Joining or assembly engineer | M8, M12–M13 |
| Shop capability | Available gauges and sheet sizes, forming tools, bend radius and minimum flange limits, clearances, springback or bend allowance data, and measured process capability. | Prototype or production shop | M10–M13 |
| Drawing requirements | Customer datum conventions and interface tolerances, special characteristics, material and coating callouts, title-block template, revision scheme, and release authority. | Design and quality engineers | M13 |

### Editable demonstration inputs

Ship two editable synthetic sample profiles. The reference profile reuses the existing bracket and nominal 500 N case. The alternate profile changes a declared load, fixture, or manufacturing constraint to demonstrate how results respond. Each profile supplies or references CAD parameters, DVP cases and limits, an explicitly synthetic elastic-plastic curve, hardware and mating assumptions, shop rules, and drawing and tolerance inputs. Document the units, assumptions, and profile ID in the result manifest. Use the same input format for future engineer-provided data.

## Shared workflow and evidence

- Preserve the existing Windows FreeCAD and CalculiX workflow. Use the working Netgen path when Gmsh is unavailable and record the approved mesher and version for project runs. M11 uses FreeCAD SheetMetal or a verified equivalent unfold method. M13 uses TechDraw and a repeatable tolerance calculation.
- Run each calculation from declared inputs and write its artifacts to a case-specific directory. Reference inputs by revision or hash. Keep solver decks, logs, result files, machine-readable summaries, and reports together or link to versioned artifact storage.
- Give requirements, cases, CAD revisions, design variants, results, and deviations stable IDs. A run manifest records input revisions, tool versions, mesh controls, assumptions, random seeds where applicable, output locations, and review status.
- Use explicit outcomes such as PASS, FAIL, BLOCKED, and NOT APPLICABLE. PASS requires a valid run and a criterion with supporting evidence. Record the reason and owner for every blocked or inapplicable item. Preserve failures for comparison.
- AI may draft reports, extract evidence, and flag deviations. The engineer owns model acceptance, interpretation, design selection, and drawing release.
- Keep one reproducible demonstrator entry point per module or use a shared command with a module argument. A rerun using the same declared inputs must reproduce the substantive checks and report values within documented numerical tolerances. CAD changes invalidate dependent solver, DfM, assembly, tolerance, and drawing evidence as applicable.

## Headless FreeCAD MCP integration

**Objective.** Give the Codex chat a local Model Context Protocol (MCP) connection to the installed Windows FreeCAD Python API. Core CAD and CAE tasks must be callable without an open FreeCAD window, desktop clicks, window focus, or an interactive macro prompt. The workspace scripts remain the reproducible entry points underneath MCP.

| Capability | Required behavior |
|---|---|
| Discover and inspect | Report FreeCAD and solver versions. Open supported workspace CAD files and return object names, model dimensions, validity, and mesh information where available. |
| Build and export | Regenerate the VAIPER bracket using declared parameters. Save a new native FreeCAD file and export STEP. Return the file locations and identify the input revision and parameter values. |
| Mesh and solve | Call the checked M8 build workflow and M9 CalculiX workflow. Keep each case in its own output directory and return completion status, solver logs, and evidence paths. Use an approved mesher available on the machine. |
| Downstream CAD operations | Add M11 unfolding and flat DXF, M12 assembly inspection, and M13 drawing exports when their underlying workflows are ready. Check headless support for each operation on the installed build and record any operation that needs a manual engineering step. |

Reuse the existing FreeCAD MCP integration and its configured transport. Verify discovery and tool names in the VAIPER Codex project before adding any adapter. Use named CAD and solver tools with workspace-scoped paths. Record any missing operations and continue them through the existing project scripts. Keep arbitrary Python execution out of the MCP interface. Long-running tasks should return useful progress or a run ID with status and logs. A failed or interrupted run must report the failure and preserve its diagnostics. MCP operations use the same run manifests, CAD revisions, and engineer review gates as direct script runs.

**Parallel work.** Discover and test the existing MCP connection while M8–M9 proceeds. Map its tools to the verified project scripts as needed. Engineering work can continue directly through the scripts.

**Acceptance.** With the FreeCAD desktop closed, a Codex session can discover the tools, inspect the existing VAIPER model, regenerate and export a new demo variant, and run one checked M8–M9 case. Verify that the resulting CAD, mesh, solver output, and manifest can be opened or checked independently. Test that a failed solver run produces a useful diagnostic and that file requests outside the project workspace are rejected.

## M8 — CAD to CAE model

**Objective.** Generate checked, repeatable solver inputs from an identified CAD revision and the DVP.

1. Regenerate the solid from named parameters and validate its units, body integrity, dimensions, bend, and mounting geometry. Map load, support, contact, and hardware regions to named features or validated geometric selections. Stop when a selection resolves to the wrong number of regions or cannot be confirmed after regeneration.
2. Create a per-case setup for static, modal, and nonlinear strength. Represent the actual test fixture, bolts, weld nuts, contact, and preload where the DVP and approved modeling procedure require them. Record reference points, coupling assumptions, contact definitions, and any idealizations.
3. Use the approved elements and sizing controls. Apply local refinement at bends, mounting holes, contacts, and load patches as needed. Record element types and counts, requested and actual sizing, and applicable quality metrics such as invalid elements or Jacobians and the distribution of aspect ratios. Check loads and constraints have nonempty, intended node or face regions.
4. Prepare elastic material for applicable linear cases and the approved elastic-plastic curve for the nonlinear strength case. Validate units, ordering, curve coverage, and the conversion to the solver's required stress and plastic-strain convention. Review large-deformation, contact and increment settings for the strength case.
5. Export a deck per DVP case. Compare geometry, mesh, material, connections, loads, constraints, and solver settings against the approved CAE procedure. Include any departure, its impact, and the engineer's disposition.

**Deliverables.** Native CAD/FEM model, parameter file, one deck and manifest entry per case, mesh-quality report, and CAE procedure comparison with deviations.

**Acceptance.** Rebuild the same case from its declared inputs. Confirm the CAD and topology checks pass, quality meets the approved mesh criteria, connections and regions match the case definition, and solver input checks succeed. A reviewer can trace every case back to the DVP and inspect its boundary conditions in FreeCAD or exported evidence.

## M9 — CAE to pass/fail

**Objective.** Run all applicable cases and supply defensible evidence for each verification requirement.

1. Run the reviewed M8 decks and preserve solver versions, input revisions, logs, and output files. Check job completion, convergence and warnings. Check the static force and reaction balance and, where applicable, reaction moments. Review rigid-body modes, contact behavior, and nonlinear step completion against the case definition.
2. Compare coarse and finer meshes for the outputs the decision depends on. Report the percentage change and the engineer-approved acceptance threshold. If peak stress changes substantially near an idealized restraint or contact, flag it and use a DVP-approved extraction region or refined model to resolve it.
3. Extract static deflection and stress, modal frequencies and mode shapes, and strength-case load–displacement response, equivalent plastic strain and any DVP-specific limit. Use consistent locations, units and result conventions. Mark hotspots with annotated plots and likely causes. Record whether mesh sensitivity, load application or restraint idealization affects interpretation.
4. Update the RTM. Include each requirement ID, case ID, source criterion, measured result, units, margin or engineering disposition, outcome, artifact location, and review status. Show each failed or blocked item with its cause and next action.

**Deliverables.** CAE report, requirement-level result table, RTM update, hotspot and mode plots, and solver evidence.

**Acceptance.** Every applicable requirement has a valid result or an explicit disposition. For a numerical PASS, independently recompute the reported comparison from the solver output and verify the linked artifact. Engineer accepts the report and carries unresolved cases into redesign or input clarification.

## M10 — Design optimization

**Objective.** Rank feasible designs using editable preference weights and give engineers the evidence to make the final selection.

1. Define the scoring metrics, hard constraints, full-FEA baseline, and admissible bounds. Cover sheet thickness using available gauges, flange heights, rib depth, and hole positions. Lock interface dimensions that the customer controls. If the geometry has no rib or a variable is fixed, record the approved treatment and its effect on study scope.
2. Run a reproducible design of experiments over the permitted variables. For each point, regenerate CAD, check geometry and applicable DfM limits, and record simulation results, mass, and cost inputs if cost is the objective. Preserve invalid or failed designs with their reasons.
3. Train a surrogate, a fast prediction model fitted to the simulation data. Evaluate it on held-out points or by cross-validation. Report errors in engineering units and near constraint limits. Use the error estimates to identify candidates requiring direct FEA and avoid unverified extrapolation.
4. Show feasible trade-offs against the original design. Rebuild and rerun full FEA for the proposed choice against all applicable performance checks. Use the approved material and thickness variation ranges to test robustness. Report worst observed outcomes or distributions using the approved method.
5. Show ranked candidates, score contributions, raw engineering results, and reasons for exclusions. Preserve the exact parameters of the demo candidate for M11–M13. Engineers make any project selection.

### Editable preferences and scoring

- Support mass, performance, and a third metric such as cost when sample cost inputs are available. Define the performance measure from documented simulation results. Convert raw metrics to a common scale with higher scores preferred and keep the normalization references fixed when comparing weights on the same candidate set.
- Include a performance-first preset with **0.10 mass, 0.80 performance, and 0.10 cost**, plus a mass-first preset. Allow users to edit the weights. Accept finite, nonnegative weights with at least one positive value. Normalize them to sum to one and show the effective weights.
- Apply hard DVP, fit, and manufacturing constraints before ranking. Compute the score as the sum of each normalized metric multiplied by its effective weight. Failed or blocked candidates cannot win through a high score. Flag unavailable metrics and require the user to resolve them or set their weights to zero before scoring.
- Re-rank existing results when only the weights change. Show raw metrics, normalized scores, weights, and weighted contributions for each candidate. Verify that the score and ranking are recomputed across both presets and that infeasible candidates remain excluded.

**Deliverables.** Experiment matrix, editable weight presets, ranked candidate and score table, surrogate and error report, trade-off chart, demo candidate parameters, full-FEA confirmation results, and robustness assessment.

**Acceptance.** The proposed design meets applicable DVP and DfM constraints in confirmed simulations at the chosen settings. Document the outcomes under approved variation. The engineer can reproduce the chosen point and approve it from the trade-off evidence.

## M11 — Sheet-metal manufacturability

**Objective.** Verify the selected bracket against the intended forming process and produce a usable flat pattern for review.

1. Check every relevant feature against material and shop limits. Include bend radius, minimum straight flange, hole-to-bend and hole-to-edge ligaments, reliefs, emboss geometry, applicable grain direction, and tooling access. Record the feature, measured value, rule, margin, and suggested correction.
2. Unfold the same CAD revision using approved tool and material bend data or a justified K-factor. Check flat dimensions, hole centers and diameters, blank width and length against stocked sheet, and springback assumptions. Add springback allowance using proven shop data or mark it for trial validation. Simulate a critical bend only where useful and supported.
3. Export a millimeter DXF with a closed outer profile and valid hole contours. Use distinct bend-reference geometry so cut geometry can be identified. Re-import the DXF and verify profile counts, dimensions, orientation, and scale. Apply approved changes through the source CAD parameters and rerun affected upstream checks.

**Deliverables.** Feature-level DfM deviation report, corrected CAD revision, flat-pattern DXF, and unfolding/bend assumptions.

**Acceptance.** Engineer approves the dispositions and confirms the DXF corresponds to the checked CAD revision. Shop data support the bend and blank checks, with any trial-dependent corrections explicitly recorded.

## M12 — Assembly and joining

**Objective.** Show that the bracket fits the mating parts and can be assembled in the intended sequence.

1. Build the assembly using the actual bracket, seat-track and floor interfaces, and hardware or approved envelope models. Use the hardware catalog and installation constraints to check interference, seating, engagement, weld-nut placement and joining access.
2. Inspect the tool approach, engagement and withdrawal at every fastener with the relevant tool envelope. Check reversed and left/right-swapped assembly configurations. Propose geometry or process controls when incorrect assembly is physically possible.
3. Write the assembly sequence with engagement direction, tool access, hardware references, joining and inspection steps, and approved setup or torque references where applicable. Route proposed CAD changes through the design and verification checks they affect.

**Deliverables.** Assembly CAD, clash and access evidence, DfA report, corrected bracket CAD if required, and assembly instruction sheet.

**Acceptance.** Engineer approves the assembly sequence with evidence for fit, access, weld-nut placement and incorrect-orientation controls. Record each disposition against the exact assembly and bracket revisions.

## M13 — Tolerancing and drawing release

**Objective.** Document the verified design and show how manufacturing variation affects fit.

1. Establish the datum reference frame from the bracket's functional mounting interfaces. Propose geometric dimensioning and tolerancing (GD&T) using customer requirements, mating geometry and actual shop capability. Identify the inspection reference for each special characteristic and define how it links to the RTM.
2. Model the mounting-hole fit, including mating-part position tolerances, hole and fastener sizes, datum alignment, and any allowed registration or assembly movement. Run a reproducible Monte Carlo tolerance stack-up with a recorded seed, input distributions and basis, assumed correlations, sample count, and fit criterion. Report fit fraction, sensitivity, and key failure modes. Where capability data are absent, label the assumptions and withhold the project fit decision until reviewed.
3. Generate the drawing from the same CAD revision. Include the required views and details, dimensions, datum and GD&T annotations, material and coating notes, special-characteristic symbols, units, and title block with part number and revision.
4. Check the exported PDF for readable views and annotations. Reopen the drawing DXF and STEP and verify their units, revision identity, and geometry. Confirm the drawing DXF and M11 flat-pattern DXF are clearly identified for their different uses.
5. Submit the reviewed model, drawing, tolerance evidence, and open deviations to the authorized engineer. Record approval and the release revision, then hand the package to M14.

**Deliverables.** PDF/DXF drawing, STEP model, source CAD and drawing, tolerance stack-up report and reproducible calculation, and release record.

**Acceptance.** The approved drawing, STEP and source CAD agree. The approved tolerance assessment supports the assembly requirements or explicitly records an authorized disposition. The release record identifies the approver, date and exact revision.

## Parallel execution plan

Use the same dependencies with one implementer or several. With one person, switch to a ready workstream while a solver runs or an input is under review. With several people, give each workstream an owner and agree on the shared input revisions. The gate table below governs project approval.

| Workstream | Can start in parallel | Depends on before completion | Handoff |
|---|---|---|---|
| FreeCAD MCP reuse | Discover the existing server and verify inspection while M8–M9 proceeds. | Verify build and solver tools against the demo with the FreeCAD desktop closed. | Tool mapping and smoke-test evidence. |
| Project inputs | Request CAD, DVP, material data, mating parts, hardware, shop limits, and drawing requirements from their owners while demonstrator work proceeds. | Project inputs are approved before the dependent project checks are accepted. | Input register with status, revision, owner, and affected checks. |
| M8–M9 simulation and reporting | Build the nonlinear strength setup while preparing the RTM fields, result extraction, and report. Static, modal, and nonlinear cases can run independently once each deck is checked. | Each M9 run uses its reviewed M8 deck and applicable DVP criteria. | Case decks and verified results linked to the CAD revision and requirements. |
| M10 optimization preparation | Define variables, objective, bounds, and the experiment matrix while M8–M9 mature. Collect preliminary forming and assembly constraints from M11 and M12. | Run the study against a verified simulation baseline. Confirm the candidate with full FEA before engineer selection. | Selected CAD revision with confirmed performance and trade-offs. |
| M11 and M12 design review | Prepare forming checks, shop rules, mating assemblies, and tool envelopes early. Run manufacturability and assembly checks concurrently on the same candidate CAD revision. | Review any proposed changes together before applying them to shared CAD. Repeat the affected checks on the resulting revision. | DfM report and flat pattern, DfA report and assembly sequence, with resolved fixes or approved dispositions. |
| M13 drawing and tolerancing | Prepare the drawing template, proposed datum scheme, and tolerance calculation while M11 and M12 proceed. | Finalize the drawing and fit assessment on the same revision approved by M11 and M12. Close affected verification checks and obtain engineer release before M14 handoff. | Released PDF/DXF, STEP, tolerance report, and release record. |

Use the run manifest to record the input revision for each parallel task. Write independent solver runs to separate case directories. If two reviews propose a change to the same CAD, reconcile them before publishing the next revision, then rerun the affected simulation, forming, assembly, tolerance, or drawing checks. When an input is missing, record the dependent check and its owner and continue the work that can proceed with available inputs.

## Execution order and release gates

| Gate | Evidence needed | Decision |
|---|---|---|
| Simulation setup | M8 model, decks, quality and procedure checks | Approve cases for execution |
| Verification | M9 results, hotspot evidence, and RTM | Accept verified cases and identify redesign work |
| Design selection | M10 trade-off and full-FEA confirmation | Select the candidate revision |
| Make and assemble | M11 DfM/flat pattern and M12 assembly evidence | Approve fixes and close affected verification checks |
| Drawing release | M13 drawing, exported geometry, tolerances and release record | Authorize M14 handoff |

Start with the two editable sample profiles, verification of the existing MCP connection, the nonlinear demo strength case, and the M9 report. Use the editable M10 weights to rank candidates and carry a labeled demo candidate through M11–M13. Keep the project input register for future engineering use. If the CAD changes, rerun the affected checks.

Source scope follows the VAIPER Project 1 AI-led seat bracket demonstrator pipeline, modules M8–M13, with the existing implementation evidence linked above.
