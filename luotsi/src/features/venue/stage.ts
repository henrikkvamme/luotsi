import { PerspectiveCamera } from "three";
import type { Camera, Vector3 } from "three";

import { radians } from "./maths.ts";

export const pixelSpan = (camera: Camera, at: Vector3, viewHeight: number) => {
  const fov = camera instanceof PerspectiveCamera ? camera.fov : 40;

  return (2 * camera.position.distanceTo(at) * Math.tan(radians(fov) / 2)) / viewHeight;
};
