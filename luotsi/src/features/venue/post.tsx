import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import type { RefObject } from "react";
import { Vector2 } from "three";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { ShaderPass } from "three/examples/jsm/postprocessing/ShaderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";

import { capture } from "./capture.tsx";
import { nextRatio, resolutionOf } from "./resolution.ts";
import { finishFragment, finishVertex, styleUniforms } from "./shaders.ts";
import type { StyleUniforms } from "./shaders.ts";
import type { VenueStyle } from "./style.ts";
import type { Playhead } from "./timeline.ts";
import { applyUniforms, setUniform, setUniformPair } from "./uniforms.ts";

const finishShader = () => ({
  fragmentShader: finishFragment,
  uniforms: {
    tDiffuse: { value: null },
    uExposure: { value: 1.06 },
    uFade: { value: 0 },
    uFringe: { value: 0.006 },
    uGrain: { value: 0.045 },
    uMono: { value: 1 },
    uTexel: { value: new Vector2(1 / 1920, 1 / 1080) },
    uTime: { value: 0 },
    uVignette: { value: 0.5 },
  },
  vertexShader: finishVertex,
});

const bloomScale = 4;

const tune = (bloom: UnrealBloomPass, look: StyleUniforms["bloom"]) => {
  bloom.strength = look.strength;
  bloom.radius = look.radius;
  bloom.threshold = look.threshold;
};

export const Post = ({
  playheadRef,
  still,
  style,
}: {
  readonly playheadRef: RefObject<Playhead>;
  readonly still: boolean;
  readonly style: VenueStyle;
}) => {
  const renderer = useThree((state) => state.gl);
  const scene = useThree((state) => state.scene);
  const camera = useThree((state) => state.camera);
  const size = useThree((state) => state.size);
  const pixelRatio = useThree((state) => state.viewport.dpr);
  const setDpr = useThree((state) => state.setDpr);

  const resolutionRef = useRef(
    resolutionOf(typeof window === "undefined" ? 1 : window.devicePixelRatio),
  );

  const stack = useMemo(() => {
    const composer = new EffectComposer(renderer);
    const finish = new ShaderPass(finishShader());
    const bloom = new UnrealBloomPass(new Vector2(960, 540), 0.75, 0.55, 1);

    composer.addPass(new RenderPass(scene, camera));
    composer.addPass(bloom);
    composer.addPass(finish);

    return { bloom, composer, finish };
  }, [renderer, scene, camera]);

  useEffect(() => {
    const look = styleUniforms(style, 1);

    tune(stack.bloom, look.bloom);
    applyUniforms(stack.finish.material, look.finish);
  }, [stack, style]);

  useEffect(() => {
    stack.composer.setPixelRatio(pixelRatio);
    stack.composer.setSize(size.width, size.height);
    stack.bloom.setSize(
      Math.round((size.width * pixelRatio) / bloomScale),
      Math.round((size.height * pixelRatio) / bloomScale),
    );
    setUniformPair(stack.finish.material, "uTexel", [
      1 / (size.width * pixelRatio),
      1 / (size.height * pixelRatio),
    ]);
  }, [stack, size, pixelRatio]);

  useEffect(
    () => () => {
      stack.composer.dispose();
    },
    [stack],
  );

  useFrame((_, delta) => {
    setUniform(
      stack.finish.material,
      "uTime",
      still && capture.t === undefined ? 0 : playheadRef.current.time,
    );
    setUniform(stack.finish.material, "uFade", playheadRef.current.fade);
    stack.composer.render(delta);

    if (capture.t === undefined && delta > 0) {
      const ratio = nextRatio(resolutionRef.current, Math.min(delta, 0.25), pixelRatio);

      if (ratio !== pixelRatio) {
        setDpr(ratio);
      }
    }
  }, 1);

  return null;
};
