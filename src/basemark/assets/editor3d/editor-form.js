const $ = (id) => document.getElementById(id);

export const fields = [
  "text",
  "height",
  "depth",
  "angle",
  "offset_u",
  "offset_v",
  "operation",
];
export const defaults = Object.fromEntries(
  fields.map((name) => [name, $(name).value]),
);

export function readStamp(placement, active, record) {
  if (!placement || !active) return null;
  const result = { ...placement, mesh_hash: active.fingerprint };
  for (const name of fields) {
    const value = $(name).value;
    result[name] = ["text", "operation"].includes(name)
      ? value
      : value === ""
        ? null
        : Number(value);
  }
  if (record.confirmation_required && !$("material-confirmed").checked) {
    return { ...result, text_mode: "legacy" };
  }
  return {
    ...result,
    text_mode: $("text-mode").value,
    material: $("material").value.trim(),
    material_confirmed: $("material-confirmed").checked,
  };
}
export function readForm(placement) {
  return JSON.stringify({
    placement,
    values: fields.map((name) => $(name).value),
    mode: $("text-mode").value,
    material: $("material").value,
    confirmed: $("material-confirmed").checked,
  });
}
export function restoreForm(data, suggestion) {
  fields.forEach((name, i) => {
    $(name).value = data.values[i];
  });
  $("text-mode").value = data.mode;
  $("material").value = data.material;
  $("material-confirmed").checked = data.confirmed;
  updateMaterial(suggestion);
}
export function updateMaterial(suggestion) {
  $("text").readOnly = $("text-mode").value === "linked";
  if ($("text").readOnly) {
    const value = $("material").value.trim();
    $("text").value = value ? `(${value})` : "";
  }
  const material = $("material").value.trim();
  $("material-source").textContent = suggestion?.value
    ? `${suggestion.value} · ${suggestion.source}${material !== suggestion.value ? " · differs from entered filament" : ""}`
    : "Filament assignment unknown. Check the slicer.";
}
