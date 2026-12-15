"use strict";

const el = id => document.getElementById(id);
const metrics = ["mass", "performance", "cost"];
let workspace;
let active;
let currentJob;
let pendingRank = 0;
let chatHistory = [];
let shownVariant = null;
let shownCases = [];
let lastRanking;
let analysisJob;
let draftGeometry;
let dimensionSource;
let dimensionRequest = 0;
let loadTimer;
const concepts = new Map();
const conceptEdits = new Map();

function selectedConcept() {
  return concepts.get(el("concept-select").value);
}

async function request(path, body) {
  const response = await fetch(path, body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  } : undefined);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request failed.");
  return data;
}

function renderFiles(artifacts) {
  el("artifacts").replaceChildren();
  for (const file of artifacts) {
    const link = document.createElement("a");
    link.className = "file";
    link.href = file.url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = file.label;
    el("artifacts").append(link);
  }
}

function renderConceptManufacturing(model) {
  const details = el("concept-manufacturing");
  const panel = el("concept-manufacturing-details");
  const report = model?.manufacturing;
  details.hidden = !report;
  panel.replaceChildren();
  if (!report) return;
  const line = value => {
    const p = document.createElement("p");
    p.textContent = value;
    panel.append(p);
  };
  const {dfm, cost, basis} = report;
  if (basis) line(basis.document_id + " Rev " + basis.revision);
  line("Manufacturing checks · " + (dfm ? dfm.passed ? "Pass" : "Fail" : "Pending · regenerate the 3D preview"));
  for (const message of [...(dfm?.violations || []), ...(dfm?.warnings || [])]) line(message);
  line("Estimated cost · ₹" + cost.total_inr.toFixed(2) + " per foot" +
    (basis ? " · ₹" + basis.cost_limit_inr + " target" + (cost.total_inr <= basis.cost_limit_inr ? "" : " exceeded") : ""));
  const breakdown = [
    ["Material after scrap credit", cost.material_inr], ["Tooling amortization", cost.tooling_amort_inr],
    ["Stamping", cost.stamping_inr], ["Weld nut and welding", cost.weld_nut_inr],
    ["E-coat", cost.ecoat_inr], ["Overhead and margin", cost.overhead_inr],
  ];
  line(breakdown.map(([name, value]) => name + " ₹" + value.toFixed(2)).join(" · "));
  const dvp = workspace.upstream_dvp;
  if (!dvp) return;
  const matched = model.step_geometry_sha256 && model.step_geometry_sha256 === dvp.step_geometry_sha256;
  line(matched ? "Saved project DVP evidence matches this geometry."
    : "Saved project DVP evidence applies to " + dvp.concept_id + ". This geometry needs its own project results.");
  const link = document.createElement("a");
  link.href = "#upstream-dvp";
  link.textContent = "Open upstream DVP cases";
  link.onclick = () => { el("upstream-dvp").open = true; };
  panel.append(link);
}

function bindDvpViewer(details, select, register) {
  const wrapper = el("dvp-viewer"), status = el("dvp-viewer-status");
  const display = el("dvp-display"), scale = el("dvp-scale");
  const modePicker = el("dvp-mode"), play = el("dvp-mode-play");
  let viewer, mesh, selection, animation = null, sequence = 0, displaySequence = 0;

  function stopAnimation() {
    if (animation !== null) cancelAnimationFrame(animation);
    animation = null;
    play.textContent = "Animate";
    play.setAttribute("aria-pressed", "false");
  }

  play.onclick = () => {
    if (animation !== null) {
      stopAnimation();
      viewer.setResultScale(Number(scale.value));
      return;
    }
    play.textContent = "Pause";
    play.setAttribute("aria-pressed", "true");
    const start = performance.now();
    function oscillate(now) {
      viewer.setResultScale(Number(scale.value) * Math.cos((now - start) * Math.PI / 1000));
      animation = requestAnimationFrame(oscillate);
    }
    animation = requestAnimationFrame(oscillate);
  };

  async function renderField() {
    if (!selection) return;
    const active = selection, serial = ++displaySequence;
    const {model, setup, caseId} = active;
    const mode = display.value;
    stopAnimation();
    el("dvp-mode-control").hidden = mode !== "mode";
    play.hidden = true;
    el("dvp-scale-control").hidden = true;
    el("dvp-field-legend").hidden = true;
    el("dvp-fixture-legend").hidden = false;
    status.hidden = true;
    if (mode === "setup") {
      viewer.displayResult(null, "", 0);
      const {force_N, moment_Nm} = setup.setup;
      const force = force_N.some(Boolean) ? "Nominal force (X, Y, Z) · " + force_N.join(", ") + " N"
        : "Modal fixture · no static force applied";
      const moment = moment_Nm.some(Boolean) ? " · Moment (X, Y, Z) · " + moment_Nm.join(", ") + " N·m" : "";
      el("dvp-viewer-caption").textContent = force + moment +
        (setup.field_load_factor == null ? " · Static stress and displacement are unavailable." : "");
      return;
    }
    el("dvp-viewer-caption").textContent = "Loading saved CalculiX surface…";
    try {
      if (mode === "mode") {
        const number = Number(modePicker.value);
        const saved = setup.modes.find(item => item.mode === number);
        const data = await request("/api/dvp-viewer/" + caseId + "/mode/" + number);
        if (active !== selection || serial !== displaySequence) return;
        if (data.mode !== number || data.frequency_hz !== saved.frequency_hz ||
            data.vectors.length !== model.positions.length || !(data.peak_vector_magnitude > 0)) {
          throw new Error("The saved mode shape does not match this case.");
        }
        const vectors = new Float32Array(data.vectors.length);
        const relativeAmplitude = new Float32Array(vectors.length / 3);
        for (let i = 0; i < vectors.length; i++) vectors[i] = 5 * data.vectors[i] / data.peak_vector_magnitude;
        for (let i = 0; i < relativeAmplitude.length; i++) {
          const j = i * 3;
          relativeAmplitude[i] = Math.hypot(vectors[j], vectors[j + 1], vectors[j + 2]) / 5;
        }
        viewer.displayResult({...model, vectors, displacement: relativeAmplitude, surface_peak_displacement_mm: 1},
          "displacement", Number(scale.value));
        play.hidden = false;
        el("dvp-scale-control").hidden = false;
        el("dvp-fixture-legend").hidden = true;
        el("dvp-field-legend").hidden = false;
        el("dvp-field-min").textContent = "Low relative amplitude";
        el("dvp-field-max").textContent = "Peak relative amplitude";
        el("dvp-viewer-caption").textContent = "Mode " + number + " · " + data.frequency_hz.toFixed(2) +
          " Hz · Normalized shape and slow-motion animation for display.";
        return;
      }
      active.field ??= request("/api/dvp-viewer/" + caseId + "/field").catch(error => {
        active.field = null;
        throw error;
      });
      const field = await active.field;
      if (active !== selection || serial !== displaySequence) return;
      viewer.displayResult({...model, ...field}, mode, Number(scale.value));
      el("dvp-scale-control").hidden = false;
      el("dvp-fixture-legend").hidden = true;
      el("dvp-field-legend").hidden = false;
      const stress = mode === "stress", unit = stress ? " MPa" : " mm";
      el("dvp-field-min").textContent = "0" + unit;
      const peak = stress ? field.surface_peak_stress_mpa : field.surface_peak_displacement_mm;
      el("dvp-field-max").textContent = Number(peak.toPrecision(4)) + unit;
      const fraction = setup.field_load_factor;
      const load = fraction === 1 ? "Full nominal load" : "Partial field · " + (100*fraction).toFixed(2) + "% of nominal load";
      const force = Math.hypot(...setup.setup.force_N) * fraction;
      el("dvp-viewer-caption").textContent = load + " · " + Number(force.toPrecision(5)) +
        " N applied · Deformation scale changes the displayed shape.";
    } catch (error) {
      if (active !== selection || serial !== displaySequence) return;
      display.value = "setup";
      void renderField();
      status.textContent = error.message;
      status.hidden = false;
    }
  }

  function loadMesh() {
    mesh ??= request("/api/dvp-viewer/mesh").catch(error => { mesh = null; throw error; });
    return mesh;
  }

  async function selectCase() {
    const serial = ++sequence, caseId = select.value;
    stopAnimation();
    selection = null;
    wrapper.hidden = true;
    status.hidden = true;
    const row = register.cases.find(item => item.load_case_id === caseId);
    if (!details.open || !row?.result) return;
    status.textContent = "Loading project solver mesh…";
    status.hidden = false;
    try {
      const [setup, model, library] = await Promise.all([
        request("/api/dvp-viewer/" + caseId + "/setup"), loadMesh(), import("/bracket-viewer.js"),
      ]);
      if (serial !== sequence || !details.open) return;
      if (model.mesh_sha256 !== setup.mesh_sha256) throw new Error("The project solver mesh does not match this case.");
      viewer ??= library.createBracketViewer(el("dvp-viewport"), el("dvp-viewer-tools"), el("dvp-force-label"));
      selection = {caseId, setup, model};
      wrapper.hidden = false;
      display.value = "setup";
      scale.value = "1";
      el("dvp-scale-value").textContent = "×1";
      const modes = setup.modes || [];
      modePicker.replaceChildren(...modes.map(item =>
        new Option("Mode " + item.mode + " · " + item.frequency_hz.toFixed(2) + " Hz", item.mode)));
      for (const option of display.options) {
        if (option.value === "mode") {
          option.hidden = option.disabled = modes.length === 0;
        } else if (option.value !== "setup") {
          option.disabled = setup.field_load_factor == null;
        }
      }
      el("dvp-moment-key").hidden = !setup.setup.moment_Nm.some(Boolean);
      viewer.showDvp(model, setup.setup, caseId + " solver mesh, actual load and supports. Drag to rotate.");
      void renderField();
    } catch (error) {
      if (serial !== sequence || !details.open) return;
      status.textContent = error.message;
    }
  }

  details.addEventListener("toggle", selectCase);
  select.addEventListener("change", selectCase);
  display.onchange = renderField;
  modePicker.onchange = renderField;
  scale.oninput = () => {
    el("dvp-scale-value").textContent = "×" + scale.value;
    viewer?.setResultScale(Number(scale.value));
  };
}

function renderUpstreamDvp(register) {
  if (!register?.cases.length) return;
  const details = el("upstream-dvp");
  const select = el("upstream-case");
  const panel = el("upstream-case-details");
  el("upstream-dvp-source").textContent =
    [register.document_id, register.document_revision && "Rev " + register.document_revision, register.concept_id]
      .filter(Boolean).join(" · ");
  select.replaceChildren(...register.cases.map(row => new Option(row.load_case_id + " · " + row.name, row.load_case_id)));
  const labels = {
    PILOT_READY: "Ready for pilot solve",
    ENGINEERING_REVIEW: "Engineering review needed",
    PHYSICAL_TEST_PENDING: "Physical test pending",
    MISSING_DVP_CASE: "Missing from upstream DVP",
  };
  const line = text => {
    const p = document.createElement("p");
    p.textContent = text;
    panel.append(p);
  };
  select.onchange = () => {
    const row = register.cases.find(item => item.load_case_id === select.value);
    panel.replaceChildren();
    const requirements = [...new Set([...row.req_ids, ...(row.missing_dvp_requirement_ids || [])])];
    if (row.dvp_id) line(row.dvp_id);
    line(requirements.map(id => id + " · " + register.requirement_outcomes[id].replaceAll("_", " ")).join(" / "));
    line(row.result ? "Pilot result · " + row.result.requirement_outcome : labels[row.status]);
    if (row.force_vector_N?.some(Boolean)) line("Force (X, Y, Z) · " + row.force_vector_N.join(", ") + " N");
    if (row.moment_vector_Nm?.some(Boolean)) line("Moment (X, Y, Z) · " + row.moment_vector_Nm.join(", ") + " N·m");
    if (row.load_target_tag && row.verification_type === "CAE") {
      line("Load target · " + row.load_target_tag + " · Supports · " + row.fixture_tags.join(", "));
    }
    if (row.acceptance_criterion) line(row.acceptance_criterion);
    if (!row.result) {
      if (row.requirements_case?.moment_Nm) line("Source moment · " + row.requirements_case.moment_Nm + " N·m about the R-point");
      line(row.detail);
      if (row.required_inputs?.length) {
        const list = document.createElement("ul");
        for (const input of row.required_inputs) {
          const item = document.createElement("li");
          item.textContent = input;
          list.append(item);
        }
        panel.append(list);
      }
      return;
    }
    if (row.result.solver_status) {
      const solverStates = {
        COMPLETE: "Completed", TIMED_OUT: "Timed out", INCOMPLETE: "Stopped before full load",
        RESULT_UNAVAILABLE: "Field verification needed",
      };
      line("Nonlinear pilot solve · " + solverStates[row.result.solver_status]);
      if (row.result.last_completed_load_factor != null) {
        line("Last converged load · " + (100 * row.result.last_completed_load_factor).toFixed(1) + "% of nominal");
      }
      if (row.result.solver_note) line(row.result.solver_note);
      line(row.detail);
    }
    for (const check of row.result.checks) {
      const value = check.value == null ? "" : Number(check.value.toPrecision(4)) + " " + check.unit + " · ";
      line(check.metric + " · " + value + check.outcome + (check.reason ? " · " + check.reason : ""));
    }
    if (row.result.peak_loaded_displacement_mm != null) {
      line("Peak displacement under load · " + row.result.peak_loaded_displacement_mm.toFixed(3) + " mm");
    }
    if (row.load_case_id === "PER_MISUSE" && row.result.peak_nodal_von_mises_mpa != null) {
      line("Peak linear-elastic stress · " + row.result.peak_nodal_von_mises_mpa.toFixed(1) + " MPa · review material response and unloading");
    }
    if (row.result.peak_equivalent_plastic_strain != null) {
      line("Peak von Mises stress at full load · " + row.result.peak_nodal_von_mises_mpa.toFixed(1) + " MPa");
      line("Peak equivalent plastic strain at full load · " + (100 * row.result.peak_equivalent_plastic_strain).toPrecision(4) + "%");
    }
    for (const limit of row.result.model_limits || []) line(limit);
    if (row.result.frequencies_hz) {
      line("Computed frequencies · " + row.result.frequencies_hz.map(value => value.toFixed(1)).join(", ") + " Hz");
    }
  };
  details.hidden = false;
  bindDvpViewer(details, select, register);
  select.onchange();
}

let viewerPromise;
let viewerRequest = 0;
let surfaceRequest;
let displayedField;

function surfaceAt(selection) {
  const key = JSON.stringify(selection);
  if (surfaceRequest?.key !== key) {
    const entry = {key, promise:request("/api/surface", selection)};
    surfaceRequest = entry;
    entry.promise.then(data => {
      if (!data.available && surfaceRequest === entry) surfaceRequest = null;
    }, () => {
      if (surfaceRequest === entry) surfaceRequest = null;
    });
  }
  return surfaceRequest.promise;
}

async function showSolvedField(viewer, row, ticket) {
  const mode = el("result-mode").value;
  const legend = el("result-legend");
  const feedback = el("result-feedback");
  const selection = {load_n:Number(el("load").value),
    ...(row.concept || row.dimensions ? activeDesign() : {variant_id:row.id})};
  const key = JSON.stringify({selection, mode});
  if (displayedField === key) return;
  displayedField = null;
  viewer.displayResult(null, "", 0);
  legend.hidden = true;
  el("deformation-control").hidden = true;
  feedback.hidden = mode === "geometry";
  el("load-legend").hidden = false;
  el("load-key").textContent = row.concept ? "Lateral force on top face (+Y)" : "Applied force";
  el("support-key").textContent = row.concept ? "Fixed underside (Bottom view)" : "Fixed support";
  if (mode === "geometry") return;

  feedback.textContent = "Loading the solved CalculiX field…";
  try {
    const data = await surfaceAt(selection);
    if (ticket !== viewerRequest) return;
    if (!data.available) {
      if (selection.concept_id || selection.preview_id) {
        const run = document.createElement("button");
        const mainRun = el("run-analysis");
        run.type = "button";
        run.className = "secondary";
        run.textContent = "Run analysis at " + selection.load_n + " N";
        run.disabled = mainRun.disabled;
        run.onclick = () => {
          run.disabled = true;
          void startSelectedAnalysis().finally(() => {
            run.disabled = mainRun.disabled;
          });
        };
        feedback.replaceChildren("No solved result for this geometry at " + selection.load_n + " N. ", run);
        return;
      }
      feedback.textContent = data.message;
      return;
    }
    displayedField = key;
    viewer.displayResult(data, mode, Number(el("deformation-scale").value));
    el("deformation-control").hidden = false;
    el("load-legend").hidden = true;
    const stress = mode === "stress";
    const max = stress ? data.surface_peak_stress_mpa : data.surface_peak_displacement_mm;
    const digits = stress ? 1 : 3, unit = stress ? " MPa" : " mm";
    el("result-title").textContent = (stress ? "Von Mises stress" : "Displacement magnitude") +
      " · " + data.load_n + " N static case";
    el("result-min").textContent = "0" + unit;
    el("result-mid").textContent = (max/2).toFixed(digits) + unit;
    el("result-max").textContent = max.toFixed(digits) + unit;
    legend.hidden = false;
    feedback.textContent = "Peak movement: " + data.peak_displacement_mm.toFixed(3) +
      " mm. The scale exaggerates the displayed shape only. Colors retain solved values.";
  } catch (error) {
    if (ticket === viewerRequest) feedback.textContent = error.message;
  }
}
function showBracket(row) {
  if (!row || !workspace) return;
  const spec = row.dimensions || workspace.geometry;
  if (!row.concept) drawBracketFallback(row, spec);
  const requestId = ++viewerRequest;
  const viewport = el("cad-viewport");
  viewerPromise ??= import("/bracket-viewer.js").then(module =>
    module.createBracketViewer(viewport, el("viewer-tools"), el("force-label"))
  ).catch(() => null);
  viewerPromise.then(async viewer => {
    if (requestId !== viewerRequest) return;
    if (!viewer) {
      if (row.concept) el("concept-status").textContent = "3D preview unavailable. The STEP file is available above.";
      return;
    }
    try {
      const loaded = await viewer.show(row, spec, Number(el("load").value),
        Number(el("load").min), row.concept
          ? row.name + " seat riser with a lateral force on its top face and fixed support on the underside."
          : el("bracket").getAttribute("aria-label"));
      if (requestId === viewerRequest && loaded) {
        el("viewer-tools").hidden = false;
        el("bracket").hidden = true;
        el("concept-status").hidden = true;
        el("result-controls").hidden = false;
        void showSolvedField(viewer, row, requestId);
      }
    } catch {
      if (requestId !== viewerRequest) return;
      viewport.classList.remove("is-3d");
      el("force-label").hidden = true;
      el("viewer-tools").hidden = true;
      el("result-controls").hidden = true;
      el("result-legend").hidden = true;
      el("result-feedback").hidden = true;
      el("load-legend").hidden = Boolean(row.concept);
      el("bracket").hidden = Boolean(row.concept);
      if (row.concept) {
        el("concept-status").hidden = false;
        el("concept-status").textContent = "3D preview unavailable. The STEP file is available above.";
      }
    }
  });
}

function drawBracketFallback(row, spec) {
  if (!row || !workspace) return;
  const { width_mm: w, base_mm: b, hole_pitch_mm: pitch, hole_height_mm: offset,
    hole_diameter_mm: diameter, inside_radius_mm: r, base_hole_height_mm: baseOffset = offset, holes_per_row: count = 2 } = spec;
  const t = row.thickness_mm, h = row.flange_mm, bend = r + t;
  const canvas = el("bracket"), ctx = canvas.getContext("2d");
  const load = Number(el("load").value);
  const project = ([x, y, z]) => [118 + 3.55*x + 1.6*y, 200 - .58*x + .89*y - 3.0*z];
  const force = "#b84922", support = "#326bb0";
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  function polygon(vertices, fill, stroke = "#35554d", thickness = 1.3) {
    ctx.beginPath();
    vertices.forEach((v, i) => i ? ctx.lineTo(...project(v)) : ctx.moveTo(...project(v)));
    if (fill) {
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
    }
    if (stroke) {
      ctx.lineWidth = thickness;
      ctx.strokeStyle = stroke;
      ctx.stroke();
    }
  }
  function arc(x, radius) {
    return Array.from({ length: 13 }, (_, i) => {
      const angle = Math.PI + Math.PI*i/24;
      return [x, bend + radius*Math.cos(angle), bend + radius*Math.sin(angle)];
    });
  }
  const outer = arc(w, bend), inner = arc(w, r);
  polygon([[w,0,h], ...outer, [w,b,0], [w,b,t], ...inner.slice().reverse(), [w,t,h]], "#7eaaa0");
  polygon([[0,b,t],[w,b,t],[w,b,0],[0,b,0]], "#8cb0a6");
  polygon([[0,bend,t],[w,bend,t],[w,b,t],[0,b,t]], "#c4d9d2");
  polygon([...arc(0, r), ...inner.slice().reverse()], "#b5cfc7");
  polygon([[0,t,bend],[w,t,bend],[w,t,h],[0,t,h]], "#dae7e2");
  polygon([[0,t,h],[w,t,h],[w,0,h],[0,0,h]], "#a9c7bd");
  for (let position = 0; position < count; position++) {
    const x = (w - (count - 1) * pitch) / 2 + position * pitch;
    for (const plane of ["base", "flange"]) {
      const hole = Array.from({ length: 33 }, (_, i) => {
        const angle = 2*Math.PI*i/32;
        const xx = x + diameter/2*Math.cos(angle), radial = (plane === "base" ? baseOffset : offset) + diameter/2*Math.sin(angle);
        return plane === "base" ? [xx,radial,t] : [xx,t,radial];
      });
      polygon(hole, "#f0f5f4");
    }
  }
  polygon([[0,b,t],[w,b,t]], null, support, 4);
  for (let x = 2; x < w; x += 4) polygon([[x,b,t],[x-1,b+4,t-1]], null, support, 2);
  const arrowLength = 30 + .16*(load - Number(el("load").min));
  function arrow(start, end) {
    const [x1,y1] = project(start), [x2,y2] = project(end);
    const theta = Math.atan2(y2-y1, x2-x1);
    ctx.lineWidth = 3;
    ctx.strokeStyle = force;
    ctx.beginPath(); ctx.moveTo(x1,y1); ctx.lineTo(x2,y2); ctx.stroke();
    ctx.fillStyle = force;
    ctx.beginPath(); ctx.moveTo(x2,y2);
    for (const a of [-.48,.48]) ctx.lineTo(x2-12*Math.cos(theta+a),y2-12*Math.sin(theta+a));
    ctx.closePath(); ctx.fill();
  }
  for (const x of [w*.2,w*.5,w*.8]) arrow([x,t/2,h], [x,t/2+arrowLength,h]);
  const forceLabel = project([w*.8,t/2+arrowLength,h]);
  ctx.font = 'bold 18px "Segoe UI", sans-serif';
  ctx.fillStyle = force;
  ctx.fillText(load + " N total", forceLabel[0]+13, forceLabel[1]+6);
  ctx.fillStyle = support;
  const fixedLabel = project([w*.37,b,t]);
  ctx.fillText("Fixed base edge", fixedLabel[0]-18, fixedLabel[1]+30);
  el("shown-variant").textContent = (row.dimensions ? "Custom · " : "") + row.thickness_mm + " mm sheet / " + row.flange_mm + " mm flange"
    + " · " + count + " holes/row"
    + (row.displacement_mm == null ? "" : " · " + row.displacement_mm.toFixed(3) + " mm movement");
  canvas.setAttribute("aria-label", load + " newtons applied in the positive Y direction across the flange tip. "
    + "The opposite base edge is fixed. " + el("shown-variant").textContent);
}

function savedVariant() {
  return shownCases.find(row => row.id === shownVariant) || shownCases.find(row => !row.comparison_only);
}

function setDimensionValues(values) {
  for (const input of el("dimensions").querySelectorAll("input")) input.value = values[input.name];
}

function writeDimensions(row) {
  if (!row) return;
  setDimensionValues(savedDimensions(row));
  dimensionSource = row.id;
}

function savedDimensions(row) {
  return { holes_per_row: 2, ...workspace.geometry, base_hole_height_mm: workspace.geometry.hole_height_mm, ...row };
}

function activeDesign() {
  const concept = selectedConcept();
  if (concept) return { concept_id: concept.id, preview_id: conceptEdits.get(concept.id)?.id ?? null };
  return { variant_id: savedVariant()?.id ?? null, preview_id: draftGeometry?.id ?? null };
}

function applyGeometryPreview(preview) {
  draftGeometry = preview;
  el("result-mode").value = "geometry";
  el("analysis-status").hidden = true;
  setDimensionValues(preview.dimensions);
  const download = el("custom-step");
  download.href = preview.step_url;
  download.hidden = false;
  el("dimension-editor").open = true;
  const d = preview.dimensions;
  el("dimension-status").textContent =
    "Custom bracket ready: " + d.holes_per_row + " holes per row, Ø" + d.hole_diameter_mm
    + " mm. Use Run analysis for stress and displacement on this revision.";
  showActiveBracket();
  renderBars(shownCases);
}

function showActiveBracket() {
  el("run-analysis").hidden = !selectedConcept() && !draftGeometry;
  if (selectedConcept()) {
    el("case-type").textContent = "CAD preview";
    el("load-note").textContent = "Concept fixture: fixed bottom mounting faces, lateral load on the top track face. Ranking is a simulation comparison.";
    el("package").disabled = true;
    el("package").title = "Choose a solved primary bracket variant to build a package.";
    const concept = selectedConcept(), edit = conceptEdits.get(concept.id);
    showBracket({id:edit?.id || concept.id, concept:true, name:concept.name,
      mesh_url:edit?.mesh_url || "/concepts/" + concept.id + ".stl"});
    return;
  }
  const row = savedVariant();
  if (draftGeometry) {
    const d = draftGeometry.dimensions;
    showBracket({ id: "custom-" + draftGeometry.id, dimensions: d, mesh_url: draftGeometry.mesh_url,
      thickness_mm: d.thickness_mm, flange_mm: d.flange_mm });
    el("case-type").textContent = "Custom geometry";
    el("load-note").textContent = "The arrows show the selected load on the edited bracket. Stress and displacement require a solved case for these dimensions and this load.";
    el("package").disabled = true;
    el("package").title = "Restore a saved variant to build a verified draft package.";
  } else if (row) {
    if (dimensionSource !== row.id) writeDimensions(row);
    showBracket(row);
  }
}

function restoreDimensions() {
  dimensionRequest++;
  draftGeometry = null;
  el("apply-dimensions").disabled = false;
  el("custom-step").hidden = true;
  el("dimension-status").textContent = "Changing the width adjusts the hole count while keeping the diameter and spacing.";
  writeDimensions(savedVariant());
  if (lastRanking) renderRanking(lastRanking);
}

async function updateDimensions(event) {
  event.preventDefault();
  const form = el("dimensions");
  if (!workspace || !form.reportValidity()) return;
  const fields = [...form.querySelectorAll("input")];
  const baseline = draftGeometry?.dimensions || savedDimensions(savedVariant());
  const changes = Object.fromEntries(fields.filter(input => input.valueAsNumber !== baseline[input.name])
    .map(input => [input.name, input.valueAsNumber]));
  if (!Object.keys(changes).length) {
    el("dimension-status").textContent = "Change a dimension to update the preview.";
    return;
  }
  const id = ++dimensionRequest;
  el("apply-dimensions").disabled = true;
  el("dimension-status").textContent = "Regenerating the bracket in FreeCAD…";
  try {
    const preview = await request("/api/geometry", { ...activeDesign(), changes });
    if (id !== dimensionRequest) return;
    applyGeometryPreview(preview);
  } catch (error) {
    if (id === dimensionRequest) el("dimension-status").textContent = error.message;
  } finally {
    if (id === dimensionRequest) el("apply-dimensions").disabled = false;
  }
}

function renderBars(rows) {
  const list = el("variants");
  list.replaceChildren();
  const conceptsOnly = el("ranking-scope").value === "concepts";
  const visible = rows.filter(row => conceptsOnly ? row.concept_id : !row.concept_id);
  for (const row of visible) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "bar-row";
    if (row.fixture) button.title = row.fixture;
    const design = activeDesign();
    button.setAttribute("aria-pressed", String(row.concept_id
      ? row.concept_id === design.concept_id && (row.preview_id ?? null) === design.preview_id
      : !selectedConcept() && (draftGeometry ? row.preview_id === draftGeometry.id : row.id === shownVariant)));
    button.onclick = () => {
      if (row.comparison_only) {
        if (row.concept_id) {
          if (!row.preview_id) conceptEdits.delete(row.concept_id);
          el("concept-select").value = row.concept_id;
          refreshModel();
        } else {
          el("concept-select").value = "";
          refreshModel();
        }
        return;
      }
      shownVariant = row.id;
      el("concept-select").value = "";
      restoreDimensions();
      refreshModel();

    };
    const label = document.createElement("span");
    label.className = "bar-label";
    const title = document.createElement("strong"), info = document.createElement("small");
    title.textContent = row.preview_id && row.concept_id ? row.name + " (edited)" : row.name || row.id;
    info.textContent = (row.mass_kg*1000).toFixed(0) + " g"
      + (row.cost_inr_per_foot == null ? "" : " · ₹" + row.cost_inr_per_foot.toFixed(2) + "/foot")
      + (row.displacement_mm == null ? "" : " · " + row.displacement_mm.toFixed(3) + " mm");
    label.append(title, info);
    const track = document.createElement("span");
    track.className = "track" + (row.excluded_by.length ? " excluded" : "");
    track.setAttribute("aria-hidden", "true");
    if (row.contributions) {
      track.title = metrics.map(key => key + ": " + row.contributions[key].toFixed(3)).join(" · ");
      for (const key of metrics) {
        const segment = document.createElement("i");
        segment.className = "segment " + key;
        segment.style.width = (row.contributions[key]*100) + "%";
        track.append(segment);
      }
    } else {
      info.title = row.excluded_by.join(", ");
      button.title = row.excluded_by.join(", ");
    }
    const score = document.createElement("span");
    score.className = "bar-score" + (row.excluded_by.length ? " is-excluded" : "");
    score.textContent = row.score?.toFixed(3) ?? (row.analysis_pending && row.excluded_by.length === 1 ? "Solve needed" : "Excluded");
    button.append(label, track, score);
    item.append(button);
    list.append(item);
  }
  const winner = visible.find(row => row.score !== undefined);
  const label = metrics.map(key => (active.weights[key] * 100).toFixed(0) + "% " + key).join(" · ");
  el("winner").textContent = winner
    ? "Top scoring design · " + (winner.name || winner.thickness_mm + " mm sheet / " + winner.flange_mm + " mm flange") + " · " + label
    : "No eligible design at this load.";
  el("ranking-description").textContent = conceptsOnly
    ? "Provisional comparison using the selected lateral demo load, upstream manufacturing checks, and INR per foot. Project DVP evidence is below."
    : "Compare primary bracket variants using their demo fixture, shop checks, and cost assumptions.";
}

function renderRanking(data) {
  lastRanking = data;
  active = { profile: data.profile, load_n: data.load_n, weights: data.weights };
  const canPackage = data.variants.some(row => row.score !== undefined && !row.comparison_only);
  el("case-type").textContent = data.estimated ? "Estimated case" : "Solved case";
  el("load-note").textContent = data.estimated
    ? "Static values are interpolated. Strength uses the larger endpoint strain. Build packages at a solved endpoint."
    : "Saved CalculiX run. Arrow length represents the selected force; the bracket is shown undeformed.";
  el("package").disabled = !canPackage || Boolean(currentJob) || data.estimated;
  el("package").title = data.estimated ? "Select a solved endpoint to build a package." : "";
  shownCases = data.variants;
  const primary = data.variants.filter(row => !row.comparison_only);
  const shown = primary.find(row => row.id === shownVariant) || primary.find(row => row.score !== undefined) || primary[0];
  shownVariant = shown?.id;
  showActiveBracket();
  renderBars(data.variants);
}

async function rerank() {
  if (!workspace || !el("ranking").reportValidity()) return;
  const serial = ++pendingRank;
  const weights = Object.fromEntries(metrics.map(key => [key, el(key).valueAsNumber]));
  el("package").disabled = true;
  try {
    const result = await request("/api/rank", { load_n: Number(el("load").value), weights, design: activeDesign() });
    if (serial === pendingRank) renderRanking(result);
  } catch (error) {
    if (serial === pendingRank) el("winner").textContent = error.message;
  }
}

function usePreset() {
  const values = workspace.preferences[el("preset").value];
  if (values) for (const key of metrics) el(key).value = values[key];
  shownVariant = null;
  return rerank();
}

async function watch(job) {
  currentJob = job.id;
  const status = el("job-status");
  status.hidden = false;
  el("package").disabled = true;
  el("evidence").scrollIntoView({ behavior: "smooth", block: "nearest" });
  try {
    while (job.status === "building") {
      status.textContent = "Building draft package for " + job.variant + "…";
      await new Promise(resolve => setTimeout(resolve, 1300));
      job = await request("/api/jobs/" + job.id);
    }
    if (job.status === "failed") {
      status.textContent = job.error + " ";
      const link = document.createElement("a");
      link.href = job.log;
      link.textContent = "Download build log";
      status.append(link);
    } else {
      status.textContent = "Draft package ready";
      el("evidence-name").textContent = job.profile + " profile · " + job.variant;
      renderFiles(job.artifacts.concat(workspace.artifacts.filter(file => file.url.endsWith("/rtm"))));
    }
  } catch (error) {
    status.textContent = error.message;
  } finally {
    currentJob = null;
    await rerank();
  }
}

function appendInline(parent, text) {
  // Build text nodes and allowlisted links. Assistant text never becomes HTML.
  const tokens = /\x60([^\x60\n]+)\x60|\*\*([^*\n]+)\*\*|\*([^*\n]+)\*|\[([^\]\n]+)\]\((\/(?:files\/(?:base|[a-f0-9]{32})\/[a-z]+|geometry\/[a-f0-9]{24}\/(?:bracket\.(?:step|stl)|dimensions\.json)))\)/g;
  let cursor = 0;
  for (const match of text.matchAll(tokens)) {
    parent.append(text.slice(cursor, match.index));
    if (match[4] !== undefined) {
      const link = document.createElement("a");
      link.href = match[5];
      link.target = "_blank";
      link.rel = "noopener";
      appendInline(link, match[4]);
      parent.append(link);
    } else {
      const node = document.createElement(match[1] !== undefined ? "code" : match[2] !== undefined ? "strong" : "em");
      if (match[1] !== undefined) node.textContent = match[1];
      else appendInline(node, match[2] ?? match[3]);
      parent.append(node);
    }
    cursor = match.index + match[0].length;
  }
  parent.append(text.slice(cursor));
}

function formatReply(box, text) {
  let list = null;
  const paragraph = [];
  function flushParagraph() {
    if (!paragraph.length) return;
    const element = document.createElement("p");
    appendInline(element, paragraph.join("\n"));
    box.append(element);
    paragraph.length = 0;
  }
  for (const line of text.split(/\r?\n/)) {
    const item = line.match(/^\s*(?:([-+*])|(\d+)\.)\s+(.+)$/);
    if (item) {
      flushParagraph();
      const type = item[2] ? "ol" : "ul";
      if (!list || list.localName !== type) {
        list = document.createElement(type);
        if (item[2]) list.start = Number(item[2]);
        box.append(list);
      }
      const row = document.createElement("li");
      appendInline(row, item[3]);
      list.append(row);
    } else {
      list = null;
      if (line.trim()) paragraph.push(line);
      else flushParagraph();
    }
  }
  flushParagraph();
}

function message(role, text) {
  const box = document.createElement("div");
  box.className = "message " + role + "-message";
  if (role === "assistant") formatReply(box, text);
  else box.textContent = text;
  el("conversation").append(box);
  box.scrollIntoView({ block: "nearest" });
}

async function sendChat(text) {
  if (el("send").disabled || !text.trim()) return;
  el("send").disabled = true;
  el("message").value = "";
  el("chat-status").textContent = "Sol is working…";
  message("user", text);
  try {
    const messages = [...chatHistory, { role: "user", content: text }].slice(-19);
    const response = await request("/api/chat", { ...active, design: activeDesign(), messages });
    message("assistant", response.answer);
    chatHistory = [...messages, { role: "assistant", content: response.answer.slice(0, 4000) }].slice(-18);
    for (const action of response.actions) {
      if (action.type === "ranking") {
        el("load").value = action.load_n;
        el("load-value").textContent = action.load_n + " N";
        shownVariant = null;
        el("preset").value = "custom";
        for (const key of metrics) el(key).value = action.weights[key];
        await rerank();
      }
      if (action.type === "concept") {
        conceptEdits.set(action.concept_id, action);
        el("concept-select").value = action.concept_id;
        el("dimension-editor").open = true;
        refreshModel();
      }
      if (action.type === "geometry") {
        dimensionRequest++;
        el("apply-dimensions").disabled = false;
        applyGeometryPreview(action);
      }
      if (action.type === "analysis") void watchAnalysis(action);
      if (action.type === "package") void watch(action);
    }
  } catch (error) {
    message("assistant", error.message);
    el("message").value = text;
  } finally {
    el("chat-status").textContent = "";
    el("send").disabled = false;
  }
}

async function boot() {
  try {
    workspace = await request("/api/workspace");
    const loads = Object.values(workspace.profiles).map(settings => settings.static_n);
    const slider = el("load");
    slider.min = Math.min(...loads);
    slider.max = Math.max(...loads);
    slider.value = workspace.ranking.load_n;
    slider.disabled = false;
    el("load-min").textContent = slider.min + " N";
    el("load-max").textContent = slider.max + " N";
    el("load-value").textContent = slider.value + " N";
    for (const key of metrics) el(key).value = workspace.ranking.weights[key];
    renderRanking(workspace.ranking);
    void loadConcepts();
    renderFiles(workspace.artifacts);
    renderUpstreamDvp(workspace.upstream_dvp);
    el("model").textContent = workspace.model + (workspace.chat_provider === "codex_mcp"
      ? " · Signed-in Codex MCP" : workspace.chat_ready ? " · Connected" : " · Sign-in needed");
    el("chat-status").textContent = workspace.chat_ready ? "" : "Sign in to Codex with ChatGPT, then restart this app.";
    el("send").disabled = !workspace.chat_ready;
    el("message").disabled = !workspace.chat_ready;
    for (const button of el("suggestions").querySelectorAll("button")) {
      button.disabled = !workspace.chat_ready;
      button.onclick = () => void sendChat(button.textContent);
    }
  } catch (error) {
    el("winner").textContent = error.message;
    el("model").textContent = "Workspace connection unavailable";
  }
}

el("dimensions").onsubmit = updateDimensions;
el("restore-dimensions").onclick = restoreDimensions;
el("ranking").onsubmit = event => { event.preventDefault(); void rerank(); };
el("ranking-scope").onchange = () => { if (lastRanking) renderBars(shownCases); };
el("load").oninput = () => {
  el("load-value").textContent = el("load").value + " N";
  showActiveBracket();
  el("package").disabled = true;
  pendingRank++;
  clearTimeout(loadTimer);
  loadTimer = setTimeout(() => void rerank(), 85);
};
el("preset").onchange = () => void usePreset();
for (const key of metrics) el(key).oninput = () => { el("preset").value = "custom"; };
el("chat").onsubmit = event => { event.preventDefault(); void sendChat(el("message").value.trim()); };
el("package").onclick = async () => {
  el("package").disabled = true;
  try {
    await watch(await request("/api/package", active));
  } catch (error) {
    el("winner").textContent = error.message;
    el("package").disabled = false;
  }
};
void boot();

async function loadConcepts() {
  try {
    for (const concept of (await request("/api/concepts")).concepts) {
      concepts.set(concept.id, concept);
      el("concept-select").add(new Option(concept.name, concept.id));
    }
  } catch (error) {
    el("concept-select").title = error.message;
  }
}

function refreshModel() {
  const concept = selectedConcept();
  const edit = concept && conceptEdits.get(concept.id);
  el("viewer-title").textContent = concept?.name || "Bracket loading";
  el("viewer-description").textContent = concept?.description ||
    "Static load on the flange tip with the base edge held fixed.";
  el("load-control").hidden = false;
  el("dimensions").hidden = Boolean(concept);
  el("concept-dimensions").hidden = !concept;
  el("concept-step").hidden = !concept;
  el("concept-status").hidden = !concept;
  el("ranking-scope").value = concept ? "concepts" : "primary";
  renderConceptManufacturing(edit || concept);
  if (!concept) {
    if (lastRanking) renderRanking(lastRanking);
    return;
  }
  const fields = el("concept-fields");
  fields.replaceChildren();
  const data = edit || concept;
  for (const [key, title] of Object.entries(concept.editable_fields)) {
    const label = document.createElement("label"), input = document.createElement("input");
    label.textContent = title + " (mm)";
    Object.assign(input, {type:"number", name:key, min:"0.01", step:"any", required:true, value:data.parameters[key]});
    label.append(input);
    fields.append(label);
  }
  const viewport = el("cad-viewport");
  viewport.classList.remove("is-3d");
  el("bracket").hidden = true;
  el("force-label").hidden = true;
  el("concept-status").textContent = "Loading " + concept.name + "…";
  el("concept-edit-status").textContent = edit ? "Edited model ready. " : "";
  el("concept-step").href = edit?.step_url || "/concepts/" + concept.id + ".step";
  el("shown-variant").textContent = concept.name + " · " + data.size_mm.join(" × ") + " mm · " + data.mass_g + " g";
  showActiveBracket();
  renderBars(shownCases);
  void rerank();
}

el("concept-select").onchange = refreshModel;
el("restore-concept").onclick = () => {
  conceptEdits.delete(selectedConcept().id);
  refreshModel();
};
el("concept-dimensions").onsubmit = async event => {
  event.preventDefault();
  const concept = selectedConcept();
  const prior = conceptEdits.get(concept.id);
  const base = prior?.parameters || concept.parameters;
  const changes = Object.fromEntries([...el("concept-fields").querySelectorAll("input")]
    .filter(input => input.valueAsNumber !== base[input.name])
    .map(input => [input.name, input.valueAsNumber]));
  const feedback = el("concept-edit-status");
  if (!Object.keys(changes).length) {
    if (!prior || prior.manufacturing?.dfm) {
      feedback.textContent = "Change a dimension to update the preview.";
      return;
    }
    const key = Object.keys(concept.editable_fields)[0];
    changes[key] = base[key];
  }
  el("apply-concept").disabled = true;
  feedback.textContent = "Regenerating the CAD model…";
  try {
    const edit = await request("/api/concept", {...activeDesign(), changes});
    if (conceptEdits.get(concept.id) !== prior) return;
    conceptEdits.set(concept.id, edit);
    if (selectedConcept()?.id === concept.id) refreshModel();
  } catch (error) {
    if (selectedConcept()?.id === concept.id) feedback.textContent = error.message;
  } finally {
    el("apply-concept").disabled = false;
  }
};

async function watchAnalysis(job) {
  analysisJob = job.id;
  const feedback = el("analysis-status");
  feedback.hidden = false;
  el("run-analysis").disabled = true;
  try {
    while (job.status === "queued" || job.status === "running") {
      feedback.textContent = job.label + " · " + job.load_n + " N · " +
        (job.status === "queued" ? "Queued" : "Meshing and running CalculiX…");
      await new Promise(resolve => setTimeout(resolve, 2000));
      job = await request("/api/analysis/" + job.id);
    }
    if (job.status === "ready") {
      feedback.textContent = job.label + " · " + job.load_n + " N · " +
        job.result.static.displacement_mm.toFixed(3) + " mm movement · " +
        job.result.static.von_mises_mpa.toFixed(1) + " MPa · " +
        job.result.modal.frequency_hz.toFixed(1) + " Hz";
      surfaceRequest = null;
      displayedField = null;
      const design = activeDesign();
      if (Number(el("load").value) === job.load_n &&
          (design.concept_id ?? null) === (job.concept_id ?? null) &&
          (design.preview_id ?? null) === (job.preview_id ?? null)) {
        if (el("result-mode").value === "geometry") el("result-mode").value = "stress";
        showActiveBracket();
      }
      await rerank();
    } else {
      feedback.textContent = job.error + " ";
      const link = document.createElement("a");
      link.href = job.log_url;
      link.textContent = "Analysis log";
      feedback.append(link);
    }
  } catch (error) {
    feedback.textContent = error.message;
  } finally {
    analysisJob = null;
    el("run-analysis").disabled = false;
  }
}

async function startSelectedAnalysis() {
  if (el("run-analysis").disabled) return;
  el("run-analysis").disabled = true;
  try {
    await watchAnalysis(await request("/api/analysis", { ...activeDesign(), load_n: Number(el("load").value) }));
  } catch (error) {
    el("analysis-status").hidden = false;
    el("analysis-status").textContent = error.message;
    el("run-analysis").disabled = false;
  }
}

el("run-analysis").onclick = startSelectedAnalysis;

el("result-mode").onchange = () => showActiveBracket();
el("deformation-scale").oninput = async () => {
  const scale = Number(el("deformation-scale").value);
  el("deformation-value").textContent = "×" + scale;
  const viewer = await viewerPromise;
  viewer?.setResultScale(scale);
};
