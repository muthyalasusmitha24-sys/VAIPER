# VAIPER seat bracket demonstrator

Start the local web app with `python serve_vaiper.py` and open <http://127.0.0.1:8765/>. This repository includes the CAD assets, saved ranking inputs, and static solver fields for the 3D result viewer. Install FreeCAD and configure the native tool paths below to edit geometry, extract or regenerate result fields, or run new analyses. The installer, workstation-specific MCP config, and raw modal and strength field files are stored outside Git. Saved modal and strength metrics remain available.

The [M4–M8 handoff review](docs/upstream-handoff.md) records the verified upstream corrections, the working-load pilot, and the remaining engineering inputs. The pilot result is available under **Engineering evidence → Upstream working-load verification**.

Run `python vaiper_demo.py` from this directory with Python 3. The script uses the standard library, reads `demo.json` and writes the files below to `demo_output`. Use `--spec` and `--out` to run a separate scenario. All loads, dimensions, material values and shop settings are synthetic. Outputs are for engineering review.

| Module | Review output | Remaining work for the project bracket |
|---|---|---|
| M8 | Static and modal shell input decks and mesh report | Use approved CAD, fixture, holes, joints and material curve in solver models. Add nonlinear strength case. |
| M9 | Traceable stress and deflection screening checks | Run approved solver cases and record per-requirement results in the project RTM. |
| M10 | Nine variants ranked by mass with a conservative scatter screen | Run the design study on the approved model, including the rib and hole variables. Validate the surrogate and selected candidate with full FEA. |
| M11 | Flat DXF and bend and ligament calculations | Apply actual shop rules and verify bend allowance, formability and springback. |
| M12 | Planar tool-clearance estimate and assembly sequence | Check mating CAD, weld nuts, orientation and 3D tool access. |
| M13 | Dimension proposal and Monte Carlo fit estimate | Set datums and tolerances from actual interfaces, create the PDF/DXF drawing and STEP, and obtain release approval. |
| M14 | Prototype and production routes with draft risk and control entries | Complete and approve PFMEA, control plan, strip concept, tonnage and bilingual work instructions. |
| M15 | Nested cutting geometry and preliminary bend setup | Validate collision clearance and backgauge settings. Postprocess for the shop machine. |

The flat-pattern DXF includes a separate reference bend layer. The nest DXF contains only contour and hole geometry. Both use millimeters.

## Presentation workflow for M8–M13

Open [the design trade-off tool](presentation_run/index.html) in a browser. Choose a load profile and edit the three weight fields. A change to weights updates the candidate ranking immediately using the saved solver results. [Engineering evidence](presentation_run/README.md) links the RTM, assembly, flat pattern, drawing, and STEP file.

The editable demo data live in [presentation_inputs.json](presentation_inputs.json). The reference uses 500 N in the static case and 650 N in the strength case. The alternate uses 600 N and 780 N. The material curve contains synthetic true stress and equivalent plastic strain pairs. Cost is a demonstration estimate using a fixed operation allowance and the mass-based material cost. Its units are illustrative. The sample shop's 1.5-times-thickness ligament rule is a declared demonstration assumption. Confirm the actual shop and material rules for project work.

For a custom score from the terminal, use `python rank_presentation.py --profile reference --weights 0.10 0.80 0.10`. This writes a separate custom result folder. The default design package follows the reference performance-first run.

To reproduce the solver and presentation outputs after editing the case loads or criteria, run these commands from the repository. The solver script uses the saved M8 volume meshes and refreshes any case whose solver deck changes. Rebuild the affected M8 meshes first if changing CAD geometry.

```powershell
$FreeCADPython = 'C:/Program Files/FreeCAD 26.3/bin/python.exe'
& $FreeCADPython run_presentation_cae.py
foreach ($profile in @('reference','alternate')) {
    foreach ($preset in @('performance_first','mass_first')) {
        python rank_presentation.py --profile $profile --preset $preset
    }
}
$decision = 'presentation_run/decisions/reference/performance_first'
& $FreeCADPython build_presentation_assembly.py $decision
# Run this with a Python environment that has ReportLab installed.
python draw_presentation.py $decision
python summarize_presentation.py
```

The deliverables use FreeCAD and CalculiX headlessly through the installed API and solver. This session exposed no FreeCAD MCP server in Codex. Reusing the existing MCP endpoint still requires its connection to be visible in this project.

## Local engineering web app and signed-in Codex chat

Run `python serve_vaiper.py` from the VAIPER folder and open <http://127.0.0.1:8765/>. The local app ranks variants under either sample load profile, serves the verification evidence, and builds a new M11–M13 draft package for the selected feasible variant. Package outputs are written under `presentation_run/web_jobs/`. A draft package reuses saved CAE evidence and runs the FreeCAD assembly and drawing scripts headlessly.

The web app uses your local Codex sign-in to run GPT-6.2 Sol with the VAIPER MCP tools. Run `codex login` and choose ChatGPT sign-in if needed, then start or restart `python serve_vaiper.py`. The chat header shows **Signed-in Codex MCP** when it is ready. An OpenAI API key is optional for the separate Responses API fallback and is unnecessary for signed-in Codex.

The MCP server is `vaiper_mcp.py`. This workstation's project configuration registers it as `vaiper`. Open a new local Codex chat in the trusted VAIPER project to use it directly, or use the chat panel in the web app. The tool can rank at any slider load, inspect saved endpoint runs, read manufacturing and assembly evidence, and build downloadable draft packages at solved endpoints. It uses the existing headless FreeCAD scripts. Run `codex mcp get vaiper` to confirm project registration.

If moving the project to another Windows PC, create the local environment with `uv venv .freecad-mcp-venv` and install `mcp>=1.30,<2` into it. Update the paths in the project MCP configuration accordingly. The server binds to loopback, and engineering approval stays with the project team.

If FreeCAD is installed elsewhere, set `VAIPER_FREECAD_PYTHON` to its bundled Python path. For drawing generation install ReportLab in the web server's Python environment with `python -m pip install reportlab`, or set `VAIPER_DRAW_PYTHON` to an existing interpreter that has it. On this PC the server can also use the bundled Codex Python for drawing generation.

### CAD model selection and editing

Use **CAD model** above the 3D viewer to switch between the primary bracket and the four imported seat-riser concepts. **Edit bracket dimensions** adapts to the selected shape. The Engineering assistant can edit the active shape as well. For example, select **Gusseted L** and ask it to “Set the width to 64 mm.” Edited concepts export their own STEP files and retain their family-specific mounting layout. The load slider and saved ranking correspond to the primary bracket.

Concept editing uses the upstream CAD checkout and its pinned build123d environment. On this workstation the defaults are `%USERPROFILE%/AppData/Local/Temp/vaiper-concept-source-e5b49be` and `%USERPROFILE%/AppData/Local/Temp/vaiper-concept-build123d/Scripts/python.exe`. For a permanent installation or another PC, set `VAIPER_CONCEPT_SOURCE` to a checkout of the revision recorded in the concept catalog. Run `uv sync --locked --extra cad --no-install-project` within that checkout and set `VAIPER_CONCEPT_PYTHON` to the resulting Python executable.

### Simulating CAD concepts

Choose a CAD model and load, then select **Run analysis** or ask the Engineering assistant to run the analysis on the selected CAD. The local server queues the job. FreeCAD creates a quadratic solid mesh and CalculiX runs the static, modal, and nonlinear strength cases. The results are keyed to the STEP revision and load. At intermediate loads a concept appears in the ranking once that exact load has been solved. The primary bracket slider can show the existing interpolated estimates.

The concept fixture fixes its underside mounting faces and applies a lateral load to its top mounting face. The primary bracket uses its existing edge fix and tip load. The **Compare** selector uses the same editable weights for each group. Seat-riser scores combine solved demo performance with the upstream manufacturing checks and the M5 should-cost estimate in INR per foot. Concepts with pending analysis or manufacturing checks, failed gates, or a cost above the upstream target receive no score. The separate primary group uses its existing demo cost and forming checks. Case inputs, logs, and outputs are in `presentation_run/cad_analysis/`. Draft package generation is for the saved primary variants.

Select a seat-riser concept and open **Manufacturing and cost** to see the check outcome and the material, tooling, stamping, welding, coating, and overhead breakdown. Editing a concept regenerates manufacturing evidence and interface tags with the pinned upstream CAD workflow. The cost estimate uses M5 assumptions of 70% nesting utilization, ₹85/kg steel, ₹28/kg scrap credit, and tooling amortized over three years at 80,000 feet per month. The estimate is a screening input.

**Engineering evidence → Upstream verification cases** shows Jack's named DVP cases and saved project pilot results. The assessment panel checks the STEP data fingerprint before associating that evidence with the selected geometry. The 500–600 N viewer continues to show its exact-revision demo fields. The DVP panel records independent project verification evidence, including pending cases.

The project case viewer uses the CalculiX mesh and the deck's load reference, track coupling, grounded floor-bolt set, and Z restraints at the floor pad. Choose **Loads and supports**, **Von Mises stress**, or **Displacement**. For `PER_MODAL`, choose **Mode shape** and select one of the ten saved eigenvectors by frequency. The shape is normalized for comparison, and **Animate** plays an illustrative slow-motion cycle. The frequencies come from the saved solve. Cases without saved solver decks retain their review or test status. LC4 displays the complete saved field at 47.56% of nominal load. The last converged increment reported in the solver history reached 47.66%.

Regenerate the compressed viewer evidence with FreeCAD's Python using `export_upstream_viewer.py <case-id> <case-evidence-directory>` after publishing the matching case report. The exporter verifies deck, mesh, and set fingerprints and checks field completeness against the converged CalculiX increments.

To refresh baseline manufacturing evidence after importing a newly generated concept catalog, run `python upstream_manufacturing.py <m4_concepts-directory> <srb_req_001.json>` using the original upstream M4 outputs. The import checks that the STEP data and parameters match the displayed concepts.
