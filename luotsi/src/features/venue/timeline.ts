import type { Scan } from "#/domain/scan.ts";

import { cameraPath, cameraShot } from "./camera-path.ts";
import type { CameraKey } from "./camera-path.ts";
import { between, blend, clamp, during, flatUnit, mix, radians, smoother } from "./maths.ts";
import type { Triple } from "./maths.ts";
import { levelAt, pointAt } from "./plan.ts";
import type { Crowd, Floors, Level, Plan, Scale } from "./plan.ts";

export type Key = CameraKey;

export interface Leg {
  readonly end: number;
  readonly from: number;
  readonly start: number;
  readonly to: number;
}

export interface Stop {
  readonly at: number;
  readonly metres: number;
  readonly until: number;
}

export interface Timing {
  readonly arrive: number;
  readonly glide: number;
  readonly legs: readonly Leg[];
  readonly reveal: number;
  readonly search: number;
  readonly settle: number;
  readonly stop: Stop | undefined;
  readonly total: number;
}

export type Beat =
  | "arrive"
  | "clear"
  | "establish"
  | "glide"
  | "reveal"
  | "search"
  | "settle"
  | "wait";

export interface Cast {
  readonly crowd: Crowd;
  readonly floors: Floors;
  readonly plan: Plan;
  readonly scale: Scale;
  readonly timing: Timing;
}

export interface Walk {
  at: Triple;
  heading: readonly [number, number];
  shown: number;
  seat: number;
  stride: number;
  swing: number;
}

export interface Moment {
  readonly amber: number;
  readonly beacon: number;
  readonly beat: Beat;
  readonly block: number;
  readonly blockSwing: number;
  readonly cut: number;
  readonly dof: number;
  readonly fade: number;
  readonly front: number;
  readonly ghost: number;
  readonly graph: number;
  readonly labels: number;
  readonly lamp: number;
  readonly clear: number;
  readonly routeGain: number;
  readonly routeHead: number;
  readonly spot: number;
  readonly walk: Walk;
  readonly walked: number;
  readonly wave: number;
}

export type Playhead = { -readonly [Name in keyof Moment]: Moment[Name] } & {
  focus: number;
  rim: number;
  shutter: number;
  time: number;
};

const beats = {
  establish: 5.5,
  hold: 3,
  lead: 4.4,
  reveal: 3,
  search: 3.5,
  settle: 4,
  wait: 2.6,
};

const ramp = 0.22;

const eased = (value: number) => {
  const part = clamp(value, 0, 1);

  if (part < ramp) {
    return (part * part) / (2 * ramp * (1 - ramp));
  }

  if (part > 1 - ramp) {
    return 1 - ((1 - part) * (1 - part)) / (2 * ramp * (1 - ramp));
  }

  return (part - ramp / 2) / (1 - ramp);
};

const paceAt = (part: number) => clamp(Math.min(part, 1 - part) / ramp, 0, 1);

export const timingOf = (plan: Plan, crowd: Crowd): Timing => {
  const settle = beats.establish;
  const search = settle + beats.settle;
  const reveal = search + beats.search;
  const glide = reveal + beats.reveal;
  const begin = glide + beats.lead;
  const { metres } = plan.path;
  const walk = clamp(metres / 4.2, 4.5, 12.5);
  const { crossing } = crowd;

  if (crossing === undefined || crossing.metres < 6 || metres - crossing.metres < 4) {
    const arrive = begin + walk;

    return {
      arrive,
      glide,
      legs: [{ end: metres, from: begin, start: 0, to: arrive }],
      reveal,
      search,
      settle,
      stop: undefined,
      total: arrive + beats.hold,
    };
  }

  const pause = crossing.metres - 1.9;
  const at = begin + Math.max(1.8, (walk * pause) / metres);
  const until = at + beats.wait;
  const arrive = until + Math.max(1.8, (walk * (metres - pause)) / metres);

  return {
    arrive,
    glide,
    legs: [
      { end: pause, from: begin, start: 0, to: at },
      { end: metres, from: until, start: pause, to: arrive },
    ],
    reveal,
    search,
    settle,
    stop: { at, metres: crossing.metres, until },
    total: arrive + beats.hold,
  };
};

interface Stride {
  readonly metres: number;
  readonly moved: number;
  readonly speed: number;
}

const strideAt = (timing: Timing, t: number): Stride => {
  let metres = timing.legs[0]?.start ?? 0;
  let moved = 0;
  let speed = 0;

  for (const leg of timing.legs) {
    if (t >= leg.from) {
      const length = Math.max(0.001, leg.to - leg.from);
      const part = clamp((t - leg.from) / length, 0, 1);

      metres = mix(leg.start, leg.end, eased(part));
      moved += part * length;
      speed = part < 1 ? paceAt(part) : 0;
    }
  }

  return { metres, moved, speed };
};

export const beatAt = (timing: Timing, t: number): Beat => {
  const { stop } = timing;

  if (t < timing.settle) {
    return "establish";
  }

  if (t < timing.search) {
    return "settle";
  }

  if (t < timing.reveal) {
    return "search";
  }

  if (t < timing.glide) {
    return "reveal";
  }

  if (t >= timing.arrive - 0.4) {
    return "arrive";
  }

  if (stop !== undefined && t >= stop.at - 0.7 && t < stop.until - 0.3) {
    return "wait";
  }

  return stop !== undefined && t >= stop.until - 0.3 && t < stop.until + 1.6 ? "clear" : "glide";
};

interface Transit {
  readonly from: number;
  readonly to: number;
}

const transitOf = (plan: Plan): Transit => {
  const { lengths, points } = plan.path;
  const first = points.findIndex((point) => Math.abs(point[2] - plan.origin[2]) > 0.05);
  const last = points.findLastIndex((point) => Math.abs(point[2] - plan.target[2]) > 0.05);

  return first === -1 || last === -1
    ? { from: Infinity, to: -Infinity }
    : { from: lengths[first] ?? 0, to: lengths[last] ?? 0 };
};

const headroom = 1.9;

const ceilingOver = (cast: Cast, transit: Transit, metres: number, z: number) => {
  const { floors, plan } = cast;

  if (metres <= transit.from) {
    return levelAt(floors, plan.origin[2]).ceiling;
  }

  if (metres >= transit.to) {
    return levelAt(floors, plan.target[2]).ceiling;
  }

  const near = metres - transit.from < transit.to - metres ? plan.origin[2] : plan.target[2];
  const inside = clamp(Math.min(metres - transit.from, transit.to - metres) / 1.5, 0, 1);

  return mix(levelAt(floors, near).ceiling, z + headroom, smoother(inside));
};

const headingAt = (plan: Plan, metres: number, facing: number): readonly [number, number] => {
  const before = pointAt(plan.path, metres - 0.6);
  const after = pointAt(plan.path, metres + 0.6);
  const [x, y] = flatUnit(after[0] - before[0], after[1] - before[1], [1, 0]);
  const [ax, ay] = flatUnit(plan.aim[0] - plan.target[0], plan.aim[1] - plan.target[1], [x, y]);

  return flatUnit(mix(x, ax, facing), mix(y, ay, facing), [ax, ay]);
};

const riseSeconds = 1.2;

const seatedHeading = (
  seat: readonly [number, number] | undefined,
  heading: readonly [number, number],
  seated: number,
) =>
  seat === undefined
    ? heading
    : flatUnit(mix(heading[0], seat[0], seated), mix(heading[1], seat[1], seated), heading);

export const momentAt = (cast: Cast, t: number, loops: boolean): Moment => {
  const { floors, plan, scale, timing } = cast;
  const { stop } = timing;
  const stride = strideAt(timing, t);
  const transit = transitOf(plan);
  const at = pointAt(plan.path, stride.metres);
  const searched = clamp((t - timing.search) / (timing.reveal - timing.search), 0, 1);
  const revealed = clamp((t - timing.reveal) / (timing.glide - timing.reveal), 0, 1);
  const gliding = smoother((t - timing.glide) / 2.4);
  const arrived = smoother((t - (timing.arrive - 0.6)) / 1.2);
  const opened = smoother((t - timing.settle) / 3.2);
  const over = mix(floors.top, levelAt(floors, plan.high).ceiling, opened);
  const storeys = plan.high - plan.low > 1;

  const peeled = storeys
    ? smoother((searched - 0.3) / 0.45) * levelAt(floors, plan.low).ceiling +
      (1 - smoother((searched - 0.3) / 0.45)) * over
    : over;

  const ceiling = ceilingOver(cast, transit, stride.metres, at[2]);
  const crossing = stop === undefined ? 0 : clamp((t - (stop.at - 1.6)) / 4.4, 0, 1);
  const begin = timing.legs[0]?.from ?? timing.glide;

  const seated =
    plan.seat === undefined ? 0 : 1 - smoother((t - (begin - riseSeconds - 0.1)) / riseSeconds);

  return {
    amber: stop === undefined ? 0 : during(t, stop.at - 1.1, stop.until - 0.5, 0.45),
    beacon: mix(smoother((searched - 0.8) / 0.2) * 0.75, 1, arrived),
    beat: beatAt(timing, t),
    block: eased(crossing),
    blockSwing: crossing > 0 && crossing < 1 ? paceAt(crossing) : 0,
    clear: gliding,
    cut: mix(over, ceiling, gliding),
    dof: mix(0.86, 1, gliding),
    fade: loops ? smoother((t - (timing.total - 0.55)) / 0.5) : 0,
    front:
      plan.span * 1.06 * clamp(searched / 0.88, 0, 1) + revealed * scale.radius * 1.2 * gliding,
    ghost: mix(peeled, ceiling, gliding),
    graph:
      smoother((t - (timing.search - 0.9)) / 0.9) *
      mix(1, 0.34, smoother(revealed / 0.4)) *
      mix(1, 0.4, gliding),
    labels: smoother((searched - 0.82) / 0.18),
    lamp: smoother((t - (timing.settle + 1.4)) / 1.2),
    routeGain: revealed > 0 ? 1 : 0,
    routeHead: plan.path.metres * smoother(revealed / 0.86) * 1.02,
    spot: smoother((t - (timing.arrive - 1.2)) / 2),
    walk: {
      at,
      heading: seatedHeading(plan.seat, headingAt(plan, stride.metres, arrived), seated),
      seat: seated,
      shown: smoother((t - (timing.settle + 1.4)) / 1),
      stride: stride.moved * 12.5,
      swing: stride.speed,
    },
    walked: stride.metres,
    wave: smoother((t - timing.search) / 0.4) * (1 - smoother((revealed - 0.2) / 0.5)),
  };
};

interface Box {
  readonly high: Triple;
  readonly low: Triple;
}

interface Orbit {
  readonly azimuth: number;
  readonly elevation: number;
  readonly fov: number;
  readonly reach: number;
  readonly t: number;
  readonly target: Triple;
}

const fit = { bottom: 0.8, side: 0.86, top: 0.8 };

const directionOf = (azimuth: number, elevation: number): Triple => [
  Math.cos(elevation) * Math.cos(azimuth),
  Math.cos(elevation) * Math.sin(azimuth),
  Math.sin(elevation),
];

const fitDistance = (box: Box, orbit: Omit<Orbit, "reach" | "t">, aspect: number) => {
  const [bx, by, bz] = directionOf(orbit.azimuth, orbit.elevation);
  const forward: Triple = [-bx, -by, -bz];
  const flat = Math.max(0.0001, Math.hypot(forward[0], forward[1]));
  const right: Triple = [forward[1] / flat, -forward[0] / flat, 0];

  const up: Triple = [
    right[1] * forward[2] - right[2] * forward[1],
    right[2] * forward[0] - right[0] * forward[2],
    right[0] * forward[1] - right[1] * forward[0],
  ];

  const tanV = Math.tan(radians(orbit.fov) / 2);
  const tanH = tanV * aspect;
  let distance = 0.1;

  for (let corner = 0; corner < 8; corner += 1) {
    const x = (corner % 2 === 0 ? box.low[0] : box.high[0]) - orbit.target[0];
    const y = (Math.floor(corner / 2) % 2 === 0 ? box.low[1] : box.high[1]) - orbit.target[1];
    const z = (corner < 4 ? box.low[2] : box.high[2]) - orbit.target[2];
    const sideways = Math.abs(x * right[0] + y * right[1] + z * right[2]);
    const upward = x * up[0] + y * up[1] + z * up[2];
    const depth = x * forward[0] + y * forward[1] + z * forward[2];
    const vertical = upward >= 0 ? upward / (tanV * fit.top) : -upward / (tanV * fit.bottom);

    distance = Math.max(distance, Math.max(sideways / (tanH * fit.side), vertical) - depth);
  }

  return distance;
};

const orbitOver = (box: Box, orbit: Omit<Orbit, "reach">, aspect: number, zoom: number): Orbit => ({
  ...orbit,
  reach: fitDistance(box, orbit, aspect) * zoom,
});

const keyOf = (orbit: Orbit): Key => {
  const [x, y, z] = directionOf(orbit.azimuth, orbit.elevation);

  return {
    focus: orbit.reach,
    fov: orbit.fov,
    position: [
      orbit.target[0] + x * orbit.reach,
      orbit.target[1] + y * orbit.reach,
      orbit.target[2] + z * orbit.reach,
    ],
    t: orbit.t,
    target: orbit.target,
  };
};

type Row = readonly number[];

interface Track {
  readonly rows: readonly Row[];
  readonly times: readonly number[];
}

const cell = (track: Track, row: number, column: number) => track.rows[row]?.[column] ?? 0;

const slope = (track: Track, row: number, column: number) => {
  const before = Math.max(0, row - 1);
  const after = Math.min(track.rows.length - 1, row + 1);
  const span = (track.times[after] ?? 0) - (track.times[before] ?? 0);

  return span > 0 ? (cell(track, after, column) - cell(track, before, column)) / span : 0;
};

const sample = (track: Track, t: number): Row => {
  const last = track.times.length - 1;
  let low = 0;
  let high = last;

  while (high - low > 1) {
    const middle = Math.floor((low + high) / 2);

    if ((track.times[middle] ?? 0) <= t) {
      low = middle;
    } else {
      high = middle;
    }
  }

  const from = track.times[low] ?? 0;
  const length = (track.times[high] ?? from) - from;
  const part = length > 0 ? clamp((t - from) / length, 0, 1) : 0;
  const square = part * part;
  const cube = square * part;

  return (track.rows[low] ?? []).map(
    (value, column) =>
      (2 * cube - 3 * square + 1) * value +
      (cube - 2 * square + part) * length * slope(track, low, column) +
      (3 * square - 2 * cube) * cell(track, high, column) +
      (cube - square) * length * slope(track, high, column),
  );
};

const orbitTrack = (orbits: readonly Orbit[]): Track => ({
  rows: orbits.map((orbit) => [
    ...orbit.target,
    orbit.azimuth,
    orbit.elevation,
    orbit.reach,
    orbit.fov,
  ]),
  times: orbits.map((orbit) => orbit.t),
});

const orbitAt = (track: Track, t: number): Orbit => {
  const [x = 0, y = 0, z = 0, azimuth = 0, elevation = 0, reach = 1, fov = 40] = sample(track, t);

  return { azimuth, elevation, fov, reach, t, target: [x, y, z] };
};

export interface Film {
  readonly keys: readonly Key[];
  readonly track: Track;
}

export const filmOf = (keys: readonly Key[]): Film => ({
  keys,
  track: {
    rows: keys.map((key) => [...key.position, ...key.target, key.fov, key.focus]),
    times: keys.map((key) => key.t),
  },
});

export const keyAt = (film: Film, t: number): Key => {
  const [px = 0, py = 0, pz = 0, tx = 0, ty = 0, tz = 0, fov = 40, focus = 1] = sample(
    film.track,
    t,
  );

  return { focus, fov, position: [px, py, pz], t, target: [tx, ty, tz] };
};

export const blendKey = (from: Key, to: Key, part: number): Key => ({
  focus: mix(from.focus, to.focus, part),
  fov: mix(from.fov, to.fov, part),
  position: blend(from.position, to.position, part),
  t: to.t,
  target: blend(from.target, to.target, part),
});

const boxOf = (bounds: Scan["bounds"]): Box => ({
  high: [bounds.max[0] ?? 1, bounds.max[1] ?? 1, bounds.max[2] ?? 1],
  low: [bounds.min[0] ?? 0, bounds.min[1] ?? 0, bounds.min[2] ?? 0],
});

const centreOf = (box: Box, rise: number): Triple => [
  (box.low[0] + box.high[0]) / 2,
  (box.low[1] + box.high[1]) / 2,
  mix(box.low[2], box.high[2], rise),
];

export const sideOf = (scale: Scale, plan: Plan) => {
  const toward =
    (plan.target[0] - scale.centre[0]) * Math.cos(scale.side) +
    (plan.target[1] - scale.centre[1]) * Math.sin(scale.side);

  return scale.aimed || toward <= 0 ? scale.side : scale.side + Math.PI;
};

const routeBox = (plan: Plan, pad: number): Box => {
  const xs = plan.path.points.map((point) => point[0]);
  const ys = plan.path.points.map((point) => point[1]);

  return {
    high: [Math.max(...xs) + pad, Math.max(...ys) + pad, plan.high + pad * 0.5],
    low: [Math.min(...xs) - pad, Math.min(...ys) - pad, plan.low],
  };
};

const stepSeconds = 0.25;

const descent = 4.4;

const overviewOrbits = (cast: Cast, bounds: Scan["bounds"], aspect: number) => {
  const { floors, plan, scale, timing } = cast;
  const side = sideOf(scale, plan);
  const wide = aspect >= 1;
  const full = boxOf(bounds);
  const ceiling = Math.min(full.high[2], levelAt(floors, plan.high).ceiling);
  const storey: Box = { high: [full.high[0], full.high[1], ceiling], low: full.low };
  const route = routeBox(plan, Math.max(scale.radius * 0.1, 0.4));
  const hall = centreOf(storey, 0.12);
  const path = centreOf(route, 0.2);

  return [
    orbitOver(
      full,
      {
        azimuth: side + 0.62,
        elevation: radians(7),
        fov: 30,
        t: 0,
        target: centreOf(full, 0.45),
      },
      aspect,
      0.94,
    ),
    orbitOver(
      full,
      {
        azimuth: side + 0.36,
        elevation: radians(21),
        fov: 32,
        t: timing.settle,
        target: centreOf(full, 0.34),
      },
      aspect,
      0.96,
    ),
    orbitOver(
      storey,
      {
        azimuth: side + 0.14,
        elevation: radians(wide ? 50 : 58),
        fov: 36,
        t: timing.search,
        target: hall,
      },
      aspect,
      0.98,
    ),
    orbitOver(
      storey,
      {
        azimuth: side - 0.02,
        elevation: radians(wide ? 47 : 56),
        fov: 36,
        t: timing.reveal,
        target: blend(hall, path, 0.5),
      },
      aspect,
      0.9,
    ),
    orbitOver(
      route,
      {
        azimuth: side - 0.16,
        elevation: radians(wide ? 42 : 52),
        fov: 37,
        t: timing.glide,
        target: path,
      },
      aspect,
      1.3,
    ),
  ];
};

interface Rig {
  position: Triple;
  target: Triple;
}

const chaseOf = (scale: Scale) => {
  const size = clamp(scale.radius / 22, 0.2, 1);

  return {
    back: 5.4 * size,
    height: 3.1 * size,
    lead: 4.4 * size,
    side: 0.9 * size,
    size,
  };
};

const settledKey = (cast: Cast): Omit<Key, "t"> => {
  const { aim, target } = cast.plan;
  const { size } = chaseOf(cast.scale);
  const [x, y] = flatUnit(aim[0] - target[0], aim[1] - target[1], [1, 0]);

  const reach = Math.max(size, 0.5);

  const position: Triple = [
    target[0] - x * 5.4 * reach - y * 3 * reach,
    target[1] - y * 5.4 * reach + x * 3 * reach,
    target[2] + 2.3 * reach,
  ];

  const look: Triple = [aim[0], aim[1], mix(target[2], aim[2], size) - 0.15 * size];

  return { focus: between(position, look), fov: 35, position, target: look };
};

const glideKeys = (cast: Cast, overview: (t: number) => Key): Key[] => {
  const { floors, plan, scale, timing } = cast;
  const chase = chaseOf(scale);
  const settled = settledKey(cast);
  const keys: Key[] = [];
  const handover = overview(timing.glide);
  const rig: Rig = { position: handover.position, target: handover.target };
  let heading: readonly [number, number] = [1, 0];
  let primed = false;

  for (let t = timing.glide; t < timing.total + stepSeconds; t += stepSeconds) {
    const { metres } = strideAt(timing, t);
    const at = pointAt(plan.path, metres);
    const behind = pointAt(plan.path, metres - chase.lead);
    const ahead = pointAt(plan.path, metres + chase.lead);
    const stairs = clamp(Math.abs(levelAt(floors, at[2]).z - at[2]) / 0.6, 0, 1);

    heading = flatUnit(ahead[0] - behind[0], ahead[1] - behind[1], heading);

    const back = chase.back + stairs * 3 * chase.size;

    const wanted: Triple = [
      at[0] - heading[0] * back - heading[1] * chase.side,
      at[1] - heading[1] * back + heading[0] * chase.side,
      at[2] + chase.height + stairs * 2.6 * chase.size,
    ];

    const look: Triple = [
      mix(at[0], ahead[0], 0.7),
      mix(at[1], ahead[1], 0.7),
      mix(at[2], ahead[2], 0.7) + 1.1 * chase.size,
    ];

    rig.position = primed ? blend(rig.position, wanted, 1 - Math.exp(-stepSeconds / 1.1)) : wanted;
    rig.target = primed ? blend(rig.target, look, 1 - Math.exp(-stepSeconds / 0.5)) : look;
    primed = true;

    const from = overview(t);
    const descended = smoother((t - timing.glide) / descent);
    const settling = smoother((t - (timing.arrive - 2.2)) / 3.4);
    const pushed = clamp((t - timing.arrive) / Math.max(0.1, timing.total - timing.arrive), 0, 1);
    const end = blend(settled.position, settled.target, 0.07 * pushed);
    const position = blend(blend(from.position, rig.position, descended), end, settling);
    const target = blend(blend(from.target, rig.target, descended), settled.target, settling);
    const subject = blend(at, settled.target, settling);

    keys.push({
      focus: Math.max(scale.frustum, between(position, subject)),
      fov: mix(mix(from.fov, 46, descended), settled.fov, settling),
      position,
      t,
      target,
    });
  }

  return keys;
};

const onward = (last: number, before: number, part: number) => last + (last - before) * part;

const tailOf = (orbits: readonly Orbit[]): readonly Orbit[] => {
  const last = orbits.at(-1);
  const before = orbits.at(-2);

  if (last === undefined || before === undefined || last.t <= before.t) {
    return orbits;
  }

  const part = (0.5 * descent) / (last.t - before.t);

  return [
    ...orbits,
    {
      azimuth: onward(last.azimuth, before.azimuth, part),
      elevation: onward(last.elevation, before.elevation, part),
      fov: onward(last.fov, before.fov, part),
      reach: onward(last.reach, before.reach, part),
      t: last.t + descent,
      target: [
        onward(last.target[0], before.target[0], part),
        onward(last.target[1], before.target[1], part),
        onward(last.target[2], before.target[2], part),
      ],
    },
  ];
};

export const keysOf = (cast: Cast, bounds: Scan["bounds"], aspect: number): readonly Key[] => {
  const track = orbitTrack(tailOf(overviewOrbits(cast, bounds, aspect)));
  const keys: Key[] = [];

  for (let t = 0; t < cast.timing.glide; t += stepSeconds) {
    keys.push(keyOf(orbitAt(track, t)));
  }

  return [...keys, ...glideKeys(cast, (t) => keyOf(orbitAt(track, t)))];
};

export const bakedFor = (cast: Cast, aspect: number) => {
  const { plan, timing } = cast;

  return (
    Math.abs(aspect - cameraShot.aspect) < 0.12 &&
    Math.abs(plan.path.metres - cameraShot.metres) < 0.5 &&
    Math.abs(timing.total - cameraShot.total) < 0.05 &&
    between(plan.origin, cameraShot.origin) < 0.3 &&
    between(plan.target, cameraShot.target) < 0.3
  );
};

export const filmKeys = (cast: Cast, bounds: Scan["bounds"], aspect: number): readonly Key[] =>
  bakedFor(cast, aspect) ? cameraPath : keysOf(cast, bounds, aspect);

export const levelKey = (cast: Cast, bounds: Scan["bounds"], aspect: number, level: Level): Key => {
  const full = boxOf(bounds);

  const storey: Box = {
    high: [full.high[0], full.high[1], Math.min(full.high[2], level.ceiling)],
    low: [full.low[0], full.low[1], Math.min(level.z, full.high[2])],
  };

  return keyOf(
    orbitOver(
      storey,
      {
        azimuth: sideOf(cast.scale, cast.plan) + 0.2,
        elevation: radians(aspect >= 1 ? 48 : 56),
        fov: 38,
        t: 0,
        target: centreOf(storey, 0.1),
      },
      aspect,
      1,
    ),
  );
};

export const stillsOf = (timing: Timing): readonly number[] => [
  timing.settle * 0.5,
  timing.search - 0.1,
  timing.reveal - 0.1,
  timing.glide - 0.1,
  timing.stop === undefined ? mix(timing.glide, timing.arrive, 0.6) : timing.stop.at + 0.9,
  timing.total - 0.8,
];
