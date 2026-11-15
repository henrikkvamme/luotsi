import { Matrix4, Vector2, Vector3 } from "three";
import type { IUniform, ShaderMaterial } from "three";

import type { UniformSet } from "./shaders.ts";

export const setUniform = (material: ShaderMaterial, name: string, value: number) => {
  const uniform = material.uniforms[name];

  if (uniform !== undefined) {
    uniform.value = value;
  }
};

export const setUniformVector = (
  material: ShaderMaterial,
  name: string,
  value: readonly [number, number, number],
) => {
  const held: unknown = material.uniforms[name]?.value;

  if (held instanceof Vector3) {
    held.set(value[0], value[1], value[2]);
  }
};

export const setUniformPair = (
  material: ShaderMaterial,
  name: string,
  value: readonly [number, number],
) => {
  const held: unknown = material.uniforms[name]?.value;

  if (held instanceof Vector2) {
    held.set(value[0], value[1]);
  }
};

export const setUniformMatrix = (material: ShaderMaterial, name: string, value: Matrix4) => {
  const held: unknown = material.uniforms[name]?.value;

  if (held instanceof Matrix4) {
    held.copy(value);
  }
};

export const uniformsOf = (...sets: readonly UniformSet[]) => {
  const uniforms = new Map<string, IUniform>();

  for (const set of sets) {
    for (const [name, value] of set.numbers) {
      uniforms.set(name, { value });
    }

    for (const [name, value] of set.colours) {
      uniforms.set(name, { value: new Vector3(...value) });
    }
  }

  return Object.fromEntries(uniforms);
};

export const applyUniforms = (material: ShaderMaterial, set: UniformSet) => {
  for (const [name, value] of set.numbers) {
    setUniform(material, name, value);
  }

  for (const [name, value] of set.colours) {
    setUniformVector(material, name, value);
  }
};
