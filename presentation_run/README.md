# VAIPER seat bracket demonstrator

This package demonstrates M8–M13 with synthetic geometry, loads, material and mating parts. The engineer selects any project design and releases its drawing after review.

## M8–M9 | Simulation and verification

The demo meshes use quadratic solid elements. The base edge face is fixed and the top edge is pushed sideways. The reference and alternate loads are 500 N and 600 N, respectively. Strength cases use geometric nonlinearity and a documented synthetic plastic curve at 650 N and 780 N. Each passing execution records input deck identity, solver evidence and reaction balance. A trial mesh with invalid Jacobians is preserved in the logs. That variant was remeshed before scoring.

| Profile | Variant | Movement (mm) | Equivalent stress (MPa) | First mode (Hz) | Peak plastic strain | CAE outcome |
|---|---|---:|---:|---:|---:|---|
| reference | original | 1.28 | 285 | 395 | 0.000535 | FAIL |
| alternate | original | 1.54 | 342 | 395 | 0.00109 | FAIL |
| reference | t4_h35 | 0.524 | 158 | 539 | 0 | FAIL |
| alternate | t4_h35 | 0.629 | 189 | 539 | 0 | FAIL |
| reference | t4p5_h36 | 0.383 | 131 | 601 | 0 | PASS |
| alternate | t4p5_h36 | 0.46 | 157 | 601 | 0 | PASS |
| reference | t4p5_h40_remesh | 0.465 | 144 | 558 | 0 | PASS |
| alternate | t4p5_h40_remesh | 0.557 | 173 | 558 | 0 | FAIL |
| reference | t5_h40 | 0.337 | 118 | 627 | 0 | PASS |
| alternate | t5_h40 | 0.404 | 142 | 627 | 0 | PASS |
| reference | t5p5_h40 | 0.25 | 98.3 | 697 | 0 | PASS |
| alternate | t5p5_h40 | 0.299 | 118 | 697 | 0 | PASS |

See the [mesh and case checks](M08_quality.json) and [requirements traceability matrix](RTM.csv). The [solver summaries](results.json) include hotspot node coordinates and nonlinear load–displacement points. Stress can concentrate near the holes, the bend or the idealized restraints, depending on the case. The hotspot coordinates allow a reviewer to locate the peak on the corresponding model.

## M10 | Weighted design ranking

| Profile and preset | Highest-ranked feasible design | Weighted score |
|---|---|---:|
| [alternate / mass_first](decisions/alternate/mass_first/ranking.json) | t4p5_h36 | 0.334 |
| [alternate / performance_first](decisions/alternate/performance_first/ranking.json) | t5p5_h40 | 0.476 |
| [reference / mass_first](decisions/reference/mass_first/ranking.json) | t4p5_h36 | 0.375 |
| [reference / performance_first](decisions/reference/performance_first/ranking.json) | t5p5_h40 | 0.583 |

Edit the weights in presentation_inputs.json or pass three values with --weights to rank_presentation.py. Re-ranking reuses the existing simulations. The example fixes hole positions to preserve the mating pattern and studies thickness and flange height on an unribbed bracket. The small surrogate study is diagnostic. Candidate scoring uses the verified solver results.

## M11–M13 | Handoff package

- [Flat-pattern DXF](decisions/reference/performance_first/M11_flat_pattern.dxf) and [forming rules](decisions/reference/performance_first/M11_DfM.json).
- [Native assembly](decisions/reference/performance_first/M12_assembly.FCStd) and [clearance and joining review](decisions/reference/performance_first/M12_DfA.json).
- [Draft drawing PDF](decisions/reference/performance_first/M13_bracket_draft.pdf), [drawing views DXF](decisions/reference/performance_first/M13_bracket_views.dxf), [STEP](decisions/reference/performance_first/M13_bracket.step), and [sample fit analysis](decisions/reference/performance_first/M13_tolerance.json).

The forming review uses the synthetic shop rules and a K-factor unfold for one circular bend. The assembly uses mating and fastener envelopes. The GD&T and orientation proposals need engineer and shop review before using them for the actual bracket.

[Refined mesh confirmation](models/confirmation/verification.json) passed all demo criteria at the higher load.

[Combined lower thickness and yield trial](models/lower_gauge/verification.json) passed all demo criteria at the higher load.
