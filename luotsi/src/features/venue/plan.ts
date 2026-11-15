import { searchRoute } from "#/domain/route.ts";
import type { Scan } from "#/domain/scan.ts";

import { demo } from "./demo.ts";
import { at, between, blend, clamp, flatUnit, mix, noise, tripleAt } from "./maths.ts";
import type { Triple } from "./maths.ts";

export interface Scale {
  readonly aimed: boolean;
  readonly centre: Triple;
  readonly density: number;
  readonly frustum: number;
  readonly height: number;
  readonly radius: number;
  readonly reach: number;
  readonly side: number;
  readonly spacing: number;
}

export interface Level {
  readonly ceiling: number;
  readonly z: number;
}

export interface Floors {
  readonly eye: number;
  readonly levels: readonly Level[];
  readonly top: number;
}

export interface Path {
  readonly lengths: readonly number[];
  readonly metres: number;
  readonly points: readonly Triple[];
}

export interface Visit {
  readonly keyframe: number;
  readonly metres: number;
}

export interface Plan {
  readonly aim: Triple;
  readonly goal: number;
  readonly high: number;
  readonly label: string;
  readonly low: number;
  readonly origin: Triple;
  readonly path: Path;
  readonly placeId: string | undefined;
  readonly route: readonly number[];
  readonly seat: readonly [number, number] | undefined;
  readonly span: number;
  readonly start: number;
  readonly startLabel: string;
  readonly target: Triple;
  readonly visited: readonly Visit[];
}

export interface WalkPlace {
  readonly id: string;
  readonly label: string;
  readonly order: number;
  readonly position: Triple;
}

export interface Walker {
  readonly from: Triple;
  readonly pace: number;
  readonly phase: number;
  readonly to: Triple;
}

export interface Crossing {
  readonly from: Triple;
  readonly metres: number;
  readonly to: Triple;
}

export interface Crowd {
  readonly crossing: Crossing | undefined;
  readonly walkers: readonly Walker[];
}

export interface DotLine {
  readonly along: Float32Array;
  readonly positions: Float32Array;
}

export interface Graph {
  readonly edges: DotLine;
  readonly nodes: DotLine;
}

const medianOf = (values: readonly number[], fallback: number) => {
  const sorted = values.toSorted((a, b) => a - b);

  return sorted[Math.floor(sorted.length / 2)] ?? fallback;
};

const reachOf = (scan: Scan, fallback: number) => {
  const keyframes = scan.keyframes.length / 3;
  const stride = Math.max(1, Math.floor(scan.count / 4000));
  const distances: number[] = [];

  if (keyframes === 0) {
    return fallback;
  }

  for (let index = 0; index < scan.count; index += stride) {
    const keyframe = Math.round(at(scan.seenAt, index) * (keyframes - 1));

    distances.push(between(tripleAt(scan.positions, index), tripleAt(scan.keyframes, keyframe)));
  }

  return medianOf(distances, fallback);
};

const densityOf = (scan: Scan, radius: number) => {
  const cell = Math.max(0.02, radius / 36);
  const stride = Math.max(1, Math.floor(scan.count / 240_000));
  const occupied = new Set<number>();

  for (let index = 0; index < scan.count; index += stride) {
    const [x, y, z] = tripleAt(scan.positions, index);

    occupied.add(
      Math.floor(x / cell) * 73_856_093 +
        Math.floor(y / cell) * 19_349_663 +
        Math.floor(z / cell) * 83_492_791,
    );
  }

  const area = Math.max(cell * cell, (occupied.size * cell * cell) / 1.3);

  return scan.count / area;
};

const sideOf = (scan: Scan, low: Triple, high: Triple) => {
  const keyframes = scan.keyframeForward.length / 3;
  let x = 0;
  let y = 0;

  for (let index = 0; index < keyframes; index += 1) {
    x += at(scan.keyframeForward, index * 3);
    y += at(scan.keyframeForward, index * 3 + 1);
  }

  const agreement = keyframes > 0 ? Math.hypot(x, y) / keyframes : 0;

  if (agreement > 0.3 && agreement < 0.97) {
    return { aimed: true, side: Math.atan2(-y, -x) };
  }

  return { aimed: false, side: high[0] - low[0] >= high[1] - low[1] ? -Math.PI / 2 : Math.PI };
};

export const scaleOf = (scan: Scan): Scale => {
  const low: Triple = [scan.bounds.min[0] ?? 0, scan.bounds.min[1] ?? 0, scan.bounds.min[2] ?? 0];
  const high: Triple = [scan.bounds.max[0] ?? 1, scan.bounds.max[1] ?? 1, scan.bounds.max[2] ?? 1];
  const radius = Math.max(0.5, Math.hypot(high[0] - low[0], high[1] - low[1]) / 2);
  const height = Math.max(0.5, high[2] - low[2]);
  const reach = clamp(reachOf(scan, radius * 0.6), radius * 0.15, radius * 1.2);
  const density = densityOf(scan, radius);

  return {
    ...sideOf(scan, low, high),
    centre: [(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]],
    density,
    frustum: Math.min(reach * 0.13, 0.7),
    height,
    radius,
    reach,
    spacing: 1 / Math.sqrt(density),
  };
};

const eyeLevels = (scan: Scan) => {
  const bin = 0.25;
  const tally = new Map<number, number>();

  for (let index = 2; index < scan.keyframes.length; index += 3) {
    const key = Math.round(at(scan.keyframes, index) / bin);

    tally.set(key, (tally.get(key) ?? 0) + 1);
  }

  const most = Math.max(1, ...tally.values());

  const strong = [...tally.entries()]
    .filter(([, count]) => count >= most * 0.08)
    .toSorted((a, b) => a[0] - b[0]);

  const groups: { total: number; weight: number }[] = [];
  let last = -Infinity;

  for (const [key, count] of strong) {
    const z = key * bin;
    const open = groups.at(-1);

    if (open !== undefined && z - last < 1.5) {
      open.total += z * count;
      open.weight += count;
    } else {
      groups.push({ total: z * count, weight: count });
    }

    last = z;
  }

  return groups.map((group) => group.total / group.weight);
};

const surfacesUnder = (scan: Scan, eyes: readonly number[]) => {
  const bin = 0.1;
  const tally = new Map<number, { count: number; total: number }>();
  const stride = Math.max(1, Math.floor(scan.count / 200_000));

  for (let index = 0; index < scan.count; index += stride) {
    const z = at(scan.positions, index * 3 + 2);
    const key = Math.floor(z / bin);
    const slot = tally.get(key) ?? { count: 0, total: 0 };

    slot.count += 1;
    slot.total += z;
    tally.set(key, slot);
  }

  const layers = [...tally.entries()]
    .map(([key, slot]) => ({ count: slot.count, z: slot.total / slot.count, zone: key * bin }))
    .toSorted((one, other) => one.zone - other.zone);

  return eyes.map((eye) => {
    const below = layers.filter((layer) => layer.zone > eye - 2.3 && layer.zone < eye - 0.4);
    const most = Math.max(0, ...below.map((layer) => layer.count));

    return below.find((layer) => layer.count >= most * 0.4)?.z ?? eye - 1.6;
  });
};

export const floorsOf = (scan: Scan): Floors => {
  const eyes = eyeLevels(scan);
  const surfaces = surfacesUnder(scan, eyes);
  const top = (scan.bounds.max[2] ?? 0) + 1;
  const gaps = surfaces.slice(1).map((z, index) => z - (surfaces[index] ?? z));
  const storey = gaps.length > 0 ? Math.min(...gaps) : top;

  const levels = surfaces.map((z, index) => {
    const next = surfaces[index + 1];

    return { ceiling: next === undefined ? Math.min(top, z + storey * 0.92) : next - 0.4, z };
  });

  if (levels.length === 0) {
    return { eye: 1.6, levels: [{ ceiling: top, z: scan.bounds.min[2] ?? 0 }], top };
  }

  return {
    eye: medianOf(
      eyes.map((eye, index) => eye - (surfaces[index] ?? eye - 1.6)),
      1.6,
    ),
    levels,
    top,
  };
};

export const footOf = (scan: Scan, floors: Floors, keyframe: number): Triple => {
  const [x, y, z] = tripleAt(scan.keyframes, keyframe);
  const foot = z - floors.eye;
  const level = floors.levels.find((candidate) => Math.abs(candidate.z - foot) < 0.5);

  return [x, y, level?.z ?? foot];
};

export const feetOf = (scan: Scan, floors: Floors): readonly Triple[] =>
  Array.from({ length: scan.keyframes.length / 3 }, (_, keyframe) =>
    footOf(scan, floors, keyframe),
  );

export const levelAt = (floors: Floors, z: number): Level => {
  let best: Level = floors.levels[0] ?? { ceiling: floors.top, z };

  for (const level of floors.levels) {
    if (Math.abs(level.z - z) < Math.abs(best.z - z)) {
      best = level;
    }
  }

  return best;
};

export const pathOf = (points: readonly Triple[]): Path => {
  const lengths = points.map(() => 0);

  for (let index = 1; index < points.length; index += 1) {
    const from = points[index - 1];
    const to = points[index];

    lengths[index] =
      (lengths[index - 1] ?? 0) + (from === undefined || to === undefined ? 0 : between(from, to));
  }

  return { lengths, metres: lengths.at(-1) ?? 0, points };
};

const origin: Triple = [0, 0, 0];

export const pointAt = (path: Path, metres: number): Triple => {
  const [first] = path.points;
  const last = path.points.at(-1);

  if (first === undefined || last === undefined || metres <= 0) {
    return first ?? origin;
  }

  if (metres >= path.metres) {
    return last;
  }

  let low = 0;
  let high = path.lengths.length - 1;

  while (high - low > 1) {
    const middle = Math.floor((low + high) / 2);

    if ((path.lengths[middle] ?? 0) <= metres) {
      low = middle;
    } else {
      high = middle;
    }
  }

  const from = path.lengths[low] ?? 0;
  const to = path.lengths[high] ?? from;

  return blend(
    path.points[low] ?? first,
    path.points[high] ?? last,
    to > from ? (metres - from) / (to - from) : 0,
  );
};

interface Nearest {
  readonly distance: number;
  readonly metres: number;
}

export const nearestOn = (path: Path, point: Triple): Nearest => {
  let distance = Infinity;
  let metres = 0;

  for (let index = 1; index < path.points.length; index += 1) {
    const from = path.points[index - 1] ?? origin;
    const to = path.points[index] ?? from;
    const length = between(from, to);

    const part =
      length > 0
        ? clamp(
            ((point[0] - from[0]) * (to[0] - from[0]) +
              (point[1] - from[1]) * (to[1] - from[1]) +
              (point[2] - from[2]) * (to[2] - from[2])) /
              (length * length),
            0,
            1,
          )
        : 0;

    const off = between(point, blend(from, to, part));

    if (off < distance) {
      distance = off;
      metres = (path.lengths[index - 1] ?? 0) + length * part;
    }
  }

  return { distance, metres };
};

const cornersOf = (points: readonly Triple[], tolerance: number) => {
  const keep = new Set([0, points.length - 1]);
  const open: (readonly [number, number])[] = [[0, points.length - 1]];

  for (let span = open.pop(); span !== undefined; span = open.pop()) {
    const [from, to] = span;
    const chord = pathOf([points[from] ?? origin, points[to] ?? origin]);
    let worst = -1;
    let off = tolerance;

    for (let index = from + 1; index < to; index += 1) {
      const { distance } = nearestOn(chord, points[index] ?? origin);

      if (distance > off) {
        off = distance;
        worst = index;
      }
    }

    if (worst > 0) {
      keep.add(worst);
      open.push([from, worst], [worst, to]);
    }
  }

  return [...keep].toSorted((a, b) => a - b).map((index) => points[index] ?? origin);
};

const bend = 6;

const rounded = (points: readonly Triple[], radius: number): readonly Triple[] => {
  const [first] = points;
  const last = points.at(-1);

  if (first === undefined || last === undefined || points.length < 3) {
    return points;
  }

  const out: Triple[] = [first];

  for (let index = 1; index < points.length - 1; index += 1) {
    const before = points[index - 1] ?? first;
    const corner = points[index] ?? first;
    const after = points[index + 1] ?? last;
    const into = between(before, corner);
    const away = between(corner, after);
    const cut = Math.min(radius, into / 2, away / 2);
    const from = blend(corner, before, into > 0 ? cut / into : 0);
    const to = blend(corner, after, away > 0 ? cut / away : 0);

    for (let step = 0; step <= bend; step += 1) {
      const part = step / bend;

      out.push(blend(blend(from, corner, part), blend(corner, to, part), part));
    }
  }

  out.push(last);

  return out;
};

export const routePath = (scan: Scan, floors: Floors, route: readonly number[]): Path =>
  pathOf(
    rounded(
      cornersOf(
        route.map((keyframe) => footOf(scan, floors, keyframe)),
        0.45,
      ),
      1.1,
    ),
  );

export const metresText = (metres: number) => {
  if (metres < 2.95) {
    return `${Math.max(0.1, metres).toFixed(1)} metres`;
  }

  return `${String(Math.round(metres))} metres`;
};

const aimOf = (scan: Scan, target: Triple, path: Path): Triple => {
  const before = pointAt(path, path.metres - 1.5);
  const [ahead, aside] = flatUnit(target[0] - before[0], target[1] - before[1], [1, 0]);
  let x = 0;
  let y = 0;
  let found = 0;

  for (let index = 0; index < scan.count; index += 1) {
    const dx = at(scan.positions, index * 3) - target[0];
    const dy = at(scan.positions, index * 3 + 1) - target[1];
    const dz = at(scan.positions, index * 3 + 2) - target[2];

    if (dz > 1.85 && dz < 2.6 && dx * dx + dy * dy < 6.5) {
      x += dx;
      y += dy;
      found += 1;
    }
  }

  const reach = found > 30 ? Math.hypot(x, y) / found : 0;

  if (reach < 0.25) {
    return [target[0] + ahead * 1.2, target[1] + aside * 1.2, target[2] + 1.2];
  }

  const [towardsX, towardsY] = flatUnit(x, y, [ahead, aside]);

  return [target[0] + towardsX * 1.1, target[1] + towardsY * 1.1, target[2] + 1.25];
};

export const planOf = (scan: Scan, floors: Floors, key: string | undefined): Plan => {
  const keyframes = Math.max(1, scan.keyframes.length / 3);
  const startId = demo.starts.get(key ?? demo.route) ?? demo.starts.get(demo.route);

  const place =
    scan.places.find((candidate) => candidate.id === demo.destination) ?? scan.places.at(-1);

  const from =
    scan.places.find((candidate) => candidate.id === startId) ??
    scan.places.find((candidate) => candidate.id !== place?.id);

  const start = clamp(from?.keyframe ?? 0, 0, keyframes - 1);
  const goal = clamp(place?.keyframe ?? keyframes - 1, 0, keyframes - 1);
  const search = searchRoute(scan.edges, keyframes, start, goal);
  const route = search.route.length > 1 ? search.route : [start, goal];
  const path = routePath(scan, floors, route);
  const heights = path.points.map((point) => point[2]);
  const target = footOf(scan, floors, goal);

  return {
    aim: aimOf(scan, target, path),
    goal,
    high: Math.max(...heights),
    label: place?.label ?? "destination",
    low: Math.min(...heights),
    origin: footOf(scan, floors, start),
    path,
    placeId: place?.id,
    route,
    seat: from?.facing === undefined ? undefined : [Math.cos(from.facing), Math.sin(from.facing)],
    span: Math.max(0.5, search.visited.at(-1)?.metres ?? path.metres),
    start,
    startLabel: from?.label ?? "start",
    target,
    visited: search.visited,
  };
};

export const placesOf = (scan: Scan, floors: Floors): readonly WalkPlace[] =>
  scan.places.map((place, order) => ({
    id: place.id,
    label: place.label,
    order,
    position: footOf(scan, floors, place.keyframe),
  }));

export const routeDots = (path: Path, spacing: number, lift: number): DotLine => {
  const total = path.points.length < 2 ? 0 : Math.max(2, Math.floor(path.metres / spacing) + 1);
  const positions = new Float32Array(total * 3);
  const along = new Float32Array(total);

  for (let index = 0; index < total; index += 1) {
    const metres = (index / (total - 1)) * path.metres;
    const [x, y, z] = pointAt(path, metres);

    positions.set([x, y, z + lift], index * 3);
    along[index] = metres;
  }

  return { along, positions };
};

const unreached = 1_000_000;

const shownEdges = (scan: Scan, keyframes: number) => {
  if (scan.edges.length <= keyframes * 5) {
    return scan.edges;
  }

  const nearest: { metres: number; to: number }[][] = Array.from({ length: keyframes }, () => []);

  for (const edge of scan.edges) {
    nearest[edge.from]?.push({ metres: edge.metres, to: edge.to });
  }

  const close = nearest.map(
    (list) =>
      new Set(
        list
          .toSorted((a, b) => a.metres - b.metres)
          .slice(0, 3)
          .map((edge) => edge.to),
      ),
  );

  return scan.edges.filter(
    (edge) => Math.abs(edge.from - edge.to) === 1 || close[edge.from]?.has(edge.to) === true,
  );
};

export const graphOf = (scan: Scan, feet: readonly Triple[], plan: Plan, lift: number): Graph => {
  const keyframes = feet.length;
  const metres = new Float32Array(keyframes).fill(unreached);
  const shown = shownEdges(scan, keyframes);
  const nodes = new Float32Array(keyframes * 3);
  const edges = new Float32Array(shown.length * 6);
  const along = new Float32Array(shown.length * 2);

  for (const visit of plan.visited) {
    metres[visit.keyframe] = visit.metres;
  }

  for (const [index, [x, y, z]] of feet.entries()) {
    nodes.set([x, y, z + lift], index * 3);
  }

  for (const [index, edge] of shown.entries()) {
    edges.set(tripleAt(nodes, edge.from), index * 6);
    edges.set(tripleAt(nodes, edge.to), index * 6 + 3);
    along[index * 2] = at(metres, edge.from);
    along[index * 2 + 1] = at(metres, edge.to);
  }

  return { edges: { along, positions: edges }, nodes: { along: metres, positions: nodes } };
};

export const visitedAt = (plan: Plan, front: number) => {
  let low = 0;
  let high = plan.visited.length;

  while (low < high) {
    const middle = Math.floor((low + high) / 2);

    if ((plan.visited[middle]?.metres ?? Infinity) <= front) {
      low = middle + 1;
    } else {
      high = middle;
    }
  }

  return low;
};

interface Hop {
  readonly to: number;
  readonly x: number;
  readonly y: number;
}

const hopsOf = (scan: Scan, feet: readonly Triple[]) => {
  const hops: Hop[][] = feet.map(() => []);

  for (const edge of scan.edges) {
    const from = feet[edge.from];
    const to = feet[edge.to];

    if (from !== undefined && to !== undefined && Math.abs(from[2] - to[2]) < 0.05) {
      const [x, y] = flatUnit(to[0] - from[0], to[1] - from[1], [1, 0]);

      hops[edge.from]?.push({ to: edge.to, x, y });
      hops[edge.to]?.push({ to: edge.from, x: -x, y: -y });
    }
  }

  return hops;
};

const strideFrom = (
  hops: readonly (readonly Hop[])[],
  from: number,
  [x, y]: readonly [number, number],
  steps: number,
) => {
  let node = from;

  for (let step = 0; step < steps; step += 1) {
    const next = (hops[node] ?? []).find((hop) => hop.x * x + hop.y * y > 0.94);

    if (next === undefined) {
      break;
    }

    node = next.to;
  }

  return node;
};

const crossingOf = (
  feet: readonly Triple[],
  hops: readonly (readonly Hop[])[],
  plan: Plan,
): Crossing | undefined => {
  const last = plan.route.length - 1;
  let first = last;

  while (
    first > 0 &&
    Math.abs((feet[plan.route[first - 1] ?? 0]?.[2] ?? 0) - plan.target[2]) < 0.05
  ) {
    first -= 1;
  }

  let best: Crossing | undefined;
  let reach = 0;

  for (const part of [0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74]) {
    const index = Math.round(mix(first, last, part));
    const node = plan.route[index];
    const before = feet[plan.route[index - 1] ?? -1];
    const after = feet[plan.route[index + 1] ?? -1];
    const here = node === undefined ? undefined : feet[node];

    if (node !== undefined && here !== undefined && before !== undefined && after !== undefined) {
      const [x, y] = flatUnit(after[0] - before[0], after[1] - before[1], [1, 0]);
      const from = feet[strideFrom(hops, node, [-y, x], 4)] ?? here;
      const to = feet[strideFrom(hops, node, [y, -x], 4)] ?? here;
      const clear = Math.min(between(from, here), between(to, here));

      if (clear > reach) {
        reach = clear;
        best = { from, metres: nearestOn(plan.path, here).metres, to };
      }

      if (clear >= 1.4) {
        break;
      }
    }
  }

  return best;
};

const offPath = (path: Path, from: Triple, to: Triple) => {
  let clear = Infinity;

  for (let step = 0; step <= 8; step += 1) {
    clear = Math.min(clear, nearestOn(path, blend(from, to, step / 8)).distance);
  }

  return clear;
};

const walkersOf = (
  feet: readonly Triple[],
  hops: readonly (readonly Hop[])[],
  plan: Plan,
  scale: Scale,
) => {
  const pool = feet.flatMap((foot, node) =>
    Math.abs(foot[2] - plan.target[2]) < 0.05 || Math.abs(foot[2] - plan.origin[2]) < 0.05
      ? [node]
      : [],
  );

  const wanted = clamp(Math.round(scale.radius / 2.6), 1, 14);
  const shortest = Math.min(3, scale.radius * 0.5);
  const walkers: Walker[] = [];

  for (let attempt = 0; attempt < wanted * 60 && walkers.length < wanted; attempt += 1) {
    const node = pool[Math.floor(noise(attempt * 7.13 + 3.1) * pool.length)];
    const here = node === undefined ? undefined : feet[node];
    const options = node === undefined ? [] : (hops[node] ?? []);
    const hop = options[Math.floor(noise(attempt * 3.77 + 9.2) * options.length)];

    if (node !== undefined && here !== undefined && hop !== undefined) {
      const end = strideFrom(hops, node, [hop.x, hop.y], 6 + Math.floor(noise(attempt + 0.5) * 9));
      const there = feet[end] ?? here;

      if (between(here, there) >= shortest && offPath(plan.path, here, there) > 1.3) {
        walkers.push({
          from: here,
          pace: 0.85 + noise(attempt * 1.9 + 4.4) * 0.5,
          phase: noise(attempt * 5.3 + 1.7),
          to: there,
        });
      }
    }
  }

  return walkers;
};

export const crowdOf = (scan: Scan, feet: readonly Triple[], plan: Plan, scale: Scale): Crowd => {
  const hops = hopsOf(scan, feet);

  return { crossing: crossingOf(feet, hops, plan), walkers: walkersOf(feet, hops, plan, scale) };
};
