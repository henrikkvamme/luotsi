import { useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";

import { bakedFor } from "./timeline.ts";
import type { Cast, Timing } from "./timeline.ts";

export interface Capture {
  step: number;
  t: number | undefined;
}

export const capture: Capture = { step: 0, t: undefined };

export interface FilmFacts {
  readonly arrive: number;
  readonly baked: boolean;
  readonly reveal: number;
  readonly search: number;
  readonly settle: number;
  readonly stop: { readonly at: number; readonly until: number } | undefined;
  readonly total: number;
}

export const factsOf = (timing: Timing, baked: boolean): FilmFacts => ({
  arrive: timing.arrive,
  baked,
  reveal: timing.reveal,
  search: timing.search,
  settle: timing.settle,
  stop: timing.stop === undefined ? undefined : { at: timing.stop.at, until: timing.stop.until },
  total: timing.total,
});

type Seek = (time: number, step?: number) => Promise<number>;

declare global {
  interface Window {
    __luotsiCamera?: () => readonly number[];
    __luotsiFilm?: FilmFacts;
    __luotsiSeek?: Seek;
  }
}

const frameStep = 1 / 30;

const drawn = new Uint8Array(4);

export const CaptureHook = ({ cast }: { readonly cast: Cast }) => {
  const advance = useThree((state) => state.advance);
  const gl = useThree((state) => state.gl);
  const camera = useThree((state) => state.camera);
  const aspect = useThree((state) => state.size.width / Math.max(1, state.size.height));
  const facts = useMemo(() => factsOf(cast.timing, bakedFor(cast, aspect)), [aspect, cast]);
  const setFrameloop = useThree((state) => state.setFrameloop);

  useEffect(() => {
    const draw = (time: number) => {
      capture.t = Math.max(0, time);
      advance(capture.t, true);
    };

    const seek: Seek = async (time, step = frameStep) => {
      if (capture.t === undefined) {
        setFrameloop("never");
      }

      capture.step = step;
      draw(time - step);
      draw(time);
      const context = gl.getContext();

      context.readPixels(0, 0, 1, 1, context.RGBA, context.UNSIGNED_BYTE, drawn);
      await Promise.resolve();

      return time;
    };

    window.__luotsiSeek = seek;
    window.__luotsiFilm = facts;
    window.__luotsiCamera = () => camera.position.toArray();

    return () => {
      delete window.__luotsiSeek;
      delete window.__luotsiFilm;
      delete window.__luotsiCamera;
      capture.t = undefined;
      setFrameloop("always");
    };
  }, [advance, camera, facts, gl, setFrameloop]);

  return null;
};
