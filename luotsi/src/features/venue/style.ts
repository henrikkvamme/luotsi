export interface VenueStyle {
  readonly accent: string;
  readonly background: string;
  readonly base: string;
  readonly baseDark: string;
  readonly bloomRadius: number;
  readonly bloomStrength: number;
  readonly bloomThreshold: number;
  readonly bokeh: number;
  readonly bokehMaxPixels: number;
  readonly brightness: number;
  readonly contrast: number;
  readonly cutOffset: number;
  readonly cutRim: number;
  readonly exposure: number;
  readonly focusRange: number;
  readonly fog: number;
  readonly fogEnd: number;
  readonly fogStart: number;
  readonly floorShade: number;
  readonly fringe: number;
  readonly grain: number;
  readonly heightHigh: string;
  readonly heightLow: string;
  readonly horizon: string;
  readonly mono: number;
  readonly pointBudget: number;
  readonly pointFalloff: number;
  readonly pointMinPixels: number;
  readonly pointSize: number;
  readonly route: string;
  readonly routeFlow: number;
  readonly routeGlow: number;
  readonly routeMinPixels: number;
  readonly routeWidth: number;
  readonly saturation: number;
  readonly scanMix: number;
  readonly twinkle: number;
  readonly twinkleSpeed: number;
  readonly vignette: number;
  readonly wait: string;
  readonly waitGlow: number;
  readonly walkerBrightness: number;
  readonly wave: string;
  readonly waveSpeed: number;
  readonly waveStrength: number;
  readonly wearerBrightness: number;
  readonly whiteLimit: number;
}

export const defaultStyle: VenueStyle = {
  accent: "#f0b9a6",
  background: "#000000",
  base: "#a9d4ff",
  baseDark: "#0a1f5c",
  bloomRadius: 0.7,
  bloomStrength: 0.34,
  bloomThreshold: 0.74,
  bokeh: 0.0042,
  bokehMaxPixels: 14,
  brightness: 1.3,
  contrast: 1.8,
  cutOffset: 0,
  cutRim: 0.25,
  exposure: 1,
  focusRange: 0,
  fog: 0.62,
  fogEnd: 4.5,
  fogStart: 1.1,
  floorShade: 0.86,
  fringe: 0.003,
  grain: 0.03,
  heightHigh: "#ffffff",
  heightLow: "#ffffff",
  horizon: "#070707",
  mono: 1,
  pointBudget: 3,
  pointFalloff: 1,
  pointMinPixels: 1.1,
  pointSize: 0.55,
  route: "#f0b9a6",
  routeFlow: 2.5,
  routeGlow: 1.5,
  routeMinPixels: 3.6,
  routeWidth: 0.13,
  saturation: 1.15,
  scanMix: 0,
  twinkle: 0.04,
  twinkleSpeed: 2.2,
  vignette: 0.8,
  wait: "#ffffff",
  waitGlow: 2.3,
  walkerBrightness: 1,
  wave: "#ffffff",
  waveSpeed: 1,
  waveStrength: 0.34,
  wearerBrightness: 1.35,
  whiteLimit: 0.88,
};

export type Rgb = readonly [number, number, number];

const channel = (hex: string, at: number) => {
  const value = Number.parseInt(hex.slice(at, at + 2), 16);

  return Number.isFinite(value) ? value / 255 : 1;
};

export const rgbOf = (hex: string): Rgb => {
  const text = hex.startsWith("#") ? hex.slice(1) : hex;

  return [channel(text, 0), channel(text, 2), channel(text, 4)];
};

export const scaled = (colour: Rgb, gain: number): Rgb => [
  colour[0] * gain,
  colour[1] * gain,
  colour[2] * gain,
];
