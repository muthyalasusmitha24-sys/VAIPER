import * as THREE from "three";
import { OrbitControls } from "/vendor/three/OrbitControls.js";
import { STLLoader } from "/vendor/three/STLLoader.js";

const views = {
  Iso: new THREE.Vector3(-110, 145, 105),
  Front: new THREE.Vector3(0, 200, 0),
  Top: new THREE.Vector3(0, .01, 200),
  Bottom: new THREE.Vector3(0, .01, -200),
  Side: new THREE.Vector3(200, 0, 0),
};

function planarRegion(geometry, z) {
  const points = [];
  const samples = [];
  const positions = geometry.attributes.position;
  // The concept solver selects the horizontal faces at the STEP Z extrema.
  // Allow for the single-precision coordinates in the display STL.
  for (let i = 0; i < positions.count; i += 3) {
    const a = new THREE.Vector3().fromBufferAttribute(positions, i);
    const b = new THREE.Vector3().fromBufferAttribute(positions, i + 1);
    const c = new THREE.Vector3().fromBufferAttribute(positions, i + 2);
    if ([a, b, c].some(point => Math.abs(point.z - z) > 1e-4)) continue;
    points.push(...a.toArray(), ...b.toArray(), ...c.toArray());
    samples.push(a.clone().add(b).add(c).divideScalar(3));
  }
  const surface = new THREE.BufferGeometry();
  surface.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  return {surface, samples};
}

function loadAnchors(samples) {
  if (!samples.length) return [];
  const bounds = new THREE.Box3().setFromPoints(samples);
  const size = bounds.getSize(new THREE.Vector3());
  const axis = size.x >= size.y ? "x" : "y";
  const available = [...samples];
  return [0.2, 0.5, 0.8].slice(0, samples.length).map(fraction => {
    const target = bounds.getCenter(new THREE.Vector3());
    target[axis] = bounds.min[axis] + fraction * size[axis];
    let nearest = 0;
    available.forEach((point, index) => {
      if (point.distanceToSquared(target) < available[nearest].distanceToSquared(target)) nearest = index;
    });
    return available.splice(nearest, 1)[0];
  });
}

export function createBracketViewer(viewport, tools, label) {
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  const canvas = renderer.domElement;
  canvas.className = "cad-canvas";
  canvas.tabIndex = 0;
  canvas.setAttribute("role", "img");
  viewport.prepend(canvas);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0xf0f5f4);
  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0x799890, 2.5));
  const key = new THREE.DirectionalLight(0xffffff, 2);
  key.position.set(-100, 70, 155);
  scene.add(key);

  const camera = new THREE.OrthographicCamera(-100, 100, 55, -55, 1, 1500);
  camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, canvas);
  controls.minZoom = .45;
  controls.maxZoom = 5;
  const material = new THREE.MeshStandardMaterial({color:0x94b9ae, metalness:.14, roughness:.62});
  const outline = new THREE.LineBasicMaterial({color:0x385b52, transparent:true, opacity:.8});
  const solid = new THREE.Mesh(new THREE.BufferGeometry(), material);
  const edges = new THREE.LineSegments(new THREE.BufferGeometry(), outline);
  const support = new THREE.LineSegments(new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({color:0x326bb0}));
  function fixtureSurface(color) {
    return new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({
      color, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
    }));
  }
  const loadedFace = fixtureSurface(0xe8a27e);
  const fixedFaces = fixtureSurface(0x386faf);
  const arrows = Array.from({length:3}, () => new THREE.ArrowHelper(
    new THREE.Vector3(0,1,0), new THREE.Vector3(), 24, 0xb7471f, 6, 4));
  const fieldGeometry = new THREE.BufferGeometry();
  const field = new THREE.Mesh(fieldGeometry, new THREE.MeshBasicMaterial({
    vertexColors: true, side: THREE.DoubleSide,
  }));
  field.visible = false;
  const projectMarkers = new THREE.Group();
  scene.add(solid, edges, support, loadedFace, fixedFaces, field, projectMarkers, ...arrows);
  const stops = [0x1733a3, 0x16a1dc, 0x37c87d, 0xffdc54, 0xce2e3b].map(color => new THREE.Color(color));
  let fieldData;
  const loader = new STLLoader(), cache = new Map();
  const center = new THREE.Vector3(40,36,17), anchor = new THREE.Vector3(), projected = new THREE.Vector3();
  let current, revision = 0, modelScale = 1, concept = false, conceptAnchors = [], project = false;

  function render() {
    renderer.render(scene, camera);
    projected.copy(anchor).project(camera);
    label.hidden = project || field.visible || (concept && !conceptAnchors.length) || !current || !viewport.classList.contains("is-3d") ||
      Math.abs(projected.x) > .95 || Math.abs(projected.y) > .92;
    if (!label.hidden) {
      label.style.left = Math.min(88, (projected.x+1)*50) + "%";
      label.style.top = (1-projected.y)*50 + "%";
    }
  }

  function resize() {
    const {width,height} = viewport.getBoundingClientRect();
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    const aspect = width / height, span = Math.max(106, 157/aspect)*modelScale;
    camera.left = -span*aspect/2;
    camera.right = span*aspect/2;
    camera.top = span/2;
    camera.bottom = -span/2;
    camera.updateProjectionMatrix();
    render();
  }

  function setView(name) {
    controls.target.copy(center);
    camera.position.copy(center).add(views[name]);
    camera.zoom = 1;
    camera.updateProjectionMatrix();
    controls.update();
    render();
  }

  function getModel(id, url) {
    if (!cache.has(id)) {
      cache.set(id, loader.loadAsync(url || "/models/" + encodeURIComponent(id) + ".stl").then(geometry =>
        ({geometry, edges: new THREE.EdgesGeometry(geometry, 22)})
      ).catch(error => { cache.delete(id); throw error; }));
    }
    return cache.get(id);
  }

  function displayResult(data, metric, scale) {
    const active = Boolean(data);
    solid.visible = !active;
    edges.visible = !active;
    support.visible = !active && !project && !concept;
    loadedFace.visible = fixedFaces.visible = !active && !project && concept;
    arrows.forEach((arrow, i) => { arrow.visible = !active && !project && (!concept || i < conceptAnchors.length); });
    projectMarkers.visible = project && !active;
    field.visible = active;
    if (active) {
      const values = metric === "stress" ? data.stress : data.displacement;
      const max = metric === "stress" ? data.surface_peak_stress_mpa : data.surface_peak_displacement_mm;
      const colors = new Float32Array(3 * values.length);
      const color = new THREE.Color();
      for (let i = 0; i < values.length; i++) {
        const point = THREE.MathUtils.clamp(max ? values[i] / max * 4 : 0, 0, 4);
        const band = Math.min(3, Math.floor(point));
        color.copy(stops[band]).lerp(stops[band + 1], point - band).toArray(colors, i * 3);
      }
      // Release the old GPU buffers when switching result meshes.
      field.geometry.dispose();
      field.geometry = new THREE.BufferGeometry();
      field.geometry.setAttribute("position", new THREE.BufferAttribute(Float32Array.from(data.positions), 3));
      field.geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
      field.geometry.setIndex(data.triangles);
    }
    fieldData = data;
    setResultScale(scale);
  }

  function setResultScale(scale) {
    if (fieldData) {
      const positions = field.geometry.attributes.position;
      for (let i = 0; i < positions.array.length; i++) {
        positions.array[i] = fieldData.positions[i] + scale * fieldData.vectors[i];
      }
      positions.needsUpdate = true;
      field.geometry.computeBoundingSphere();
    }
    render();
  }

  function showDvp(mesh, setup, description) {
    const first = !project;
    project = true;
    if (first) {
      solid.geometry.dispose();
      edges.geometry.dispose();
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(mesh.positions, 3));
      geometry.setIndex(mesh.triangles);
      geometry.computeVertexNormals();
      geometry.computeBoundingBox();
      geometry.boundingBox.getCenter(center);
      modelScale = Math.max(1, geometry.boundingBox.getSize(new THREE.Vector3()).length() / 108);
      solid.geometry = geometry;
      edges.geometry = new THREE.EdgesGeometry(geometry, 28);
    }
    projectMarkers.traverse(object => {
      if (object.userData.ownsGeometry) object.geometry.dispose();
      if (object.material) object.material.dispose();
    });
    projectMarkers.clear();
    for (const [points, color] of [[setup.floor_bolt_nodes_mm, 0x184f98],
      [setup.floor_pad_nodes_mm, 0x439ced], [setup.track_nodes_mm, 0xb7471f]]) {
      const geometry = new THREE.BufferGeometry().setFromPoints(points.map(p => new THREE.Vector3(...p)));
      const markers = new THREE.Points(geometry, new THREE.PointsMaterial({color, size: 3, sizeAttenuation: false,
        depthTest: false}));
      markers.userData.ownsGeometry = true;
      projectMarkers.add(markers);
    }
    const reference = new THREE.Vector3(...setup.track_reference_mm);
    const force = new THREE.Vector3(...setup.force_N);
    if (force.length()) {
      // Arrowhead lands on the actual load reference point.
      const direction = force.normalize(), length = 25 * modelScale;
      const tail = reference.clone().addScaledVector(direction, -length);
      projectMarkers.add(new THREE.ArrowHelper(direction, tail, length, 0xb7471f, 7, 5));
    }
    const moment = new THREE.Vector3(...setup.moment_Nm);
    if (moment.length()) {
      const axis = moment.normalize();
      const radial = new THREE.Vector3(0, 0, 1);
      if (Math.abs(axis.dot(radial)) > .9) radial.set(0, 1, 0);
      radial.cross(axis).normalize().multiplyScalar(12 * modelScale);
      const arc = Array.from({length:32}, (_, i) =>
        radial.clone().applyAxisAngle(axis, 1.6 * Math.PI * i / 31).add(reference));
      const curve = new THREE.Line(new THREE.BufferGeometry().setFromPoints(arc),
        new THREE.LineBasicMaterial({color:0x8a367b, depthTest:false}));
      curve.userData.ownsGeometry = true;
      projectMarkers.add(curve);
      const tip = arc.at(-1);
      const tangent = axis.clone().cross(tip.clone().sub(reference)).normalize();
      projectMarkers.add(new THREE.ArrowHelper(tangent, tip, 5, 0x8a367b, 4, 3));
    }
    canvas.setAttribute("aria-label", description);
    viewport.classList.add("is-3d");
    displayResult(null, "", 0);
    if (first) setView("Iso");
    resize();
  }

  async function show(row, spec, load, minLoad, description) {
    const ticket = ++revision;
    const w = spec.width_mm, b = spec.base_mm, t = row.thickness_mm, h = row.flange_mm;
    const changed = current !== row.id, first = current === undefined;
    const next = changed ? await getModel(row.id, row.mesh_url) : null;
    if (ticket !== revision) return false;
    if (changed) {
      if (first) {
        solid.geometry.dispose();
        edges.geometry.dispose();
      }
      concept = row.concept === true;
      solid.geometry = next.geometry;
      edges.geometry = next.edges;
      current = row.id;
      const oldCenter = center.clone();
      if (concept) {
        const size = new THREE.Vector3();
        next.geometry.computeBoundingBox();
        next.geometry.boundingBox.getCenter(center);
        next.geometry.boundingBox.getSize(size);
        modelScale = Math.max(1, size.length()/108);
        const top = planarRegion(next.geometry, next.geometry.boundingBox.max.z);
        const bottom = planarRegion(next.geometry, next.geometry.boundingBox.min.z);
        loadedFace.geometry.dispose();
        fixedFaces.geometry.dispose();
        loadedFace.geometry = top.surface;
        fixedFaces.geometry = bottom.surface;
        conceptAnchors = loadAnchors(top.samples);
      } else {
        center.set(w/2, b*.61, h*.44);
        modelScale = Math.max(1, w/80, b/60, h/40);
      }
      if (!first) {
        const shift = center.clone().sub(oldCenter);
        controls.target.add(shift);
        camera.position.add(shift);
        controls.update();
      }
      if (!concept) {
        const lines = [0,b+.15,t,w,b+.15,t, 0,b+.15,0,w,b+.15,0];
        for (let x = 0; x <= w; x += 4) lines.push(x,b+.15,0,Math.min(x+2,w),b+.15,t);
        support.geometry.dispose();
        support.geometry = new THREE.BufferGeometry();
        support.geometry.setAttribute("position", new THREE.Float32BufferAttribute(lines,3));
      }
      displayResult(null, "", 0);
    }
    if (concept && conceptAnchors.length) {
      const length = (18 + .09*(load-minLoad)) * modelScale;
      conceptAnchors.forEach((point, i) => {
        arrows[i].position.copy(point);
        arrows[i].position.z += .6 * modelScale;
        arrows[i].setLength(length, 5 * modelScale, 3.6 * modelScale);
      });
      anchor.copy(conceptAnchors[Math.floor(conceptAnchors.length / 2)]);
      anchor.y += length + 5 * modelScale;
      anchor.z += 13 * modelScale;
    } else if (!concept) {
      const length = 24 + .13*(load-minLoad);
      arrows.forEach((arrow,i) => {
        arrow.position.set(w*(i+1)/4,t/2,h+.15);
        arrow.setLength(length,6,4.2);
      });
      anchor.set(w*.75,t/2+length+6,h+4);
    }
    label.textContent = load + " N total";
    canvas.setAttribute("aria-label", description + " Drag to rotate, scroll to zoom, or right-drag to pan.");
    viewport.classList.add("is-3d");
    if (first || (changed && row.dimensions)) setView("Iso");
    resize();
    return true;
  }

  controls.addEventListener("change", render);
  new ResizeObserver(resize).observe(viewport);
  tools.querySelectorAll("[data-view]").forEach(button =>
    button.addEventListener("click", () => setView(button.dataset.view)));
  canvas.addEventListener("keydown", event => {
    if (!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","+","-","0"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "0") return setView("Iso");
    if (event.key === "+" || event.key === "-") {
      camera.zoom = THREE.MathUtils.clamp(camera.zoom*(event.key === "+" ? 1.15 : 1/1.15),.45,5);
      camera.updateProjectionMatrix();
    } else {
      const delta = camera.position.clone().sub(controls.target);
      const angle = .13*(["ArrowLeft","ArrowUp"].includes(event.key) ? 1 : -1);
      const axis = ["ArrowLeft","ArrowRight"].includes(event.key)
        ? camera.up : new THREE.Vector3().crossVectors(delta,camera.up).normalize();
      camera.position.copy(controls.target).add(delta.applyAxisAngle(axis,angle));
      controls.update();
    }
    render();
  });
  return {show, showDvp, displayResult, setResultScale};
}
