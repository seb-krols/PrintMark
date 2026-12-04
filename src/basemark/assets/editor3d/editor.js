import * as THREE from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';

const $ = id => document.getElementById(id);
const viewport = $('viewport');
const scene = new THREE.Scene();
scene.background = new THREE.Color('#eaf0f3');
const camera = new THREE.PerspectiveCamera(38, 1, .01, 100000);
camera.up.set(0, 0, 1);
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ antialias: true });
} catch (error) {
  $('empty').textContent = 'This browser cannot create a 3D view. Enable WebGL 2 or use another browser.';
  $('status').textContent = 'A WebGL 2 capable browser is required.';
  $('model-file').disabled = true;
  throw error;
}
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setClearColor('#eaf0f3');
viewport.prepend(renderer.domElement);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
scene.add(new THREE.HemisphereLight(0xffffff, 0x7c8d9c, 2.7));
const light = new THREE.DirectionalLight(0xffffff, 3.2);
light.position.set(30, -80, 150);
scene.add(light);
const grid = new THREE.GridHelper(300, 30, 0xc2d0d7, 0xdbe3e7);
grid.rotation.x = Math.PI / 2;
grid.position.z = -.05;
scene.add(grid);
const models = new THREE.Group();
scene.add(models);
let stampMesh = null, project = null, active = null, placement = null, revision = 0, timer;
let undoStack = [], redoStack = [], lastState = null;
const fields = ['text', 'height', 'depth', 'angle', 'offset_u', 'offset_v', 'operation'];
const raycaster = new THREE.Raycaster();

function meshGeometry(mesh) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(mesh.vertices.flat(), 3));
  geometry.setIndex(mesh.triangles.flat());
  geometry.computeVertexNormals();
  return geometry;
}
function disposeStamp() {
  if (!stampMesh) return;
  scene.remove(stampMesh); stampMesh.geometry.dispose(); stampMesh.material.dispose(); stampMesh = null;
  for (const mesh of models.children) mesh.visible = true;
}
function error(message) {
  $('status').textContent = message;
  $('status').parentElement.classList.add('error');
  $('export').disabled = true;
  $('warnings').replaceChildren();
  $('thickness').textContent = '';
}
async function api(path, data) {
  const response = await fetch(`./api/${path}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data)
  });
  if (!response.ok) {
    const result = await response.json();
    throw new Error(result.error || 'The editor could not complete this action.');
  }
  return response;
}
function currentStamp() {
  if (!placement || !active) return null;
  const result = { ...placement, mesh_hash: active.fingerprint };
  for (const name of fields) {
    result[name] = ['text', 'operation'].includes(name) ? $(name).value : Number($(name).value);
    if (!$(name).checkValidity()) throw new Error(`Check ${$(name).labels[0]?.textContent || name}.`);
  }
  return result;
}
async function preview(expectedRevision) {
  if (!placement || !active) {
    disposeStamp(); $('warnings').replaceChildren(); $('thickness').textContent = '';
    $('status').parentElement.classList.remove('error');
    $('status').textContent = 'Choose a surface to begin';
    $('selection').textContent = 'Click a surface on the model.'; $('selection').classList.remove('ready');
    return;
  }
  try {
    const stamp = currentStamp();
    const response = await api('preview', { object_id: active.id, stamp });
    const result = await response.json();
    if (expectedRevision !== revision) return;
    project.marks ||= {}; project.marks[active.id] = { stamp };
    disposeStamp();
    const indexed = meshGeometry(result.result);
    const geometry = indexed.toNonIndexed(); indexed.dispose();
    const markedFaces = new Set(result.marked_faces);
    const colors = [], baseColor = new THREE.Color('#8ca5ad'), markColor = new THREE.Color('#d98c45');
    for (let face = 0; face < result.result.triangles.length; face++) {
      const color = markedFaces.has(face) ? markColor : baseColor;
      for (let vertex = 0; vertex < 3; vertex++) colors.push(color.r, color.g, color.b);
    }
    geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    stampMesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
      vertexColors: true, roughness: .7, metalness: .05, flatShading: true,
    }));
    models.children.find(mesh => mesh.userData.id === active.id).visible = false;
    scene.add(stampMesh);
    $('status').parentElement.classList.remove('error');
    $('status').textContent = 'Solid geometry checked · review before exporting';
    $('warnings').replaceChildren(...[...result.warnings, ...(result.recovery_error ? [result.recovery_error] : [])].map(text => {
      const item = document.createElement('li'); item.textContent = text; return item;
    }));
    $('thickness').textContent = `Sampled wall thickness: ${result.thickness.toFixed(2)} mm · ` +
      (result.surface === 'curved' ? `follows a curved surface (up to ${result.max_slope}° slope)` : 'flat face');
    $('export').disabled = false;
    $('export').textContent = result.warnings.length ? 'Export with warnings' : 'Export marked 3MF';
    $('save-placement').disabled = false;
  } catch (err) {
    if (expectedRevision === revision) { disposeStamp(); error(err.message); }
  }
}
function editorState() {
  return JSON.stringify({ placement, values: fields.map(name => $(name).value) });
}
function applyState(state) {
  const data = JSON.parse(state);
  placement = data.placement;
  fields.forEach((name, i) => { $(name).value = data.values[i]; });
  lastState = state;
  schedulePreview();
}
function resetHistory() { undoStack = []; redoStack = []; lastState = editorState(); }
function undo() {
  if (!undoStack.length) return;
  redoStack.push(editorState()); applyState(undoStack.pop());
}
function redo() {
  if (!redoStack.length) return;
  undoStack.push(editorState()); applyState(redoStack.pop());
}
function schedulePreview() {
  const state = editorState();
  if (lastState !== null && state !== lastState) {
    undoStack.push(lastState); redoStack = [];
    if (undoStack.length > 200) undoStack.shift();
  }
  lastState = state;
  revision++; clearTimeout(timer);
  $('export').disabled = true; $('save-placement').disabled = true; $('fit-size').disabled = !placement;
  if (placement) $('status').textContent = 'Checking placement…';
  timer = setTimeout(() => preview(revision), 180);
}
function fitView() {
  if (!models.children.length) return;
  const bounds = new THREE.Box3().setFromObject(models);
  const center = bounds.getCenter(new THREE.Vector3());
  const size = bounds.getSize(new THREE.Vector3()).length();
  controls.target.copy(center);
  camera.position.copy(center).add(new THREE.Vector3(.7, -1.2, .85).multiplyScalar(size));
  camera.near = Math.max(size / 10000, .01); camera.far = Math.max(size * 100, 1000);
  camera.updateProjectionMatrix(); controls.update();
  grid.position.x = center.x; grid.position.y = center.y;
}
function selectObject(id, restore = true) {
  active = project.objects.find(obj => obj.id === id);
  $('object').value = id;
  placement = null; disposeStamp(); revision++;
  $('export').disabled = true; $('save-placement').disabled = true;
  $('selection').textContent = 'Click a surface on the model.';
  $('selection').classList.remove('ready');
  $('status').textContent = 'Choose a surface to begin';
  $('status').parentElement.classList.remove('error');
  $('warnings').replaceChildren(); $('thickness').textContent = '';
  for (const mesh of models.children) mesh.material.color.set(mesh.userData.id === id ? '#8ca5ad' : '#c4d0d5');
  $('fit-size').disabled = true;
  resetHistory();
  if (restore && project.marks?.[id]) {
    const saved = project.marks[id].stamp;
    if (saved.mesh_hash !== active.fingerprint) { error('Model coordinates changed. Select the surface again.'); return; }
    placement = { face: saved.face, anchor: saved.anchor };
    for (const name of fields) $(name).value = saved[name];
    $('selection').textContent = 'Saved surface placement restored';
    $('selection').classList.add('ready');
    lastState = editorState();
    schedulePreview();
  }
}
function loadScene(data) {
  revision++; clearTimeout(timer); project = data;
  for (const mesh of [...models.children]) { models.remove(mesh); mesh.geometry.dispose(); mesh.material.dispose(); }
  disposeStamp(); placement = null; active = null;
  $('object').replaceChildren();
  for (const obj of data.objects) {
    const mesh = new THREE.Mesh(meshGeometry(obj), new THREE.MeshStandardMaterial({
      color: '#8ca5ad', roughness: .8, metalness: .05, flatShading: true,
    }));
    mesh.userData.id = obj.id; models.add(mesh);
    const option = document.createElement('option'); option.value = obj.id; option.textContent = obj.name;
    $('object').append(option);
  }
  $('object').disabled = !data.objects.length;
  $('empty').hidden = Boolean(data.objects.length);
  $('filename').textContent = data.filename || 'No model open';
  $('recover').disabled = !data.recovery_available;
  if (data.objects.length) {
    $('material').value = data.material || '';
    $('text').value = data.material ? `(${data.material})` : '';
    selectObject(data.objects[0].id); fitView();
  }
}
let press = null;
renderer.domElement.addEventListener('pointerdown', event => { press = [event.clientX, event.clientY]; });
renderer.domElement.addEventListener('pointerup', event => {
  if (event.button !== 0 || !press || Math.hypot(event.clientX-press[0], event.clientY-press[1]) > 4) return;
  press = null;
  const rect = renderer.domElement.getBoundingClientRect();
  camera.updateMatrixWorld();
  models.updateMatrixWorld(true);
  raycaster.setFromCamera(new THREE.Vector2((event.clientX-rect.left)/rect.width*2-1,
    -(event.clientY-rect.top)/rect.height*2+1), camera);
  const visible = models.children.map(mesh => mesh.visible);
  for (const mesh of models.children) mesh.visible = true;
  const hit = raycaster.intersectObjects(models.children, false)[0];
  models.children.forEach((mesh, i) => { mesh.visible = visible[i]; });
  if (!hit) return;
  if (active?.id !== hit.object.userData.id) selectObject(hit.object.userData.id, false);
  placement = { face: hit.faceIndex, anchor: hit.point.toArray() };
  $('offset_u').value = 0; $('offset_v').value = 0;
  $('selection').textContent = 'Surface selected · adjust the stamp below';
  $('selection').classList.add('ready'); schedulePreview();
});
for (const name of fields) $(name).addEventListener('input', schedulePreview);
$('material').addEventListener('input', () => { $('text').value = `(${$('material').value})`; schedulePreview(); });
$('object').addEventListener('change', event => selectObject(event.target.value));
$('rotate').addEventListener('click', () => { $('angle').value = (Number($('angle').value)+90)%360; schedulePreview(); });
$('fit').addEventListener('click', fitView);
$('fit-size').addEventListener('click', async () => {
  if (!placement || !active) return;
  $('fit-size').disabled = true;
  $('status').textContent = 'Finding the largest text that fits…';
  try {
    const { height } = await (await api('fit', { object_id: active.id, stamp: currentStamp() })).json();
    $('height').value = height; schedulePreview();
  } catch (err) { error(err.message); $('fit-size').disabled = false; }
});
function nudge(name, step) {
  if (!placement) return;
  $(name).value = Math.round((Number($(name).value) + step) * 100) / 100; schedulePreview();
}
addEventListener('keydown', event => {
  const typing = ['INPUT', 'SELECT', 'TEXTAREA'].includes(event.target.tagName);
  const key = event.key.toLowerCase();
  if ((event.ctrlKey || event.metaKey) && (key === 'z' || key === 'y')) {
    if (typing && event.target.type !== 'number' && event.target.tagName !== 'SELECT') return; // keep native text undo
    event.preventDefault();
    if (key === 'y' || event.shiftKey) redo(); else undo();
    return;
  }
  if (typing || event.ctrlKey || event.metaKey || event.altKey) return;
  const step = event.shiftKey ? 5 : .5;
  const moves = { ArrowLeft: ['offset_u', -step], ArrowRight: ['offset_u', step],
    ArrowDown: ['offset_v', -step], ArrowUp: ['offset_v', step], '[': ['angle', -5], ']': ['angle', 5] };
  if (moves[event.key]) { event.preventDefault(); nudge(...moves[event.key]); }
});
$('recover').addEventListener('click', async () => {
  revision++; clearTimeout(timer); $('export').disabled = true;
  try { loadScene(await (await api('recover', {})).json()); }
  catch (err) { error(err.message); }
});
$('model-file').addEventListener('change', async event => {
  const file = event.target.files[0]; if (!file) return;
  revision++; clearTimeout(timer); $('export').disabled = true;
  try {
    const response = await fetch('./api/model', { method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name) }, body: file });
    const result = await response.json(); if (!response.ok) throw new Error(result.error);
    loadScene(result);
  } catch (err) { error(err.message); }
  event.target.value = '';
});
function download(blob, name) {
  const url = URL.createObjectURL(blob); const link = document.createElement('a');
  link.href = url; link.download = name; link.click(); setTimeout(() => URL.revokeObjectURL(url), 10000);
}
$('export').addEventListener('click', async () => {
  $('export').disabled = true;
  try {
    const stamp = currentStamp();
    const response = await api('export', { object_id: active.id, stamp });
    project.marks ||= {}; project.marks[active.id] = { stamp };
    download(await response.blob(), `${project.filename.replace(/\.(stl|3mf)$/i, '')}.printmark.3mf`);
    $('status').textContent = 'Project downloaded · open and slice in OrcaSlicer';
  } catch (err) { error(err.message); }
  finally { schedulePreview(); }
});
$('save-placement').addEventListener('click', () => {
  download(new Blob([JSON.stringify({object_id: active.id, stamp: currentStamp()}, null, 2)],
    { type: 'application/json' }), 'printmark-placement.json');
});
new ResizeObserver(() => {
  const rect = viewport.getBoundingClientRect(); renderer.setSize(rect.width, rect.height);
  camera.aspect = rect.width/rect.height; camera.updateProjectionMatrix();
}).observe(viewport);
renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });
try { loadScene(await (await fetch('./api/scene')).json()); } catch (err) { error(err.message); }

export { camera, controls, models, scene };
