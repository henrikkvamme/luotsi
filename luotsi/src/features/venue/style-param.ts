import { Option, Schema } from "effect";

import { defaultStyle } from "./style.ts";
import type { VenueStyle } from "./style.ts";

const amount = Schema.optionalKey(Schema.Finite);

const colour = Schema.optionalKey(Schema.String.check(Schema.isPattern(/^#[0-9a-f]{6}$/iu)));

type Field<Value> = Value extends number ? typeof amount : typeof colour;

const fields = {
  accent: colour,
  background: colour,
  base: colour,
  baseDark: colour,
  bloomRadius: amount,
  bloomStrength: amount,
  bloomThreshold: amount,
  bokeh: amount,
  bokehMaxPixels: amount,
  brightness: amount,
  contrast: amount,
  cutOffset: amount,
  cutRim: amount,
  exposure: amount,
  focusRange: amount,
  fog: amount,
  fogEnd: amount,
  fogStart: amount,
  floorShade: amount,
  fringe: amount,
  grain: amount,
  heightHigh: colour,
  heightLow: colour,
  horizon: colour,
  mono: amount,
  pointBudget: amount,
  pointFalloff: amount,
  pointMinPixels: amount,
  pointSize: amount,
  route: colour,
  routeFlow: amount,
  routeGlow: amount,
  routeMinPixels: amount,
  routeWidth: amount,
  saturation: amount,
  scanMix: amount,
  twinkle: amount,
  twinkleSpeed: amount,
  vignette: amount,
  wait: colour,
  waitGlow: amount,
  walkerBrightness: amount,
  wave: colour,
  waveSpeed: amount,
  waveStrength: amount,
  wearerBrightness: amount,
  whiteLimit: amount,
} satisfies { readonly [Key in keyof VenueStyle]: Field<VenueStyle[Key]> };

const decodePatch = Schema.decodeUnknownOption(
  Schema.StringFromBase64.pipe(Schema.decodeTo(Schema.fromJsonString(Schema.Struct(fields)))),
);

export const styleFrom = (encoded: string | undefined): VenueStyle => {
  if (encoded === undefined) {
    return defaultStyle;
  }

  const text = encoded.replaceAll(" ", "+").replaceAll("-", "+").replaceAll("_", "/");

  return { ...defaultStyle, ...Option.getOrElse(decodePatch(text), () => ({})) };
};
