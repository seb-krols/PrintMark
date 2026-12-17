import { exportIntent } from "./editor-state.js";
import {
  defaults,
  fields,
  readForm,
  readStamp,
  restoreForm,
  updateMaterial as displayMaterial,
} from "./editor-form.js";
import * as THREE from "three";
import { checked, post } from "./editor-api.js";
import {
  meshGeometry,
  resultMesh,
  sectionSegments,
  surfaceChoices,
} from "./editor-viewport.js";
import { OrbitControls } from "./vendor/OrbitControls.js";

const $ = (id) => document.getElementById(id);
const viewport = $("viewport");
const scene = new THREE.Scene();
scene.background = new THREE.Color("#eaf0f3");
const camera = new THREE.PerspectiveCamera(38, 1, 0.01, 100000);
camera.up.set(0, 0, 1);
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ antialias: true });
} catch (error) {
  $("empty").textContent =
    "This browser cannot create a 3D view. Enable WebGL 2 or use another browser.";
  $("status").textContent = "A WebGL 2 capable browser is required.";
  $("open").disabled = true;
  throw error;
}
renderer.localClippingEnabled = true;
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setClearColor("#eaf0f3");
viewport.prepend(renderer.domElement);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
scene.add(new THREE.HemisphereLight(0xffffff, 0x7c8d9c, 2.7));
const light = new THREE.DirectionalLight(0xffffff, 3.2);
light.position.set(30, -80, 150);
scene.add(light);
const grid = new THREE.GridHelper(300, 30, 0xc2d0d7, 0xdbe3e7);
grid.rotation.x = Math.PI / 2;
grid.position.z = -0.05;
scene.add(grid);
const models = new THREE.Group();
const markedMeshes = new Map();
const drawings = new THREE.Group();
scene.add(models, drawings);
let project = null,
  active = null,
  placement = null,
  revision = 0,
  timer;
let undoStack = [],
  redoStack = [],
  lastState = null;
let running = false,
  changingModel = false,
  downloading = false,
  reviewed = null;
let previewFlight, fitFlight;
let conflicted = false,
  faces = [];
const histories = new Map(),
  previews = new Map(),
  queued = new Map();
const version = () => ({
  generation: project.generation,
  revision: project.revision,
});
const raycaster = new THREE.Raycaster();
const reviewRows = new Map();
const axes = [...$("axes").children];
const axisVector = new THREE.Vector3();
const viewRotation = new THREE.Quaternion();

function inspectFinding(id) {
  selectObject(id);
  const preview = previews.get(id);
  const samples = preview?.findings ?? [];
  const target =
    samples.find((f) => f.severity === "warning" && f.location)?.location ??
    samples.find((f) => f.code === "remaining_wall")?.location ??
    preview?.frame?.[0];
  if (target) {
    const next = new THREE.Vector3(...target);
    camera.position.add(next.clone().sub(controls.target));
    controls.target.copy(next);
    controls.update();
  }
  viewport.focus({ preventScroll: true });
}

function removeMesh(mesh) {
  mesh.removeFromParent();
  mesh.geometry.dispose();
  mesh.material.dispose();
}
function updateObjectMesh(id, result) {
  const prior = markedMeshes.get(id);
  if (prior) {
    removeMesh(prior);
    markedMeshes.delete(id);
  }
  if (result?.result && !result.working[id].error) {
    const mesh = resultMesh(result);
    markedMeshes.set(id, mesh);
    scene.add(mesh);
  }
  updateView();
}
function modelMesh(id) {
  return models.children.find((mesh) => mesh.userData.id === id);
}
function line(points, color, dashed = false) {
  if (!points.length) return;
  const material = dashed
    ? new THREE.LineDashedMaterial({
        color,
        depthTest: false,
        dashSize: 0.6,
        gapSize: 0.6,
      })
    : new THREE.LineBasicMaterial({ color, depthTest: false });
  const mesh = new THREE.LineSegments(
    new THREE.BufferGeometry().setFromPoints(points),
    material,
  );
  if (dashed) mesh.computeLineDistances();
  mesh.renderOrder = 1;
  drawings.add(mesh);
}
function updateView() {
  requestFrame();
  for (const item of [...drawings.children]) removeMesh(item);
  const mode = $("view-mode").value;
  const isolated = $("isolate").checked;
  const preview = active ? previews.get(active.id) : null;
  const frame = preview?.frame?.map((value) => new THREE.Vector3(...value));
  const plane =
    frame && mode === "section"
      ? new THREE.Plane().setFromNormalAndCoplanarPoint(frame[1], frame[0])
      : null;
  for (const base of models.children) {
    const id = base.userData.id,
      mark = markedMeshes.get(id);
    const visible = !isolated || id === active?.id;
    base.visible = visible && (mode === "original" || !mark);
    base.material.clippingPlanes = plane && id === active.id ? [plane] : [];
    if (mark) {
      mark.visible = visible && mode !== "original";
      mark.material.clippingPlanes = plane && id === active.id ? [plane] : [];
    }
  }
  $("face-view").disabled = !frame;
  const legend = $("view-legend");
  if (!frame || mode === "original") {
    legend.textContent =
      mode === "original" ? "Original geometry" : "Orange · changed surface";
    return;
  }
  const [point, u, v, normal] = frame;
  if (plane) {
    line(sectionSegments(active, plane), "#274c73");
    line(sectionSegments(preview.result, plane), "#bc6624", true);
  } else {
    for (const [direction, color] of [
      [u, "#b7392d"],
      [v, "#287a53"],
      [normal, "#3949a4"],
    ]) {
      line([point, point.clone().addScaledVector(direction, 4)], color);
    }
  }
  const stamp = project.working[active.id].stamp;
  if (stamp) {
    const depth = stamp.operation === "raise" ? stamp.depth : -stamp.depth;
    const start = point.clone().addScaledVector(v, stamp.height / 2 + 1);
    const end = start.clone().addScaledVector(normal, depth);
    const tick = v.clone().multiplyScalar(0.45);
    line(
      [
        start,
        end,
        start.clone().sub(tick),
        start.clone().add(tick),
        end.clone().sub(tick),
        end.clone().add(tick),
      ],
      "#702a9b",
    );
  }
  for (const finding of preview.findings) {
    if (
      !finding.location ||
      (finding.code !== "remaining_wall" && finding.severity !== "warning")
    )
      continue;
    const sample = new THREE.Vector3(...finding.location);
    const a = u.clone().multiplyScalar(0.6),
      b = v.clone().multiplyScalar(0.6);
    line(
      [
        sample.clone().sub(a),
        sample.clone().add(a),
        sample.clone().sub(b),
        sample.clone().add(b),
      ],
      "#171f29",
    );
  }
  const depth = stamp ? ` · ${stamp.depth} mm depth in purple` : "";
  legend.textContent =
    (plane
      ? "Section · blue original, dashed orange marked"
      : "Red U · green V · blue normal") +
    depth +
    " · crosses mark samples";
}
function error(message) {
  $("status").textContent = message;
  $("status").parentElement.classList.add("error");
  $("save-placement").disabled = true;
  $("thickness").textContent = "";
}
async function api(path, data = {}, signal) {
  try {
    return await post(path, version(), data, signal);
  } catch (err) {
    if (err.status === 409) {
      conflicted = true;
      $("reload").hidden = false;
    }
    throw err;
  }
}
function currentStamp() {
  return active
    ? readStamp(placement, active, project.working[active.id])
    : null;
}
function showWorking() {
  if (!project) return;
  const marks = Object.entries(project.working);
  for (const [id, mark] of marks) {
    let row = reviewRows.get(id);
    if (!row) {
      const item = document.createElement("li");
      const select = document.createElement("button");
      const detail = document.createElement("span");
      const findings = document.createElement("div");
      const obj = project.objects.find((obj) => obj.id === id);
      select.type = "button";
      select.textContent = `${obj.name} (#${id})`;
      select.addEventListener("click", () => selectObject(id));
      item.append(select, detail, findings);
      $("warnings").append(item);
      row = { select, detail, findings, key: null };
      reviewRows.set(id, row);
    }
    row.select.setAttribute("aria-pressed", String(active?.id === id));
    const stamp = mark.stamp;
    const stale = queued.has(id) || previewFlight?.id === id;
    const key = JSON.stringify([
      mark,
      stale,
      Boolean(previews.get(id)?.result),
    ]);
    if (row.key === key) continue;
    row.key = key;
    const description =
      mark.action === "remove"
        ? "Remove saved stamp"
        : stamp
          ? `${stamp.text} · ${stamp.operation} ${stamp.depth} mm`
          : "No stamp";
    row.detail.textContent = ` ${description}${stale ? " · checking" : ""}`;
    row.findings.replaceChildren();
    for (const text of [
      mark.error,
      mark.confirmation_required
        ? "Confirm the saved label for this object."
        : "",
      ...mark.warnings,
    ].filter(Boolean)) {
      const finding = document.createElement("div");
      finding.textContent = text;
      row.findings.append(finding);
    }
    if (mark.warnings.length && previews.get(id)?.result && !stale) {
      const inspect = document.createElement("button");
      inspect.type = "button";
      inspect.textContent = "Inspect warning";
      inspect.setAttribute("aria-label", `Inspect warning on object ${id}`);
      inspect.addEventListener("click", () => inspectFinding(id));
      row.findings.append(inspect);
    }
  }
  const count = marks.filter(([, mark]) => mark.stamp).length;
  $("job-count").textContent =
    `${marks.length} objects · ${count} ${count === 1 ? "stamp" : "stamps"}`;
  $("draft-status").textContent =
    project.recovery_error || project.recovery_status || "";
  const busy =
    running || queued.size || changingModel || downloading || conflicted;
  const valid =
    !busy &&
    !marks.some(([, mark]) => mark.error || mark.confirmation_required);
  $("review").disabled =
    !valid || !marks.some(([, mark]) => mark.action !== "absent");
  for (const button of ["export", "save-master", "save-sidecar"]) {
    $(button).disabled = !valid || reviewed !== project.revision;
  }
  $("save-placement").disabled =
    !valid || !active || !previews.get(active.id)?.result;
  $("clear").disabled = !placement || changingModel || downloading;
  $("discard").disabled = !active || !project.working[active.id].error;
  $("undo").disabled = !undoStack.length;
  $("redo").disabled = !redoStack.length;
  $("fit-size").disabled = !placement || busy;
  $("open").disabled = Boolean(
    running || queued.size || changingModel || downloading,
  );
  $("recover").disabled =
    !project.recovery_available ||
    Boolean(busy) ||
    Boolean(
      project.drafts.find((draft) => draft.id === $("draft").value)?.error,
    );
  $("remove-draft").disabled = !project.recovery_available || Boolean(busy);
}
function renderPreview(result) {
  updateView();
  $("thickness").textContent = "";
  $("status").parentElement.classList.remove("error");
  if (result?.working[active.id].error) {
    error(result.working[active.id].error);
    return;
  }
  if (!result?.result) {
    $("status").textContent = placement
      ? "Checking placement… · original shown"
      : "Choose a surface to begin";
    return;
  }
  $("status").textContent = "Solid geometry checked · review before exporting";
  const wall = result.findings.find(
    (finding) => finding.code === "remaining_wall",
  );
  $("thickness").textContent =
    `Lowest sampled remaining wall: ${wall.value.toFixed(2)} mm · ` +
    (result.surface === "curved"
      ? `follows a curved surface (up to ${result.max_slope}° slope)`
      : "flat face");
}
async function validateCandidate(id, candidate) {
  const controller = new AbortController();
  previewFlight = { id, controller };
  try {
    for (let attempt = 0; attempt < 72; attempt++) {
      try {
        return await (
          await api(
            "preview",
            { object_id: id, ...candidate },
            controller.signal,
          )
        ).json();
      } catch (err) {
        if (err.name === "AbortError") return null;
        if (err.status !== 503 || attempt === 71) throw err;
        await new Promise((resolve) => setTimeout(resolve, 85));
      }
    }
  } finally {
    previewFlight = null;
  }
}
async function flushPreview() {
  if (!queued.size || running || changingModel || downloading || conflicted)
    return;
  running = true;
  showWorking();
  try {
    while (queued.size) {
      const [id, candidate] = queued.entries().next().value;
      queued.delete(id);
      const rendered = await validateCandidate(id, candidate);
      if (!rendered || queued.has(id)) continue;
      const result = candidate.inspect
        ? { working: project.working }
        : await (await api("edit", { ticket: rendered.ticket })).json();
      if (!candidate.inspect)
        Object.assign(project, {
          revision: result.revision,
          working: result.working,
          recovery_error: result.recovery_error,
          recovery_status: result.recovery_status,
        });
      if (!queued.has(id)) {
        const view = { ...rendered, ...result };
        previews.set(id, view);
        updateObjectMesh(id, view);
        if (active?.id === id) renderPreview(view);
      }
      showWorking();
    }
  } catch (err) {
    queued.clear();
    previews.clear();
    conflicted = true;
    $("reload").hidden = false;
    error(err.message);
  } finally {
    running = false;
    showWorking();
  }
}
function editorState() {
  return readForm(placement);
}
function restoreState(data) {
  placement = data.placement;
  restoreForm(data, active?.material_suggestion);
}
function updateMaterial() {
  displayMaterial(active?.material_suggestion);
}
function applyState(state) {
  const data = JSON.parse(state);
  restoreState(data);
  lastState = state;
  updateSelection();
  schedulePreview();
}
function undo() {
  if (!undoStack.length) return;
  redoStack.push(editorState());
  applyState(undoStack.pop());
}
function redo() {
  if (!redoStack.length) return;
  undoStack.push(editorState());
  applyState(redoStack.pop());
}
function schedulePreview() {
  if (!active) return;
  const state = editorState();
  if (lastState !== null && state !== lastState) {
    undoStack.push(lastState);
    redoStack = [];
    if (undoStack.length > 200) undoStack.shift();
  }
  lastState = state;
  revision++;
  clearTimeout(timer);
  reviewed = null;
  previews.delete(active.id);
  queued.set(active.id, { stamp: currentStamp() });
  if (previewFlight?.id === active.id) previewFlight.controller.abort();
  fitFlight?.abort();
  updateObjectMesh(active.id, null);
  renderPreview(null);
  showWorking();
  timer = setTimeout(flushPreview, 65);
}
function fitView(selected = false) {
  if (!models.children.length || (selected && !active)) return;
  const bounds = new THREE.Box3().setFromObject(
    selected ? modelMesh(active.id) : models,
  );
  const center = bounds.getCenter(new THREE.Vector3());
  const size = bounds.getSize(new THREE.Vector3()).length();
  controls.target.copy(center);
  camera.position
    .copy(center)
    .add(new THREE.Vector3(0.7, -1.2, 0.85).multiplyScalar(size));
  camera.near = Math.max(size / 10000, 0.01);
  camera.far = Math.max(size * 100, 1000);
  camera.updateProjectionMatrix();
  controls.update();
  grid.position.x = center.x;
  grid.position.y = center.y;
  if (!selected) grid.scale.setScalar(Math.max(size / 220, 0.05));
}
function setStamp(stamp) {
  placement = stamp ? { face: stamp.face, anchor: stamp.anchor } : null;
  if (stamp) {
    for (const name of fields) $(name).value = stamp[name];
    $("text-mode").value = stamp.text_mode || "custom";
    $("material").value = stamp.material || active.material_suggestion.value;
    $("material-confirmed").checked = stamp.material_confirmed || false;
  }
  updateMaterial();
  updateSelection();
}
function updateSelection() {
  $("selection").textContent = placement
    ? "Surface selected · adjust the stamp below"
    : "Click a surface on the model.";
  $("selection").classList.toggle("ready", Boolean(placement));
}
function selectObject(id) {
  if (active?.id === id) return;
  fitFlight?.abort();
  if (active)
    histories.set(active.id, { state: editorState(), undoStack, redoStack });
  active = project.objects.find((obj) => obj.id === id);
  $("object").value = id;
  revision++;
  for (const mesh of models.children)
    mesh.material.color.set(mesh.userData.id === id ? "#8ca5ad" : "#c4d0d5");
  const history = histories.get(id);
  undoStack = history?.undoStack || [];
  redoStack = history?.redoStack || [];
  const stamp = project.working[id].stamp;
  for (const name of fields) $(name).value = defaults[name];
  const suggestion = active.material_suggestion;
  $("material").value = suggestion.value;
  $("text-mode").value = suggestion.value ? "linked" : "custom";
  $("material-confirmed").checked = suggestion.source === "demo";
  setStamp(stamp);
  if (history) restoreState(JSON.parse(history.state));
  lastState = editorState();
  updateSelection();
  renderPreview(previews.get(id));
  if (project.working[id].error && !previews.has(id))
    error(project.working[id].error);
  showFaces();
  updateView();
  showWorking();
}
function loadScene(data) {
  revision++;
  clearTimeout(timer);
  project = data;
  histories.clear();
  reviewRows.clear();
  $("warnings").replaceChildren();
  previews.clear();
  queued.clear();
  reviewed = null;
  conflicted = false;
  for (const mesh of [...models.children]) {
    models.remove(mesh);
    mesh.geometry.dispose();
    mesh.material.dispose();
  }
  for (const mesh of markedMeshes.values()) removeMesh(mesh);
  markedMeshes.clear();
  placement = null;
  active = null;
  $("object").replaceChildren();
  for (const obj of data.objects) {
    const mesh = new THREE.Mesh(
      meshGeometry(obj),
      new THREE.MeshStandardMaterial({
        color: "#8ca5ad",
        roughness: 0.8,
        metalness: 0.05,
        flatShading: true,
      }),
    );
    mesh.userData.id = obj.id;
    models.add(mesh);
    const option = document.createElement("option");
    option.value = obj.id;
    option.textContent = `${obj.name} (#${obj.id})`;
    $("object").append(option);
  }
  $("object").disabled = !data.objects.length;
  $("empty").hidden = Boolean(data.objects.length);
  $("filename").textContent = data.filename || "No model open";
  showDrafts(data.drafts);
  $("status").textContent = "Choose a surface to begin";
  if (data.objects.length) {
    selectObject(data.objects[0].id);
    fitView();
    for (const [id, mark] of Object.entries(data.working)) {
      if (mark.stamp && !mark.error)
        queued.set(id, { stamp: mark.stamp, inspect: true });
    }
    if (!changingModel) flushPreview();
  }
  if (sessionStorage.getItem("printmark-download") === data.generation) {
    $("status").textContent =
      "A download request was interrupted. Review the job to retry.";
  }
  showWorking();
}
function showDrafts(drafts) {
  $("draft-picker").hidden = !drafts.length;
  const options = drafts.map((draft) => {
    const option = document.createElement("option");
    option.value = draft.id;
    const time = new Date(draft.time * 1000).toLocaleString();
    const size = Math.ceil(draft.size / 1024);
    option.textContent = draft.error
      ? `Unreadable draft · ${time} · ${size} KiB`
      : `${draft.filename} · ${draft.marks} stamps · ${time} · ${size} KiB`;
    option.title = draft.error || option.textContent;
    return option;
  });
  $("draft").replaceChildren(...options);
}
function showFaces() {
  faces = active ? surfaceChoices(active) : [];
  const prompt = document.createElement("option");
  prompt.textContent = "Choose a face or click the model";
  prompt.value = "";
  $("face-list").replaceChildren(
    prompt,
    ...faces.map((face, index) => {
      const option = document.createElement("option");
      option.value = String(index);
      option.textContent = face.name;
      return option;
    }),
  );
  $("face-list").disabled = !faces.length;
}
function place(face, anchor) {
  placement = { face, anchor };
  $("offset_u").value = 0;
  $("offset_v").value = 0;
  updateSelection();
  schedulePreview();
}
$("face-list").addEventListener("change", (event) => {
  const choice = faces[event.target.value];
  if (choice) place(choice.face, choice.anchor);
  event.target.value = "";
});
let press = null;
renderer.domElement.addEventListener("pointerdown", (event) => {
  press = [event.clientX, event.clientY];
});
renderer.domElement.addEventListener("pointerup", (event) => {
  if (
    changingModel ||
    downloading ||
    event.button !== 0 ||
    !press ||
    Math.hypot(event.clientX - press[0], event.clientY - press[1]) > 4
  )
    return;
  press = null;
  const rect = renderer.domElement.getBoundingClientRect();
  camera.updateMatrixWorld();
  models.updateMatrixWorld(true);
  raycaster.setFromCamera(
    new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      (-(event.clientY - rect.top) / rect.height) * 2 + 1,
    ),
    camera,
  );
  const visible = models.children.map((mesh) => mesh.visible);
  for (const mesh of models.children) mesh.visible = true;
  const pickable = $("isolate").checked
    ? [modelMesh(active.id)]
    : models.children;
  const hit = raycaster.intersectObjects(pickable, false)[0];
  models.children.forEach((mesh, i) => {
    mesh.visible = visible[i];
  });
  if (!hit) return;
  if (active?.id !== hit.object.userData.id) {
    selectObject(hit.object.userData.id);
    return;
  }
  viewport.focus({ preventScroll: true });
  place(hit.faceIndex, hit.point.toArray());
});
for (const name of fields) $(name).addEventListener("input", schedulePreview);
$("material").addEventListener("input", () => {
  $("material-confirmed").checked = false;
  updateMaterial();
  schedulePreview();
});
$("text-mode").addEventListener("change", () => {
  updateMaterial();
  schedulePreview();
});
$("material-confirmed").addEventListener("change", schedulePreview);
$("object").addEventListener("change", (event) =>
  selectObject(event.target.value),
);
$("rotate").addEventListener("click", () => {
  $("angle").value = (Number($("angle").value) + 90) % 360;
  schedulePreview();
});
$("fit").addEventListener("click", () => {
  $("isolate").checked = false;
  fitView();
  updateView();
});
$("fit-selection").addEventListener("click", () => fitView(true));
$("isolate").addEventListener("change", updateView);
$("view-mode").addEventListener("change", updateView);
$("jump-review").addEventListener("click", () => {
  $("review-panel").scrollIntoView({ block: "nearest" });
  $("review-panel").focus({ preventScroll: true });
});
$("face-view").addEventListener("click", () => {
  const frame = active && previews.get(active.id)?.frame;
  if (!frame) return;
  const distance = camera.position.distanceTo(controls.target);
  controls.target.set(...frame[0]);
  const normal = new THREE.Vector3(...frame[3]);
  if (Math.abs(normal.z) > 0.999) normal.y += 0.001;
  camera.position
    .copy(controls.target)
    .addScaledVector(normal.normalize(), distance);
  controls.update();
});
$("fit-size").addEventListener("click", async () => {
  if (!placement || !active) return;
  $("fit-size").disabled = true;
  fitFlight?.abort();
  const controller = new AbortController();
  fitFlight = controller;
  const expected = revision;
  $("status").textContent = "Checking candidate text sizes…";
  try {
    const { height } = await (
      await api(
        "fit",
        { object_id: active.id, stamp: currentStamp() },
        controller.signal,
      )
    ).json();
    if (expected === revision) {
      $("height").value = height;
      schedulePreview();
    }
  } catch (err) {
    if (expected === revision && err.name !== "AbortError") error(err.message);
  } finally {
    if (fitFlight === controller) fitFlight = null;
    showWorking();
  }
});
function nudge(name, step) {
  if (!placement) return;
  $(name).value = Math.round((Number($(name).value) + step) * 100) / 100;
  schedulePreview();
}
document.querySelector("main").addEventListener("keydown", (event) => {
  const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(event.target.tagName);
  const key = event.key.toLowerCase();
  if ((event.ctrlKey || event.metaKey) && (key === "z" || key === "y")) {
    if (typing) return;
    event.preventDefault();
    if (key === "y" || event.shiftKey) redo();
    else undo();
    return;
  }
  if (typing || event.ctrlKey || event.metaKey || event.altKey) return;
  const step = event.shiftKey ? 5 : 0.5;
  const moves = {
    ArrowLeft: ["offset_u", -step],
    ArrowRight: ["offset_u", step],
    ArrowDown: ["offset_v", -step],
    ArrowUp: ["offset_v", step],
    "[": ["angle", -5],
    "]": ["angle", 5],
  };
  if (moves[event.key]) {
    event.preventDefault();
    nudge(...moves[event.key]);
  }
});
async function changeModel(load) {
  if (running || queued.size || changingModel || downloading) return;
  changingModel = true;
  fitFlight?.abort();
  revision++;
  showWorking();
  try {
    loadScene(await load());
  } catch (err) {
    error(err.message);
  } finally {
    changingModel = false;
    showWorking();
    flushPreview();
  }
}
$("open").addEventListener("click", () => $("model-file").click());
$("reload").addEventListener("click", () => location.reload());
$("recover").addEventListener("click", () =>
  changeModel(async () =>
    (await api("recover", { draft: $("draft").value })).json(),
  ),
);
$("draft").addEventListener("change", showWorking);
$("remove-draft").addEventListener("click", async () => {
  if (
    !confirm(
      "Delete this recovery draft? Its stored model and placements will be removed.",
    )
  )
    return;
  try {
    const updated = await (
      await api("remove-draft", { draft: $("draft").value, confirm: true })
    ).json();
    Object.assign(project, {
      revision: updated.revision,
      drafts: updated.drafts,
      recovery_available: updated.recovery_available,
    });
    showDrafts(updated.drafts);
    showWorking();
  } catch (err) {
    error(err.message);
  }
});
$("model-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  await changeModel(async () => {
    const response = await fetch("./api/model", {
      method: "POST",
      headers: {
        "Content-Type": "application/octet-stream",
        "X-Filename": encodeURIComponent(file.name),
        "X-Generation": project.generation,
        "X-Revision": project.revision,
      },
      body: file,
    });
    if (response.status === 409) {
      conflicted = true;
      $("reload").hidden = false;
    }
    return (await checked(response)).json();
  });
  event.target.value = "";
});
$("undo").addEventListener("click", undo);
$("redo").addEventListener("click", redo);
$("clear").addEventListener("click", () => {
  setStamp(null);
  schedulePreview();
});
$("discard").addEventListener("click", () => {
  setStamp(project.working[active.id].stamp);
  schedulePreview();
});
function download(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
$("review").addEventListener("click", async () => {
  downloading = true;
  showWorking();
  try {
    const intent = exportIntent(project.working);
    const result = await (await api("review", { intent })).json();
    if (!queued.size) {
      reviewed = result.revision;
      $("status").textContent =
        "Review the object list, then export the project.";
    }
  } catch (err) {
    error(err.message);
  } finally {
    downloading = false;
    showWorking();
    flushPreview();
  }
});
async function exportReviewed(path, suffix) {
  downloading = true;
  showWorking();
  const filename = `${project.filename.replace(/\.(?:printmark|orca)\.3mf$|\.(stl|3mf)$/i, "")}${suffix}`;
  sessionStorage.setItem("printmark-download", project.generation);
  try {
    const response = await api(path);
    download(await response.blob(), filename);
    sessionStorage.removeItem("printmark-download");
    $("status").textContent = "Download requested";
  } catch (err) {
    error(`${err.message} Retry export to request the download again.`);
  } finally {
    downloading = false;
    showWorking();
    flushPreview();
  }
}
$("export").addEventListener("click", () =>
  exportReviewed("export", ".orca.3mf"),
);
$("save-master").addEventListener("click", () =>
  exportReviewed("export", ".printmark.3mf"),
);
$("save-sidecar").addEventListener("click", () =>
  exportReviewed("sidecar", ".printmark.json"),
);
$("save-placement").addEventListener("click", () => {
  download(
    new Blob(
      [
        JSON.stringify(
          { object_id: active.id, stamp: currentStamp() },
          null,
          2,
        ),
      ],
      { type: "application/json" },
    ),
    "printmark-placement.json",
  );
});
new ResizeObserver(() => {
  const rect = viewport.getBoundingClientRect();
  renderer.setSize(rect.width, rect.height);
  requestFrame();
  camera.aspect = rect.width / rect.height;
  camera.updateProjectionMatrix();
}).observe(viewport);
let frameRequest = null;
function requestFrame() {
  if (frameRequest === null) frameRequest = requestAnimationFrame(drawFrame);
}
function drawFrame() {
  frameRequest = null;
  controls.update();
  renderer.render(scene, camera);
  const facing = camera.position.clone().sub(controls.target).normalize();
  const side = [Math.abs(facing.x), Math.abs(facing.y), Math.abs(facing.z)];
  const axis = side.indexOf(Math.max(...side));
  const name = [
    ["Left", "Right"],
    ["Front", "Back"],
    ["Bottom", "Top"],
  ][axis][Number(facing.getComponent(axis) >= 0)];
  const label = `${name} view · millimetres`;
  if ($("axis-label").textContent !== label)
    $("axis-label").textContent = label;
  viewRotation.copy(camera.quaternion).invert();
  axes.forEach((axisLabel, index) => {
    axisVector
      .set(0, 0, 0)
      .setComponent(index, 1)
      .applyQuaternion(viewRotation);
    axisLabel.style.transform = `translate(${axisVector.x * 17}px, ${-axisVector.y * 17}px)`;
    axisLabel.style.zIndex = String(Math.round(axisVector.z * 10) + 11);
  });
}
controls.addEventListener("change", requestFrame);
controls.addEventListener("start", requestFrame);
requestFrame();
try {
  loadScene(await (await fetch("./api/scene")).json());
} catch (err) {
  error(err.message);
}

export { camera, controls, models, renderer, scene };
