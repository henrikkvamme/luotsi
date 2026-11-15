import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import type { RefObject } from "react";
import { BufferAttribute, BufferGeometry, Matrix4, Vector2, Vector3 } from "three";
import type { ShaderMaterial } from "three";

import type { Scan } from "#/domain/scan.ts";

import { between, mix, noise } from "./maths.ts";
import type { Plan, Scale } from "./plan.ts";
import { cloudFragment, cloudSceneUniforms, cloudVertex, styleUniforms } from "./shaders.ts";
import type { UniformSet } from "./shaders.ts";
import { defaultStyle } from "./style.ts";
import type { VenueStyle } from "./style.ts";
import {
  applyUniforms,
  setUniform,
  setUniformMatrix,
  setUniformVector,
  uniformsOf,
} from "./uniforms.ts";
import type { Playhead } from "./timeline.ts";

const prepass = { PREPASS: "" };

const cloudGeometry = (scan: Scan) => {
  const geometry = new BufferGeometry();
  const random = new Float32Array(scan.count * 2);

  for (let index = 0; index < scan.count; index += 1) {
    random[index * 2] = noise(index * 0.731 + 17.3);
    random[index * 2 + 1] = noise(index);
  }

  geometry.setAttribute("position", new BufferAttribute(scan.positions, 3));
  geometry.setAttribute("aColour", new BufferAttribute(scan.colours, 3));
  geometry.setAttribute("aRandom", new BufferAttribute(random, 2));

  return geometry;
};

const cloudUniforms = (scan: Scan, scale: Scale, plan: Plan, look: UniformSet) => ({
  ...uniformsOf(cloudSceneUniforms({ ...scale, hasColour: scan.hasColour }), look),
  uBeaconAt: { value: new Vector3(...plan.aim) },
  uLampAt: { value: new Vector3(...plan.origin) },
  uViewProjectionBefore: { value: new Matrix4() },
  uViewport: { value: new Vector2(1920, 1080) },
  uWaveAt: { value: new Vector3(...plan.origin) },
  uWaveBand: { value: Math.max(scale.reach * 0.05, plan.span * 0.05) },
});

const slots = styleUniforms(defaultStyle, 1).cloud;

interface Before {
  primed: boolean;
  viewProjection: Matrix4;
}

export const Cloud = ({
  dimmed,
  plan,
  playheadRef,
  scale,
  scan,
  style,
}: {
  readonly dimmed: boolean;
  readonly plan: Plan;
  readonly playheadRef: RefObject<Playhead>;
  readonly scale: Scale;
  readonly scan: Scan;
  readonly style: VenueStyle;
}) => {
  const colourMaterialRef = useRef<ShaderMaterial>(null);
  const depthMaterialRef = useRef<ShaderMaterial>(null);
  const dimRef = useRef(0);
  const beforeRef = useRef<Before>({ primed: false, viewProjection: new Matrix4() });
  const geometry = useMemo(() => cloudGeometry(scan), [scan]);
  const pixelRatio = useThree((state) => state.viewport.dpr);
  const look = useMemo(() => styleUniforms(style, pixelRatio).cloud, [style, pixelRatio]);
  const uniforms = useMemo(() => cloudUniforms(scan, scale, plan, slots), [scan, scale, plan]);
  const current = useMemo(() => new Matrix4(), []);
  const ring = between(plan.origin, plan.target) / plan.span;

  useEffect(
    () => () => {
      geometry.dispose();
    },
    [geometry],
  );

  useFrame((state, delta) => {
    const colour = colourMaterialRef.current;
    const depth = depthMaterialRef.current;
    const playhead = playheadRef.current;
    const before = beforeRef.current;

    if (colour === null || depth === null) {
      return;
    }

    const width = state.size.width * pixelRatio;
    const height = state.size.height * pixelRatio;

    state.camera.updateMatrixWorld();
    current.multiplyMatrices(state.camera.projectionMatrix, state.camera.matrixWorldInverse);

    if (!before.primed) {
      before.primed = true;
      before.viewProjection.copy(current);
    }

    dimRef.current = mix(dimRef.current, dimmed ? 1 : 0, 1 - Math.exp(-delta * 3));

    for (const material of [depth, colour]) {
      const viewport: unknown = material.uniforms.uViewport?.value;

      if (viewport instanceof Vector2) {
        viewport.set(width, height);
      }

      setUniform(material, "uCut", playhead.cut);
      setUniform(material, "uGhost", playhead.ghost);
      setUniform(material, "uFocus", playhead.focus);
      applyUniforms(material, look);
      setUniform(material, "uClear", playhead.clear);
      setUniformVector(material, "uLampAt", playhead.walk.at);
    }

    setUniform(colour, "uShutter", delta > 0 ? playhead.shutter / Math.min(delta, 0.05) : 0);
    setUniform(colour, "uDof", playhead.dof * style.bokeh);
    setUniform(colour, "uDim", dimRef.current);
    setUniform(colour, "uRim", playhead.rim);
    setUniform(colour, "uFront", playhead.front * ring);
    setUniform(colour, "uWave", playhead.wave);
    setUniform(colour, "uBeacon", playhead.beacon);
    setUniform(colour, "uSpot", playhead.spot);
    setUniform(colour, "uLamp", playhead.lamp);
    setUniform(colour, "uTime", playhead.time);
    setUniform(colour, "uMaxStreak", Math.min(width, height) * 0.022);
    setUniformMatrix(colour, "uViewProjectionBefore", before.viewProjection);

    before.viewProjection.copy(current);
  });

  return (
    <>
      <points frustumCulled={false} geometry={geometry} renderOrder={1}>
        <shaderMaterial
          colorWrite={false}
          defines={prepass}
          fragmentShader={cloudFragment}
          ref={depthMaterialRef}
          uniforms={uniforms}
          vertexShader={cloudVertex}
        />
      </points>
      <points frustumCulled={false} geometry={geometry} renderOrder={2}>
        <shaderMaterial
          depthWrite={false}
          fragmentShader={cloudFragment}
          ref={colourMaterialRef}
          transparent
          uniforms={uniforms}
          vertexShader={cloudVertex}
        />
      </points>
    </>
  );
};
