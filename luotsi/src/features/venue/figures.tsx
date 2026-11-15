import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import type { RefObject } from "react";
import { AdditiveBlending, BufferAttribute, BufferGeometry, Color, Vector2, Vector3 } from "three";
import type { Group, MeshBasicMaterial, ShaderMaterial } from "three";

import { clamp } from "./maths.ts";
import type { Triple } from "./maths.ts";
import type { Crowd as CrowdPlan, Scale, Walker } from "./plan.ts";
import {
  figureFragment,
  figureVertex,
  glowFragment,
  glowVertex,
  styleUniforms,
} from "./shaders.ts";
import type { UniformSet } from "./shaders.ts";
import { rgbOf } from "./style.ts";
import type { Rgb, VenueStyle } from "./style.ts";
import {
  applyUniforms,
  setUniform,
  setUniformPair,
  setUniformVector,
  uniformsOf,
} from "./uniforms.ts";
import { pixelSpan } from "./stage.ts";
import type { Playhead, Walk } from "./timeline.ts";

interface Body {
  readonly limbs: number[];
  readonly offsets: number[];
}

const turn = 2.399963;

const bodyOf = (): Body => {
  const body: Body = { limbs: [], offsets: [] };

  for (let index = 0; index < 26; index += 1) {
    const rise = 1 - (2 * (index + 0.5)) / 26;
    const flat = Math.sqrt(1 - rise * rise);

    body.offsets.push(
      Math.cos(index * turn) * flat * 0.105,
      Math.sin(index * turn) * flat * 0.105,
      1.62 + rise * 0.115,
    );
    body.limbs.push(0, 0);
  }

  for (let index = 0; index < 54; index += 1) {
    const part = (index + 0.5) / 54;

    body.offsets.push(
      Math.cos(index * turn) * 0.095,
      Math.sin(index * turn) * (0.15 + 0.05 * part),
      0.88 + part * 0.58,
    );
    body.limbs.push(0, 0);
  }

  for (const side of [-1, 1]) {
    for (let index = 0; index < 24; index += 1) {
      const part = (index + 0.5) / 24;
      const girth = 0.045 + 0.02 * part;

      body.offsets.push(
        Math.cos(index * turn) * girth,
        side * 0.095 + Math.sin(index * turn) * girth,
        0.03 + part * 0.87,
      );
      body.limbs.push(side, 0.9);
    }

    for (let index = 0; index < 13; index += 1) {
      const part = (index + 0.5) / 13;

      body.offsets.push(
        Math.cos(index * turn) * 0.038,
        side * 0.25 + Math.sin(index * turn) * 0.038,
        0.84 + part * 0.58,
      );
      body.limbs.push(side * -0.8, 1.42);
    }
  }

  return body;
};

const body = bodyOf();

const dots = body.offsets.length / 3;

interface Cast {
  readonly from: Triple;
  readonly pace: number;
  readonly phase: number;
  readonly role: number;
  readonly to: Triple;
}

const figureGeometry = (cast: readonly Cast[]) => {
  const geometry = new BufferGeometry();
  const count = Math.max(1, cast.length);
  const positions = new Float32Array(count * dots * 3);
  const limbs = new Float32Array(count * dots * 2);
  const from = new Float32Array(count * dots * 3);
  const to = new Float32Array(count * dots * 3);
  const clock = new Float32Array(count * dots * 3);

  for (const [walker, role] of cast.entries()) {
    for (let dot = 0; dot < dots; dot += 1) {
      const index = walker * dots + dot;

      positions.set(body.offsets.slice(dot * 3, dot * 3 + 3), index * 3);
      limbs.set(body.limbs.slice(dot * 2, dot * 2 + 2), index * 2);
      from.set(role.from, index * 3);
      to.set(role.to, index * 3);
      clock.set([role.phase, role.pace, role.role], index * 3);
    }
  }

  if (cast.length === 0) {
    positions.set(body.offsets);
    limbs.set(body.limbs);
  }

  geometry.setAttribute("position", new BufferAttribute(positions, 3));
  geometry.setAttribute("aLimb", new BufferAttribute(limbs, 2));
  geometry.setAttribute("aFrom", new BufferAttribute(from, 3));
  geometry.setAttribute("aTo", new BufferAttribute(to, 3));
  geometry.setAttribute("aClock", new BufferAttribute(clock, 3));

  return geometry;
};

const castOf = (crowd: CrowdPlan): readonly Cast[] => [
  ...crowd.walkers.map((walker: Walker) => ({ ...walker, role: 0 })),
  ...(crowd.crossing === undefined
    ? []
    : [{ from: crowd.crossing.from, pace: 0, phase: 0, role: 1, to: crowd.crossing.to }]),
];

const figureUniforms = (look: UniformSet, size: number) => ({
  ...uniformsOf(look),
  uAmber: { value: 0 },
  uAt: { value: new Vector3() },
  uBlock: { value: 0 },
  uBlockSwing: { value: 0 },
  uCut: { value: 1_000_000 },
  uGain: { value: 0 },
  uHeading: { value: new Vector2(1, 0) },
  uLimits: { value: new Vector2(1.5, 46) },
  uPixelRatio: { value: 1 },
  uSeat: { value: 0 },
  uSize: { value: size },
  uStride: { value: 0 },
  uSwing: { value: 0 },
  uTime: { value: 0 },
  uViewHeight: { value: 1080 },
});

export const Crowd = ({
  crowd,
  playheadRef,
  style,
}: {
  readonly crowd: CrowdPlan;
  readonly playheadRef: RefObject<Playhead>;
  readonly style: VenueStyle;
}) => {
  const materialRef = useRef<ShaderMaterial>(null);
  const geometry = useMemo(() => figureGeometry(castOf(crowd)), [crowd]);
  const look = useMemo(() => styleUniforms(style, 1).crowd, [style]);
  const uniforms = useMemo(() => figureUniforms(look, 0.062), [look]);

  useEffect(
    () => () => {
      geometry.dispose();
    },
    [geometry],
  );

  useFrame((state) => {
    const material = materialRef.current;
    const playhead = playheadRef.current;

    if (material === null) {
      return;
    }

    applyUniforms(material, look);
    setUniform(material, "uTime", playhead.time);
    setUniform(material, "uBlock", playhead.block);
    setUniform(material, "uBlockSwing", playhead.blockSwing);
    setUniform(material, "uAmber", playhead.amber);
    setUniform(material, "uCut", playhead.cut);
    setUniform(material, "uGain", 1);
    setUniform(material, "uPixelRatio", state.viewport.dpr);
    setUniform(material, "uViewHeight", state.size.height * state.viewport.dpr);
  });

  return (
    <points frustumCulled={false} geometry={geometry} renderOrder={3}>
      <shaderMaterial
        depthWrite={false}
        fragmentShader={figureFragment}
        ref={materialRef}
        transparent
        uniforms={uniforms}
        vertexShader={figureVertex}
      />
    </points>
  );
};

const solo = { SOLO: "" };

const white = new Color(1, 1, 1);

const rings = [0, 0.5];

const stem: Triple[] = [
  [0, 0, 0],
  [0, 0, 1],
];

const tinted = (colour: Rgb) => new Color(colour[0], colour[1], colour[2]);

export const Wearer = ({
  colour,
  scale,
  style,
  walkRef,
}: {
  readonly colour: string;
  readonly scale: Scale;
  readonly style: VenueStyle;
  readonly walkRef: RefObject<{ readonly walk: Walk; readonly time: number }>;
}) => {
  const groupRef = useRef<Group>(null);
  const floorRef = useRef<Group>(null);
  const postRef = useRef<Group>(null);
  const firstRef = useRef<Group>(null);
  const secondRef = useRef<Group>(null);
  const firstMaterialRef = useRef<MeshBasicMaterial>(null);
  const secondMaterialRef = useRef<MeshBasicMaterial>(null);
  const figureRef = useRef<ShaderMaterial>(null);
  const size = clamp(scale.radius / 22, 0.2, 1);
  const geometry = useMemo(() => figureGeometry([]), []);
  const tone = useMemo(() => tinted(rgbOf(colour)), [colour]);

  const bright = useMemo(
    () => tone.clone().lerp(white, 0.3).multiplyScalar(style.wearerBrightness),
    [tone, style.wearerBrightness],
  );

  const look = useMemo((): UniformSet => {
    const { colours, numbers } = styleUniforms(style, 1).wearer;

    return {
      colours: [...colours, ["uColour", [bright.r, bright.g, bright.b]]],
      numbers,
    };
  }, [style, bright]);

  const uniforms = useMemo(() => figureUniforms(look, 0.07), [look]);
  const glow = useMemo(() => ({ uColour: { value: tone }, uGain: { value: 0.55 } }), [tone]);

  useEffect(
    () => () => {
      geometry.dispose();
    },
    [geometry],
  );

  useFrame((state) => {
    const group = groupRef.current;
    const floor = floorRef.current;
    const post = postRef.current;
    const figure = figureRef.current;
    const { time, walk } = walkRef.current;

    if (group === null || floor === null || post === null || figure === null) {
      return;
    }

    group.visible = walk.shown > 0.002;
    group.position.set(walk.at[0], walk.at[1], walk.at[2] + scale.spacing * 0.5);

    const pixel = pixelSpan(state.camera, group.position, state.size.height);

    floor.scale.setScalar(clamp(pixel * 20, 0.55 * size, 6 * size) * walk.shown);
    post.position.set(0, 0, 1.9);
    post.scale.set(1, 1, Math.max(0.0001, pixel * 54 * walk.shown));
    applyUniforms(figure, look);
    setUniformVector(figure, "uAt", walk.at);
    setUniformPair(figure, "uHeading", walk.heading);
    setUniform(figure, "uStride", walk.stride);
    setUniform(figure, "uSwing", walk.swing);
    setUniform(figure, "uSeat", walk.seat);
    setUniform(figure, "uTime", time);
    setUniform(figure, "uGain", walk.shown);
    setUniform(figure, "uPixelRatio", state.viewport.dpr);
    setUniform(figure, "uViewHeight", state.size.height * state.viewport.dpr);

    for (const [index, offset] of rings.entries()) {
      const ring = index === 0 ? firstRef.current : secondRef.current;
      const material = index === 0 ? firstMaterialRef.current : secondMaterialRef.current;
      const phase = (time * 0.55 + offset) % 1;

      ring?.scale.setScalar(1 + phase * 3.2);

      if (material !== null) {
        material.opacity = (1 - phase) ** 1.5 * 0.9;
      }
    }
  });

  return (
    <>
      <group ref={groupRef} visible={false}>
        <group ref={floorRef}>
          <mesh renderOrder={6}>
            <planeGeometry args={[3.6, 3.6]} />
            <shaderMaterial
              blending={AdditiveBlending}
              depthTest={false}
              depthWrite={false}
              fragmentShader={glowFragment}
              transparent
              uniforms={glow}
              vertexShader={glowVertex}
            />
          </mesh>
          <group ref={firstRef}>
            <mesh renderOrder={7}>
              <ringGeometry args={[0.3, 0.335, 48]} />
              <meshBasicMaterial
                color={bright}
                depthTest={false}
                depthWrite={false}
                ref={firstMaterialRef}
                toneMapped={false}
                transparent
              />
            </mesh>
          </group>
          <group ref={secondRef}>
            <mesh renderOrder={7}>
              <ringGeometry args={[0.3, 0.335, 48]} />
              <meshBasicMaterial
                color={bright}
                depthTest={false}
                depthWrite={false}
                ref={secondMaterialRef}
                toneMapped={false}
                transparent
              />
            </mesh>
          </group>
          <mesh renderOrder={8}>
            <ringGeometry args={[0.25, 0.3, 48]} />
            <meshBasicMaterial
              color={bright}
              depthTest={false}
              depthWrite={false}
              toneMapped={false}
              transparent
            />
          </mesh>
        </group>
        <group ref={postRef}>
          <Line
            color={tone}
            depthTest={false}
            depthWrite={false}
            lineWidth={1}
            opacity={0.55}
            points={stem}
            renderOrder={8}
            transparent
          />
        </group>
      </group>
      <points frustumCulled={false} geometry={geometry} renderOrder={9}>
        <shaderMaterial
          defines={solo}
          depthTest={false}
          depthWrite={false}
          fragmentShader={figureFragment}
          ref={figureRef}
          transparent
          uniforms={uniforms}
          vertexShader={figureVertex}
        />
      </points>
    </>
  );
};
