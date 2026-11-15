import { contractVersion } from "#/domain/venue.ts";
import type { Edge, Keyframe, Place, VenueMap } from "#/domain/venue.ts";

interface Point {
  readonly b: number;
  readonly g: number;
  readonly keyframe: number;
  readonly r: number;
  readonly x: number;
  readonly y: number;
  readonly z: number;
}

interface Booth {
  readonly colour: readonly [number, number, number];
  readonly h: number;
  readonly x: number;
  readonly y: number;
  readonly z: number;
}

const width = 32;

const depth = 20;

const wallHeight = 4;

const eyeHeight = 1.6;

const spacing = 0.5;

const randomFrom = (seed: number) => {
  let state = seed;

  return () => {
    state = (state * 1_664_525 + 1_013_904_223) % 4_294_967_296;

    return state / 4_294_967_296;
  };
};

const corners: readonly (readonly [number, number])[] = [
  [3, 3],
  [29, 3],
  [29, 10],
  [16, 10],
  [16, 17],
  [3, 17],
  [3, 10],
  [16, 10],
  [16, 3],
];

const walkPath = () => {
  const points: [number, number][] = [];

  for (let index = 0; index < corners.length - 1; index += 1) {
    const [ax, ay] = corners[index] ?? [0, 0];
    const [bx, by] = corners[index + 1] ?? [0, 0];
    const steps = Math.max(1, Math.round(Math.hypot(bx - ax, by - ay) / spacing));

    for (let step = 0; step < steps; step += 1) {
      points.push([ax + ((bx - ax) * step) / steps, ay + ((by - ay) * step) / steps]);
    }
  }

  points.push([...(corners.at(-1) ?? [0, 0])]);

  return points;
};

const yawQuaternion = (heading: number): Keyframe["rotation"] => {
  const forward = [Math.cos(heading), Math.sin(heading), 0];
  const right = [Math.sin(heading), -Math.cos(heading), 0];
  const down = [0, 0, -1];

  const m = [
    [right[0] ?? 0, down[0] ?? 0, forward[0] ?? 0],
    [right[1] ?? 0, down[1] ?? 0, forward[1] ?? 0],
    [right[2] ?? 0, down[2] ?? 0, forward[2] ?? 0],
  ];

  const at = (row: number, column: number) => m[row]?.[column] ?? 0;
  const trace = at(0, 0) + at(1, 1) + at(2, 2);

  if (trace > 0) {
    const s = Math.sqrt(trace + 1) * 2;

    return [(at(2, 1) - at(1, 2)) / s, (at(0, 2) - at(2, 0)) / s, (at(1, 0) - at(0, 1)) / s, s / 4];
  }

  if (at(0, 0) > at(1, 1) && at(0, 0) > at(2, 2)) {
    const s = Math.sqrt(1 + at(0, 0) - at(1, 1) - at(2, 2)) * 2;

    return [s / 4, (at(0, 1) + at(1, 0)) / s, (at(0, 2) + at(2, 0)) / s, (at(2, 1) - at(1, 2)) / s];
  }

  if (at(1, 1) > at(2, 2)) {
    const s = Math.sqrt(1 + at(1, 1) - at(0, 0) - at(2, 2)) * 2;

    return [(at(0, 1) + at(1, 0)) / s, s / 4, (at(1, 2) + at(2, 1)) / s, (at(0, 2) - at(2, 0)) / s];
  }

  const s = Math.sqrt(1 + at(2, 2) - at(0, 0) - at(1, 1)) * 2;

  return [(at(0, 2) + at(2, 0)) / s, (at(1, 2) + at(2, 1)) / s, s / 4, (at(1, 0) - at(0, 1)) / s];
};

const booths: readonly Booth[] = [
  { colour: [220, 70, 60], h: 2.2, x: 24, y: 6.5, z: 0 },
  { colour: [60, 130, 220], h: 1.2, x: 9, y: 6.5, z: 0 },
  { colour: [240, 180, 40], h: 2.5, x: 22, y: 14, z: 0 },
  { colour: [120, 200, 120], h: 1.1, x: 9, y: 13.5, z: 0 },
  { colour: [180, 90, 200], h: 3, x: 29.5, y: 17.5, z: 0 },
];

const trussHeight = 4.6;

const sightMetres = 7;

type Colour = readonly [number, number, number];

const firstSeenBy = (keyframes: readonly Keyframe[]) => (x: number, y: number) => {
  let best = 0;
  let bestDistance = Infinity;

  for (const keyframe of keyframes) {
    const distance = Math.hypot(keyframe.position[0] - x, keyframe.position[1] - y);

    if (distance < sightMetres) {
      return keyframe.id;
    }

    if (distance < bestDistance) {
      best = keyframe.id;
      bestDistance = distance;
    }
  }

  return best;
};

const nearestKeyframe = (keyframes: readonly Keyframe[], x: number, y: number) => {
  let best = 0;
  let bestDistance = Infinity;

  for (const keyframe of keyframes) {
    const distance = Math.hypot(keyframe.position[0] - x, keyframe.position[1] - y);

    if (distance < bestDistance) {
      best = keyframe.id;
      bestDistance = distance;
    }
  }

  return best;
};

const inDoor = (along: number, z: number, doors: readonly (readonly [number, number])[]) =>
  doors.some(([from, to]) => along > from && along < to && z < 2.4);

const cloudPoints = (keyframes: readonly Keyframe[]) => {
  const random = randomFrom(7);
  const seenBy = firstSeenBy(keyframes);
  const points: Point[] = [];

  const add = (x: number, y: number, z: number, colour: Colour) => {
    const shade = 0.85 + random() * 0.3;

    points.push({
      b: Math.min(255, Math.round(colour[2] * shade)),
      g: Math.min(255, Math.round(colour[1] * shade)),
      keyframe: seenBy(x, y),
      r: Math.min(255, Math.round(colour[0] * shade)),
      x,
      y,
      z,
    });
  };

  const segment = (
    from: readonly [number, number, number],
    to: readonly [number, number, number],
    count: number,
    colour: Colour,
  ) => {
    for (let index = 0; index < count; index += 1) {
      const along = random();
      const jitter = () => (random() - 0.5) * 0.04;

      add(
        from[0] + (to[0] - from[0]) * along + jitter(),
        from[1] + (to[1] - from[1]) * along + jitter(),
        from[2] + (to[2] - from[2]) * along + jitter(),
        colour,
      );
    }
  };

  const box = (
    centre: readonly [number, number],
    half: readonly [number, number],
    height: number,
    count: number,
    colour: Colour,
  ) => {
    const front = half[0] * height;
    const top = half[0] * half[1] * 2;
    const total = top + front * 2 + half[1] * height * 2;

    for (let index = 0; index < count; index += 1) {
      const pickArea = random() * total;
      const u = random() * 2 - 1;
      const z = random() * height;

      if (pickArea < top) {
        add(centre[0] + u * half[0], centre[1] + (random() * 2 - 1) * half[1], height, colour);
      } else if (pickArea < top + front * 2) {
        add(centre[0] + u * half[0], centre[1] + (random() < 0.5 ? -half[1] : half[1]), z, colour);
      } else {
        add(centre[0] + (random() < 0.5 ? -half[0] : half[0]), centre[1] + u * half[1], z, colour);
      }
    }
  };

  const cylinder = (
    centre: readonly [number, number],
    radius: number,
    from: number,
    to: number,
    count: number,
    colour: Colour,
  ) => {
    for (let index = 0; index < count; index += 1) {
      const angle = random() * Math.PI * 2;

      add(
        centre[0] + Math.cos(angle) * radius,
        centre[1] + Math.sin(angle) * radius,
        from + random() * (to - from),
        colour,
      );
    }
  };

  for (let index = 0; index < 90_000; index += 1) {
    const x = random() * width;
    const y = random() * depth;
    const seam = Math.min(x % 2, y % 2) < 0.04;

    add(x, y, random() * 0.015, seam ? [110, 114, 126] : [70, 72, 80]);
  }

  const walls: readonly {
    readonly doors: readonly (readonly [number, number])[];
    readonly length: number;
    readonly point: (along: number) => readonly [number, number];
    readonly windows: boolean;
  }[] = [
    { doors: [[1.8, 4.2]], length: width, point: (along) => [along, 0], windows: false },
    { doors: [], length: width, point: (along) => [along, depth], windows: true },
    { doors: [[10.8, 13.2]], length: depth, point: (along) => [0, along], windows: false },
    { doors: [[15, 17]], length: depth, point: (along) => [width, along], windows: false },
  ];

  for (const wall of walls) {
    const count = Math.round(wall.length * 1300);

    for (let index = 0; index < count; index += 1) {
      const along = random() * wall.length;
      const z = random() * wallHeight;
      const window = wall.windows && z > 1.4 && z < 3.2 && along % 4 > 0.6 && along % 4 < 3.4;

      if (!window && !inDoor(along, z, wall.doors)) {
        const [x, y] = wall.point(along);

        add(x, y, z, z > 3.2 ? [200, 200, 210] : [140, 145, 160]);
      }
    }

    for (const [from, to] of wall.doors) {
      const [ax, ay] = wall.point(from);
      const [bx, by] = wall.point(to);

      segment([ax, ay, 0], [ax, ay, 2.4], 400, [240, 240, 250]);
      segment([bx, by, 0], [bx, by, 2.4], 400, [240, 240, 250]);
      segment([ax, ay, 2.4], [bx, by, 2.4], 500, [240, 240, 250]);
    }
  }

  for (let y = 2; y < depth; y += 4) {
    segment([0, y, trussHeight], [width, y, trussHeight], 2600, [170, 175, 190]);
    segment([0, y, trussHeight - 0.5], [width, y, trussHeight - 0.5], 2600, [170, 175, 190]);

    for (let x = 0; x < width; x += 1) {
      segment([x, y, trussHeight - 0.5], [x + 1, y, trussHeight], 90, [150, 155, 170]);
    }
  }

  for (const pillar of [
    [12, 8],
    [20, 8],
    [12, 12],
    [20, 12],
  ] as const) {
    cylinder(pillar, 0.3, 0, trussHeight, 3500, [160, 165, 180]);
  }

  for (const booth of booths) {
    box([booth.x, booth.y - 0.4], [1.5, 0.45], 1.05, 4500, booth.colour);
    box([booth.x, booth.y + 0.9], [1.6, 0.06], booth.h, 4500, booth.colour);
    segment(
      [booth.x - 1.6, booth.y + 0.85, booth.h + 0.4],
      [booth.x + 1.6, booth.y + 0.85, booth.h + 0.4],
      1500,
      [250, 250, 255],
    );
  }

  box([31, 10], [1, 3.5], 0.6, 9000, [110, 100, 140]);
  box([29.8, 10], [0.2, 1.5], 0.3, 1500, [110, 100, 140]);

  for (let index = 0; index < 4; index += 1) {
    cylinder([30.5 + index * 0.4, 6.8], 0.04, 0.6, 3.6, 500, [230, 230, 240]);
    cylinder([30.5 + index * 0.4, 13.2], 0.04, 0.6, 3.6, 500, [230, 230, 240]);
  }

  for (let index = 0; index < 6; index += 1) {
    const centre = [5 + index * 1.8, 18.9] as const;

    cylinder(centre, 0.45, 0.74, 0.76, 900, [200, 160, 110]);
    cylinder(centre, 0.05, 0, 0.74, 200, [200, 160, 110]);

    for (const side of [-0.7, 0.7]) {
      box([centre[0] + side, centre[1]], [0.2, 0.2], 0.45, 300, [150, 120, 90]);
    }
  }

  return points;
};

export const plyBytes = (points: readonly Point[]) => {
  const header = [
    "ply",
    "format binary_little_endian 1.0",
    `element vertex ${String(points.length)}`,
    "property float x",
    "property float y",
    "property float z",
    "property uchar red",
    "property uchar green",
    "property uchar blue",
    "property uint keyframe",
    "end_header",
    "",
  ].join("\n");

  const head = new TextEncoder().encode(header);
  const stride = 19;
  const bytes = new Uint8Array(head.length + points.length * stride);
  const view = new DataView(bytes.buffer);

  bytes.set(head, 0);

  for (const [index, point] of points.entries()) {
    const at = head.length + index * stride;

    view.setFloat32(at, point.x, true);
    view.setFloat32(at + 4, point.y, true);
    view.setFloat32(at + 8, point.z, true);
    view.setUint8(at + 12, point.r);
    view.setUint8(at + 13, point.g);
    view.setUint8(at + 14, point.b);
    view.setUint32(at + 15, point.keyframe, true);
  }

  return bytes;
};

const placeAt = (
  keyframes: readonly Keyframe[],
  place: Omit<Place, "keyframe"> & { readonly x: number; readonly y: number },
): Place => ({
  hazards: place.hazards,
  id: place.id,
  keyframe: nearestKeyframe(keyframes, place.x, place.y),
  label: place.label,
  signs: place.signs,
});

export const stubVenue = () => {
  const path = walkPath();

  const keyframes: Keyframe[] = path.map(([x, y], id) => {
    const [nx, ny] = path[Math.min(id + 1, path.length - 1)] ?? [x, y];
    const [px, py] = path[Math.max(id - 1, 0)] ?? [x, y];
    const heading = Math.atan2(ny - py, nx - px);

    return {
      heading,
      id,
      image: null,
      position: [x, y, eyeHeight],
      rotation: yawQuaternion(heading),
      t: id * 0.7,
    };
  });

  const walkEdges: Edge[] = keyframes.slice(1).map((keyframe, index) => ({
    from: index,
    kind: "walk",
    metres: Math.hypot(
      keyframe.position[0] - (keyframes[index]?.position[0] ?? 0),
      keyframe.position[1] - (keyframes[index]?.position[1] ?? 0),
    ),
    to: keyframe.id,
  }));

  const crossingEdges: Edge[] = keyframes.flatMap((a) =>
    keyframes.flatMap((b): Edge[] => {
      const metres = Math.hypot(a.position[0] - b.position[0], a.position[1] - b.position[1]);

      return b.id > a.id + 10 && metres < 0.8
        ? [{ from: a.id, kind: "crossing", metres, to: b.id }]
        : [];
    }),
  );

  const points = cloudPoints(keyframes);

  const places: Place[] = [
    placeAt(keyframes, {
      hazards: ["door"],
      id: "entrance",
      label: "Entrance",
      signs: ["Welcome"],
      x: 3,
      y: 3,
    }),
    placeAt(keyframes, {
      hazards: [],
      id: "meta-booth",
      label: "Meta booth",
      signs: ["Meta"],
      x: 24,
      y: 3,
    }),
    placeAt(keyframes, {
      hazards: ["step"],
      id: "stage",
      label: "Stage",
      signs: ["Main stage"],
      x: 29,
      y: 10,
    }),
    placeAt(keyframes, {
      hazards: [],
      id: "coffee",
      label: "Coffee",
      signs: ["Cafe"],
      x: 9,
      y: 17,
    }),
    placeAt(keyframes, {
      hazards: ["door"],
      id: "toilets",
      label: "Toilets",
      signs: ["WC"],
      x: 3,
      y: 12,
    }),
  ];

  const map: VenueMap = {
    bounds: { max: [width, depth, trussHeight], min: [0, 0, 0] },
    geometry: { file: "cloud.ply" },
    createdAt: new Date(0).toISOString(),
    edges: [...walkEdges, ...crossingEdges],
    hazards: places.flatMap((place) =>
      place.hazards.map((hazard) => ({ hazard, keyframe: place.keyframe })),
    ),
    id: "stub",
    keyframes,
    name: "Stub venue",
    places,
    source: { device: "none", reconstruction: "stub", walk: "synthetic" },
    version: contractVersion,
  };

  return { map, ply: plyBytes(points) };
};
