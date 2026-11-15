import { Schema } from "effect";

import { GeometryUnreadable } from "./geometry.ts";
import type { Geometry } from "./geometry.ts";

const Accessor = Schema.Struct({
  bufferView: Schema.optional(Schema.Int),
  byteOffset: Schema.optional(Schema.Int),
  componentType: Schema.Int,
  count: Schema.Int,
  normalized: Schema.optional(Schema.Boolean),
  sparse: Schema.optional(Schema.Unknown),
  type: Schema.String,
});

type Accessor = typeof Accessor.Type;

const BufferView = Schema.Struct({
  buffer: Schema.Int,
  byteLength: Schema.Int,
  byteOffset: Schema.optional(Schema.Int),
  byteStride: Schema.optional(Schema.Int),
});

const Primitive = Schema.Struct({
  attributes: Schema.Record(Schema.String, Schema.Int),
  extensions: Schema.optional(Schema.Record(Schema.String, Schema.Unknown)),
  indices: Schema.optional(Schema.Int),
  material: Schema.optional(Schema.Int),
  mode: Schema.optional(Schema.Int),
});

const Node = Schema.Struct({
  children: Schema.optional(Schema.Array(Schema.Int)),
  matrix: Schema.optional(Schema.Array(Schema.Finite)),
  mesh: Schema.optional(Schema.Int),
  rotation: Schema.optional(Schema.Array(Schema.Finite)),
  scale: Schema.optional(Schema.Array(Schema.Finite)),
  translation: Schema.optional(Schema.Array(Schema.Finite)),
});

type Node = typeof Node.Type;

const Material = Schema.Struct({
  pbrMetallicRoughness: Schema.optional(
    Schema.Struct({ baseColorFactor: Schema.optional(Schema.Array(Schema.Finite)) }),
  ),
});

const Gltf = Schema.Struct({
  accessors: Schema.optional(Schema.Array(Accessor)),
  bufferViews: Schema.optional(Schema.Array(BufferView)),
  extensionsRequired: Schema.optional(Schema.Array(Schema.String)),
  materials: Schema.optional(Schema.Array(Material)),
  meshes: Schema.optional(Schema.Array(Schema.Struct({ primitives: Schema.Array(Primitive) }))),
  nodes: Schema.optional(Schema.Array(Node)),
  scene: Schema.optional(Schema.Int),
  scenes: Schema.optional(
    Schema.Array(Schema.Struct({ nodes: Schema.optional(Schema.Array(Schema.Int)) })),
  ),
});

type Gltf = typeof Gltf.Type;

const decodeGltf = Schema.decodeUnknownSync(Schema.fromJsonString(Gltf));

const componentSizes = new Map([
  [5120, 1],
  [5121, 1],
  [5122, 2],
  [5123, 2],
  [5125, 4],
  [5126, 4],
]);

const widths = new Map([
  ["SCALAR", 1],
  ["VEC2", 2],
  ["VEC3", 3],
  ["VEC4", 4],
]);

const normalizers = new Map([
  [5120, 127],
  [5121, 255],
  [5122, 32_767],
  [5123, 65_535],
]);

const glbMagic = 0x46_54_6c_67;

const jsonChunk = 0x4e_4f_53_4a;

const binChunk = 0x00_4e_49_42;

type Matrix = readonly number[];

const identity: Matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];

const multiply = (a: Matrix, b: Matrix): Matrix =>
  Array.from({ length: 16 }, (_, index) => {
    const column = Math.floor(index / 4);
    const row = index % 4;
    let sum = 0;

    for (let k = 0; k < 4; k += 1) {
      sum += (a[k * 4 + row] ?? 0) * (b[column * 4 + k] ?? 0);
    }

    return sum;
  });

const localMatrix = (node: Node): Matrix => {
  if (node.matrix !== undefined) {
    return node.matrix;
  }

  const [tx = 0, ty = 0, tz = 0] = node.translation ?? [];
  const [x = 0, y = 0, z = 0, w = 1] = node.rotation ?? [];
  const [sx = 1, sy = 1, sz = 1] = node.scale ?? [];

  return [
    (1 - 2 * (y * y + z * z)) * sx,
    2 * (x * y + z * w) * sx,
    2 * (x * z - y * w) * sx,
    0,
    2 * (x * y - z * w) * sy,
    (1 - 2 * (x * x + z * z)) * sy,
    2 * (y * z + x * w) * sy,
    0,
    2 * (x * z + y * w) * sz,
    2 * (y * z - x * w) * sz,
    (1 - 2 * (x * x + y * y)) * sz,
    0,
    tx,
    ty,
    tz,
    1,
  ];
};

const chunks = (bytes: Uint8Array) => {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);

  if (bytes.length < 20 || view.getUint32(0, true) !== glbMagic) {
    throw new GeometryUnreadable({ message: "The file is not a binary glTF (GLB) file" });
  }

  let json = "";
  let bin: Uint8Array = new Uint8Array(0);
  let at = 12;

  while (at + 8 <= bytes.length) {
    const length = view.getUint32(at, true);
    const type = view.getUint32(at + 4, true);
    const body = bytes.subarray(at + 8, at + 8 + length);

    if (type === jsonChunk) {
      json = new TextDecoder().decode(body);
    } else if (type === binChunk) {
      bin = body;
    }

    at += 8 + length;
  }

  return { bin, json };
};

class AccessorReader {
  readonly #bin: Uint8Array;
  readonly #gltf: Gltf;

  constructor(gltf: Gltf, bin: Uint8Array) {
    this.#gltf = gltf;
    this.#bin = bin;
  }

  read(index: number, normalize: boolean) {
    const accessor = this.#gltf.accessors?.[index];

    if (accessor === undefined) {
      throw new GeometryUnreadable({ message: `GLB accessor ${String(index)} is missing` });
    }

    if (accessor.sparse !== undefined) {
      throw new GeometryUnreadable({ message: "GLB sparse accessors are not supported" });
    }

    return { values: this.#values(accessor, normalize), width: widths.get(accessor.type) ?? 1 };
  }

  #values(accessor: Accessor, normalize: boolean) {
    const width = widths.get(accessor.type) ?? 1;
    const size = componentSizes.get(accessor.componentType) ?? 4;
    const view = this.#gltf.bufferViews?.[accessor.bufferView ?? -1];
    const out = new Float32Array(accessor.count * width);

    if (view === undefined) {
      return out;
    }

    const stride = view.byteStride ?? width * size;
    const start = this.#bin.byteOffset + (view.byteOffset ?? 0) + (accessor.byteOffset ?? 0);
    const data = new DataView(this.#bin.buffer);
    const scale = normalize ? (normalizers.get(accessor.componentType) ?? 1) : 1;

    for (let row = 0; row < accessor.count; row += 1) {
      for (let item = 0; item < width; item += 1) {
        out[row * width + item] =
          readComponent(data, start + row * stride + item * size, accessor.componentType) / scale;
      }
    }

    return out;
  }
}

const readComponent = (data: DataView, at: number, type: number) => {
  switch (type) {
    case 5120: {
      return data.getInt8(at);
    }

    case 5121: {
      return data.getUint8(at);
    }

    case 5122: {
      return data.getInt16(at, true);
    }

    case 5123: {
      return data.getUint16(at, true);
    }

    case 5125: {
      return data.getUint32(at, true);
    }

    default: {
      return data.getFloat32(at, true);
    }
  }
};

interface Builder {
  colours: number[];
  hasColour: boolean;
  positions: number[];
  seen: number[];
  hasSeen: boolean;
  triangles: number[];
}

const meshNodes = (gltf: Gltf) => {
  const nodes = gltf.nodes ?? [];
  const roots = gltf.scenes?.[gltf.scene ?? 0]?.nodes ?? nodes.map((_, index) => index);
  const found: { readonly matrix: Matrix; readonly mesh: number }[] = [];

  const visit = (index: number, parent: Matrix, depth: number) => {
    const node = nodes[index];

    if (node === undefined || depth > 64) {
      return;
    }

    const matrix = multiply(parent, localMatrix(node));

    if (node.mesh !== undefined) {
      found.push({ matrix, mesh: node.mesh });
    }

    for (const child of node.children ?? []) {
      visit(child, matrix, depth + 1);
    }
  };

  for (const root of roots) {
    visit(root, identity, 0);
  }

  return found;
};

type Primitive = typeof Primitive.Type;

const addPositions = (builder: Builder, positions: Float32Array, matrix: Matrix) => {
  const m = (index: number) => matrix[index] ?? 0;

  for (let row = 0; row < positions.length / 3; row += 1) {
    const x = positions[row * 3] ?? 0;
    const y = positions[row * 3 + 1] ?? 0;
    const z = positions[row * 3 + 2] ?? 0;
    const wx = m(0) * x + m(4) * y + m(8) * z + m(12);
    const wy = m(1) * x + m(5) * y + m(9) * z + m(13);
    const wz = m(2) * x + m(6) * y + m(10) * z + m(14);

    builder.positions.push(wx, -wz, wy);
  }
};

const addColours = (
  builder: Builder,
  reader: AccessorReader,
  gltf: Gltf,
  primitive: Primitive,
  count: number,
) => {
  const accessor = primitive.attributes.COLOR_0;

  if (accessor !== undefined) {
    const { values, width } = reader.read(accessor, true);

    builder.hasColour = true;

    for (let row = 0; row < count; row += 1) {
      builder.colours.push(
        values[row * width] ?? 0,
        values[row * width + 1] ?? 0,
        values[row * width + 2] ?? 0,
      );
    }

    return;
  }

  const factor = gltf.materials?.[primitive.material ?? -1]?.pbrMetallicRoughness?.baseColorFactor;
  const [r = 0.8, g = 0.8, b = 0.8] = factor ?? [];

  builder.hasColour ||= factor !== undefined;

  for (let row = 0; row < count; row += 1) {
    builder.colours.push(r, g, b);
  }
};

const addSeen = (builder: Builder, reader: AccessorReader, primitive: Primitive, count: number) => {
  const accessor = primitive.attributes._KEYFRAME ?? primitive.attributes._FRAME;
  const seen = accessor === undefined ? undefined : reader.read(accessor, false).values;

  builder.hasSeen ||= seen !== undefined;

  for (let row = 0; row < count; row += 1) {
    builder.seen.push(seen?.[row] ?? 0);
  }
};

const addTriangles = (
  builder: Builder,
  reader: AccessorReader,
  primitive: Primitive,
  base: number,
  count: number,
) => {
  const indices =
    primitive.indices === undefined
      ? Array.from({ length: count }, (_, index) => index)
      : reader.read(primitive.indices, false).values;

  for (const index of indices) {
    builder.triangles.push(base + index);
  }
};

const addPrimitive = (
  builder: Builder,
  reader: AccessorReader,
  gltf: Gltf,
  primitive: Primitive,
  matrix: Matrix,
) => {
  const mode = primitive.mode ?? 4;
  const positionAccessor = primitive.attributes.POSITION;

  if ((mode !== 4 && mode !== 0) || positionAccessor === undefined) {
    return;
  }

  const base = builder.positions.length / 3;
  const { values: positions } = reader.read(positionAccessor, false);
  const count = positions.length / 3;

  addPositions(builder, positions, matrix);
  addColours(builder, reader, gltf, primitive, count);
  addSeen(builder, reader, primitive, count);

  if (mode === 4) {
    addTriangles(builder, reader, primitive, base, count);
  }
};

export const readGlb = (buffer: ArrayBuffer | Uint8Array): Geometry => {
  const bytes = buffer instanceof Uint8Array ? buffer : new Uint8Array(buffer);
  const { bin, json } = chunks(bytes);
  const gltf = decodeGltf(json);
  const compressed = gltf.extensionsRequired?.find((name) => name !== "KHR_materials_unlit");

  if (compressed !== undefined) {
    throw new GeometryUnreadable({
      message: `GLB needs the extension ${compressed}. Export it without compression`,
    });
  }

  const reader = new AccessorReader(gltf, bin);

  const builder: Builder = {
    colours: [],
    hasColour: false,
    hasSeen: false,
    positions: [],
    seen: [],
    triangles: [],
  };

  for (const { matrix, mesh } of meshNodes(gltf)) {
    for (const primitive of gltf.meshes?.[mesh]?.primitives ?? []) {
      addPrimitive(builder, reader, gltf, primitive, matrix);
    }
  }

  return {
    colours: builder.hasColour ? Float32Array.from(builder.colours) : undefined,
    count: builder.positions.length / 3,
    format: "glb",
    opacity: undefined,
    positions: Float32Array.from(builder.positions),
    seen: builder.hasSeen ? { isTime: false, values: Float32Array.from(builder.seen) } : undefined,
    triangles: builder.triangles.length === 0 ? undefined : Uint32Array.from(builder.triangles),
  };
};
