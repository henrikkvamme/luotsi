import type { OrbitControls } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import type { ComponentRef, RefObject } from "react";
import { PerspectiveCamera } from "three";
import type { Camera } from "three";

import type { Scan } from "#/domain/scan.ts";

import { capture } from "./capture.tsx";
import { between, clamp, mix, smoother } from "./maths.ts";
import type { Triple } from "./maths.ts";
import { visitedAt } from "./plan.ts";
import type { Level } from "./plan.ts";
import { blendKey, filmKeys, filmOf, keyAt, levelKey, momentAt } from "./timeline.ts";
import type { VenueStyle } from "./style.ts";
import type { Beat, Cast, Film, Key, Moment, Playhead } from "./timeline.ts";

export type Controls = ComponentRef<typeof OrbitControls>;

export type Stage = "explore" | "film";

interface Clock {
  beat: Beat | undefined;
  count: number;
  cut: number | undefined;
  ended: boolean;
  entered: Key | undefined;
  exploring: number;
  overview: Key | undefined;
  run: number;
  t: number;
  view: string;
}

export const formatCount = (count: number) => count.toLocaleString("en-US").replaceAll(",", " ");

const aim = (camera: Camera, controls: Controls | null, key: Key) => {
  camera.position.set(...key.position);
  camera.up.set(0, 0, 1);
  camera.lookAt(...key.target);
  controls?.target.set(...key.target);

  if (camera instanceof PerspectiveCamera && Math.abs(camera.fov - key.fov) > 0.0005) {
    camera.fov = key.fov;
    camera.updateProjectionMatrix();
  }
};

const frameView = (clock: Clock, camera: Camera, cast: Cast, view: string) => {
  if (clock.view !== view && camera instanceof PerspectiveCamera) {
    clock.view = view;
    camera.near = Math.min(cast.scale.radius * 0.012, cast.scale.frustum * 0.2);
    camera.far = cast.scale.radius * 400;
    camera.updateProjectionMatrix();
  }
};

const heldKey = (camera: Camera, controls: Controls | null): Key => {
  const position: Triple = [camera.position.x, camera.position.y, camera.position.z];

  const target: Triple =
    controls === null ? position : [controls.target.x, controls.target.y, controls.target.z];

  return {
    focus: between(position, target),
    fov: camera instanceof PerspectiveCamera ? camera.fov : 40,
    position,
    t: 0,
    target,
  };
};

const exploring = (playhead: Playhead, ceiling: number, eased: number): Moment => ({
  amber: 0,
  beacon: 0,
  beat: "arrive",
  block: playhead.block,
  blockSwing: 0,
  clear: 0,
  cut: mix(playhead.cut, ceiling, eased),
  dof: 1,
  fade: 0,
  front: 0,
  ghost: mix(playhead.ghost, ceiling, eased),
  graph: 0.34,
  labels: Math.min(1, playhead.labels + eased * 0.4),
  lamp: 0,
  routeGain: 0,
  routeHead: 0,
  spot: 0,
  walk: { ...playhead.walk, shown: 0 },
  walked: 0,
  wave: 0,
});

interface Visit {
  readonly camera: Camera;
  readonly cast: Cast;
  readonly controls: Controls | null;
  readonly delta: number;
  readonly interacted: boolean;
  readonly ceiling: number;
  readonly overview: Key;
  readonly step: number;
  readonly still: boolean;
}

const explore = (clock: Clock, playhead: Playhead, visit: Visit) => {
  const held = heldKey(visit.camera, visit.controls);

  if (clock.overview !== visit.overview || clock.entered === undefined) {
    clock.overview = visit.overview;
    clock.entered = held;
    clock.exploring = 0;
  }

  clock.exploring += visit.delta;
  Object.assign(
    playhead,
    exploring(playhead, visit.ceiling, visit.still ? 1 : 1 - Math.exp(-visit.delta * 4)),
    { shutter: visit.still ? 0 : 0.011, time: playhead.time + visit.step },
  );

  if (visit.interacted) {
    playhead.focus = Math.max(visit.cast.scale.frustum, held.focus);

    return;
  }

  const key = blendKey(
    clock.entered,
    visit.overview,
    visit.still ? 1 : smoother(clock.exploring / 2.2),
  );

  playhead.focus = key.focus;
  aim(visit.camera, visit.controls, key);
};

const trace = (clock: Clock, playhead: Playhead, step: number) => {
  const moved =
    clock.cut === undefined || step === 0 ? 0 : Math.abs(playhead.cut - clock.cut) / step;

  clock.cut = playhead.cut;
  playhead.rim = mix(playhead.rim, clamp(moved / 2.5, 0, 1), step === 0 ? 1 : 0.2);
};

interface Take {
  readonly cast: Cast;
  readonly film: Film;
  readonly loops: boolean;
  readonly pausedAt: number | undefined;
  readonly step: number;
}

const roll = (clock: Clock, take: Take) => {
  const { total } = take.cast.timing;
  const start = take.film.keys[0]?.t ?? 0;

  clock.t = take.pausedAt ?? clock.t + take.step;

  if (clock.t < total) {
    return false;
  }

  if (take.loops && take.pausedAt === undefined) {
    clock.t = start;

    return false;
  }

  clock.t = total;

  return true;
};

export const Director = ({
  bounds,
  cast,
  clean,
  controlsRef,
  counterRef,
  interactedRef,
  level,
  onBeat,
  onEnd,
  pausedAt,
  playheadRef,
  run,
  stage,
  still,
  style,
}: {
  readonly bounds: Scan["bounds"];
  readonly cast: Cast;
  readonly clean: boolean;
  readonly controlsRef: RefObject<Controls | null>;
  readonly counterRef: RefObject<HTMLSpanElement | null>;
  readonly interactedRef: RefObject<boolean>;
  readonly level: Level;
  readonly onBeat: (beat: Beat) => void;
  readonly onEnd: () => void;
  readonly pausedAt: number | undefined;
  readonly playheadRef: RefObject<Playhead>;
  readonly run: number;
  readonly stage: Stage;
  readonly still: boolean;
  readonly style: VenueStyle;
}) => {
  const aspect = useThree((state) => state.size.width / state.size.height);
  const film = useMemo(() => filmOf(filmKeys(cast, bounds, aspect)), [cast, bounds, aspect]);

  const overview = useMemo(
    () => levelKey(cast, bounds, aspect, level),
    [cast, bounds, aspect, level],
  );

  const clockRef = useRef<Clock>({
    beat: undefined,
    count: -1,
    cut: undefined,
    ended: false,
    entered: undefined,
    exploring: 0,
    overview: undefined,
    run,
    t: 0,
    view: "",
  });

  useFrame((state, delta) => {
    const clock = clockRef.current;
    const playhead = playheadRef.current;
    const controls = controlsRef.current;
    const held = capture.t ?? pausedAt;
    const seeking = capture.t !== undefined;
    const running = held === undefined ? Math.min(delta, 0.05) : 0;
    const step = seeking ? capture.step : running;

    if (clock.run !== run) {
      clock.run = run;
      clock.t = film.keys[0]?.t ?? 0;
      clock.ended = false;
      interactedRef.current = false;
    }

    frameView(clock, state.camera, cast, String(cast.scale.radius));

    if (stage === "film") {
      const ended = roll(clock, { cast, film, loops: clean, pausedAt: held, step });
      const key = keyAt(film, clock.t);

      clock.entered = undefined;
      clock.overview = undefined;
      const moment = momentAt(cast, clock.t, clean && held === undefined);

      Object.assign(playhead, moment, {
        cut: moment.cut + style.cutOffset,
        focus: key.focus,
        front: moment.front * style.waveSpeed,
        ghost: moment.ghost + style.cutOffset,
        shutter: step > 0 ? 0.011 : 0,
        time: clock.t,
      });
      aim(state.camera, controls, key);

      if (ended && !clock.ended) {
        clock.ended = true;
        onEnd();
      }
    } else {
      explore(clock, playhead, {
        camera: state.camera,
        cast,
        controls,
        delta: Math.min(delta, 0.05),
        ceiling: level.ceiling + style.cutOffset,
        interacted: interactedRef.current,
        overview,
        step,
        still,
      });
    }

    trace(clock, playhead, step);

    if (playhead.beat !== clock.beat) {
      clock.beat = playhead.beat;
      onBeat(playhead.beat);
    }

    const count = visitedAt(cast.plan, playhead.front);

    if (count !== clock.count && counterRef.current !== null) {
      clock.count = count;
      counterRef.current.textContent = formatCount(count);
    }
  });

  return null;
};
