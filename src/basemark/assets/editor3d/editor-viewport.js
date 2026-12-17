import * as THREE from "three";

export function meshGeometry(mesh) {
  const vertices = new Float32Array(mesh.vertices.length * 3);
  const faces = new Uint32Array(mesh.triangles.length * 3);
  mesh.vertices.forEach((point, index) => vertices.set(point, index * 3));
  mesh.triangles.forEach((face, index) => faces.set(face, index * 3));
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(vertices, 3));
  geometry.setIndex(new THREE.BufferAttribute(faces, 1));
  geometry.computeVertexNormals();
  return geometry;
}

export function resultMesh(result) {
  const indexed = meshGeometry(result.result);
  const geometry = indexed.toNonIndexed();
  indexed.dispose();
  const marked = new Uint8Array(result.result.triangles.length);
  for (const face of result.marked_faces) marked[face] = 1;
  const colors = new Float32Array(marked.length * 9);
  const base = new THREE.Color("#8ca5ad").toArray();
  const change = new THREE.Color("#d98c45").toArray();
  marked.forEach((flag, face) => {
    for (let vertex = 0; vertex < 3; vertex++) {
      colors.set(flag ? change : base, face * 9 + vertex * 3);
    }
  });
  geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  return new THREE.Mesh(
    geometry,
    new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.7,
      metalness: 0.05,
      flatShading: true,
    }),
  );
}

export function sectionSegments(mesh, plane) {
  const distances = mesh.vertices.map(
    (p) => plane.normal.dot(new THREE.Vector3(...p)) + plane.constant,
  );
  const segments = [];
  for (const face of mesh.triangles) {
    const hits = [];
    for (let edge = 0; edge < 3; edge++) {
      const a = face[edge],
        b = face[(edge + 1) % 3];
      if (distances[a] < 0 === distances[b] < 0) continue;
      const fraction = distances[a] / (distances[a] - distances[b]);
      hits.push(
        new THREE.Vector3(...mesh.vertices[a]).lerp(
          new THREE.Vector3(...mesh.vertices[b]),
          fraction,
        ),
      );
    }
    if (hits.length === 2 && hits[0].distanceToSquared(hits[1]) > 1e-12)
      segments.push(...hits);
  }
  return segments;
}

export function surfaceChoices(mesh) {
  const best = new Map();
  mesh.triangles.forEach((face, index) => {
    const [a, b, c] = face.map(
      (vid) => new THREE.Vector3(...mesh.vertices[vid]),
    );
    const normal = b.clone().sub(a).cross(c.clone().sub(a));
    const area = normal.length();
    const values = normal.normalize().toArray();
    const side = values
      .map(Math.abs)
      .indexOf(Math.max(...values.map(Math.abs)));
    const name = [
      ["Left", "Right"],
      ["Front", "Back"],
      ["Bottom", "Top"],
    ][side][Number(values[side] >= 0)];
    if (!best.has(name) || best.get(name).area < area) {
      best.set(name, {
        name,
        face: index,
        area,
        anchor: a.add(b).add(c).divideScalar(3).toArray(),
      });
    }
  });
  return [...best.values()];
}
