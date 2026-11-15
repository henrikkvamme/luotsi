export interface Resolution {
  readonly ceiling: number;
  readonly floor: number;
  frames: number;
  raises: number;
  slow: number;
  spent: number;
  window: number;
}

const windowSeconds = 1;

const slowFrame = 1 / 48;

const fastFrame = 1 / 58;

const stepRatio = 0.25;

const maxRaises = 2;

export const resolutionOf = (device: number): Resolution => ({
  ceiling: Math.min(device, 1.75),
  floor: Math.min(device, 0.75),
  frames: 0,
  raises: 0,
  slow: 0,
  spent: 0,
  window: 0,
});

export const nextRatio = (state: Resolution, delta: number, ratio: number): number => {
  state.frames += 1;
  state.spent += delta;

  if (state.spent < windowSeconds) {
    return ratio;
  }

  const mean = state.spent / state.frames;

  state.frames = 0;
  state.spent = 0;
  state.window += 1;

  if (mean > slowFrame) {
    state.slow += 1;

    return state.slow >= 2 ? Math.max(state.floor, ratio - stepRatio) : ratio;
  }

  state.slow = 0;

  if (
    mean < fastFrame &&
    ratio < state.ceiling &&
    state.raises < maxRaises &&
    state.window % 5 === 0
  ) {
    state.raises += 1;

    return Math.min(state.ceiling, ratio + stepRatio);
  }

  return ratio;
};
