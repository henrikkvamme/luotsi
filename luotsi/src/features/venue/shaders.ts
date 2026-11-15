import { rgbOf, scaled } from "./style.ts";
import type { Rgb, VenueStyle } from "./style.ts";

export interface UniformSet {
  readonly colours: readonly (readonly [string, Rgb])[];
  readonly numbers: readonly (readonly [string, number])[];
}

export interface StyleUniforms {
  readonly bloom: {
    readonly radius: number;
    readonly strength: number;
    readonly threshold: number;
  };
  readonly cloud: UniformSet;
  readonly crowd: UniformSet;
  readonly finish: UniformSet;
  readonly route: UniformSet;
  readonly sky: UniformSet;
  readonly wearer: UniformSet;
}

const walkerTone: Rgb = [0.78, 0.86, 0.98];

const greyed = (colour: Rgb, part: number): Rgb => {
  const luma = colour[0] * 0.299 + colour[1] * 0.587 + colour[2] * 0.114;

  return [
    colour[0] + (luma - colour[0]) * part,
    colour[1] + (luma - colour[1]) * part,
    colour[2] + (luma - colour[2]) * part,
  ];
};

const lifted = (colour: Rgb, part: number): Rgb => [
  colour[0] + (1 - colour[0]) * part,
  colour[1] + (1 - colour[1]) * part,
  colour[2] + (1 - colour[2]) * part,
];

export const styleUniforms = (style: VenueStyle, pixelRatio: number): StyleUniforms => {
  const wait = scaled(rgbOf(style.wait), style.waitGlow);

  return {
    bloom: {
      radius: style.bloomRadius,
      strength: style.bloomStrength,
      threshold: style.bloomThreshold,
    },
    cloud: {
      colours: [
        ["uShadow", rgbOf(style.baseDark)],
        ["uBase", rgbOf(style.base)],
        ["uHeightLow", rgbOf(style.heightLow)],
        ["uHeightHigh", rgbOf(style.heightHigh)],
        ["uWaveColour", rgbOf(style.wave)],
        ["uAccent", rgbOf(style.accent)],
      ],
      numbers: [
        ["uPointScale", style.pointSize],
        ["uFalloff", style.pointFalloff],
        ["uMinPixels", style.pointMinPixels * pixelRatio],
        ["uBudget", style.pointBudget],
        ["uScanMix", style.scanMix],
        ["uSaturation", style.saturation],
        ["uContrast", style.contrast],
        ["uBrightness", style.brightness],
        ["uWhite", style.whiteLimit],
        ["uFog", style.fog],
        ["uFogStart", style.fogStart],
        ["uFogEnd", style.fogEnd],
        ["uTwinkle", style.twinkle],
        ["uTwinkleSpeed", style.twinkleSpeed],
        ["uDof", style.bokeh],
        ["uDofRange", style.focusRange],
        ["uMaxBlur", style.bokehMaxPixels * pixelRatio],
        ["uWaveGain", style.waveStrength],
        ["uRimGain", style.cutRim],
        ["uMono", style.mono],
        ["uFloorShade", style.floorShade],
      ],
    },
    crowd: {
      colours: [
        ["uColour", scaled(greyed(walkerTone, style.mono), style.walkerBrightness)],
        ["uWait", wait],
      ],
      numbers: [],
    },
    finish: {
      colours: [],
      numbers: [
        ["uExposure", style.exposure],
        ["uFringe", style.fringe],
        ["uGrain", style.grain],
        ["uVignette", style.vignette],
        ["uMono", style.mono],
      ],
    },
    route: {
      colours: [
        ["uColour", scaled(rgbOf(style.route), style.routeGlow)],
        ["uWait", wait],
      ],
      numbers: [
        ["uFlowSpeed", style.routeFlow],
        ["uMono", style.mono],
      ],
    },
    sky: {
      colours: [
        ["uBackground", rgbOf(style.background)],
        ["uHorizon", rgbOf(style.horizon)],
      ],
      numbers: [],
    },
    wearer: {
      colours: [
        ["uColour", scaled(lifted(rgbOf(style.route), 0.3), style.wearerBrightness)],
        ["uWait", wait],
      ],
      numbers: [],
    },
  };
};

export interface CloudScene {
  readonly centre: Rgb;
  readonly density: number;
  readonly hasColour: boolean;
  readonly height: number;
  readonly radius: number;
  readonly spacing: number;
}

export const cloudSceneUniforms = (scene: CloudScene): UniformSet => {
  const size = Math.min(1, Math.max(0.2, scene.radius / 22));

  return {
    colours: [["uCentre", scene.centre]],
    numbers: [
      ["uBand", 0.5 * size],
      ["uBeacon", 0],
      ["uBeaconReach", 1.7 * size],
      ["uBias", scene.spacing * 8],
      ["uClear", 0],
      ["uCut", 1_000_000],
      ["uDensity", scene.density],
      ["uDim", 0],
      ["uFocus", scene.radius * 2],
      ["uFront", 0],
      ["uGhost", 1_000_000],
      ["uHaze", 1],
      ["uHeight", scene.height],
      ["uLamp", 0],
      ["uLampReach", 3.4 * size],
      ["uMaxStreak", 60],
      ["uRadius", scene.radius],
      ["uRim", 0],
      ["uShutter", 0],
      ["uSpacing", scene.spacing],
      ["uSpot", 0],
      ["uStreakThin", 0.55],
      ["uTime", 0],
      ["uTint", scene.hasColour ? 1 : 0],
      ["uWave", 0],
    ],
  };
};

export const cloudVertex = /* glsl */ `
uniform float uCut;
uniform float uGhost;
uniform float uBand;
uniform float uRim;
uniform mat4 uViewProjectionBefore;
uniform float uShutter;
uniform float uMaxStreak;
uniform float uStreakThin;
uniform vec2 uViewport;
uniform float uSpacing;
uniform float uPointScale;
uniform float uFalloff;
uniform float uMinPixels;
uniform float uMaxBlur;
uniform float uFocus;
uniform float uDof;
uniform float uDofRange;
uniform float uDensity;
uniform float uBudget;
uniform float uDim;
uniform float uTint;
uniform float uBias;
uniform vec3 uCentre;
uniform float uRadius;
uniform float uHeight;
uniform vec3 uWaveAt;
uniform float uFront;
uniform float uWaveBand;
uniform float uWave;
uniform vec3 uBeaconAt;
uniform float uBeaconReach;
uniform float uBeacon;
uniform float uSpot;
uniform float uClear;
uniform vec3 uLampAt;
uniform float uLampReach;
uniform float uLamp;
uniform float uHaze;
uniform float uFog;
uniform float uFogStart;
uniform float uFogEnd;
uniform vec3 uShadow;
uniform vec3 uBase;
uniform vec3 uHeightLow;
uniform vec3 uHeightHigh;
uniform float uScanMix;
uniform float uSaturation;
uniform float uContrast;
uniform float uBrightness;
uniform float uWhite;
uniform vec3 uWaveColour;
uniform float uWaveGain;
uniform float uRimGain;
uniform float uMono;
uniform float uFloorShade;
uniform vec3 uAccent;
uniform float uTwinkle;
uniform float uTwinkleSpeed;
uniform float uTime;

attribute vec3 aColour;
attribute vec2 aRandom;

varying vec4 vColour;
varying vec4 vShape;
varying float vSoft;

const vec3 weights = vec3(0.299, 0.587, 0.114);

vec3 synthetic() {
  vec3 q = (position - uCentre) / uRadius;
  float swirl = 0.5 + 0.5 * sin(q.x * 3.1 + q.y * 2.3 + sin(q.y * 4.1 - q.x * 1.7) * 1.2);
  float height = clamp(q.z * 3.0, 0.0, 1.0);
  vec3 warm = vec3(0.93, 0.66, 0.38);
  vec3 cool = vec3(0.36, 0.62, 0.74);
  vec3 pale = vec3(0.82, 0.85, 0.9);
  vec3 colour = mix(cool, warm, smoothstep(0.25, 0.75, swirl));

  return mix(colour, pale, 0.25 + 0.5 * height) * (0.55 + 0.45 * fract(aRandom.y * 7.31));
}

vec3 graded(vec3 scanned) {
  float luma = dot(scanned, weights);
  float rise = clamp((position.z - uCentre.z) / max(uHeight, 0.001) + 0.5, 0.0, 1.0);
  vec3 palette = mix(uShadow, uBase, smoothstep(0.02, 0.92, luma)) * mix(uHeightLow, uHeightHigh, rise);
  vec3 tone = mix(scanned, palette, uScanMix);
  float spark = 1.0 + uTwinkle * sin(uTime * uTwinkleSpeed + aRandom.x * 43.98);

  tone = mix(vec3(dot(tone, weights)), tone, uSaturation);
  tone = pow(max(tone, vec3(0.0)), vec3(uContrast));
  tone *= mix(1.0 - uFloorShade, 1.0, smoothstep(0.03, 0.5, position.z - uCentre.z + 0.5 * uHeight));

  return tone * uBrightness * (0.9 + 0.18 * fract(aRandom.y * 5.17)) * spark;
}

void main() {
  vColour = vec4(0.0);
  vShape = vec4(1.0, 0.0, 0.0, 0.5);
  vSoft = 0.0;
  gl_PointSize = 0.0;
  gl_Position = vec4(2.0, 2.0, 2.0, 1.0);

  float over = position.z - uCut;
  float under = 1.0 - smoothstep(-uBand, 0.0, over);

  if (under <= 0.001) {
    return;
  }

  float ghost = smoothstep(uGhost - uBand, uGhost, position.z);
  vec4 view = modelViewMatrix * vec4(position, 1.0);
  vec4 clip = projectionMatrix * view;
  float w = max(clip.w, 0.0001);
  float pixelsPerMetre = projectionMatrix[1][1] * uViewport.y * 0.5 / w;
  float base = max(uSpacing * uPointScale * pixelsPerMetre * pow(max(w / uFocus, 0.0001), 1.0 - uFalloff), uMinPixels);
  float near = uFocus / w - 1.0;
  vec3 sight = uLampAt + vec3(0.0, 0.0, 1.1) - cameraPosition;
  float range = max(length(sight), 0.001);
  vec3 offset = position - cameraPosition;
  float reached = dot(offset, sight) / range;
  float beside = length(offset - sight / range * reached);
  float opened = (1.0 - smoothstep(0.9, 2.4, beside)) * (1.0 - smoothstep(range - 2.2, range - 0.9, reached)) * uClear;

#ifdef PREPASS
  if (under < 0.6 || ghost > 0.4 || near > 0.3 || opened > 0.25) {
    return;
  }

  vec4 pushed = projectionMatrix * vec4(view.xyz * (1.0 + uBias / w), 1.0);

  gl_Position = clip;
  gl_Position.z = pushed.z / pushed.w * clip.w;
  gl_PointSize = base * 0.9;
#else
  float blur = min(uDof * uViewport.y * max(abs(near) - uDofRange, 0.0), uMaxBlur);
  float size = sqrt(base * base + blur * blur);
  vec4 clipBefore = uViewProjectionBefore * vec4(position, 1.0);
  vec2 motion = vec2(0.0);

  if (clipBefore.w > 0.0001) {
    motion = (clip.xy / w - clipBefore.xy / clipBefore.w) * 0.5 * uViewport * uShutter;
  }

  float streak = length(motion);
  vec2 along = streak > 0.001 ? motion / streak : vec2(1.0, 0.0);

  streak = min(streak, uMaxStreak);

  float sprite = size + streak;
  float perPixel = uDensity / (pixelsPerMetre * pixelsPerMetre);
  float cover = perPixel * sprite * mix(size, sprite, uStreakThin);
  float keep = clamp(uBudget / max(cover, 0.0001), 0.0, 1.0) * mix(1.0, 0.3, ghost);
  float kept = 1.0 - smoothstep(keep * 0.8, keep, aRandom.y);

  if (kept <= 0.0) {
    return;
  }

  float veil = 1.0 - 0.94 * smoothstep(0.3, 1.9, near);
  vec3 scanned = mix(synthetic(), aColour, uTint);
  float luma = dot(scanned, weights);
  vec3 map = graded(scanned);
  float ring = length(position - uWaveAt);
  float lead = (uFront - ring) / uWaveBand;
  float crest = exp(-lead * lead) * uWave;
  float wake = smoothstep(0.0, 1.0, lead) * uWave * 0.16;
  float away = length(position - uBeaconAt) / uBeaconReach;
  float glow = exp(-away * away) * uBeacon * (0.8 + 0.2 * sin(uTime * 2.6 - away * 5.0));
  float around = length(position - uLampAt) / uLampReach;
  float lamp = exp(-around * around) * uLamp;
  float rim = exp(-pow((over + uBand) / uBand, 2.0) * 5.0) * uRim;
  float far = smoothstep(uFocus * uFogStart, uFocus * uFogEnd, w) * uHaze;

  map = min(map, vec3(uWhite));
  map = mix(map, map * vec3(0.82, 0.98, 1.1), clamp(wake * 5.0 + lamp * 0.8, 0.0, 1.0));
  map += uWaveColour * crest * uWaveGain * (1.0 - 0.6 * luma);
  map *= 1.0 + glow * 0.14;
  map *= mix(1.0, mix(0.4, 1.0, exp(-away * away * 0.5)), uSpot);
  float pool = exp(-away * away * 5.0) * uSpot;
  float can = smoothstep(0.12, 0.4, scanned.r - max(scanned.g, scanned.b));
  map = min(map * (1.0 + pool * 0.22), vec3(0.97));
  map += vec3(0.4, 0.78, 1.25) * rim * uRimGain;
  map = mix(map, vec3(dot(map, weights)), uMono);
  map += mix(vec3(1.0, 0.45, 0.1), uAccent, uMono) * glow * 0.06;
  map += mix(vec3(1.0, 0.1, 0.07), uAccent, uMono) * pool * can * (0.75 + 0.2 * sin(uTime * 3.0));
  map *= mix(1.0, 1.0 - uFog, far);
  map *= mix(1.0, 0.5, ghost);
  map = mix(map, map * 0.42, uDim);

  vColour = vec4(map, veil * kept * under * mix(1.0, 0.62, ghost) * (1.0 - 0.94 * opened));
  vShape = vec4(along, 0.5 * streak / sprite, 0.5 * size / sprite);
  vSoft = mix(0.3, 0.0, clamp(blur / size, 0.0, 1.0));
  gl_Position = clip;
  gl_PointSize = sprite * (1.0 + crest * 0.4);
#endif
}
`;

export const cloudFragment = /* glsl */ `
varying vec4 vColour;
varying vec4 vShape;
varying float vSoft;

void main() {
#ifdef PREPASS
  vec2 c = gl_PointCoord - 0.5;

  if (dot(c, c) > 0.25) {
    discard;
  }

  gl_FragColor = vec4(0.0);
#else
  vec2 p = gl_PointCoord - 0.5;

  p.y = -p.y;

  float along = clamp(dot(p, vShape.xy), -vShape.z, vShape.z);
  float d = length(p - vShape.xy * along) / vShape.w;

  if (d >= 1.0) {
    discard;
  }

  gl_FragColor = vec4(vColour.rgb, vColour.a * (1.0 - smoothstep(vSoft, 1.0, d)));
#endif
}
`;

export const dotsVertex = /* glsl */ `
uniform float uHead;
uniform float uHeadGlow;
uniform float uTail;
uniform float uWalked;
uniform float uTime;
uniform float uFlow;
uniform float uFlowSpeed;
uniform vec3 uWait;
uniform float uWave;
uniform float uPixelRatio;
uniform float uSize;
uniform vec2 uLimits;
uniform float uGain;
uniform float uViewHeight;
uniform float uCut;
uniform float uAmber;
uniform float uAmberAt;
uniform float uAmberSpan;
uniform float uMono;
uniform vec3 uColour;

attribute float aAlong;

varying vec4 vColour;

void main() {
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);

  float w = max(gl_Position.w, 0.001);
  float shown = step(aAlong, uHead) * (1.0 - smoothstep(uCut - 0.3, uCut, position.z));
  float head = exp(-max(uHead - aAlong, 0.0) / uTail) * uHeadGlow;
  float pulse = pow(0.5 + 0.5 * sin(aAlong * uWave - uTime * uFlowSpeed), 6.0) * uFlow;
  float ahead = smoothstep(uWalked - 0.6, uWalked + 0.6, aAlong);
  float blocked = (1.0 - smoothstep(uAmberSpan * 0.7, uAmberSpan, abs(aAlong - uAmberAt))) * uAmber;
  float beat = 0.6 + 0.4 * sin(uTime * 7.5);
  float pixelsPerMetre = projectionMatrix[1][1] * uViewHeight * 0.5 / w;
  float size = uSize * pixelsPerMetre * (1.0 + head * 0.9 + pulse * 0.7 + blocked * 0.5 * beat);
  float pixels = clamp(size, uLimits.x * uPixelRatio, uLimits.y * uPixelRatio * (1.0 + pulse * 0.5));
  vec3 lit = mix(uColour, mix(vec3(1.25, 1.5, 1.7), vec3(1.5), uMono), clamp(head + pulse * 0.8, 0.0, 1.0));
  vec3 colour = mix(lit, uWait * beat, blocked);

  vColour = vec4(
    colour * mix(0.34, 1.0, ahead),
    uGain * shown * clamp(0.62 + head + pulse * 0.8 + blocked, 0.0, 1.0) * mix(0.5, 1.0, ahead)
  );
  gl_PointSize = pixels * shown * mix(0.7, 1.0, ahead);
}
`;

export const dotsFragment = /* glsl */ `
varying vec4 vColour;

void main() {
  vec2 c = gl_PointCoord - 0.5;
  float d = length(c) * 2.0;

  if (d > 1.0) {
    discard;
  }

  float core = 1.0 - smoothstep(0.35, 0.9, d);

  gl_FragColor = vec4(vColour.rgb, core * vColour.a);
}
`;

export const graphVertex = /* glsl */ `
uniform float uFront;
uniform float uBand;
uniform float uGain;
uniform float uRest;
uniform float uMono;
uniform float uPixelRatio;
uniform float uCut;
uniform vec2 uLimits;

attribute float aAlong;

varying vec4 vColour;

void main() {
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);

  float behind = uFront - aAlong;
  float lit = smoothstep(0.0, uBand * 0.35, behind);
  float head = exp(-max(behind, 0.0) / uBand) * step(0.0, behind);
  float under = 1.0 - smoothstep(uCut - 0.3, uCut, position.z);
  vec3 colour = mix(vec3(0.24, 0.42, 0.9), vec3(0.32, 0.66, 0.95), lit);
  vec3 lead = mix(colour, vec3(1.1, 1.5, 1.8), clamp(head, 0.0, 1.0));

  vColour = vec4(
    mix(lead, vec3(dot(lead, vec3(0.299, 0.587, 0.114))) * 1.3, uMono),
    uGain * under * clamp(uRest + lit * 0.34 + head, 0.0, 1.0)
  );
  gl_PointSize = mix(uLimits.x, uLimits.y, clamp(lit * 0.25 + head, 0.0, 1.0)) * uPixelRatio;
}
`;

export const graphFragment = /* glsl */ `
varying vec4 vColour;

void main() {
#ifdef DISC
  float d = length(gl_PointCoord - 0.5) * 2.0;

  if (d > 1.0) {
    discard;
  }

  gl_FragColor = vec4(vColour.rgb, vColour.a * (1.0 - smoothstep(0.55, 1.0, d)));
#else
  gl_FragColor = vec4(vColour.rgb, vColour.a * 0.6);
#endif
}
`;

export const figureVertex = /* glsl */ `
uniform float uTime;
uniform float uBlock;
uniform float uBlockSwing;
uniform float uAmber;
uniform float uGain;
uniform float uCut;
uniform float uSize;
uniform float uPixelRatio;
uniform float uViewHeight;
uniform vec2 uLimits;
uniform vec3 uColour;
uniform vec3 uAt;
uniform vec3 uWait;
uniform vec2 uHeading;
uniform float uStride;
uniform float uSwing;
uniform float uSeat;

attribute vec2 aLimb;
attribute vec3 aFrom;
attribute vec3 aTo;
attribute vec3 aClock;

varying vec4 vColour;

void main() {
#ifdef SOLO
  vec3 base = uAt;
  vec2 heading = uHeading;
  float stride = uStride;
  float swing = uSwing;
  float warn = 0.0;
#else
  vec3 span = aTo - aFrom;
  float reach = max(length(span), 0.001);
  float cycle = fract(aClock.x + uTime * aClock.y / (2.0 * reach));
  float there = 1.0 - abs(2.0 * cycle - 1.0);
  float eased = there * there * (3.0 - 2.0 * there);
  float part = mix(eased, uBlock, aClock.z);
  float turned = mix(cycle < 0.5 ? 1.0 : -1.0, 1.0, aClock.z);
  vec3 base = aFrom + span * part;
  vec2 heading = span.xy / max(length(span.xy), 0.001) * turned;
  float stride = part * reach * 4.5;
  float swing = mix(4.0 * there * (1.0 - there), uBlockSwing, aClock.z);
  float warn = aClock.z * uAmber;
#endif

  vec3 p = position;
  float angle = aLimb.x * swing * 0.6 * sin(stride);
  float drop = p.z - aLimb.y;

  p.x = p.x * cos(angle) - drop * sin(angle);
  p.z = aLimb.y + position.x * sin(angle) + drop * cos(angle);

  vec3 seated = position;

  if (abs(aLimb.y - 0.9) < 0.01) {
    float u = clamp((position.z - 0.03) / 0.87, 0.0, 1.0);
    seated.x = u > 0.5 ? (1.0 - u) / 0.5 * 0.43 : 0.43 + position.x;
    seated.z = u > 0.5 ? 0.47 + position.x : 0.03 + u / 0.5 * 0.44;
  } else {
    seated.x = position.x + 0.1 * (position.z - 0.88);
    seated.z = position.z - 0.43;
  }

  p = mix(p, seated, uSeat);

  vec3 world = base + vec3(heading * p.x + vec2(-heading.y, heading.x) * p.y, p.z);

  gl_Position = projectionMatrix * modelViewMatrix * vec4(world, 1.0);

  float w = max(gl_Position.w, 0.001);
  float pixelsPerMetre = projectionMatrix[1][1] * uViewHeight * 0.5 / w;
  float under = 1.0 - smoothstep(uCut - 1.2, uCut - 0.6, base.z);
  float shade = 0.62 + 0.38 * smoothstep(0.0, 1.7, position.z);
  vec3 colour = mix(uColour, uWait * (0.7 + 0.3 * sin(uTime * 7.5)), warn);

  float near = smoothstep(7.0, 30.0, uSize * pixelsPerMetre / uPixelRatio);

  vColour = vec4(colour * shade * mix(1.0, 0.6, near), uGain * under * mix(1.0, 0.9, near));
  gl_PointSize = clamp(uSize * mix(1.0, 0.62, near) * pixelsPerMetre, uLimits.x * uPixelRatio, uLimits.y * uPixelRatio) * step(0.001, uGain * under);
}
`;

export const figureFragment = /* glsl */ `
varying vec4 vColour;

void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;

  if (d > 1.0) {
    discard;
  }

  float core = 1.0 - smoothstep(0.42, 0.78, d);

  gl_FragColor = vec4(vColour.rgb * mix(0.1, 1.0, core), vColour.a * (1.0 - smoothstep(0.84, 1.0, d)));
}
`;

export const finishVertex = /* glsl */ `
varying vec2 vUv;

void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

export const finishFragment = /* glsl */ `
uniform sampler2D tDiffuse;
uniform vec2 uTexel;
uniform float uTime;
uniform float uFade;
uniform float uGrain;
uniform float uFringe;
uniform float uVignette;
uniform float uExposure;
uniform float uMono;

varying vec2 vUv;

float hash(vec2 at) {
  return fract(sin(dot(at, vec2(12.9898, 78.233))) * 43758.5453);
}

vec3 shoulder(vec3 colour) {
  vec3 over = max(colour - 0.72, vec3(0.0));

  return min(colour, vec3(0.72)) + 0.28 * (1.0 - exp(-over / 0.28));
}

void main() {
  vec2 centred = vUv - 0.5;
  float aspect = uTexel.y / uTexel.x;
  float edge = length(centred * vec2(min(aspect, 1.6) / 1.6 * 1.25 + 0.2, 1.3));
  vec2 shift = centred * edge * edge * uFringe;
  vec3 colour = vec3(
    texture2D(tDiffuse, vUv + shift).r,
    texture2D(tDiffuse, vUv).g,
    texture2D(tDiffuse, vUv - shift).b
  );
  float luma = dot(colour, vec3(0.299, 0.587, 0.114));

  colour = mix(vec3(luma), colour, 1.06);
  colour += vec3(-0.012, 0.004, 0.03) * (1.0 - smoothstep(0.0, 0.5, luma)) * (1.0 - uMono);
  colour *= mix(vec3(1.0), vec3(1.04, 1.0, 0.95), smoothstep(0.35, 1.0, luma) * (1.0 - uMono));
  colour = shoulder(colour * uExposure);
  colour *= 1.0 - uVignette * smoothstep(0.42, 1.05, edge);
  colour += (hash(gl_FragCoord.xy + fract(uTime) * 311.7) - 0.5) * uGrain * (0.55 + 0.45 * (1.0 - luma));
  colour *= 1.0 - uFade;

  gl_FragColor = vec4(max(colour, vec3(0.0)), 1.0);
}
`;

export const skyVertex = /* glsl */ `
varying vec3 vDirection;

void main() {
  vDirection = position;

  vec4 clip = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.0);

  gl_Position = clip.xyww;
}
`;

export const skyFragment = /* glsl */ `
uniform vec3 uBackground;
uniform vec3 uHorizon;

varying vec3 vDirection;

float grain(vec2 at) {
  return fract(sin(dot(at, vec2(12.9898, 78.233))) * 43758.5453);
}

void main() {
  vec3 direction = normalize(vDirection);
  float band = exp(-abs(direction.z + 0.12) * 2.6);
  float drift = 0.5 + 0.5 * sin(atan(direction.y, direction.x) * 2.0 + 0.8);
  vec3 colour = uBackground;

  colour += uHorizon * band * (0.35 + 0.65 * drift);
  colour += (grain(gl_FragCoord.xy) - 0.5) / 255.0;

  gl_FragColor = vec4(colour, 1.0);
}
`;

export const starsVertex = /* glsl */ `
uniform float uTime;
uniform float uTwinkle;
uniform float uPixelRatio;
uniform float uMono;

attribute vec3 aStar;

varying vec3 vColour;
varying float vFlare;

void main() {
  vec4 clip = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.0);

  gl_Position = clip.xyww;

  float twinkle = mix(1.0, 0.72 + 0.28 * sin(uTime * (0.6 + aStar.y * 1.4) + aStar.y * 6.2832), uTwinkle);

  vFlare = aStar.z;
  vColour = mix(mix(vec3(0.72, 0.8, 1.0), vec3(1.0, 0.93, 0.84), aStar.y), vec3(0.86), uMono) * aStar.x * twinkle;
  gl_PointSize = mix(1.0 + aStar.x * 2.2, 11.0 + aStar.x * 16.0, aStar.z) * uPixelRatio;
}
`;

export const starsFragment = /* glsl */ `
varying vec3 vColour;
varying float vFlare;

void main() {
  vec2 c = (gl_PointCoord - 0.5) * 2.0;
  float d = length(c);
  float disc = 1.0 - smoothstep(0.0, 1.0, d);
  float core = exp(-d * d * 38.0);
  float halo = exp(-d * 5.0) * 0.32;
  float rays = (exp(-abs(c.x) * 26.0) + exp(-abs(c.y) * 26.0)) * exp(-d * 3.2) * 0.55;
  float light = mix(disc * disc, (core + halo + rays) * (1.0 - smoothstep(0.7, 1.0, d)), vFlare);

  gl_FragColor = vec4(vColour * light, 1.0);
}
`;

export const glowVertex = /* glsl */ `
varying vec2 vUv;

void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

export const glowFragment = /* glsl */ `
uniform vec3 uColour;
uniform float uGain;

varying vec2 vUv;

void main() {
  float d = length(vUv - 0.5) * 2.0;
  float s = pow(max(1.0 - d, 0.0), 2.4);

  gl_FragColor = vec4(uColour * s * uGain, 1.0);
}
`;
