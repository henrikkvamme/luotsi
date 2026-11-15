export type Triple = readonly [number, number, number];

export const clamp = (value: number, low: number, high: number) =>
  Math.min(high, Math.max(low, value));

export const mix = (from: number, to: number, part: number) => from + (to - from) * part;

export const smoother = (value: number) => {
  const part = clamp(value, 0, 1);

  return part * part * part * (part * (part * 6 - 15) + 10);
};

export const radians = (degrees: number) => (degrees * Math.PI) / 180;

export const blend = (from: Triple, to: Triple, part: number): Triple => [
  mix(from[0], to[0], part),
  mix(from[1], to[1], part),
  mix(from[2], to[2], part),
];

export const between = (from: Triple, to: Triple) =>
  Math.hypot(to[0] - from[0], to[1] - from[1], to[2] - from[2]);

export const flatUnit = (
  x: number,
  y: number,
  fallback: readonly [number, number],
): readonly [number, number] => {
  const length = Math.hypot(x, y);

  return length > 0.0001 ? [x / length, y / length] : fallback;
};

export const at = (values: Float32Array, index: number) => values[index] ?? 0;

export const tripleAt = (values: Float32Array, index: number): Triple => [
  at(values, index * 3),
  at(values, index * 3 + 1),
  at(values, index * 3 + 2),
];

export const noise = (seed: number) => {
  const wave = Math.sin(seed * 12.9898) * 43_758.5453;

  return wave - Math.floor(wave);
};

export const during = (value: number, from: number, to: number, ramp: number) =>
  smoother((value - from) / ramp) * (1 - smoother((value - to) / ramp));
