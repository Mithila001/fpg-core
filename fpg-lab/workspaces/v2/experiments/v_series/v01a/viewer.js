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
  state.disposed = true;
  cancelAnimationFrame(state.frame);
  state.resizeObserver.disconnect();
  window.removeEventListener("pagehide", state.onPageHide);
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
  const grid = new THREE.GridHelper(14, 14, 0x59616d, 0x363b44);
  grid.rotation.x = Math.PI / 2;
  grid.position.z = GRID_Z;
  scene.add(grid);

  const state = {
    container, scene, camera, renderer, controls, OrbitControls, projection, disposed: false,
    frame: 0, payload: null, resizeObserver: null, onPageHide: null,
    model, grid, modelRadius: 5, viewHeight: 12,
    settings: { wallHeight: 1, walls: true, colors: true, grid: true, edges: true, foundation: true, labels: true,
      trafficVisible: false, trafficHeatmap: false, heatmapOpacity: 0.85, heatSpread: 0.3,
      trafficRoute: "all", trafficColorBy: "route", trafficMuteRooms: true, trafficHighlight: false },
  };
  state.resizeObserver = new ResizeObserver(() => resize(state));
  state.resizeObserver.observe(container);
  state.onPageHide = () => dispose(state);
  window.addEventListener("pagehide", state.onPageHide, { once: true });
  instances.set(container, state);

  const draw = () => {
    if (state.disposed) return;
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

export function update(container, payload) {
  const state = instances.get(container);
  if (!state || state.disposed) throw new Error("The 3D viewer is not initialized");
  // Build in the existing XY plane; Z remains the vertical axis.
  const units = payload?.units ?? 10;
  if (!Number.isFinite(units) || units <= 0) throw new Error("Invalid project units");
  const next = new THREE.Group();
  state.settings.trafficRoute = "all";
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
  }
  for (const room of payload?.rooms ?? []) {
    const ring = room.ring;
    if (!Array.isArray(ring) || ring.length < 3 ||
        !ring.every(p => Number.isFinite(p[0]) && Number.isFinite(p[1]))) continue;
    const shape = new THREE.Shape(ring.map(([x, y]) => new THREE.Vector2(x / units, y / units)));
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
    if (label) next.add(label);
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
  }
  addTraffic(next, payload?.traffic, units, state.settings);
  addHeatmap(next, payload, units, state.settings);
  const bounds = new THREE.Box3().setFromObject(next);
  const center = new THREE.Vector3();
  const size = new THREE.Vector3();
  if (!bounds.isEmpty()) {
    bounds.getCenter(center);
    bounds.getSize(size);
    next.position.set(-center.x, -center.y, 0);
  }
  for (const mesh of state.model.children) {
    mesh.geometry.dispose();
    mesh.material.map?.dispose();
    mesh.material.dispose();
  }
  state.scene.remove(state.model);
  state.model = next;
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
  resetCamera(state);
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
  if (!state || state.disposed || !settings || typeof settings.visible !== "boolean" ||
      !["all", ...((state.payload?.traffic?.routes ?? []).map((_, i) => String(i)))].includes(settings.route) ||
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
  for (const object of state.model.children) {
    switch (object.userData.kind) {
      case "wall":
      case "edge":
        const visibleHeight = Math.max(0, Math.min(object.userData.height,
          s.wallHeight - object.userData.bottom));
        object.scale.z = visibleHeight / object.userData.height;
        object.visible = s.walls && visibleHeight > 0 &&
          (object.userData.kind !== "edge" || s.edges);
        break;
      case "label":
        object.visible = s.labels;
        break;
      case "foundation":
        object.visible = s.foundation;
        break;
      case "room":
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
  if (key === "wallHeight") {
    if (!Number.isFinite(value) || value < 0 || value > 2.8) return false;
  } else if (typeof value !== "boolean") return false;
  state.settings[key] = value;
  applySettings(state);
  return true;
}

export function setView(container, view) {
  const state = instances.get(container);
  if (!state || state.disposed || !Object.hasOwn(VIEWS, view)) return false;
  resetCamera(state, view);
  return true;
}
