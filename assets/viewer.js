'use strict';

const byId = id => document.getElementById(id);
const project = JSON.parse(byId('project').textContent);
const stage = byId('stage');
const scene = new THREE.Scene();
const {w: width, d: depth} = project.plot;
const span = Math.max(width, depth, ...project.floors.map(floor => floor.height));
const camera = new THREE.OrthographicCamera(-span, span, span, -span, span / 1000, span * 30);
const floorMenu = byId('floor');
const roomMenu = byId('room');
const wallMenu = byId('walls');
const labelLayer = byId('labels');
const clippingPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0));
const wallMaterial = new THREE.MeshStandardMaterial({
  color: '#899d94', side: THREE.DoubleSide, clippingPlanes: [clippingPlane]
});
const furnitureMaterial = new THREE.MeshStandardMaterial({color: '#ba926a'});
const selectedColor = new THREE.Color('#b9dcad');
let renderer;
let controls;
let model;
let roomMeshes = [];
let roomLabels = [];
let walls;
let furniture;

byId('title').textContent = document.title = project.title;

function makeOption(label, value) {
  const option = document.createElement('option');
  option.value = value;
  option.textContent = label;
  return option;
}

function slab(rect, elevation, thickness, material, group) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(rect.w, thickness, rect.d), material);
  mesh.position.set(rect.x + rect.w / 2, elevation + thickness / 2, rect.y + rect.d / 2);
  group.add(mesh);
  return mesh;
}

function wallPanel(line, start, end, bottom, top) {
  if (end <= start || top <= bottom) return;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(end - start, top - bottom), wallMaterial);
  const middle = (start + end) / 2;
  const elevation = (bottom + top) / 2;
  if (line.horizontal) {
    mesh.position.set(middle, elevation, line.fixed);
  } else {
    mesh.position.set(line.fixed, elevation, middle);
    mesh.rotation.y = Math.PI / 2;
  }
  walls.add(mesh);
}

function buildWalls(floor) {
  const lines = [];
  const height = floor.height;
  for (const room of floor.rooms) {
    for (const edge of ['N', 'E', 'S', 'W']) {
      const horizontal = edge === 'N' || edge === 'S';
      const origin = horizontal ? room.x : room.y;
      const length = horizontal ? room.w : room.d;
      const fixed = horizontal
        ? room.y + (edge === 'S' ? room.d : 0)
        : room.x + (edge === 'E' ? room.w : 0);
      let line = lines.find(item => item.horizontal === horizontal && Math.abs(item.fixed - fixed) < 1e-9);
      if (!line) {
        line = {horizontal, fixed, sections: []};
        lines.push(line);
      }
      const openings = (room.openings || []).filter(opening => opening.edge === edge)
        .sort((first, second) => first.offset - second.offset);
      let position = 0;
      for (const opening of openings) {
        const window = opening.type === 'window';
        const requestedHeight = opening.height ?? height * (window ? 0.4 : 0.8);
        const assumedSill = window ? Math.min(height * 0.35, height - requestedHeight) : 0;
        const sill = opening.sill ?? Math.max(0, assumedSill);
        const top = Math.min(height, sill + requestedHeight);
        const start = Math.max(position, opening.offset);
        const end = Math.min(length, opening.offset + opening.width);
        line.sections.push([origin + position, origin + start, 0, height]);
        line.sections.push([origin + start, origin + end, 0, sill]);
        line.sections.push([origin + start, origin + end, top, height]);
        position = Math.max(position, end);
      }
      line.sections.push([origin + position, origin + length, 0, height]);
    }
  }

  // Union coincident wall surfaces so shared boundaries don't flicker or double-render.
  for (const line of lines) {
    const sections = line.sections.filter(([start, end, bottom, top]) => end > start && top > bottom);
    const edges = [...new Set(sections.flatMap(([start, end]) => [start, end]))].sort((a, b) => a - b);
    for (let i = 1; i < edges.length; i++) {
      const start = edges[i - 1];
      const end = edges[i];
      const intervals = sections.filter(([left, right]) => left <= start && right >= end)
        .map(([, , bottom, top]) => [bottom, top]).sort(([a], [b]) => a - b);
      let bottom = 0;
      let top = 0;
      for (const [low, high] of intervals) {
        if (low > top) {
          wallPanel(line, start, end, bottom, top);
          bottom = low;
        }
        top = Math.max(top, high);
      }
      wallPanel(line, start, end, bottom, top);
    }
  }
}

function currentFloor() {
  return project.floors[Number(floorMenu.value)];
}

function buildFloor() {
  if (model) {
    model.traverse(object => {
      object.geometry?.dispose();
      if (object.material?.userData.local) object.material.dispose();
    });
    scene.remove(model);
  }
  model = new THREE.Group();
  walls = new THREE.Group();
  furniture = new THREE.Group();
  model.add(walls, furniture);
  scene.add(model);
  roomMeshes = [];
  roomLabels = [];
  labelLayer.replaceChildren();
  roomMenu.replaceChildren(makeOption('All rooms', '-1'));

  const floor = currentFloor();
  const inset = span / 2000;
  const siteMaterial = new THREE.MeshStandardMaterial({color: '#e0e4d7'});
  const slabMaterial = new THREE.MeshStandardMaterial({color: '#bfc4bc'});
  siteMaterial.userData.local = slabMaterial.userData.local = true;
  slab({x: 0, y: 0, w: width, d: depth}, -3 * inset, inset, siteMaterial, model);
  slab(floor.envelope, -2 * inset, inset, slabMaterial, model);

  buildWalls(floor);
  floor.rooms.forEach((room, index) => {
    const color = room.color || '#e6ded1';
    const material = new THREE.MeshStandardMaterial({color});
    material.userData.local = true;
    const mesh = slab(room, -inset, inset, material, model);
    mesh.userData.room = index;
    roomMeshes.push(mesh);
    for (const item of room.furniture || []) {
      const block = slab(item, 0, item.height ?? floor.height * 0.18, furnitureMaterial, furniture);
      block.userData.room = index;
    }
    roomMenu.append(makeOption(room.name, String(index)));
    const label = document.createElement('span');
    labelLayer.append(label);
    roomLabels.push(label);
  });
  updateDisplay();
  resetView();
}

function draw() {
  renderer.render(scene, camera);
  const showDimensions = byId('dimensions').checked;
  const selected = Number(roomMenu.value);
  currentFloor().rooms.forEach((room, index) => {
    const label = roomLabels[index];
    const pos = new THREE.Vector3(room.x + room.w / 2, 0, room.y + room.d / 2).project(camera);
    label.hidden = !showDimensions || (selected >= 0 && selected !== index)
      || Math.abs(pos.x) > 0.94 || Math.abs(pos.y) > 0.94;
    if (!label.hidden) {
      label.style.left = `${(pos.x + 1) * 50}%`;
      label.style.top = `${(1 - pos.y) * 50}%`;
    }
  });
}

function updateDisplay() {
  const floor = currentFloor();
  const selected = Number(roomMenu.value);
  const room = floor.rooms[selected];
  const units = project.unit;
  furniture.visible = byId('furniture').checked;
  walls.visible = wallMenu.value !== 'hide';
  clippingPlane.constant = floor.height * (wallMenu.value === 'cut' ? 0.48 : 1.001);
  byId('details').textContent = room
    ? `${room.name} · ${room.w} × ${room.d} ${units} · ${Number((room.w * room.d).toFixed(2))} ${units}²`
    : `${floor.name} · Height ${floor.height} ${units}`;
  floor.rooms.forEach((item, index) => {
    roomMeshes[index].material.color.set(item.color || '#e6ded1');
    if (index === selected) roomMeshes[index].material.color.lerp(selectedColor, 0.65);
    roomLabels[index].textContent = `${item.name} · ${item.w} × ${item.d} ${units}`;
  });
  draw();
}

function resize() {
  const bounds = stage.getBoundingClientRect();
  if (bounds.width === 0 || bounds.height === 0) return;
  const aspect = bounds.width / bounds.height;
  const halfHeight = Math.hypot(width, depth, currentFloor().height) * 0.55 / Math.min(1, aspect);
  camera.left = -halfHeight * aspect;
  camera.right = halfHeight * aspect;
  camera.top = halfHeight;
  camera.bottom = -halfHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(bounds.width, bounds.height, false);
  draw();
}

function resetView(top = false) {
  controls.target.set(width / 2, top ? 0 : currentFloor().height / 3, depth / 2);
  camera.position.copy(controls.target).add(top
    ? new THREE.Vector3(0, span * 2, span * 0.00002)
    : new THREE.Vector3(span, span * 1.1, span * 1.2));
  camera.zoom = 1;
  resize();
  controls.update();
  draw();
}

function zoom(factor) {
  camera.zoom = THREE.MathUtils.clamp(camera.zoom * factor, controls.minZoom, controls.maxZoom);
  camera.updateProjectionMatrix();
  draw();
}

function installPicking(canvas) {
  const raycaster = new THREE.Raycaster();
  let start;
  const pointers = new Set();
  canvas.addEventListener('pointerdown', event => {
    pointers.add(event.pointerId);
    start = pointers.size === 1 && event.button === 0 ? [event.clientX, event.clientY] : null;
  });
  canvas.addEventListener('pointercancel', event => {
    pointers.delete(event.pointerId);
    start = null;
  });
  canvas.addEventListener('pointermove', event => {
    if (start && Math.hypot(event.clientX - start[0], event.clientY - start[1]) > 5) start = null;
  });
  canvas.addEventListener('pointerup', event => {
    pointers.delete(event.pointerId);
    if (!start) return;
    start = null;
    const rect = canvas.getBoundingClientRect();
    raycaster.setFromCamera(new THREE.Vector2(
      2 * (event.clientX - rect.left) / rect.width - 1,
      1 - 2 * (event.clientY - rect.top) / rect.height
    ), camera);
    const targets = furniture.visible ? roomMeshes.concat(furniture.children) : roomMeshes;
    const hit = raycaster.intersectObjects(targets, false)[0];
    const blocked = hit && walls.visible && raycaster.intersectObjects(walls.children, false)
      .some(wall => wall.distance < hit.distance && wall.point.y <= clippingPlane.constant);
    roomMenu.value = String(blocked ? -1 : hit?.object.userData.room ?? -1);
    updateDisplay();
  });
}

function initialize() {
  try {
    renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
  } catch {
    stage.textContent = 'Open this file in a browser with WebGL enabled.';
    document.querySelectorAll('nav input, nav select, nav button').forEach(control => control.disabled = true);
    return;
  }
  renderer.localClippingEnabled = true;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  stage.prepend(renderer.domElement);
  renderer.domElement.tabIndex = 0;
  renderer.domElement.setAttribute('aria-label', 'Interactive floor model');
  scene.add(new THREE.HemisphereLight('#ffffff', '#aaa395', 2.1));
  const sun = new THREE.DirectionalLight('#fff3e3', 2);
  sun.position.set(-width, span * 2, depth);
  scene.add(sun);

  controls = new OrbitControls(camera, renderer.domElement);
  controls.minZoom = 0.5;
  controls.maxZoom = 12;
  controls.maxPolarAngle = Math.PI / 2 - 0.03;
  controls.listenToKeyEvents(renderer.domElement);
  controls.addEventListener('change', draw);
  installPicking(renderer.domElement);
  project.floors.forEach((floor, index) => floorMenu.append(makeOption(floor.name, String(index))));
  floorMenu.addEventListener('change', buildFloor);
  for (const id of ['room', 'walls', 'furniture', 'dimensions']) {
    byId(id).addEventListener('change', updateDisplay);
  }
  byId('reset').onclick = () => resetView();
  byId('top').onclick = () => resetView(true);
  byId('near').onclick = () => zoom(1.25);
  byId('far').onclick = () => zoom(0.8);
  buildFloor();
  new ResizeObserver(resize).observe(stage);
}

initialize();
