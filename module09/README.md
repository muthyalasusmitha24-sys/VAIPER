# VAIPER M9 simulation checks and first M10 design trial

This report uses the synthetic bracket and the same linear-elastic steel model in all three runs. The base edge is held fixed. A 500 N force pushes the top edge sideways. The demonstration thresholds are 0.50 mm maximum movement and 250 MPa peak equivalent stress. Equivalent stress is a single measure of the combined loads inside the metal.

| CAD variant | Target mesh size | Volume elements | Max. movement | Peak nodal equivalent stress | Demo static result |
|---|---:|---:|---:|---:|---|
| 3 mm sheet, 35 mm flange | 2.5 mm | 7,424 | 1.277 mm | 283.6 MPa | Fail both |
| 3 mm sheet, 35 mm flange | 2.0 mm | 14,037 | 1.281 mm | 285.1 MPa | Fail both |
| 4.5 mm sheet, 36 mm flange | 2.0 mm | 17,372 | 0.383 mm | 130.5 MPa | Pass both |

A finer mesh divides the shape into more pieces before calculating the response. For the 3 mm design, nearly doubling the element count changed movement by 0.31% and peak stress by 0.52%. The two meshes give the same pass/fail conclusion. In both new runs the force acts on the intended top face, the fixed nodes lie on the intended base edge, and the reaction balances the 500 N load.

The 4.5 mm trial reduced maximum movement by about 70%. Its modeled mass is 241 g, compared with 162 g for the thin bracket, an increase of about 49%. I also increased the flange height by 1 mm so the outer hole-edge ligament reaches the demo minimum of twice the thickness. The trial is a static-screening candidate. Its own mesh refinement, modal response, manufacturing review and design selection remain open.

The original analytical estimate predicted a pass. The solid model resolves the bend and the compliant base leg, and it predicts a failure under its stated fixture. Use the solid-model results for this demonstration. The original static stress exceeds the assumed yield value, so its precise post-yield response requires an elastic-plastic analysis.

The actual bracket still needs the approved geometry, material curve, load cases, mating parts and fixture. The results above do not establish production suitability.

## Open the results

Open either VAIPER_Static_Result.FCStd file in FreeCAD. Expand the FEM analysis in the model tree and double-click Static_Results to inspect the displacement and equivalent-stress plots. Each case folder also holds the STEP model, solver input, raw result and mesh report.
