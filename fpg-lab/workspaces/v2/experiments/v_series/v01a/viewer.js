import * as THREE from "three";

const instances = new WeakMap();
const mounting = new WeakMap();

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
    const viewHeight = 12;
    state.camera.left = -(viewHeight * width / height) / 2;
    state.camera.right = (viewHeight * width / height) / 2;
    state.camera.top = viewHeight / 2;
    state.camera.bottom = -viewHeight / 2;
  }
  state.camera.updateProjectionMatrix();
}

function resetCamera(state) {
  state.controls.target.set(0, 0, 0);
  state.camera.position.set(8, -10, 8);
  state.camera.up.set(0, 0, 1);
  state.camera.lookAt(state.controls.target);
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
  scene.add(new THREE.HemisphereLight(0xe6efff, 0x42444b, 2.2));
  const keyLight = new THREE.DirectionalLight(0xffffff, 2.4);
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

  const ground = new THREE.Mesh(
    new THREE.BoxGeometry(5, 4, 0.25),
    new THREE.MeshStandardMaterial({ color: 0x587a91, roughness: 0.72 }),
  );
  ground.position.z = 0.125;
  scene.add(ground);
  const marker = new THREE.Mesh(
    new THREE.SphereGeometry(0.42, 20, 14),
    new THREE.MeshStandardMaterial({ color: 0x9fc9e8, roughness: 0.45 }),
  );
  marker.position.set(0, 0, 0.65);
  scene.add(marker);
  const grid = new THREE.GridHelper(14, 14, 0x59616d, 0x363b44);
  grid.rotation.x = Math.PI / 2;
  grid.position.z = -0.02;
  scene.add(grid);

  const state = {
    container, scene, camera, renderer, controls, OrbitControls, projection, disposed: false,
    frame: 0, payload: null, resizeObserver: null, onPageHide: null,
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
  resize(state);
  draw();
  return true;
}

export function update(container, payload) {
  const state = instances.get(container);
  if (!state || state.disposed) throw new Error("The 3D viewer is not initialized");
  state.payload = payload;
  const result = {
    case: payload?.case ?? null,
    rooms: payload?.rooms?.length ?? 0,
    openings: payload?.openings?.length ?? 0,
  };
  container.dataset.v01aPayload = JSON.stringify(result);
  return result;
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
