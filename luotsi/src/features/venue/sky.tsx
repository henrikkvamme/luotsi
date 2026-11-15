import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { AdditiveBlending, BackSide, BufferAttribute, BufferGeometry } from "three";
import type { ShaderMaterial } from "three";

import { skyFragment, skyVertex, starsFragment, starsVertex, styleUniforms } from "./shaders.ts";
import type { VenueStyle } from "./style.ts";
import { setUniform, uniformsOf } from "./uniforms.ts";

const starCount = 1100;

const hash = (seed: number) => {
  const noise = Math.sin(seed * 127.1) * 43_758.5453;

  return noise - Math.floor(noise);
};

const starGeometry = () => {
  const geometry = new BufferGeometry();
  const positions = new Float32Array(starCount * 3);
  const stars = new Float32Array(starCount * 3);

  for (let index = 0; index < starCount; index += 1) {
    const around = hash(index + 1) * Math.PI * 2;
    const rise = hash(index + 1001) * 2 - 1;
    const flat = Math.sqrt(1 - rise * rise);
    const flare = hash(index + 4001) > 0.93 ? 1 : 0;

    positions[index * 3] = Math.cos(around) * flat;
    positions[index * 3 + 1] = Math.sin(around) * flat;
    positions[index * 3 + 2] = rise;
    stars[index * 3] =
      flare === 1 ? 0.45 + hash(index + 2001) * 0.55 : 0.1 + hash(index + 2001) ** 3 * 0.6;
    stars[index * 3 + 1] = hash(index + 3001);
    stars[index * 3 + 2] = flare;
  }

  geometry.setAttribute("position", new BufferAttribute(positions, 3));
  geometry.setAttribute("aStar", new BufferAttribute(stars, 3));

  return geometry;
};

const starUniforms = () => ({
  uMono: { value: 1 },
  uPixelRatio: { value: 1 },
  uTime: { value: 0 },
  uTwinkle: { value: 1 },
});

export const Sky = ({ still, style }: { readonly still: boolean; readonly style: VenueStyle }) => {
  const starsRef = useRef<ShaderMaterial>(null);
  const geometry = useMemo(() => starGeometry(), []);
  const stars = useMemo(() => starUniforms(), []);
  const sky = useMemo(() => uniformsOf(styleUniforms(style, 1).sky), [style]);

  useEffect(
    () => () => {
      geometry.dispose();
    },
    [geometry],
  );

  useFrame((state) => {
    const material = starsRef.current;

    if (material === null) {
      return;
    }

    setUniform(material, "uTime", state.clock.elapsedTime);
    setUniform(material, "uTwinkle", still ? 0 : 1);
    setUniform(material, "uMono", style.mono);
    setUniform(material, "uPixelRatio", state.viewport.dpr);
  });

  return (
    <>
      <mesh frustumCulled={false} renderOrder={-2}>
        <sphereGeometry args={[1, 32, 16]} />
        <shaderMaterial
          depthTest={false}
          depthWrite={false}
          fragmentShader={skyFragment}
          side={BackSide}
          uniforms={sky}
          vertexShader={skyVertex}
        />
      </mesh>
      <points frustumCulled={false} geometry={geometry} renderOrder={-1}>
        <shaderMaterial
          blending={AdditiveBlending}
          depthTest={false}
          depthWrite={false}
          fragmentShader={starsFragment}
          ref={starsRef}
          transparent
          uniforms={stars}
          vertexShader={starsVertex}
        />
      </points>
    </>
  );
};
