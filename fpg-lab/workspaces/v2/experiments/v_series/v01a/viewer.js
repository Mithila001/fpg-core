import * as THREE from "three";

const instances = new WeakMap();
const mounting = new WeakMap();
const FLOOR_DEPTH = 0.12;
const GRID_Z = -FLOOR_DEPTH - 0.02;

function makeCamera(mode, width, height, target) {
  let camera;
  if (mode === "perspective") {
    camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 1000);
  } else {
    const viewHeight = 12;
    camera = new THREE.OrthographicCamera(
      -(viewHeight * width / height) / 2,
      (viewHeight * width / height) / 2,
      viewHeight / 2,
      -viewHeight / 2,
      0.1,
      1000,
    );
  }
  camera.position.copy(target.position);
  camera.lookAt(target.lookAt);
  return camera;
}

function resize(state) {
  const width = state.container.clientWidth;
  const height = state.container.clientHeight;
  if (width < 1 || height < 1 || state.disposed) return;
  state.renderer.setSize(width, height, false);
  if (state.camera.isPerspectiveCamera) {
    state.camera.aspect = width / height;
  } else {
    const viewHeight = state.viewHeight;
    state.camera.left = -(viewHeight * width / height) / 2;
    state.camera.right = (viewHeight * width / height) / 2;
    state.camera.top = viewHeight / 2;
    state.camera.bottom = -viewHeight / 2;
  }
  state.camera.updateProjectionMatrix();
}

const VIEWS = {
  isometric: [8, -10, 8], top: [0, -0.0001, 1],
  front: [0, -1, 0], rear: [0, 1, 0], left: [-1, 0, 0], right: [1, 0, 0],
};

function resetCamera(state, view = "isometric") {
  const aspect = Math.max(0.01, state.container.clientWidth / Math.max(1, state.container.clientHeight));
  const radius = state.modelRadius;
  state.viewHeight = 2.4 * radius / Math.min(1, aspect);
  const halfFov = Math.atan(Math.tan(Math.PI / 8) * Math.min(1, aspect));
  const distance = 1.2 * radius / Math.sin(halfFov);
  state.controls.target.set(0, 0, 0);
  state.camera.position.copy(new THREE.Vector3(...VIEWS[view]).normalize().multiplyScalar(distance));
  state.camera.up.set(0, 0, 1);
  state.camera.zoom = 1;
  state.camera.lookAt(state.controls.target);
  resize(state);
  state.controls.update();
}

function dispose(state) {
  if (!state || state.disposed) return;
  if (state.transition) cancelTransition(state, false);
  state.disposed = true;
  cancelAnimationFrame(state.frame);
  state.resizeObserver.disconnect();
  window.removeEventListener("pagehide", state.onPageHide);
  state.renderer.domElement.removeEventListener("pointerdown", state.onVentilationPointerDown);
  state.renderer.domElement.removeEventListener("pointerup", state.onVentilationPointerUp);
  state.controls.dispose();
  state.scene.traverse((object) => {
    object.geometry?.dispose();
    const materials = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of materials) {
      if (!material) continue;
      for (const value of Object.values(material)) {
        if (value?.isTexture) value.dispose();
      }
      material.dispose();
    }
  });
  state.renderer.dispose();
  state.renderer.forceContextLoss();
  state.renderer.domElement.remove();
  instances.delete(state.container);
}

export async function mount(container, controlsUrl, projection = "orthographic") {
  if (!container) throw new Error("The 3D viewport is not available");
  const existing = instances.get(container);
  if (existing && !existing.disposed) return true;
  const pending = mounting.get(container);
  if (pending) return pending;

  const creation = createViewer(container, controlsUrl, projection);
  mounting.set(container, creation);
  try {
    return await creation;
  } finally {
    if (mounting.get(container) === creation) mounting.delete(container);
  }
}

async function createViewer(container, controlsUrl, projection) {
  const { OrbitControls } = await import(controlsUrl);
  await new Promise(requestAnimationFrame);
  const width = container.clientWidth;
  const height = container.clientHeight;
  if (!container.isConnected || width < 1 || height < 1) {
    throw new Error("The 3D viewport has no visible size");
  }

  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#1b1d22");
  scene.add(new THREE.HemisphereLight(0xe6efff, 0x77717a, 1.65));
  const keyLight = new THREE.DirectionalLight(0xfff4e5, 2.1);
  keyLight.position.set(5, -7, 12);
  scene.add(keyLight);

  const target = {
    position: new THREE.Vector3(8, -10, 8),
    lookAt: new THREE.Vector3(0, 0, 0),
  };
  const camera = makeCamera(projection, width, height, target);
  camera.up.set(0, 0, 1);
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  container.prepend(renderer.domElement);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(target.lookAt);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.update();

  const model = new THREE.Group();
  scene.add(model);
  const quantityOverlay = new THREE.Group();
  model.add(quantityOverlay);
  const ventilationOverlay = new THREE.Group();
  const ventilationVolumes = new THREE.Group();
  const ventilationFlows = new THREE.Group();
  const ventilationLabels = new THREE.Group();
  const ventilationIndicator = new THREE.Group();
  ventilationOverlay.add(ventilationVolumes, ventilationFlows, ventilationLabels, ventilationIndicator);
  model.add(ventilationOverlay);
  const grid = new THREE.GridHelper(14, 14, 0x59616d, 0x363b44);
  grid.rotation.x = Math.PI / 2;
  grid.position.z = GRID_Z;
  scene.add(grid);

  const state = {
    container, scene, camera, renderer, controls, OrbitControls, projection, disposed: false,
    frame: 0, payload: null, payloadVersion: 0, quantityOverlay, quantityOverlayVersion: 0,
    ventilationOverlay, ventilationVolumes, ventilationFlows, ventilationLabels,
    ventilationIndicator, ventilationPayload: null, ventilationVersion: 0,
    ventilationSettingsVersion: 0,
    ventilationSettings: {
      volumes: true, flows: true, wind: true, labels: false,
      opacity: 0.72, height: 2.8, followWall: true, arrowScale: 1, minFlow: 0.0001,
    },
    ventilationMeshes: new Map(), ventilationPointerStart: null,
    resizeObserver: null, onPageHide: null,
    model, grid, modelRadius: 5, viewHeight: 12, spatialOrigin: null,
    transition: null,
    settings: { wallHeight: 1, wallHeightMax: 2.8, walls: true, colors: true, grid: true, edges: true, foundation: true, labels: true,
      trafficVisible: false, trafficHeatmap: false, heatmapOpacity: 0.85, heatSpread: 0.3,
      trafficRoute: "all", trafficColorBy: "route", trafficMuteRooms: true, trafficHighlight: false,
      quantityGrid: false },
  };
  state.resizeObserver = new ResizeObserver(() => resize(state));
  state.resizeObserver.observe(container);
  state.onPageHide = () => dispose(state);
  window.addEventListener("pagehide", state.onPageHide, { once: true });
  instances.set(container, state);
  state.onVentilationPointerDown = event => {
    if (event.button !== 0) return;
    state.ventilationPointerStart = [event.clientX, event.clientY];
  };
  state.onVentilationPointerUp = event => {
    const start = state.ventilationPointerStart;
    state.ventilationPointerStart = null;
    if (!start || Math.hypot(event.clientX - start[0], event.clientY - start[1]) > 4) return;
    const rect = renderer.domElement.getBoundingClientRect();
    const pointer = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(pointer, camera);
    const hits = raycaster.intersectObjects([
      ...state.ventilationMeshes.values(), ...state.ventilationFlows.children,
    ], true);
    const flowHit = hits.find(hit => {
      let object = hit.object;
      while (object && object !== state.ventilationOverlay) {
        if (object.userData.connectionId) return true;
        object = object.parent;
      }
      return false;
    });
    if (flowHit) {
      let object = flowHit.object;
      while (object && object !== state.ventilationOverlay && !object.userData.connectionId) object = object.parent;
      container.dispatchEvent(new CustomEvent("v01a-room-selected", {
        bubbles: true,
        detail: {
          connectionId: object.userData.connectionId,
          openingId: object.userData.openingId,
          airflowM3s: object.userData.airflowM3s,
        },
      }));
      return;
    }
    const selected = hits.find(hit => hit.object.userData.kind === "ventilation-volume")?.object;
    if (!selected) return;
    container.dispatchEvent(new CustomEvent("v01a-room-selected", {
      bubbles: true,
      detail: {
        roomId: selected.userData.roomId,
        sectionId: selected.userData.sectionId ?? null,
      },
    }));
  };
  renderer.domElement.addEventListener("pointerdown", state.onVentilationPointerDown);
  renderer.domElement.addEventListener("pointerup", state.onVentilationPointerUp);

  const draw = () => {
    if (state.disposed) return;
    if (state.transition) drawTransition(state);
    state.controls.update();
    state.renderer.render(state.scene, state.camera);
    state.frame = requestAnimationFrame(draw);
  };
  resetCamera(state);
  draw();
  return true;
}

function roomLabelMesh(room, units) {
  const layout = room.label_layout;
  if (!layout?.regions.length) return null;
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  const name = String(room.label).trim().toUpperCase();
  const area = layout.area.toFixed(1) + " m²";
  const words = name.split(/\s+/);
  const variants = [[name]];
  for (let i = 1; i < words.length; i++) {
    variants.push([words.slice(0, i).join(" "), words.slice(i).join(" ")]);
  }
  let best = null;
  for (const lines of variants) {
    ctx.font = "600 100px system-ui, sans-serif";
    const nameWidth = Math.max(...lines.map(line => ctx.measureText(line).width));
    ctx.font = "400 75px system-ui, sans-serif";
    const width = Math.max(nameWidth, ctx.measureText(area).width) + 16;
    const height = lines.length * 120 + 105;
    for (const [l, b, r, t] of layout.regions) {
      for (const rotated of [false, true]) {
        const availableWidth = (rotated ? t-b : r-l) / units;
        const availableHeight = (rotated ? r-l : t-b) / units;
        const scale = Math.min(0.0022, availableWidth / width, availableHeight / height);
        // Prefer unrotated, unwrapped text when sizes are nearly equal.
        const score = scale * (rotated ? 0.97 : 1) * (lines.length > 1 ? 0.98 : 1);
        if (!best || score > best.score) {
          best = {lines, width, height, scale, score, rotated, x:(l+r)/2/units, y:(b+t)/2/units};
        }
      }
    }
  }
  if (!best || best.scale <= 0) return null;
  canvas.width = Math.ceil(best.width);
  canvas.height = Math.ceil(best.height);
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = "600 100px system-ui, sans-serif";
  ctx.fillStyle = "#34434e";
  best.lines.forEach((line, i) => ctx.fillText(line, canvas.width/2, 60+i*120));
  ctx.font = "400 75px system-ui, sans-serif";
  ctx.fillStyle = "#53616b";
  ctx.fillText(area, canvas.width/2, best.lines.length*120+48);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const material = new THREE.MeshBasicMaterial({map:texture, transparent:true, depthWrite:false});
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(canvas.width*best.scale, canvas.height*best.scale), material);
  mesh.position.set(best.x, best.y, 0.004);
  mesh.rotation.z = best.rotated ? Math.PI/2 : 0;
  mesh.userData.kind = "label";
  return mesh;
}

function disposeObject(object) {
  object.geometry?.dispose();
  const materials = Array.isArray(object.material) ? object.material : [object.material];
  for (const material of materials) {
    if (!material) continue;
    for (const value of Object.values(material)) {
      if (value?.isTexture) value.dispose();
    }
    material.dispose();
  }
}

function disposeGroupContents(group) {
  for (const child of [...group.children]) {
    group.remove(child);
    child.traverse(disposeObject);
  }
}

function rectangle(room) {
  const ring = room?.ring;
  if (!Array.isArray(ring)) return null;
  const closed = ring.length > 1 && Array.isArray(ring[0]) && Array.isArray(ring.at(-1)) &&
    ring[0][0] === ring.at(-1)[0] && ring[0][1] === ring.at(-1)[1];
  const points = closed
    ? ring.slice(0, -1) : ring;
  if (points.length !== 4 || !points.every(point => Array.isArray(point) &&
      Number.isFinite(point[0]) && Number.isFinite(point[1]))) return null;
  const xs = [...new Set(points.map(point => point[0]))].sort((a, b) => a - b);
  const ys = [...new Set(points.map(point => point[1]))].sort((a, b) => a - b);
  if (xs.length !== 2 || ys.length !== 2 || xs[0] >= xs[1] || ys[0] >= ys[1]) return null;
  if (new Set(points.map(point => `${point[0]},${point[1]}`)).size !== 4) return null;
  if (!points.every(([x, y]) => (x === xs[0] || x === xs[1]) && (y === ys[0] || y === ys[1]))) return null;
  return { x0: xs[0], x1: xs[1], y0: ys[0], y1: ys[1] };
}

function roomRelation(first, second) {
  if (first.x1 <= second.x0) return "left";
  if (second.x1 <= first.x0) return "right";
  if (first.y1 <= second.y0) return "below";
  if (second.y1 <= first.y0) return "above";
  return null;
}

function footprintTopology(footprints = []) {
  return JSON.stringify(footprints.map(footprint => [
    footprint.ring?.length ?? 0,
    (footprint.holes ?? []).map(ring => ring.length).sort((a, b) => a - b),
    footprint.outline !== false,
  ]).sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b))));
}

function canTransition(from, to) {
  if (!from || !to || from.units !== to.units ||
      JSON.stringify(from.boundary) !== JSON.stringify(to.boundary) ||
      footprintTopology(from.wall_footprints) !== footprintTopology(to.wall_footprints) ||
      footprintTopology(from.foundation_footprints) !== footprintTopology(to.foundation_footprints) ||
      JSON.stringify(from.openings ?? []) !== JSON.stringify(to.openings ?? [])) return null;
  const previous = new Map();
  const next = new Map();
  for (const room of from.rooms ?? []) {
    const id = String(room.id);
    if (previous.has(id)) return null;
    const bounds = rectangle(room);
    if (!bounds) return null;
    previous.set(id, { room, bounds });
  }
  for (const room of to.rooms ?? []) {
    const id = String(room.id);
    if (next.has(id)) return null;
    const bounds = rectangle(room);
    if (!bounds) return null;
    next.set(id, { room, bounds });
  }
  if (previous.size === 0 || previous.size !== next.size ||
      [...previous.keys()].some(id => !next.has(id))) return null;
  const ids = [...previous.keys()];
  for (let i = 0; i < ids.length; i++) {
    for (let j = i + 1; j < ids.length; j++) {
      const before = roomRelation(previous.get(ids[i]).bounds, previous.get(ids[j]).bounds);
      const after = roomRelation(next.get(ids[i]).bounds, next.get(ids[j]).bounds);
      if (!before || before !== after) return null;
    }
  }
  return { previous, next, ids };
}

function setRectangle(mesh, bounds, units) {
  const positions = mesh.geometry.attributes.position;
  const coordinates = [
    [bounds.x0, bounds.y0], [bounds.x1, bounds.y0],
    [bounds.x1, bounds.y1], [bounds.x0, bounds.y1],
  ];
  coordinates.forEach(([x, y], index) => positions.setXY(index, x / units, y / units));
  positions.needsUpdate = true;
}

function transitionRoomMesh(room, bounds, units, state) {
  const positions = new Float32Array(12);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setIndex([0, 1, 2, 0, 2, 3]);
  const color = state.settings.colors
    ? new THREE.Color(room.color ?? "#b0b0b0").lerp(new THREE.Color("#a9adb3"), 0.28)
    : new THREE.Color("#a9adb3");
  const material = new THREE.MeshStandardMaterial({
    color, roughness: 0.95, side: THREE.DoubleSide,
  });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.frustumCulled = false;
  mesh.position.z = 0.001;
  mesh.userData.kind = "transition-room";
  mesh.userData.roomColor = color.clone();
  setRectangle(mesh, bounds, units);
  geometry.computeVertexNormals();
  return mesh;
}

function cloneTransitionLabel(label, bounds, units) {
  if (!label) return null;
  const mesh = label.clone();
  mesh.geometry = label.geometry.clone();
  mesh.material = label.material.clone();
  if (label.material.map) mesh.material.map = label.material.map.clone();
  mesh.visible = true;
  mesh.userData.kind = "transition-label";
  const width = Math.max(1e-6, bounds.x1 - bounds.x0) / units;
  const height = Math.max(1e-6, bounds.y1 - bounds.y0) / units;
  mesh.userData.baseScale = mesh.scale.clone();
  mesh.userData.roomSize = { width, height };
  return mesh;
}

function captureMaterials(model, filter = () => true) {
  const entries = [];
  model.traverse(object => {
    if (!filter(object)) return;
    const materials = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of materials) {
      if (material) entries.push({
        material,
        opacity: material.opacity,
        transparent: material.transparent,
        depthWrite: material.depthWrite,
      });
    }
  });
  return entries;
}

function setMaterialsOpacity(entries, factor) {
  for (const entry of entries) {
    if (!entry.material.transparent) entry.material.needsUpdate = true;
    entry.material.transparent = true;
    entry.material.depthWrite = factor >= 1 ? entry.depthWrite : false;
    entry.material.opacity = entry.opacity * factor;
  }
}

function restoreMaterials(entries) {
  for (const entry of entries) {
    entry.material.opacity = entry.opacity;
    entry.material.transparent = entry.transparent;
    entry.material.depthWrite = entry.depthWrite;
    entry.material.needsUpdate = true;
  }
}

function sameRoomLayout(from, to) {
  const layout = payload => (payload.rooms ?? []).map(room => [String(room.id), room.ring])
    .sort((a, b) => a[0].localeCompare(b[0]));
  return from.units === to.units &&
    JSON.stringify(from.boundary) === JSON.stringify(to.boundary) &&
    JSON.stringify(layout(from)) === JSON.stringify(layout(to)) &&
    JSON.stringify(from.foundation_footprints ?? []) === JSON.stringify(to.foundation_footprints ?? []);
}

function hasOpeningChange(from, to) {
  const previous = from.openings ?? [];
  const next = to.openings ?? [];
  return (previous.length || next.length) && JSON.stringify(previous) !== JSON.stringify(next);
}

function roomGeometry(room) {
  return JSON.stringify(room?.ring ?? []);
}

function resolveRedirect(id, redirects, destinationIds) {
  let current = String(id);
  const visited = new Set();
  while (Object.hasOwn(redirects, current) && !visited.has(current)) {
    visited.add(current);
    current = String(redirects[current]);
  }
  return destinationIds.has(current) ? current : null;
}

function roomFadeMesh(room, units, state) {
  const shape = new THREE.Shape(room.ring.map(([x, y]) => new THREE.Vector2(x / units, y / units)));
  const geometry = new THREE.ShapeGeometry(shape);
  const color = state.settings.colors
    ? new THREE.Color(room.color ?? "#b0b0b0").lerp(new THREE.Color("#a9adb3"), 0.28)
    : new THREE.Color("#a9adb3");
  const material = new THREE.MeshStandardMaterial({ color, roughness: 0.95, side: THREE.DoubleSide });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.z = 0.001;
  mesh.userData.kind = "transition-room";
  mesh.userData.roomColor = color.clone();
  const label = roomLabelMesh(room, units);
  if (label) {
    label.userData.kind = "transition-label";
    label.userData.roomId = String(room.id);
  }
  return { mesh, label };
}

function startTopologyTransition(state, payload, duration) {
  if (state.payload.units !== payload.units ||
      JSON.stringify(state.payload.boundary) !== JSON.stringify(payload.boundary)) return null;
  const previous = new Map((state.payload.rooms ?? []).map(room => [String(room.id), room]));
  const next = new Map((payload.rooms ?? []).map(room => [String(room.id), room]));
  if (!previous.size || !next.size) return null;
  const changed = [...previous.keys()].some(id =>
    !next.has(id) || roomGeometry(previous.get(id)) !== roomGeometry(next.get(id))) ||
    [...next.keys()].some(id => !previous.has(id));
  if (!changed) return null;

  const sourceRooms = new Map();
  const sourceLabels = new Map();
  for (const object of state.model.children) {
    if (object.userData.kind === "room") sourceRooms.set(object.name, object);
    if (object.userData.kind === "label") sourceLabels.set(object.userData.roomId, object);
  }
  const outObjects = [];
  const inGroup = new THREE.Group();
  inGroup.userData.kind = "transition";
  const destinationIds = new Set(next.keys());
  const mergedSources = new Map();
  const redirects = payload.identity_redirects ?? {};
  for (const id of previous.keys()) {
    if (next.has(id)) continue;
    const destination = resolveRedirect(id, redirects, destinationIds);
    if (destination) {
      if (!mergedSources.has(destination)) mergedSources.set(destination, []);
      mergedSources.get(destination).push(id);
    }
  }
  for (const id of previous.keys()) {
    const before = previous.get(id);
    const after = next.get(id);
    if (after && roomGeometry(before) === roomGeometry(after)) continue;
    const roomMesh = sourceRooms.get(id);
    const labelMesh = sourceLabels.get(id);
    if (roomMesh) outObjects.push(roomMesh);
    if (labelMesh) outObjects.push(labelMesh);
  }
  for (const [id, room] of next) {
    if (previous.has(id) && roomGeometry(previous.get(id)) === roomGeometry(room)) continue;
    if (!room.ring?.length || !room.ring.every(point =>
      Array.isArray(point) && Number.isFinite(point[0]) && Number.isFinite(point[1]))) {
      disposeGroupContents(inGroup);
      return null;
    }
    const created = roomFadeMesh(room, payload.units ?? 10, state);
    created.mesh.userData.mergedFrom = mergedSources.get(id) ?? [];
    inGroup.add(created.mesh);
    if (created.label) inGroup.add(created.label);
  }
  if (!outObjects.length && !inGroup.children.length) return null;

  const outMaterials = outObjects.flatMap(object => captureMaterials(object));
  state.model.add(inGroup);
  const inMaterials = captureMaterials(inGroup);
  setMaterialsOpacity(inMaterials, 0);
  suspendTraffic(state);
  state.transition = {
    kind: "topology", payload, duration, started: performance.now(), inGroup,
    outMaterials, inMaterials,
  };
  return new Promise(resolve => { state.transition.resolve = resolve; });
}

function clearTransitionObjects(state, transition, restore) {
  state.model.remove(transition.group);
  disposeGroupContents(transition.group);
  for (const object of transition.hidden) object.visible = restore;
  if (restore) applySettings(state);
}

function cancelTransition(state, finish) {
  const transition = state.transition;
  if (!transition) return;
  state.transition = null;
  if (transition.kind === "rooms") {
    clearTransitionObjects(state, transition, true);
  } else if (transition.kind === "topology") {
    restoreMaterials(transition.outMaterials);
    restoreMaterials(transition.inMaterials);
    state.model.remove(transition.inGroup);
    disposeGroupContents(transition.inGroup);
    applySettings(state);
  } else {
    restoreMaterials(transition.materials ?? []);
    applySettings(state);
  }
  let result = false;
  if (finish) {
    result = update(state.container, transition.payload, {
      preserveCamera: true, transitionCommit: true,
    });
  }
  transition.resolve?.(result);
}

function drawTransition(state) {
  const transition = state.transition;
  if (transition.kind === "topology") {
    const raw = Math.min(1, (performance.now() - transition.started) / transition.duration);
    const eased = raw * raw * (3 - 2 * raw);
    setMaterialsOpacity(transition.outMaterials, 1 - eased);
    setMaterialsOpacity(transition.inMaterials, eased);
    if (raw < 1) return;
    state.transition = null;
    restoreMaterials(transition.outMaterials);
    restoreMaterials(transition.inMaterials);
    state.model.remove(transition.inGroup);
    disposeGroupContents(transition.inGroup);
    const result = update(state.container, transition.payload, {
      preserveCamera: true, transitionCommit: true,
    });
    transition.resolve?.(result);
    return;
  }
  if (transition.kind === "opening-reveal") {
    const raw = Math.min(1, (performance.now() - transition.started) / transition.duration);
    const eased = raw * raw * (3 - 2 * raw);
    setMaterialsOpacity(transition.materials, eased);
    if (raw < 1) return;
    state.transition = null;
    restoreMaterials(transition.materials);
    applySettings(state);
    transition.resolve?.(transition.result);
    return;
  }
  if (transition.kind === "crossfade") {
    const half = transition.duration / 2;
    const raw = Math.min(1, (performance.now() - transition.started) / half);
    const eased = raw * raw * (3 - 2 * raw);
    if (transition.phase === "out") {
      setMaterialsOpacity(transition.materials, 1 - eased);
      if (raw < 1) return;
      transition.result = update(state.container, transition.payload, {
        preserveCamera: true, transitionCommit: true,
      });
      transition.model = state.model;
      transition.materials = captureMaterials(transition.model);
      setMaterialsOpacity(transition.materials, 0);
      transition.phase = "in";
      transition.started = performance.now();
      return;
    }
    setMaterialsOpacity(transition.materials, eased);
    if (raw < 1) return;
    state.transition = null;
    restoreMaterials(transition.materials);
    applySettings(state);
    transition.resolve?.(transition.result);
    return;
  }
  const raw = Math.min(1, (performance.now() - transition.started) / transition.duration);
  const eased = raw * raw * (3 - 2 * raw);
  for (const item of transition.rooms) {
    const bounds = {};
    for (const key of ["x0", "x1", "y0", "y1"]) {
      bounds[key] = item.from[key] + (item.to[key] - item.from[key]) * eased;
    }
    setRectangle(item.mesh, bounds, transition.units);
    if (item.label) {
      item.label.position.x = item.labelFrom.x + (item.labelTo.x - item.labelFrom.x) * eased;
      item.label.position.y = item.labelFrom.y + (item.labelTo.y - item.labelFrom.y) * eased;
      const width = (bounds.x1 - bounds.x0) / transition.units;
      const height = (bounds.y1 - bounds.y0) / transition.units;
      item.label.scale.x = item.label.userData.baseScale.x * width / item.label.userData.roomSize.width;
      item.label.scale.y = item.label.userData.baseScale.y * height / item.label.userData.roomSize.height;
    }
  }
  if (raw < 1) return;
  state.transition = null;
  clearTransitionObjects(state, transition, true);
  const result = update(state.container, transition.payload, {
    preserveCamera: true, transitionCommit: true,
  });
  transition.resolve?.(result);
}

function suspendTraffic(state) {
  state.settings.trafficVisible = false;
  state.settings.trafficHeatmap = false;
  for (const object of [...state.model.children]) {
    if (object.userData.kind !== "traffic" && object.userData.kind !== "heatmap") continue;
    state.model.remove(object);
    object.traverse(disposeObject);
  }
  applySettings(state);
}

function startRoomTransition(state, payload, duration, compatible) {
  const units = payload.units ?? 10;
  const labelMeshes = new Map();
  const hidden = [];
  for (const object of state.model.children) {
    if (object.userData.kind === "label") labelMeshes.set(object.userData.roomId, object);
    if (object.userData.kind === "room" || object.userData.kind === "label") {
      object.visible = false;
      hidden.push(object);
    }
  }
  const group = new THREE.Group();
  group.userData.kind = "transition";
  state.model.add(group);
  const rooms = [];
  for (const id of compatible.ids) {
    const before = compatible.previous.get(id);
    const after = compatible.next.get(id);
    const mesh = transitionRoomMesh(after.room, before.bounds, units, state);
    group.add(mesh);
    const sourceLabel = labelMeshes.get(id);
    const label = cloneTransitionLabel(sourceLabel, before.bounds, units);
    let labelFrom = null;
    let labelTo = null;
    if (label) {
      labelFrom = sourceLabel.position.clone();
      labelTo = labelFrom.clone().add(new THREE.Vector3(
        ((after.bounds.x0 + after.bounds.x1) - (before.bounds.x0 + before.bounds.x1)) / (2 * units),
        ((after.bounds.y0 + after.bounds.y1) - (before.bounds.y0 + before.bounds.y1)) / (2 * units),
        0,
      ));
      group.add(label);
    }
    rooms.push({ mesh, label, labelFrom, labelTo, from: before.bounds, to: after.bounds });
  }
  suspendTraffic(state);
  state.transition = {
    kind: "rooms", group, hidden, rooms, units, payload, duration,
    started: performance.now(),
  };
  return new Promise(resolve => { state.transition.resolve = resolve; });
}

function startOpeningReveal(state, payload, duration) {
  suspendTraffic(state);
  const transition = {
    kind: "opening-reveal", payload, duration, started: performance.now(),
  };
  state.transition = transition;
  transition.result = update(state.container, payload, {
    preserveCamera: true, transitionCommit: true,
  });
  transition.model = state.model;
  transition.materials = captureMaterials(transition.model, object =>
    object.userData.kind === "wall" || object.userData.kind === "edge");
  setMaterialsOpacity(transition.materials, 0);
  return new Promise(resolve => { transition.resolve = resolve; });
}

function startCrossfade(state, payload, duration) {
  suspendTraffic(state);
  const transition = {
    kind: "crossfade", phase: "out", payload, duration,
    started: performance.now(), model: state.model,
  };
  transition.materials = captureMaterials(transition.model);
  state.transition = transition;
  return new Promise(resolve => { transition.resolve = resolve; });
}

export function transitionTo(container, payload, duration = 500) {
  const state = instances.get(container);
  if (!state || state.disposed) throw new Error("The 3D viewer is not initialized");
  if (state.transition) cancelTransition(state, true);
  if (!Number.isFinite(duration) || duration < 100 || duration > 2000) return false;
  if (state.payload && sameRoomLayout(state.payload, payload) && hasOpeningChange(state.payload, payload)) {
    return startOpeningReveal(state, payload, duration);
  }
  const compatible = canTransition(state.payload, payload);
  if (compatible) return startRoomTransition(state, payload, duration, compatible);
  const topology = state.payload ? startTopologyTransition(state, payload, duration) : null;
  if (topology) return topology;
  return startCrossfade(state, payload, duration);
}

export async function update(container, payload, options = {}) {
  const state = instances.get(container);
  if (!state || state.disposed) throw new Error("The 3D viewer is not initialized");
  if (Number.isSafeInteger(options?.payloadVersion)) {
    if (options.payloadVersion < state.payloadVersion) return false;
    state.payloadVersion = options.payloadVersion;
  }
  if (state.transition && options?.transitionCommit !== true) cancelTransition(state, false);
  // Build in the existing XY plane; Z remains the vertical axis.
  const units = payload?.units ?? 10;
  if (!Number.isFinite(units) || units <= 0) throw new Error("Invalid project units");
  const next = new THREE.Group();
  let built = 0;
  const yieldBuild = async () => {
    if (++built % 12 === 0) await new Promise(resolve => setTimeout(resolve, 0));
  };
  const preserveCamera = options?.preserveCamera === true;
  if (!preserveCamera) state.settings.trafficRoute = "all";
  const points = ring => ring.map(([x, y]) => new THREE.Vector2(x / units, y / units));
  for (const footprint of payload?.foundation_footprints ?? []) {
    const shape = new THREE.Shape(points(footprint.ring));
    shape.holes = footprint.holes.map(ring => new THREE.Path(points(ring)));
    const geometry = new THREE.ExtrudeGeometry(shape, { depth: FLOOR_DEPTH, bevelEnabled: false });
    const material = new THREE.MeshStandardMaterial({ color: "#92969d", roughness: 0.95 });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.userData.kind = 'foundation';
    mesh.position.z = -FLOOR_DEPTH;
    next.add(mesh);
    await yieldBuild();
  }
  for (const room of payload?.rooms ?? []) {
    const ring = room.ring;
    if (!Array.isArray(ring) || ring.length < 3 ||
        !ring.every(p => Number.isFinite(p[0]) && Number.isFinite(p[1]))) continue;
    const shape = new THREE.Shape(ring.map(([x, y]) => new THREE.Vector2(x / units, y / units)));
    shape.holes = (room.holes ?? []).map(hole =>
      new THREE.Path(hole.map(([x, y]) => new THREE.Vector2(x / units, y / units))));
    const geometry = new THREE.ShapeGeometry(shape);
    const color = new THREE.Color(room.color ?? "#b0b0b0").lerp(new THREE.Color("#a9adb3"), 0.28);
    const material = new THREE.MeshStandardMaterial({ color, roughness: 0.95 });
    const mesh = new THREE.Mesh(geometry, material);
    // Lift the finish slightly above the slab to avoid coplanar flicker.
    mesh.position.z = 0.001;
    mesh.userData.kind = 'room';
    mesh.userData.roomColor = color.clone();
    mesh.name = String(room.id);
    next.add(mesh);
    const label = roomLabelMesh(room, units);
    if (label) {
      label.userData.roomId = String(room.id);
      next.add(label);
    }
    await yieldBuild();
  }
  // Joined footprints avoid duplicate faces and gaps at wall junctions.
  for (const footprint of payload?.wall_footprints ?? []) {
    const shape = new THREE.Shape(points(footprint.ring));
    shape.holes = footprint.holes.map(ring => new THREE.Path(points(ring)));
    const geometry = new THREE.ExtrudeGeometry(shape, { depth: footprint.height, bevelEnabled: false });
    const material = new THREE.MeshStandardMaterial({ color: "#a8adb5", roughness: 0.9 });
    const wall = new THREE.Mesh(geometry, material);
    wall.userData.kind = 'wall';
    wall.userData.bottom = footprint.bottom;
    wall.userData.height = footprint.height;
    wall.position.z = footprint.bottom;
    next.add(wall);
    if (footprint.outline === false) continue;
    const edges = new THREE.EdgesGeometry(geometry, 35);
    const outline = new THREE.LineSegments(edges, new THREE.LineBasicMaterial({
      color: "#343b45", transparent: true, opacity: 0.32,
    }));
    outline.userData.kind = 'edge';
    outline.userData.bottom = footprint.bottom;
    outline.userData.height = footprint.height;
    outline.position.z = footprint.bottom;
    next.add(outline);
    await yieldBuild();
  }
  if (state.disposed || (Number.isSafeInteger(options?.payloadVersion) &&
      options.payloadVersion !== state.payloadVersion)) {
    disposeGroupContents(next);
    return false;
  }
  addTraffic(next, payload?.traffic, units, state.settings);
  addHeatmap(next, payload, units, state.settings);
  const bounds = new THREE.Box3().setFromObject(next);
  const center = new THREE.Vector3();
  const size = new THREE.Vector3();
  if (!bounds.isEmpty()) {
    bounds.getCenter(center);
    bounds.getSize(size);
  }
  if (!preserveCamera || !state.spatialOrigin) {
    state.spatialOrigin = new THREE.Vector2(center.x, center.y);
  }
  next.position.set(-state.spatialOrigin.x, -state.spatialOrigin.y, 0);
  disposeGroupContents(state.model);
  state.scene.remove(state.model);
  state.model = next;
  state.quantityOverlay = new THREE.Group();
  next.add(state.quantityOverlay);
  state.ventilationOverlay = new THREE.Group();
  state.ventilationVolumes = new THREE.Group();
  state.ventilationFlows = new THREE.Group();
  state.ventilationLabels = new THREE.Group();
  state.ventilationIndicator = new THREE.Group();
  state.ventilationOverlay.add(
    state.ventilationVolumes, state.ventilationFlows,
    state.ventilationLabels, state.ventilationIndicator,
  );
  next.add(state.ventilationOverlay);
  state.ventilationPayload = null;
  state.ventilationMeshes.clear();
  state.scene.add(next);
  state.modelRadius = Math.max(0.5, size.length() / 2 || 5);
  const gridSize = Math.max(14, 2 * Math.ceil(state.modelRadius + 1));
  state.scene.remove(state.grid);
  state.grid.geometry.dispose();
  state.grid.material.dispose();
  state.grid = new THREE.GridHelper(gridSize, gridSize, 0x59616d, 0x363b44);
  state.grid.rotation.x = Math.PI / 2;
  state.grid.position.z = GRID_Z;
  state.scene.add(state.grid);
  state.payload = payload;
  applySettings(state);
  if (!preserveCamera) resetCamera(state);
  const result = {
    case: payload?.case ?? null,
    rooms: payload?.rooms?.length ?? 0,
    openings: payload?.openings?.length ?? 0,
    walls: payload?.walls?.length ?? 0,
  };
  container.dataset.v01aPayload = JSON.stringify(result);
  return result;
}

const ROUTE_COLORS = ["#347fa5", "#b77a36", "#347e68", "#a65b87", "#5266ad",
  "#b65d48", "#9b8b35", "#8063a6", "#368e91", "#a65e65"];
const TRAFFIC_WIDTH = 0.04;
const TRAFFIC_Z = 0.021;

function trafficColor(route, index, colorBy) {
  if (colorBy !== "score" || !Number.isFinite(route.score)) return ROUTE_COLORS[index % ROUTE_COLORS.length];
  const score = Math.max(0, Math.min(100, route.score));
  const color = new THREE.Color(score < 50 ? "#e45b5b" : "#e7bc4b");
  return color.lerp(new THREE.Color(score < 50 ? "#e7bc4b" : "#55bd80"),
    score < 50 ? score / 50 : (score - 50) / 50);
}

// A flat stroke with round joins and caps. Keep the display centerline intact:
// rounding the centerline itself could cut across a wall or doorway.
function trafficStroke(points, units, width = TRAFFIC_WIDTH) {
  const radius = width / 2;
  const vertices = [];
  const triangle = (a, b, c) => {
    for (const [x, y] of [a, b, c]) vertices.push(x, y, TRAFFIC_Z);
  };
  const path = points.map(([x, y]) => [x / units, y / units]);
  for (let i = 1; i < path.length; i++) {
    const a = path[i - 1], b = path[i];
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const length = Math.hypot(dx, dy);
    if (length < 1e-8) continue;
    const nx = -dy / length * radius, ny = dx / length * radius;
    const al = [a[0] + nx, a[1] + ny], ar = [a[0] - nx, a[1] - ny];
    const bl = [b[0] + nx, b[1] + ny], br = [b[0] - nx, b[1] - ny];
    triangle(al, ar, br);
    triangle(al, br, bl);
  }
  if (!vertices.length) return null;
  // Opaque coplanar discs fill the joints and cap both ends without seams.
  const sides = 16;
  for (const center of path) {
    const rim = i => {
      const angle = i * 2 * Math.PI / sides;
      return [center[0] + radius * Math.cos(angle), center[1] + radius * Math.sin(angle)];
    };
    for (let i = 0; i < sides; i++) triangle(center, rim(i), rim(i + 1));
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(vertices, 3));
  return geometry;
}

function addTraffic(model, traffic, units, settings) {
  if (!settings.trafficVisible || !traffic?.available) return;
  const selected = settings.trafficRoute === "all" ? null : Number(settings.trafficRoute);
  for (const [index, route] of (traffic.routes ?? []).entries()) {
    const highlighting = settings.trafficHighlight && selected !== null;
    const focused = highlighting && selected === index;
    const subdued = highlighting && !focused;
    if (!highlighting && selected !== null && selected !== index) continue;
    const points = route.display_points ?? route.points;
    if (!Array.isArray(points) || points.length < 2) continue;
    const geometry = trafficStroke(points, units, focused ? TRAFFIC_WIDTH * 1.25 : TRAFFIC_WIDTH);
    if (!geometry) continue;
    const material = new THREE.MeshBasicMaterial({
      color: trafficColor(route, index, settings.trafficColorBy),
      depthTest: true, depthWrite: false, toneMapped: false,
      transparent: highlighting, opacity: subdued ? 0.22 : 1,
    });
    const line = new THREE.Mesh(geometry, material);
    line.renderOrder = focused ? 2 : 1;
    line.userData.kind = "traffic";
    model.add(line);
  }
}

const HEAT_COLORS = ["#3478B8", "#35B5C4", "#55C69A", "#EFC34E", "#D94B39"];

function addHeatmap(model, payload, units, settings) {
  const traffic = payload?.traffic;
  const floors = payload?.foundation_footprints ?? [];
  if (!settings.trafficHeatmap || !traffic?.available || !floors.length) return;
  const bounds = floors.flatMap(f => f.ring ?? []);
  if (!bounds.length) return;
  const minX = Math.min(...bounds.map(p => p[0])) / units;
  const maxX = Math.max(...bounds.map(p => p[0])) / units;
  const minY = Math.min(...bounds.map(p => p[1])) / units;
  const maxY = Math.max(...bounds.map(p => p[1])) / units;
  const width = maxX - minX, height = maxY - minY;
  if (!(width > 0 && height > 0)) return;
  const spread = settings.heatSpread;
  const padding = spread * 3;
  // Keep pixels proportional to world metres while bounding the texture cost.
  const scale = Math.min(128, 2048 / (Math.max(width, height) + 2 * padding));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.ceil((width + 2 * padding) * scale));
  canvas.height = Math.max(1, Math.ceil((height + 2 * padding) * scale));
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const x = value => (value / units - minX + padding) * scale;
  const y = value => (maxY - value / units + padding) * scale;

  // Rasterize each original evaluated route into one accumulated field before coloring.
  ctx.strokeStyle = "rgba(255,255,255,0.32)";
  ctx.lineWidth = Math.max(1, 0.08 * scale);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const route of traffic.routes ?? []) {
    const points = route.points;
    if (!Array.isArray(points) || points.length < 2) continue;
    ctx.beginPath();
    points.forEach(([px, py], index) => index ? ctx.lineTo(x(px), y(py)) : ctx.moveTo(x(px), y(py)));
    ctx.stroke();
  }
  const blurred = document.createElement("canvas");
  blurred.width = canvas.width;
  blurred.height = canvas.height;
  const blurCtx = blurred.getContext("2d", { willReadFrequently: true });
  blurCtx.filter = `blur(${Math.max(0.5, spread * scale)}px)`;
  blurCtx.drawImage(canvas, 0, 0);
  blurCtx.filter = "none";

  // Build a validity mask from the same floor and ground-level wall footprints as the model.
  const mask = document.createElement("canvas");
  mask.width = canvas.width;
  mask.height = canvas.height;
  const maskCtx = mask.getContext("2d");
  const drawFootprint = footprint => {
    maskCtx.beginPath();
    const drawRing = ring => {
      if (!ring?.length) return;
      ring.forEach(([px, py], index) => index ? maskCtx.lineTo(x(px), y(py)) : maskCtx.moveTo(x(px), y(py)));
      maskCtx.closePath();
    };
    drawRing(footprint.ring);
    for (const hole of footprint.holes ?? []) drawRing(hole);
    maskCtx.fill("evenodd");
  };
  maskCtx.fillStyle = "white";
  for (const floor of floors) drawFootprint(floor);
  maskCtx.globalCompositeOperation = "destination-out";
  for (const wall of payload.wall_footprints ?? []) {
    if (wall.bottom <= 0.021 && wall.bottom + wall.height > 0) drawFootprint(wall);
  }
  blurCtx.globalCompositeOperation = "destination-in";
  blurCtx.drawImage(mask, 0, 0);

  const image = blurCtx.getImageData(0, 0, canvas.width, canvas.height);
  const colors = HEAT_COLORS.map(value => [
    Number.parseInt(value.slice(1, 3), 16),
    Number.parseInt(value.slice(3, 5), 16),
    Number.parseInt(value.slice(5, 7), 16),
  ]);
  // Canvas blur spreads a stroke's alpha over world-space area. Normalize that
  // attenuation so one route remains visible while overlaps increase density.
  const singleRouteAlpha = 0.32 * 0.08 / (2.5 * spread);
  for (let i = 0; i < image.data.length; i += 4) {
    const density = image.data[i + 3] / 255 / singleRouteAlpha;
    if (density < 0.025) { image.data[i + 3] = 0; continue; }
    const intensity = Math.min(1, density * 0.2);
    const position = intensity * (colors.length - 1);
    const lower = Math.min(colors.length - 2, Math.floor(position));
    const fraction = position - lower;
    for (let channel = 0; channel < 3; channel++) {
      image.data[i + channel] = colors[lower][channel] * (1 - fraction) + colors[lower + 1][channel] * fraction;
    }
    image.data[i + 3] = Math.min(255, density * 200);
  }
  blurCtx.putImageData(image, 0, 0);
  const texture = new THREE.CanvasTexture(blurred);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.minFilter = THREE.LinearFilter;
  texture.magFilter = THREE.LinearFilter;
  const material = new THREE.MeshBasicMaterial({
    map: texture, transparent: true, opacity: settings.heatmapOpacity,
    depthTest: true, depthWrite: false, toneMapped: false,
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(width + 2 * padding, height + 2 * padding), material);
  mesh.position.set((minX + maxX) / 2, (minY + maxY) / 2, 0.002);
  mesh.renderOrder = 1;
  mesh.userData.kind = "heatmap";
  model.add(mesh);
}

function replaceTraffic(state) {
  for (const object of [...state.model.children]) {
    if (object.userData.kind !== "traffic") continue;
    state.model.remove(object);
    object.geometry.dispose();
    object.material.dispose();
  }
  addTraffic(state.model, state.payload?.traffic, state.payload?.units ?? 10, state.settings);
}

export function setTraffic(container, settings) {
  const state = instances.get(container);
  const routeOptions = ["all", ...((state?.payload?.traffic?.routes ?? []).map((_, i) => String(i)))];
  if (!state || state.disposed || !settings || typeof settings.visible !== "boolean" ||
      (!routeOptions.includes(settings.route) && (settings.visible || settings.heatmap)) ||
      !["route", "score"].includes(settings.colorBy) ||
      typeof settings.heatmap !== "boolean" || !Number.isFinite(settings.opacity) ||
      settings.opacity < 0.1 || settings.opacity > 1 || !Number.isFinite(settings.spread) ||
      settings.spread < 0.1 || settings.spread > 0.8) return false;
  const rebuildHeatmap = state.settings.trafficHeatmap !== settings.heatmap || state.settings.heatSpread !== settings.spread;
  state.settings.trafficVisible = settings.visible;
  state.settings.trafficHeatmap = settings.heatmap;
  state.settings.heatmapOpacity = settings.opacity;
  state.settings.heatSpread = settings.spread;
  state.settings.trafficRoute = settings.route;
  state.settings.trafficColorBy = settings.colorBy;
  state.settings.trafficMuteRooms = settings.muteRooms === true;
  state.settings.trafficHighlight = settings.highlight === true;
  replaceTraffic(state);
  if (rebuildHeatmap) {
    for (const object of [...state.model.children]) {
      if (object.userData.kind !== "heatmap") continue;
      state.model.remove(object);
      object.geometry.dispose();
      object.material.map?.dispose();
      object.material.dispose();
    }
    addHeatmap(state.model, state.payload, state.payload?.units ?? 10, state.settings);
  } else {
    for (const object of state.model.children) {
      if (object.userData.kind === "heatmap") object.material.opacity = settings.opacity;
    }
  }
  applySettings(state);
  return true;
}

export function setQuantityOverlay(container, payload, version = 0) {
  const state = instances.get(container);
  if (!state || state.disposed || !state.quantityOverlay || !payload ||
      !Number.isSafeInteger(version)) return false;
  if (version < state.quantityOverlayVersion) return false;
  state.quantityOverlayVersion = version;
  disposeGroupContents(state.quantityOverlay);
  const units = state.payload?.units ?? 10;
  if (!Number.isFinite(units) || units <= 0) return false;
  const floorColors = { general: "#31aaa6", bathroom: "#aa7acb" };
  for (const group of payload.floor_groups ?? []) {
    const color = floorColors[group.group];
    if (!color) continue;
    for (const polygon of group.polygons ?? []) {
      if (!polygon.ring?.length) continue;
      const shape = new THREE.Shape(polygon.ring.map(([x, y]) =>
        new THREE.Vector2(x / units, y / units)));
      shape.holes = (polygon.holes ?? []).map(hole =>
        new THREE.Path(hole.map(([x, y]) => new THREE.Vector2(x / units, y / units))));
      const material = new THREE.MeshBasicMaterial({
        color, transparent: true, opacity: 0.42, depthWrite: false,
        side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -1,
      });
      const mesh = new THREE.Mesh(new THREE.ShapeGeometry(shape), material);
      mesh.position.z = 0.005;
      mesh.userData.kind = "quantity-floor";
      state.quantityOverlay.add(mesh);
    }
  }

  const bands = new Map();
  for (const surface of payload.wall_surfaces ?? []) {
    const height = surface.top - surface.bottom;
    if (height <= 0 || surface.points?.length !== 2) continue;
    const key = `${surface.bottom}:${surface.top}`;
    if (!bands.has(key)) bands.set(key, {bottom: surface.bottom, height, positions: [], indices: []});
    const band = bands.get(key);
    const base = band.positions.length / 3;
    const [[x1, y1], [x2, y2]] = surface.points;
    band.positions.push(
      x1 / units, y1 / units, 0,
      x2 / units, y2 / units, 0,
      x2 / units, y2 / units, height,
      x1 / units, y1 / units, height,
    );
    band.indices.push(base, base + 1, base + 2, base, base + 2, base + 3);
  }
  const surfaceColor = {
    bathroom_wall_tiles: "#e7ae50",
    interior_paintable: "#5c9bd0",
    exterior_paintable: "#e27e55",
    skirting: "#a9be59",
  }[payload.mode] ?? "#8fb8d5";
  for (const band of bands.values()) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(band.positions, 3));
    geometry.setIndex(band.indices);
    geometry.computeVertexNormals();
    const material = new THREE.MeshBasicMaterial({
      color: surfaceColor, transparent: true, opacity: payload.mode === "skirting" ? 0.9 : 0.58,
      depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -1,
    });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.z = band.bottom;
    mesh.userData.kind = "quantity-wall";
    mesh.userData.bottom = band.bottom;
    mesh.userData.height = band.height;
    state.quantityOverlay.add(mesh);
  }

  const gridPositions = [];
  for (const segment of payload.grid_segments ?? []) {
    if (segment.length !== 2) continue;
    for (const point of segment) gridPositions.push(point[0] / units, point[1] / units, 0.009);
  }
  if (gridPositions.length) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(gridPositions, 3));
    const material = new THREE.LineBasicMaterial({
      color: "#e1e8eb", transparent: true, opacity: 0.48, depthWrite: false,
    });
    const lines = new THREE.LineSegments(geometry, material);
    lines.userData.kind = "quantity-grid";
    state.quantityOverlay.add(lines);
  }
  applySettings(state);
  return true;
}

const ventilationColorStops = [
  [0.00, new THREE.Color("#d83b3b")],
  [0.25, new THREE.Color("#ef8b35")],
  [0.50, new THREE.Color("#e6cf48")],
  [0.75, new THREE.Color("#8acb42")],
  [1.00, new THREE.Color("#26b957")],
];

function ventilationColor(payload, volume) {
  if (volume.unbounded) return new THREE.Color("#d83b3b");
  if (!Number.isFinite(volume.value)) return new THREE.Color("#77818b");
  const range = Math.max(1e-9, payload.max - payload.min);
  let amount = Math.max(0, Math.min(1, (volume.value - payload.min) / range));
  if (!payload.higher_is_better) amount = 1 - amount;
  let index = 0;
  while (index < ventilationColorStops.length - 2 && amount > ventilationColorStops[index + 1][0]) index++;
  const [firstStop, firstColor] = ventilationColorStops[index];
  const [lastStop, lastColor] = ventilationColorStops[index + 1];
  return firstColor.clone().lerp(lastColor, (amount - firstStop) / (lastStop - firstStop));
}

// Eight horizontal density slices, combined into one draw call per room.
const VENTILATION_LAYERS = 8;

function ventilationLayerGeometry(shape, layers = VENTILATION_LAYERS) {
  const base = new THREE.ShapeGeometry(shape);
  base.computeBoundingBox();
  const { min, max } = base.boundingBox;
  const width = Math.max(max.x - min.x, 1e-6);
  const height = Math.max(max.y - min.y, 1e-6);
  const source = base.attributes.position;
  const indices = base.index;
  const count = indices ? indices.count : source.count;
  const positions = [], uvs = [];
  for (let layer = 0; layer < layers; layer++) {
    const z = (layer + 0.5) / layers;
    for (let i = 0; i < count; i++) {
      const index = indices ? indices.getX(i) : i;
      const x = source.getX(index), y = source.getY(index);
      positions.push(x, y, z);
      uvs.push((x - min.x) / width, (y - min.y) / height);
    }
  }
  base.dispose();
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  // A small static alpha mask avoids evaluating polygon edges per fragment.
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(16, Math.round(128 * width / Math.max(width, height)));
  canvas.height = Math.max(16, Math.round(128 * height / Math.max(width, height)));
  const ctx = canvas.getContext("2d");
  const points = shape.getPoints();
  ctx.beginPath();
  points.forEach((point, i) => {
    const x = (point.x - min.x) / width * canvas.width;
    const y = (max.y - point.y) / height * canvas.height;
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  });
  ctx.closePath();
  ctx.fillStyle = "#fff";
  ctx.fill();
  ctx.globalCompositeOperation = "destination-out";
  ctx.lineJoin = "round";
  const fade = Math.max(2, Math.min(canvas.width, canvas.height) * 0.10);
  for (let i = 8; i >= 1; i--) {
    ctx.lineWidth = fade * i / 8;
    ctx.strokeStyle = "rgba(0,0,0,0.24)";
    ctx.stroke();
  }
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = "#000";
  ctx.stroke();
  const mask = new THREE.CanvasTexture(canvas);
  mask.userData.bounds = { x: min.x, y: min.y, width, height };
  mask.generateMipmaps = false;
  mask.minFilter = THREE.LinearFilter;
  return { geometry, mask };
}

function ventilationVolumeMaterial(color, available, unbounded, mask, layers = VENTILATION_LAYERS) {
  const material = new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: color }, uOpacity: { value: 0.72 },
      uLayers: { value: layers }, uStrength: { value: 1 },
      uBlend: { value: 0 }, uOtherColor: { value: color.clone() },
      uBlendCenter: { value: new THREE.Vector2() },
      uBlendNormal: { value: new THREE.Vector2() }, uBlendDepth: { value: 1 },
      uAvailable: { value: available ? 1 : 0 }, uUnbounded: { value: unbounded ? 1 : 0 },
      uSelected: { value: 0 }, uPartial: { value: 0 }, uMask: { value: mask },
    },
    vertexShader: `
      varying float vHeight;
      varying vec2 vUv;
      varying vec2 vPosition;
      void main() {
        vPosition = position.xy;
        vHeight = position.z;
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uColor;
      uniform float uOpacity;
      uniform float uLayers;
      uniform float uStrength;
      uniform float uBlend;
      uniform vec3 uOtherColor;
      uniform vec2 uBlendCenter;
      uniform vec2 uBlendNormal;
      uniform float uBlendDepth;
      uniform float uAvailable;
      uniform float uUnbounded;
      uniform float uSelected;
      uniform float uPartial;
      uniform sampler2D uMask;
      varying float vHeight;
      varying vec2 vUv;
      varying vec2 vPosition;
      void main() {
        float density = smoothstep(0.0, 0.18, vHeight) *
          (1.0 - smoothstep(0.72, 1.0, vHeight));
        float opacity = min(0.95, uOpacity + uSelected * 0.15);
        float alpha = (1.0 - pow(1.0 - opacity, 1.0 / uLayers)) *
          density * texture2D(uMask, vUv).a * uStrength;
        if (uAvailable < 0.5) alpha *= 0.38;
        if (uPartial > 0.5) alpha *= 0.62;
        vec3 color = mix(uColor, vec3(0.85, 0.90, 0.94), uUnbounded * 0.12);
        if (uBlend > 0.5) {
          float t = smoothstep(-uBlendDepth, uBlendDepth,
            dot(vPosition - uBlendCenter, uBlendNormal));
          color = mix(color, uOtherColor, t);
        }
        gl_FragColor = vec4(color, alpha);
        #include <colorspace_fragment>
      }
    `,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    toneMapped: false,
  });
  // Existing disposal walks direct material texture properties.
  material.ventilationMask = mask;
  material.forceSinglePass = true;
  return material;
}

function ventilationDisplayHeight(state) {
  const settings = state.ventilationSettings;
  const ceiling = state.ventilationPayload?.ceiling_height_m ?? state.settings.wallHeightMax;
  return Math.max(0, Math.min(ceiling, settings.followWall ? state.settings.wallHeight : settings.height));
}

function makeVentilationLabel(volume, payload, units) {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 112;
  const context = canvas.getContext("2d");
  context.fillStyle = "rgba(20, 25, 31, 0.78)";
  context.roundRect(4, 4, 504, 104, 18);
  context.fill();
  context.font = "600 46px system-ui, sans-serif";
  context.textAlign = "center";
  context.textBaseline = "middle";
  const value = volume.unbounded ? "∞" : Number.isFinite(volume.value) ? volume.value.toFixed(1) : "Unavailable";
  context.fillStyle = "#eef4f8";
  const partial = ["partial", "incomplete"].includes(volume.metric_status) ? " · partial" : "";
  context.fillText(`${volume.display_name} · ${value} ${payload.unit}${partial}`, 256, 56, 480);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const material = new THREE.SpriteMaterial({
    map: texture, transparent: true, depthTest: true, depthWrite: false,
  });
  const sprite = new THREE.Sprite(material);
  sprite.scale.set(1.5, 0.34, 1);
  sprite.position.set(volume.centroid[0] / units, volume.centroid[1] / units, 0.1);
  sprite.userData.kind = "ventilation-label";
  return sprite;
}

function addVentilationVolumes(state) {
  const payload = state.ventilationPayload;
  if (!payload) return;
  const units = state.payload?.units ?? 10;
  for (const volume of payload.volumes ?? []) {
    if (!Array.isArray(volume.ring) || volume.ring.length < 3) continue;
    const shape = new THREE.Shape(volume.ring.map(([x, y]) => new THREE.Vector2(x / units, y / units)));
    const { geometry, mask } = ventilationLayerGeometry(shape);
    const available = Number.isFinite(volume.value) || volume.unbounded;
    const material = ventilationVolumeMaterial(
      ventilationColor(payload, volume), available, volume.unbounded, mask,
    );
    material.uniforms.uPartial.value = ["partial", "incomplete"].includes(volume.metric_status) ? 1 : 0;
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.z = 0.06;
    mesh.scale.z = Math.max(0.001, ventilationDisplayHeight(state) - 0.06);
    mesh.userData.kind = "ventilation-volume";
    mesh.userData.roomId = volume.room_id;
    mesh.userData.sectionId = volume.section_index === null ? undefined : volume.id;
    mesh.userData.volumeId = volume.id;
    mesh.userData.value = volume.value;
    mesh.userData.airflowLabel = volume.label;
    state.ventilationVolumes.add(mesh);
    state.ventilationMeshes.set(volume.id, mesh);
    if (volume.show_label) {
      const label = makeVentilationLabel(volume, payload, units);
      label.position.set(volume.centroid[0] / units, volume.centroid[1] / units, state.ventilationSettings.height + 0.12);
      label.userData.volumeId = volume.id;
      label.userData.roomId = volume.room_id;
      label.userData.sectionId = volume.section_index === null ? undefined : volume.id;
      state.ventilationLabels.add(label);
    }
  }
}

function addVentilationBlends(state) {
  const payload = state.ventilationPayload;
  const units = state.payload?.units ?? 10;
  const volumes = new Map((payload.volumes ?? []).map(volume => [volume.id, volume]));
  for (const blend of payload.blends ?? []) {
    const a = volumes.get(blend.start_id), b = volumes.get(blend.end_id);
    if (!a || !b) continue;
    const start = new THREE.Vector2(blend.start[0] / units, blend.start[1] / units);
    const end = new THREE.Vector2(blend.end[0] / units, blend.end[1] / units);
    const tangent = end.clone().sub(start);
    const width = tangent.length();
    if (width < 0.01) continue;
    tangent.normalize();
    const normal = new THREE.Vector2(-tangent.y, tangent.x);
    // Stay inside the opening width; extend a short distance into each room.
    const depth = Math.min(0.45, width * 0.55);
    const margin = Math.min(0.025, width * 0.05);
    start.addScaledVector(tangent, margin);
    end.addScaledVector(tangent, -margin);
    const shape = new THREE.Shape([
      start.clone().addScaledVector(normal, -depth),
      end.clone().addScaledVector(normal, -depth),
      end.clone().addScaledVector(normal, depth),
      start.clone().addScaledVector(normal, depth),
    ]);
    // Remove coverage already supplied by room masks. This fills the gap
    // instead of stacking a second bright rectangle over the room interiors.
    const { geometry, mask } = ventilationLayerGeometry(shape, 4);
    const canvas = mask.image;
    const ctx = canvas.getContext("2d");
    const bounds = mask.userData.bounds;
    ctx.globalCompositeOperation = "destination-out";
    for (const id of [a.id, b.id]) {
      const roomMask = state.ventilationMeshes.get(id)?.material.ventilationMask;
      if (!roomMask) continue;
      const room = roomMask.userData.bounds;
      ctx.drawImage(roomMask.image,
        (room.x - bounds.x) / bounds.width * canvas.width,
        (bounds.y + bounds.height - room.y - room.height) / bounds.height * canvas.height,
        room.width / bounds.width * canvas.width,
        room.height / bounds.height * canvas.height);
    }
    mask.needsUpdate = true;
    const material = ventilationVolumeMaterial(
      ventilationColor(payload, a), true, false, mask, 4,
    );
    const center = start.clone().add(end).multiplyScalar(0.5);
    const delta = new THREE.Vector2(
      (b.centroid[0] - a.centroid[0]) / units,
      (b.centroid[1] - a.centroid[1]) / units);
    if (normal.dot(delta) < 0) normal.negate();
    material.uniforms.uBlend.value = 1;
    material.uniforms.uOtherColor.value = ventilationColor(payload, b);
    material.uniforms.uBlendCenter.value.copy(center);
    material.uniforms.uBlendNormal.value.copy(normal);
    material.uniforms.uBlendDepth.value = depth;
    material.uniforms.uStrength.value = blend.strength;
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.z = 0.06;
    mesh.userData.kind = "ventilation-blend";
    mesh.userData.heightLimit = blend.height_m;
    state.ventilationVolumes.add(mesh);
  }
}

function exteriorNormal(orientation) {
  return {
    front: new THREE.Vector3(0, -1, 0),
    front_left: new THREE.Vector3(-1, -1, 0).normalize(),
    left: new THREE.Vector3(-1, 0, 0),
    back_left: new THREE.Vector3(-1, 1, 0).normalize(),
    back: new THREE.Vector3(0, 1, 0),
    back_right: new THREE.Vector3(1, 1, 0).normalize(),
    right: new THREE.Vector3(1, 0, 0),
    front_right: new THREE.Vector3(1, -1, 0).normalize(),
  }[orientation] ?? null;
}

function airflowDirection(flow, units) {
  if (flow.source_exterior || flow.target_exterior) {
    const outward = exteriorNormal(flow.orientation);
    if (outward) return flow.source_exterior ? outward.negate() : outward;
  }
  if (flow.opening_normal) {
    return new THREE.Vector3(flow.opening_normal[0], flow.opening_normal[1], 0).normalize();
  }
  return null;
}

function addVentilationFlows(state) {
  const payload = state.ventilationPayload;
  if (!payload || payload.direction === "all") return;
  const units = state.payload?.units ?? 10;
  for (const flow of payload.flows ?? []) {
    if (!Number.isFinite(flow.airflow_m3_s) || flow.airflow_m3_s <= 0 || flow.airflow_m3_s < state.ventilationSettings.minFlow) continue;
    const direction = airflowDirection(flow, units);
    if (!direction || direction.lengthSq() < 1e-9) continue;
    const center = new THREE.Vector3(
      (flow.start[0] + flow.end[0]) / (2 * units),
      (flow.start[1] + flow.end[1]) / (2 * units),
      state.ventilationSettings.height * 0.52,
    );
    const group = new THREE.Group();
    const amount = Math.sqrt(Math.min(1.5, flow.airflow_m3_s / 0.1));
    const radius = Math.min(0.055, (0.008 + 0.022 * amount) * state.ventilationSettings.arrowScale);
    const color = flow.source_exterior ? "#43c7e8"
      : flow.target_exterior ? "#f09a4a"
      : flow.virtual ? "#c8d4df" : "#62d1c5";
    const shaftLength = 0.36;
    const headLength = 0.13;
    const shaft = new THREE.Mesh(
      new THREE.CylinderGeometry(radius * 0.55, radius * 0.55, shaftLength, 8),
      new THREE.MeshBasicMaterial({ color, depthWrite: false }),
    );
    shaft.position.y = shaftLength / 2;
    const head = new THREE.Mesh(
      new THREE.ConeGeometry(radius * 1.7, headLength, 9),
      new THREE.MeshBasicMaterial({ color, depthWrite: false }),
    );
    head.position.y = shaftLength + headLength / 2;
    group.add(shaft, head);
    group.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction);
    group.position.copy(center);
    group.userData.kind = "ventilation-flow";
    group.userData.connectionId = flow.id;
    group.userData.openingId = flow.opening_id;
    group.userData.airflowM3s = flow.airflow_m3_s;
    state.ventilationFlows.add(group);
  }
}

function addWindDirectionIndicator(state) {
  const payload = state.ventilationPayload;
  if (!payload || payload.direction === "all") return;
  const direction = exteriorNormal(payload.direction);
  if (!direction) return;
  const rings = (payload.volumes ?? []).map(volume => volume.ring ?? []).flat();
  if (!rings.length) return;
  const units = state.payload?.units ?? 10;
  const minX = Math.min(...rings.map(point => point[0])) / units;
  const minY = Math.min(...rings.map(point => point[1])) / units;
  const maxY = Math.max(...rings.map(point => point[1])) / units;
  const length = Math.max(1, maxY - minY);
  const position = new THREE.Vector3(minX - 0.45, minY + length * 0.18, state.ventilationSettings.height * 0.5);
  const arrow = new THREE.ArrowHelper(direction.clone().negate(), position, 0.9, "#7dd3fc", 0.2, 0.13);
  arrow.userData.kind = "ventilation-wind";
  state.ventilationIndicator.add(arrow);
  const canvas = document.createElement("canvas");
  canvas.width = 300;
  canvas.height = 72;
  const context = canvas.getContext("2d");
  context.font = "600 36px system-ui, sans-serif";
  context.fillStyle = "#d8f4ff";
  context.textAlign = "left";
  context.textBaseline = "middle";
  context.fillText(`WIND FROM ${payload.direction.replaceAll("_", " ").toUpperCase()}`, 4, 36);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const label = new THREE.Sprite(new THREE.SpriteMaterial({
    map: texture, transparent: true, depthTest: false, depthWrite: false,
  }));
  label.position.copy(position).add(new THREE.Vector3(-0.1, -0.22, 0));
  label.scale.set(1.15, 0.28, 1);
  label.userData.kind = "ventilation-wind-label";
  state.ventilationIndicator.add(label);
}

function setVentilationSelection(state, roomId, sectionId) {
  for (const mesh of state.ventilationMeshes.values()) {
    const selected = sectionId ? mesh.userData.sectionId === sectionId
      : mesh.userData.roomId === roomId;
    mesh.material.uniforms.uSelected.value = selected ? 1 : 0;
  }
}

function applyVentilationSettings(state) {
  const settings = state.ventilationSettings;
  const height = ventilationDisplayHeight(state);
  state.ventilationVolumes.visible = settings.volumes && height > 0.06;
  state.ventilationFlows.visible = settings.flows;
  state.ventilationIndicator.visible = settings.wind;
  state.ventilationLabels.visible = settings.labels;
  for (const mesh of state.ventilationVolumes.children) {
    mesh.material.uniforms.uOpacity.value = settings.opacity;
    const limit = Math.min(height, mesh.userData.heightLimit ?? height);
    mesh.visible = limit > 0.06;
    mesh.scale.z = Math.max(0.001, limit - 0.06);
  }
  for (const label of state.ventilationLabels.children) {
    label.position.z = height + 0.12;
    const selectedSection = state.ventilationPayload?.selected_section_id;
    label.visible = settings.labels && (!label.userData.sectionId || label.userData.sectionId === selectedSection);
  }
}

export function clearVentilationOverlay(container, version = 0) {
  const state = instances.get(container);
  if (!state || state.disposed || !Number.isSafeInteger(version)) return false;
  if (version < state.ventilationVersion) return false;
  state.ventilationVersion = version;
  for (const group of [state.ventilationVolumes, state.ventilationFlows,
    state.ventilationLabels, state.ventilationIndicator]) disposeGroupContents(group);
  state.ventilationPayload = null;
  state.ventilationMeshes.clear();
  return true;
}

export function setVentilationOverlay(container, payload, version = 0, components = ["volumes", "flows", "indicator"]) {
  const state = instances.get(container);
  if (!state || state.disposed || !payload || !Number.isSafeInteger(version) || !Array.isArray(components)) return false;
  if (version < state.ventilationVersion) return false;
  state.ventilationVersion = version;
  state.ventilationPayload = payload;
  if (components.includes("volumes")) {
    disposeGroupContents(state.ventilationVolumes);
    disposeGroupContents(state.ventilationLabels);
    state.ventilationMeshes.clear();
    addVentilationVolumes(state);
    addVentilationBlends(state);
  }
  if (components.includes("flows")) {
    disposeGroupContents(state.ventilationFlows);
    addVentilationFlows(state);
  }
  if (components.includes("indicator")) {
    disposeGroupContents(state.ventilationIndicator);
    addWindDirectionIndicator(state);
  }
  setVentilationSelection(state, payload.selected_room_id, payload.selected_section_id);
  applyVentilationSettings(state);
  return true;
}

export function setVentilationSettings(container, settings, version = 0) {
  const state = instances.get(container);
  if (!state || state.disposed || !settings || !Number.isSafeInteger(version)) return false;
  if (version < state.ventilationSettingsVersion) return false;
  state.ventilationSettingsVersion = version;
  const before = state.ventilationSettings;
  const next = {
    ...before,
    volumes: settings.volumes === true,
    flows: settings.flows === true,
    wind: settings.wind === true,
    labels: settings.labels === true,
    opacity: Number(settings.opacity),
    height: Number(settings.height),
    followWall: settings.followWall !== false,
    arrowScale: Number(settings.arrowScale),
    minFlow: Number(settings.minFlow),
  };
  if (!Number.isFinite(next.opacity) || next.opacity < 0.1 || next.opacity > 0.85 ||
      !Number.isFinite(next.height) || next.height < 0.5 || next.height > 10 ||
      !Number.isFinite(next.arrowScale) || next.arrowScale < 0.5 || next.arrowScale > 2.5 ||
      !Number.isFinite(next.minFlow) || next.minFlow < 0) return false;
  state.ventilationSettings = next;
  if (before.arrowScale !== next.arrowScale || before.minFlow !== next.minFlow || before.height !== next.height) {
    disposeGroupContents(state.ventilationFlows);
    addVentilationFlows(state);
  }
  if (before.height !== next.height) {
    disposeGroupContents(state.ventilationIndicator);
    addWindDirectionIndicator(state);
  }
  applyVentilationSettings(state);
  return true;
}

export function selectVentilationRoom(container, roomId, sectionId = null) {
  const state = instances.get(container);
  if (!state || state.disposed || !state.ventilationPayload) return false;
  state.ventilationPayload.selected_room_id = roomId === null ? null : String(roomId);
  state.ventilationPayload.selected_section_id = sectionId === null ? null : String(sectionId);
  setVentilationSelection(state, state.ventilationPayload.selected_room_id,
    state.ventilationPayload.selected_section_id);
  applyVentilationSettings(state);
  return true;
}

export function setProjection(container, projection) {
  const state = instances.get(container);
  if (!state || state.disposed) throw new Error("The 3D viewer is not initialized");
  if (projection !== "orthographic" && projection !== "perspective") return false;
  if (state.projection === projection) return true;
  const position = state.camera.position.clone();
  const target = state.controls.target.clone();
  state.controls.dispose();
  state.projection = projection;
  state.camera = makeCamera(projection, container.clientWidth, container.clientHeight,
    { position, lookAt: target });
  state.camera.up.set(0, 0, 1);
  state.controls = new state.OrbitControls(state.camera, state.renderer.domElement);
  state.controls.target.copy(target);
  state.controls.enableDamping = true;
  state.controls.dampingFactor = 0.08;
  state.controls.update();
  resize(state);
  return true;
}

export function reset(container) {
  const state = instances.get(container);
  if (state && !state.disposed) resetCamera(state);
}

export function disposeViewer(container) {
  dispose(instances.get(container));
}


function applySettings(state) {
  const s = state.settings;
  state.grid.visible = s.grid;
  const objects = state.model.children.flatMap(object => {
    if (object === state.quantityOverlay) return object.children;
    return object.userData.kind === "transition" ? object.children : [object];
  });
  for (const object of objects) {
    switch (object.userData.kind) {
      case "wall":
      case "edge":
      case "quantity-wall":
        const visibleHeight = Math.max(0, Math.min(object.userData.height,
          s.wallHeight - object.userData.bottom));
        object.scale.z = visibleHeight / object.userData.height;
        object.visible = s.walls && visibleHeight > 0 &&
          (object.userData.kind !== "edge" || s.edges);
        break;
      case "quantity-grid":
        object.visible = s.quantityGrid;
        break;
      case "label":
      case "transition-label":
        object.visible = s.labels;
        break;
      case "foundation":
        object.visible = s.foundation;
        break;
      case "room":
      case "transition-room":
        object.material.color.copy(s.colors ? object.userData.roomColor : new THREE.Color("#a9adb3"));
        if (s.colors && (s.trafficVisible || s.trafficHeatmap) && s.trafficMuteRooms && state.payload?.traffic?.available) {
          const color = object.material.color;
          const gray = 0.2126 * color.r + 0.7152 * color.g + 0.0722 * color.b;
          color.lerp(new THREE.Color().setRGB(gray, gray, gray), 0.72);
        }
        break;
    }
  }
}

export function setSetting(container, key, value) {
  const state = instances.get(container);
  if (!state || state.disposed || !Object.hasOwn(state.settings, key)) return false;
  if (key === "wallHeightMax") {
    if (!Number.isFinite(value) || value <= 0) return false;
    state.settings.wallHeightMax = value;
    state.settings.wallHeight = Math.min(state.settings.wallHeight, value);
    applySettings(state);
    applyVentilationSettings(state);
    return true;
  }
  if (key === "wallHeight") {
    if (!Number.isFinite(value) || value < 0 || value > state.settings.wallHeightMax) return false;
  } else if (typeof value !== "boolean") return false;
  state.settings[key] = value;
  applySettings(state);
  if (key === "wallHeight") applyVentilationSettings(state);
  return true;
}

export function setView(container, view) {
  const state = instances.get(container);
  if (!state || state.disposed || !Object.hasOwn(VIEWS, view)) return false;
  resetCamera(state, view);
  return true;
}
