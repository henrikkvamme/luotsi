import { Schema } from "effect";

export class GeometryUnreadable extends Schema.TaggedError<GeometryUnreadable>()(
  "GeometryUnreadable",
  { message: Schema.String },
) {}

export interface SeenOrder {
  readonly isTime: boolean;
  readonly values: Float32Array;
}

export interface Geometry {
  readonly colours: Float32Array | undefined;
  readonly count: number;
  readonly format: "glb" | "ply";
  readonly opacity: Float32Array | undefined;
  readonly positions: Float32Array;
  readonly seen: SeenOrder | undefined;
  readonly triangles: Uint32Array | undefined;
}

export const seenNames = ["keyframe", "frame", "frame_id", "view", "view_id", "timestamp"];

export const shDc = 0.282094792;

interface Columns {
  readonly columns: ReadonlyMap<string, Float32Array>;
  readonly count: number;
}

const pick = (table: Columns, names: readonly string[]) =>
  names.map((name) => table.columns.get(name)).find((column) => column !== undefined);

const interleave = (
  count: number,
  channels: readonly [Float32Array, Float32Array, Float32Array],
  toUnit: (value: number) => number,
) => {
  const out = new Float32Array(count * 3);

  for (let row = 0; row < count; row += 1) {
    for (let axis = 0; axis < 3; axis += 1) {
      out[row * 3 + axis] = toUnit(channels[axis]?.[row] ?? 0);
    }
  }

  return out;
};

const coloursOf = (table: Columns): Float32Array | undefined => {
  const rgb = [
    pick(table, ["red", "r", "diffuse_red"]),
    pick(table, ["green", "g", "diffuse_green"]),
    pick(table, ["blue", "b", "diffuse_blue"]),
  ];

  if (rgb[0] !== undefined && rgb[1] !== undefined && rgb[2] !== undefined) {
    const peak = Math.max(...rgb[0].subarray(0, 1000), ...rgb[1].subarray(0, 1000), 0);
    const scale = peak > 1.001 ? 1 / 255 : 1;

    return interleave(table.count, [rgb[0], rgb[1], rgb[2]], (value) => value * scale);
  }

  const dc = [
    table.columns.get("f_dc_0"),
    table.columns.get("f_dc_1"),
    table.columns.get("f_dc_2"),
  ];

  return dc[0] !== undefined && dc[1] !== undefined && dc[2] !== undefined
    ? interleave(table.count, [dc[0], dc[1], dc[2]], (value) =>
        Math.min(1, Math.max(0, 0.5 + shDc * value)),
      )
    : undefined;
};

const sigmoid = (value: number) => 1 / (1 + Math.exp(-value));

export const geometryFromColumns = (
  table: Columns & { readonly triangles: Uint32Array | undefined },
  format: Geometry["format"],
): Geometry => {
  const xs = table.columns.get("x");
  const ys = table.columns.get("y");
  const zs = table.columns.get("z");

  if (xs === undefined || ys === undefined || zs === undefined) {
    throw new GeometryUnreadable({
      message: `The vertices need x, y and z. They have: ${[...table.columns.keys()].join(", ")}`,
    });
  }

  const positions = new Float32Array(table.count * 3);

  for (let row = 0; row < table.count; row += 1) {
    positions[row * 3] = xs[row] ?? 0;
    positions[row * 3 + 1] = ys[row] ?? 0;
    positions[row * 3 + 2] = zs[row] ?? 0;
  }

  const seen = pick(table, seenNames);
  const opacity = table.columns.get("opacity");

  return {
    colours: coloursOf(table),
    count: table.count,
    format,
    opacity: opacity?.map(sigmoid),
    positions,
    seen:
      seen === undefined
        ? undefined
        : { isTime: seen === table.columns.get("timestamp"), values: seen },
    triangles: table.triangles,
  };
};
