import { Billboard, Line, Text } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import type { RefObject } from "react";
import { BufferAttribute, BufferGeometry, Vector2 } from "three";
import type { Group, MeshBasicMaterial, ShaderMaterial } from "three";

import type { Scan } from "#/domain/scan.ts";
import type { LiveState } from "#/domain/venue.ts";

import { Wearer } from "./figures.tsx";
import { clamp, mix, smoother } from "./maths.ts";
import type { Triple } from "./maths.ts";
import { graphOf, routeDots, routePath } from "./plan.ts";
import type { DotLine, Floors, Path, Plan, Scale, WalkPlace } from "./plan.ts";
import { dotsFragment, dotsVertex, graphFragment, graphVertex, styleUniforms } from "./shaders.ts";
import type { UniformSet } from "./shaders.ts";
import { defaultStyle, rgbOf, scaled } from "./style.ts";
import type { VenueStyle } from "./style.ts";
import { applyUniforms, setUniform, setUniformPair, uniformsOf } from "./uniforms.ts";
import { pixelSpan } from "./stage.ts";
import type { Playhead, Walk } from "./timeline.ts";

const space = "#030304";

const labelFont = "/fonts/geist-mono-500.ttf";

const stem: Triple[] = [
  [0, 0, 0],
  [0, 0, 1],
];

const dotGeometry = (line: DotLine) => {
  const geometry = new BufferGeometry();

  geometry.setAttribute("position", new BufferAttribute(line.positions, 3));
  geometry.setAttribute("aAlong", new BufferAttribute(line.along, 1));

  return geometry;
};

const disc = { DISC: "" };

const routeSlots = styleUniforms(defaultStyle, 1).route;

const PlaceMarker = ({
  accent,
  chosen,
  place,
  playheadRef,
  quiet,
  total,
}: {
  readonly accent: string;
  readonly chosen: boolean;
  readonly place: WalkPlace;
  readonly playheadRef: RefObject<Playhead>;
  readonly quiet: boolean;
  readonly total: number;
}) => {
  const groupRef = useRef<Group>(null);
  const floorRef = useRef<Group>(null);
  const stemRef = useRef<Group>(null);
  const labelRef = useRef<Group>(null);
  const pulseRef = useRef<Group>(null);
  const pulseMaterialRef = useRef<MeshBasicMaterial>(null);
  const colour = chosen ? accent : "#ffffff";
  const rest = quiet ? 0.4 : 0.92;
  const strength = chosen ? 1 : rest;

  useFrame((state) => {
    const group = groupRef.current;
    const floor = floorRef.current;
    const label = labelRef.current;
    const post = stemRef.current;
    const playhead = playheadRef.current;

    if (group === null || floor === null || label === null || post === null) {
      return;
    }

    const stagger = total > 1 ? place.order / (total - 1) : 0;
    const under = 1 - smoother((place.position[2] - (playhead.cut - 1.4)) / 0.6);
    const shown = smoother((playhead.labels - stagger * 0.6) / 0.4) * under;
    const pixel = pixelSpan(state.camera, group.position, state.size.height);
    const labelPixels = clamp(state.size.height / 1080, 0.86, 1.5) * (chosen ? 14.5 : 12.5);
    const lift = Math.max(2.1, pixel * (46 + (place.order % 3) * 26)) * shown;

    group.visible = shown > 0.001;
    floor.scale.setScalar(pixel * 7 * shown);
    post.scale.set(1, 1, Math.max(0.0001, lift));
    label.position.set(0, 0, lift + pixel * 7);
    label.scale.setScalar(pixel * labelPixels * shown);

    if (pulseRef.current !== null && pulseMaterialRef.current !== null) {
      const phase = (playhead.time * 0.6) % 1;

      pulseRef.current.scale.setScalar(1 + phase * 2.6);
      pulseMaterialRef.current.opacity = (1 - phase) * 0.7;
    }
  });

  return (
    <group position={place.position} ref={groupRef} visible={false}>
      <group ref={floorRef}>
        <mesh renderOrder={5}>
          <ringGeometry args={[1.5, 1.72, 48]} />
          <meshBasicMaterial
            color={colour}
            depthTest={false}
            depthWrite={false}
            opacity={strength * 0.85}
            toneMapped={false}
            transparent
          />
        </mesh>
        <mesh renderOrder={5}>
          <circleGeometry args={[0.55, 24]} />
          <meshBasicMaterial
            color={colour}
            depthTest={false}
            depthWrite={false}
            opacity={strength}
            toneMapped={false}
            transparent
          />
        </mesh>
        {chosen ? (
          <group ref={pulseRef}>
            <mesh renderOrder={5}>
              <ringGeometry args={[1.72, 1.92, 48]} />
              <meshBasicMaterial
                color={accent}
                depthTest={false}
                depthWrite={false}
                ref={pulseMaterialRef}
                toneMapped={false}
                transparent
              />
            </mesh>
          </group>
        ) : null}
      </group>
      <group ref={stemRef}>
        <Line
          color={colour}
          depthTest={false}
          depthWrite={false}
          lineWidth={1}
          opacity={strength * 0.55}
          points={stem}
          renderOrder={5}
          transparent
        />
      </group>
      <group ref={labelRef}>
        <Billboard>
          <Text
            anchorX="center"
            anchorY="bottom"
            color={colour}
            fillOpacity={strength}
            font={labelFont}
            fontSize={1}
            letterSpacing={0.16}
            material-depthTest={false}
            material-depthWrite={false}
            outlineBlur={0.34}
            outlineColor={space}
            outlineOpacity={0.9}
            outlineWidth={0.1}
            renderOrder={12}
          >
            {place.label.toUpperCase()}
          </Text>
        </Billboard>
      </group>
    </group>
  );
};

export const Places = ({
  accent,
  destination,
  places,
  playheadRef,
  quiet,
}: {
  readonly accent: string;
  readonly destination: string | null;
  readonly places: readonly WalkPlace[];
  readonly playheadRef: RefObject<Playhead>;
  readonly quiet: boolean;
}) => (
  <>
    {places.map((place) => (
      <PlaceMarker
        accent={accent}
        chosen={place.id === destination}
        key={place.id}
        place={place}
        playheadRef={playheadRef}
        quiet={quiet}
        total={places.length}
      />
    ))}
  </>
);

export const Notice = ({
  at,
  colour,
  playheadRef,
  text,
}: {
  readonly at: Triple;
  readonly colour: string;
  readonly playheadRef: RefObject<Playhead>;
  readonly text: string;
}) => {
  const groupRef = useRef<Group>(null);

  useFrame((state) => {
    const group = groupRef.current;

    if (group === null) {
      return;
    }

    const shown = playheadRef.current.amber;
    const pixel = pixelSpan(state.camera, group.position, state.size.height);

    group.visible = shown > 0.01;
    group.scale.setScalar(pixel * clamp(state.size.height / 1080, 0.86, 1.5) * 15 * shown);
  });

  return (
    <group position={[at[0], at[1], at[2] + 2.5]} ref={groupRef} visible={false}>
      <Billboard>
        <Text
          anchorX="center"
          anchorY="bottom"
          color={colour}
          font={labelFont}
          fontSize={1}
          letterSpacing={0.24}
          material-depthTest={false}
          material-depthWrite={false}
          material-toneMapped={false}
          outlineBlur={0.34}
          outlineColor={space}
          outlineOpacity={0.9}
          outlineWidth={0.1}
          renderOrder={12}
        >
          {text}
        </Text>
      </Billboard>
    </group>
  );
};

export const Graph = ({
  feet,
  mono,
  plan,
  playheadRef,
  scale,
  scan,
}: {
  readonly feet: readonly Triple[];
  readonly mono: number;
  readonly plan: Plan;
  readonly playheadRef: RefObject<Playhead>;
  readonly scale: Scale;
  readonly scan: Scan;
}) => {
  const nodesRef = useRef<ShaderMaterial>(null);
  const edgesRef = useRef<ShaderMaterial>(null);
  const groupRef = useRef<Group>(null);

  const graph = useMemo(
    () => graphOf(scan, feet, plan, scale.spacing * 1.5),
    [scan, feet, plan, scale.spacing],
  );

  const nodes = useMemo(() => dotGeometry(graph.nodes), [graph]);
  const edges = useMemo(() => dotGeometry(graph.edges), [graph]);

  const uniforms = useMemo(
    () => ({
      uBand: { value: Math.max(plan.span * 0.12, scale.reach * 0.05) },
      uCut: { value: 1_000_000 },
      uFront: { value: 0 },
      uGain: { value: 0 },
      uLimits: { value: new Vector2(2.2, 6) },
      uPixelRatio: { value: 1 },
      uMono: { value: 1 },
      uRest: { value: 0.16 },
    }),
    [plan.span, scale.reach],
  );

  useEffect(
    () => () => {
      nodes.dispose();
      edges.dispose();
    },
    [nodes, edges],
  );

  useFrame((state) => {
    const playhead = playheadRef.current;

    if (nodesRef.current === null || edgesRef.current === null || groupRef.current === null) {
      return;
    }

    groupRef.current.visible = playhead.graph > 0.002;

    for (const material of [nodesRef.current, edgesRef.current]) {
      setUniform(material, "uFront", playhead.front);
      setUniform(material, "uGain", playhead.graph);
      setUniform(material, "uCut", playhead.cut);
      setUniform(material, "uMono", mono);
      setUniform(material, "uPixelRatio", state.viewport.dpr);
    }
  });

  return (
    <group ref={groupRef} visible={false}>
      <lineSegments frustumCulled={false} geometry={edges} renderOrder={3}>
        <shaderMaterial
          depthTest={false}
          depthWrite={false}
          fragmentShader={graphFragment}
          ref={edgesRef}
          transparent
          uniforms={uniforms}
          vertexShader={graphVertex}
        />
      </lineSegments>
      <points frustumCulled={false} geometry={nodes} renderOrder={4}>
        <shaderMaterial
          defines={disc}
          depthTest={false}
          depthWrite={false}
          fragmentShader={graphFragment}
          ref={nodesRef}
          transparent
          uniforms={uniforms}
          vertexShader={graphVertex}
        />
      </points>
    </group>
  );
};

export const RouteLine = ({
  amberAt,
  colour,
  path,
  playheadRef,
  scale,
  style,
}: {
  readonly amberAt: number | undefined;
  readonly colour: string;
  readonly path: Path;
  readonly playheadRef: RefObject<Playhead> | undefined;
  readonly scale: Scale;
  readonly style: VenueStyle;
}) => {
  const materialRef = useRef<ShaderMaterial>(null);
  const size = clamp(scale.radius / 22, 0.2, 1);
  const spacing = size * 0.16;

  const look = useMemo((): UniformSet => {
    const { colours, numbers } = styleUniforms(style, 1).route;

    return {
      colours: [...colours, ["uColour", scaled(rgbOf(colour), style.routeGlow)]],
      numbers: [...numbers, ["uSize", style.routeWidth * size]],
    };
  }, [style, colour, size]);

  const geometry = useMemo(
    () => dotGeometry(routeDots(path, spacing, scale.spacing * 2)),
    [path, spacing, scale.spacing],
  );

  const uniforms = useMemo(
    () => ({
      ...uniformsOf(routeSlots),
      uAmber: { value: 0 },
      uAmberAt: { value: amberAt ?? 0 },
      uAmberSpan: { value: spacing * 20 },
      uCut: { value: 1_000_000 },
      uFlow: { value: 1 },
      uGain: { value: 1 },
      uHead: { value: 1_000_000 },
      uHeadGlow: { value: 1 },
      uLimits: { value: new Vector2(3.6, 15) },
      uPixelRatio: { value: 1 },
      uSize: { value: spacing },
      uTail: { value: spacing * 14 },
      uTime: { value: 0 },
      uViewHeight: { value: 1080 },
      uWalked: { value: -1 },
      uWave: { value: 0.45 / spacing },
    }),
    [amberAt, spacing],
  );

  useEffect(
    () => () => {
      geometry.dispose();
    },
    [geometry],
  );

  useFrame((state) => {
    const material = materialRef.current;
    const playhead = playheadRef?.current;

    if (material === null) {
      return;
    }

    applyUniforms(material, look);
    setUniformPair(material, "uLimits", [style.routeMinPixels, 15]);
    setUniform(material, "uTime", playhead?.time ?? state.clock.elapsedTime);
    setUniform(material, "uHead", playhead?.routeHead ?? 1_000_000);
    setUniform(material, "uHeadGlow", (playhead?.routeHead ?? path.metres) < path.metres ? 1 : 0);
    setUniform(material, "uGain", playhead?.routeGain ?? 1);
    setUniform(material, "uWalked", playhead?.walked ?? -1);
    setUniform(material, "uAmber", playhead?.amber ?? 0);
    setUniform(material, "uCut", playhead?.cut ?? 1_000_000);
    setUniform(material, "uPixelRatio", state.viewport.dpr);
    setUniform(material, "uViewHeight", state.size.height * state.viewport.dpr);
  });

  return (
    <points frustumCulled={false} geometry={geometry} renderOrder={6}>
      <shaderMaterial
        depthTest={false}
        depthWrite={false}
        fragmentShader={dotsFragment}
        ref={materialRef}
        transparent
        uniforms={uniforms}
        vertexShader={dotsVertex}
      />
    </points>
  );
};

const LiveWearer = ({
  at,
  heading,
  scale,
  style,
}: {
  readonly at: Triple;
  readonly heading: number | null;
  readonly scale: Scale;
  readonly style: VenueStyle;
}) => {
  const walkRef = useRef<{ time: number; walk: Walk }>({
    time: 0,
    walk: { at, heading: [1, 0], seat: 0, shown: 1, stride: 0, swing: 0 },
  });

  useFrame((state, delta) => {
    const { walk } = walkRef.current;
    const part = 1 - Math.exp(-delta * 5);

    walkRef.current.time = state.clock.elapsedTime;
    walk.at = [
      mix(walk.at[0], at[0], part),
      mix(walk.at[1], at[1], part),
      mix(walk.at[2], at[2], part),
    ];
    walk.heading =
      heading === null
        ? walk.heading
        : [
            mix(walk.heading[0], Math.cos(heading), part),
            mix(walk.heading[1], Math.sin(heading), part),
          ];
  });

  return <Wearer colour={style.accent} scale={scale} style={style} walkRef={walkRef} />;
};

export const Guidance = ({
  feet,
  floors,
  live,
  scale,
  scan,
  style,
}: {
  readonly feet: readonly Triple[];
  readonly floors: Floors;
  readonly live: LiveState;
  readonly scale: Scale;
  readonly scan: Scan;
  readonly style: VenueStyle;
}) => {
  const path = useMemo(
    () => (live.route.length > 1 ? routePath(scan, floors, live.route) : undefined),
    [scan, floors, live.route],
  );

  const at = live.fix === null ? undefined : feet[live.fix.keyframe];

  return (
    <>
      {path === undefined ? null : (
        <RouteLine
          amberAt={undefined}
          colour={style.accent}
          path={path}
          playheadRef={undefined}
          scale={scale}
          style={style}
        />
      )}
      {live.fix === null || at === undefined ? null : (
        <LiveWearer at={at} heading={live.fix.heading} scale={scale} style={style} />
      )}
    </>
  );
};
