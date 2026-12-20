// Orthographic surface picking and box geometry shared by the viewer and its tests.
// All positions/bounds stay in model millimetres; projected points use CSS pixels.
export function pickSurface(vertices, faces, projected, x, y) {
  let hit = null;
  for (let faceIndex = 0; faceIndex < faces.length; faceIndex++) {
    const face = faces[faceIndex], [a, b, c] = face.map(index => projected[index]);
    const denominator = (b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
    if (Math.abs(denominator) < 1e-10) continue;
    const u = ((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/denominator;
    const v = ((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/denominator;
    const w = 1-u-v;
    if (Math.min(u,v,w) < -1e-8) continue;
    const depth = u*a[2]+v*b[2]+w*c[2];
    if (!hit || depth > hit.depth) {
      hit = {faceIndex, depth, point: [0,1,2].map(axis =>
        u*vertices[face[0]][axis]+v*vertices[face[1]][axis]+w*vertices[face[2]][axis])};
    }
  }
  return hit;
}

export function validateRegions(regions) {
  if (!Array.isArray(regions) || regions.length > 12) throw new Error("Use up to 12 regions of each type.");
  for (const box of regions) {
    if (!box || ![box.min,box.max].every(v => Array.isArray(v) && v.length === 3 &&
        v.every(n => typeof n === "number" && Number.isFinite(n) && Math.abs(n) <= 1e5)) ||
        box.min.some((n,i) => n >= box.max[i])) throw new Error("Each region needs valid minimum and maximum coordinates.");
  }
  return regions;
}

export function regionAt(point, size) {
  if (!Array.isArray(point) || point.length !== 3 || !point.every(Number.isFinite) ||
      !Number.isFinite(size) || size < .5 || size > 500) throw new Error("Choose a region size between 0.5 and 500 mm.");
  return {min: point.map(n => Number((n-size/2).toFixed(6))), max: point.map(n => Number((n+size/2).toFixed(6)))};
}

export function resizeRegion(box, span) {
  validateRegions([box]);
  if (!Number.isFinite(span) || span < .5 || span > 500) throw new Error("Choose a region span between 0.5 and 500 mm.");
  const factor = span / Math.max(...box.max.map((n,i) => n-box.min[i]));
  const center = box.min.map((n,i) => (n+box.max[i])/2);
  return {min: center.map((n,i) => n+(box.min[i]-n)*factor), max: center.map((n,i) => n+(box.max[i]-n)*factor)};
}

export function boxesOverlap(a, b) {
  return a.min.every((n,i) => n <= b.max[i] && a.max[i] >= b.min[i]);
}

export function clipToBox(triangle, box) {
  // Sutherland–Hodgman against six axis-aligned planes. A large source triangle
  // can intersect a small region even when none of its vertices/centroid do.
  let polygon = triangle;
  for (let axis = 0; axis < 3; axis++) {
    for (const [bound,sign] of [[box.min[axis],1],[box.max[axis],-1]]) {
      const input = polygon; polygon = [];
      if (!input.length) return polygon;
      for (let i = 0; i < input.length; i++) {
        const a = input[i], b = input[(i+1)%input.length];
        const aInside = sign*(a[axis]-bound) >= -1e-9, bInside = sign*(b[axis]-bound) >= -1e-9;
        if (aInside) polygon.push(a);
        if (aInside !== bInside) {
          const t = (bound-a[axis])/(b[axis]-a[axis]);
          polygon.push(a.map((n,j) => n+t*(b[j]-n)));
        }
      }
    }
  }
  return polygon;
}
