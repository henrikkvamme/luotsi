import { geometryFromColumns, GeometryUnreadable } from "./geometry.ts";
import type { Geometry } from "./geometry.ts";
import { readGlb } from "./glb.ts";
import { readPly } from "./ply.ts";
import { geometryOf } from "./venue.ts";
import type { VenueMap } from "./venue.ts";

export interface ScanEdge {
  readonly from: number;
  readonly metres: number;
  readonly to: number;
}

export interface ScanPlace {
  readonly facing: number | undefined;
  readonly id: string;
  readonly keyframe: number;
  readonly label: string;
  readonly position: readonly [number, number, number];
}

export interface Scan {
  readonly bounds: { readonly max: readonly number[]; readonly min: readonly number[] };
  readonly colours: Float32Array;
  readonly count: number;
  readonly edges: readonly ScanEdge[];
  readonly hasColour: boolean;
  readonly keyframeForward: Float32Array;
  readonly keyframeImages: readonly (string | null)[];
  readonly keyframes: Float32Array;
  readonly places: readonly ScanPlace[];
  readonly positions: Float32Array;
  readonly seenAt: Float32Array;
  readonly source: { readonly format: Geometry["format"]; readonly surface: boolean };
}

export const readGeometry = (buffer: ArrayBuffer | Uint8Array): Geometry => {
  const bytes = buffer instanceof Uint8Array ? buffer : new Uint8Array(buffer);
  const magic = new TextDecoder().decode(bytes.subarray(0, 4));

  if (magic === "glTF") {
    return readGlb(bytes);
  }

  if (magic.startsWith("ply")) {
    return geometryFromColumns(readPly(bytes), "ply");
  }

  throw new GeometryUnreadable({
    message: "The geometry file is neither PLY nor binary glTF (GLB)",
  });
};

export type Transform = readonly number[];

const transformed = (positions: Float32Array, transform: Transform | undefined) => {
  if (transform === undefined) {
    return positions;
  }

  const m = (index: number) => transform[index] ?? 0;
  const out = new Float32Array(positions.length);

  for (let index = 0; index < positions.length; index += 3) {
    const x = positions[index] ?? 0;
    const y = positions[index + 1] ?? 0;
    const z = positions[index + 2] ?? 0;

    out[index] = m(0) * x + m(1) * y + m(2) * z + m(3);
    out[index + 1] = m(4) * x + m(5) * y + m(6) * z + m(7);
    out[index + 2] = m(8) * x + m(9) * y + m(10) * z + m(11);
  }

  return out;
};

const nearestKeyframeIndex = (keyframes: Float32Array) => {
  const cell = 2;
  const grid = new Map<string, number[]>();

  const keyOf = (x: number, y: number) =>
    `${String(Math.floor(x / cell))},${String(Math.floor(y / cell))}`;

  const total = keyframes.length / 3;

  for (let index = 0; index < total; index += 1) {
    const key = keyOf(keyframes[index * 3] ?? 0, keyframes[index * 3 + 1] ?? 0);
    grid.set(key, [...(grid.get(key) ?? []), index]);
  }

  return (x: number, y: number) => {
    const cx = Math.floor(x / cell);
    const cy = Math.floor(y / cell);

    for (let ring = 1; ring <= 64; ring *= 2) {
      let best = -1;
      let bestDistance = Infinity;

      for (let gx = cx - ring; gx <= cx + ring; gx += 1) {
        for (let gy = cy - ring; gy <= cy + ring; gy += 1) {
          for (const index of grid.get(`${String(gx)},${String(gy)}`) ?? []) {
            const distance = Math.hypot(
              (keyframes[index * 3] ?? 0) - x,
              (keyframes[index * 3 + 1] ?? 0) - y,
            );

            if (distance < bestDistance) {
              best = index;
              bestDistance = distance;
            }
          }
        }
      }

      if (best >= 0) {
        return best;
      }
    }

    return 0;
  };
};

const forwardOf = (rotation: readonly number[]) => {
  const [x = 0, y = 0, z = 0, w = 1] = rotation;

  return [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)];
};

const randomFrom = (seed: number) => {
  let state = seed;

  return () => {
    state = (state * 1_664_525 + 1_013_904_223) % 4_294_967_296;

    return state / 4_294_967_296;
  };
};

interface Samples {
  readonly colours: Float32Array;
  readonly count: number;
  readonly positions: Float32Array;
  readonly seen: Float32Array | undefined;
}

const triangleAreas = (positions: Float32Array, triangles: Uint32Array) => {
  const cumulative = new Float64Array(triangles.length / 3);
  let total = 0;

  for (let face = 0; face < cumulative.length; face += 1) {
    const a = (triangles[face * 3] ?? 0) * 3;
    const b = (triangles[face * 3 + 1] ?? 0) * 3;
    const c = (triangles[face * 3 + 2] ?? 0) * 3;
    const ux = (positions[b] ?? 0) - (positions[a] ?? 0);
    const uy = (positions[b + 1] ?? 0) - (positions[a + 1] ?? 0);
    const uz = (positions[b + 2] ?? 0) - (positions[a + 2] ?? 0);
    const vx = (positions[c] ?? 0) - (positions[a] ?? 0);
    const vy = (positions[c + 1] ?? 0) - (positions[a + 1] ?? 0);
    const vz = (positions[c + 2] ?? 0) - (positions[a + 2] ?? 0);

    total += Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx) / 2;
    cumulative[face] = total;
  }

  return { cumulative, total };
};

const faceAt = (cumulative: Float64Array, value: number) => {
  let low = 0;
  let high = cumulative.length - 1;

  while (low < high) {
    const middle = Math.floor((low + high) / 2);

    if ((cumulative[middle] ?? 0) < value) {
      low = middle + 1;
    } else {
      high = middle;
    }
  }

  return low;
};

const blendInto = (
  out: Float32Array,
  at: number,
  values: Float32Array,
  corners: Uint32Array,
  weights: Float32Array,
) => {
  for (let axis = 0; axis < 3; axis += 1) {
    out[at + axis] =
      (values[(corners[0] ?? 0) * 3 + axis] ?? 0) * (weights[0] ?? 0) +
      (values[(corners[1] ?? 0) * 3 + axis] ?? 0) * (weights[1] ?? 0) +
      (values[(corners[2] ?? 0) * 3 + axis] ?? 0) * (weights[2] ?? 0);
  }
};

const sampleSurface = (
  geometry: Geometry,
  positions: Float32Array,
  triangles: Uint32Array,
  options: Required<ScanOptions>,
): Samples => {
  const { cumulative, total } = triangleAreas(positions, triangles);

  const count = Math.min(
    options.maxPoints,
    Math.max(1, Math.round(total * options.pointsPerSquareMetre)),
  );

  const random = randomFrom(11);
  const out = new Float32Array(count * 3);
  const colours = new Float32Array(count * 3);
  const seenValues = geometry.seen?.values;
  const seen = seenValues === undefined ? undefined : new Float32Array(count);
  const corners = new Uint32Array(3);
  const weights = new Float32Array(3);

  for (let index = 0; index < count; index += 1) {
    const face = faceAt(cumulative, random() * total);
    let u = random();
    let v = random();

    if (u + v > 1) {
      u = 1 - u;
      v = 1 - v;
    }

    corners.set(triangles.subarray(face * 3, face * 3 + 3));
    weights[0] = 1 - u - v;
    weights[1] = u;
    weights[2] = v;
    blendInto(out, index * 3, positions, corners, weights);

    if (geometry.colours !== undefined) {
      blendInto(colours, index * 3, geometry.colours, corners, weights);
    }

    if (seen !== undefined && seenValues !== undefined) {
      seen[index] = Math.min(
        seenValues[corners[0] ?? 0] ?? 0,
        seenValues[corners[1] ?? 0] ?? 0,
        seenValues[corners[2] ?? 0] ?? 0,
      );
    }
  }

  return { colours, count, positions: out, seen };
};

const keptRows = (geometry: Geometry, step: number) => {
  const rows = new Uint32Array(Math.ceil(geometry.count / step));
  let count = 0;

  for (let row = 0; row < geometry.count; row += step) {
    if (geometry.opacity === undefined || (geometry.opacity[row] ?? 0) > 0.2) {
      rows[count] = row;
      count += 1;
    }
  }

  return rows.subarray(0, count);
};

const samplePoints = (
  geometry: Geometry,
  positions: Float32Array,
  options: Required<ScanOptions>,
): Samples => {
  const step = Math.max(1, Math.ceil(geometry.count / options.maxPoints));

  if (step === 1 && geometry.opacity === undefined) {
    return {
      colours: geometry.colours ?? new Float32Array(geometry.count * 3),
      count: geometry.count,
      positions,
      seen: geometry.seen?.values,
    };
  }

  const rows = keptRows(geometry, step);
  const out = new Float32Array(rows.length * 3);
  const colours = new Float32Array(rows.length * 3);
  const source = geometry.colours;
  const seenValues = geometry.seen?.values;
  const seen = seenValues === undefined ? undefined : new Float32Array(rows.length);

  for (let index = 0; index < rows.length; index += 1) {
    const row = rows[index] ?? 0;

    for (let axis = 0; axis < 3; axis += 1) {
      out[index * 3 + axis] = positions[row * 3 + axis] ?? 0;
      colours[index * 3 + axis] = source?.[row * 3 + axis] ?? 0;
    }

    if (seen !== undefined) {
      seen[index] = seenValues?.[row] ?? 0;
    }
  }

  return { colours, count: rows.length, positions: out, seen };
};

const normalizeSeen = (order: Float32Array, lastKeyframe: number | undefined) => {
  let first = lastKeyframe === undefined ? Infinity : 0;
  let last = lastKeyframe ?? -Infinity;

  if (lastKeyframe === undefined) {
    for (const value of order) {
      first = Math.min(first, value);
      last = Math.max(last, value);
    }
  }

  const span = last - first;

  return order.map((value) => (span > 0 ? Math.min(1, Math.max(0, (value - first) / span)) : 0));
};

export interface ScanOptions {
  readonly maxPoints?: number;
  readonly pointsPerSquareMetre?: number;
}

export const scanFromVenue = (
  map: VenueMap,
  geometry: Geometry,
  options: ScanOptions = {},
): Scan => {
  const settings = { maxPoints: 1_500_000, pointsPerSquareMetre: 30_000, ...options };
  const positions = transformed(geometry.positions, geometryOf(map).transform);
  const keyframes = new Float32Array(map.keyframes.flatMap((keyframe) => [...keyframe.position]));

  const samples =
    geometry.triangles === undefined
      ? samplePoints(geometry, positions, settings)
      : sampleSurface(geometry, positions, geometry.triangles, settings);

  const nearest = nearestKeyframeIndex(keyframes);

  const order =
    samples.seen ??
    Float32Array.from({ length: samples.count }, (_, index) =>
      nearest(samples.positions[index * 3] ?? 0, samples.positions[index * 3 + 1] ?? 0),
    );

  const isTime = geometry.seen?.isTime ?? false;

  return {
    bounds: map.bounds,
    colours: samples.colours,
    count: samples.count,
    edges: map.edges.map((edge) => ({ from: edge.from, metres: edge.metres, to: edge.to })),
    hasColour: geometry.colours !== undefined,
    keyframeForward: new Float32Array(
      map.keyframes.flatMap((keyframe) => forwardOf(keyframe.rotation)),
    ),
    keyframeImages: map.keyframes.map((keyframe) => keyframe.image),
    keyframes,
    places: map.places.map((place) => {
      const at = map.keyframes[place.keyframe]?.position ?? [0, 0, 0];

      return {
        facing: place.facing,
        id: place.id,
        keyframe: place.keyframe,
        label: place.label,
        position: [at[0], at[1], 0],
      };
    }),
    positions: samples.positions,
    seenAt: normalizeSeen(order, isTime ? undefined : map.keyframes.length - 1),
    source: { format: geometry.format, surface: geometry.triangles !== undefined },
  };
};

export const scanProblems = (map: VenueMap, geometry: Geometry) => {
  const problems: string[] = [];

  if (geometry.count === 0) {
    return ["the geometry has no vertices"];
  }

  if (
    geometry.seen !== undefined &&
    !geometry.seen.isTime &&
    geometry.seen.values.some((value) => value >= map.keyframes.length)
  ) {
    problems.push(`a vertex keyframe value is not below ${String(map.keyframes.length)}`);
  }

  const scan = scanFromVenue(map, geometry, { maxPoints: 200_000, pointsPerSquareMetre: 2000 });
  const { max, min } = map.bounds;
  const margin = 1;
  let outside = 0;

  for (let index = 0; index < scan.count; index += 1) {
    for (let axis = 0; axis < 3; axis += 1) {
      const value = scan.positions[index * 3 + axis] ?? 0;

      if (value < (min[axis] ?? 0) - margin || value > (max[axis] ?? 0) + margin) {
        outside += 1;
        break;
      }
    }
  }

  if (scan.count > 0 && outside / scan.count > 0.05) {
    problems.push(
      `${String(Math.round((outside / scan.count) * 100))}% of the points are outside bounds. Put the geometry in the floor frame (z up; GLB is y up as glTF says), or set geometry.transform`,
    );
  }

  return problems;
};
