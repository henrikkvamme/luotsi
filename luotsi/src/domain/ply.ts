import { GeometryUnreadable } from "./geometry.ts";

export interface PlyTable {
  readonly columns: ReadonlyMap<string, Float32Array>;
  readonly count: number;
  readonly triangles: Uint32Array | undefined;
}

type Encoding = "ascii" | "big" | "little";

interface Property {
  readonly countType: string;
  readonly name: string;
  readonly type: string;
}

interface Element {
  readonly count: number;
  readonly name: string;
  readonly properties: readonly Property[];
}

const sizes = new Map<string, number>([
  ["char", 1],
  ["double", 8],
  ["float", 4],
  ["float32", 4],
  ["float64", 8],
  ["int", 4],
  ["int16", 2],
  ["int32", 4],
  ["int8", 1],
  ["short", 2],
  ["uchar", 1],
  ["uint", 4],
  ["uint16", 2],
  ["uint32", 4],
  ["uint8", 1],
  ["ushort", 2],
]);

const encodings = new Map<string, Encoding>([
  ["ascii", "ascii"],
  ["binary_big_endian", "big"],
]);

const faceNames = new Set(["vertex_indices", "vertex_index"]);

const sizeOf = (type: string) => {
  const size = sizes.get(type);

  if (size === undefined) {
    throw new GeometryUnreadable({ message: `PLY property type ${type} is not known` });
  }

  return size;
};

const readValue = (view: DataView, at: number, type: string, little: boolean) => {
  switch (type) {
    case "char":
    case "int8": {
      return view.getInt8(at);
    }

    case "uchar":
    case "uint8": {
      return view.getUint8(at);
    }

    case "short":
    case "int16": {
      return view.getInt16(at, little);
    }

    case "ushort":
    case "uint16": {
      return view.getUint16(at, little);
    }

    case "int":
    case "int32": {
      return view.getInt32(at, little);
    }

    case "uint":
    case "uint32": {
      return view.getUint32(at, little);
    }

    case "double":
    case "float64": {
      return view.getFloat64(at, little);
    }

    default: {
      return view.getFloat32(at, little);
    }
  }
};

const headerEnd = (bytes: Uint8Array) => {
  const text = new TextDecoder().decode(bytes.subarray(0, Math.min(bytes.length, 65_536)));
  const marker = /end_header\r?\n/u.exec(text);

  if (!text.startsWith("ply") || marker === null) {
    throw new GeometryUnreadable({ message: "The file is not a PLY file" });
  }

  return { end: marker.index + marker[0].length, text: text.slice(0, marker.index) };
};

const propertyOf = (words: readonly string[]): Property =>
  words[1] === "list"
    ? { countType: words[2] ?? "uchar", name: words.at(-1) ?? "", type: words[3] ?? "int" }
    : { countType: "", name: words.at(-1) ?? "", type: words[1] ?? "float" };

const parseHeader = (text: string) => {
  const elements: Element[] = [];
  let encoding: Encoding = "little";

  for (const line of text.split(/\r?\n/u)) {
    const words = line.trim().split(/\s+/u);
    const last = elements.at(-1);

    if (words[0] === "format") {
      encoding = encodings.get(words[1] ?? "") ?? "little";
    } else if (words[0] === "element") {
      elements.push({ count: Number(words[2] ?? 0), name: words[1] ?? "", properties: [] });
    } else if (words[0] === "property" && last !== undefined) {
      elements[elements.length - 1] = {
        ...last,
        properties: [...last.properties, propertyOf(words)],
      };
    }
  }

  return { elements, encoding };
};

type ReadAt = (view: DataView, at: number) => number;

const readerOf = (type: string, little: boolean): ReadAt => {
  switch (type) {
    case "char":
    case "int8": {
      return (view, at) => view.getInt8(at);
    }

    case "uchar":
    case "uint8": {
      return (view, at) => view.getUint8(at);
    }

    case "short":
    case "int16": {
      return (view, at) => view.getInt16(at, little);
    }

    case "ushort":
    case "uint16": {
      return (view, at) => view.getUint16(at, little);
    }

    case "int":
    case "int32": {
      return (view, at) => view.getInt32(at, little);
    }

    case "uint":
    case "uint32": {
      return (view, at) => view.getUint32(at, little);
    }

    case "double":
    case "float64": {
      return (view, at) => view.getFloat64(at, little);
    }

    default: {
      return (view, at) => view.getFloat32(at, little);
    }
  }
};

const isTable = (element: Element) =>
  element.properties.every((property) => property.countType === "");

const strideOf = (element: Element) =>
  element.properties.reduce((sum, property) => sum + sizeOf(property.type), 0);

interface Cursor {
  at: number;
}

const fanTriangles = (corners: readonly number[], into: number[]) => {
  for (let index = 1; index + 1 < corners.length; index += 1) {
    into.push(corners[0] ?? 0, corners[index] ?? 0, corners[index + 1] ?? 0);
  }
};

class BinaryReader {
  readonly #little: boolean;
  readonly #view: DataView;

  constructor(bytes: Uint8Array, little: boolean) {
    this.#view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    this.#little = little;
  }

  read(cursor: Cursor, type: string) {
    if (cursor.at + sizeOf(type) > this.#view.byteLength) {
      throw new GeometryUnreadable({ message: "PLY ends before its last element" });
    }

    const value = readValue(this.#view, cursor.at, type, this.#little);

    cursor.at += sizeOf(type);

    return value;
  }

  readTable(cursor: Cursor, element: Element, columns: Float32Array[]) {
    const stride = strideOf(element);
    const start = cursor.at;

    if (start + element.count * stride > this.#view.byteLength) {
      throw new GeometryUnreadable({ message: "PLY ends before its last element" });
    }

    let offset = 0;

    for (const [index, property] of element.properties.entries()) {
      const column = columns[index];

      if (column !== undefined) {
        const read = readerOf(property.type, this.#little);

        for (let row = 0; row < element.count; row += 1) {
          column[row] = read(this.#view, start + offset + row * stride);
        }
      }

      offset += sizeOf(property.type);
    }

    cursor.at = start + element.count * stride;
  }

  readElement(cursor: Cursor, element: Element, columns: Float32Array[], triangles: number[]) {
    for (let row = 0; row < element.count; row += 1) {
      for (const [index, property] of element.properties.entries()) {
        if (property.countType === "") {
          const column = columns[index];
          const value = this.read(cursor, property.type);

          if (column !== undefined) {
            column[row] = value;
          }
        } else {
          const corners = Array.from({ length: this.read(cursor, property.countType) }, () =>
            this.read(cursor, property.type),
          );

          if (faceNames.has(property.name)) {
            fanTriangles(corners, triangles);
          }
        }
      }
    }
  }
}

const readAscii = (bytes: Uint8Array, end: number, elements: readonly Element[]) => {
  const lines = new TextDecoder().decode(bytes.subarray(end)).split(/\r?\n/u);
  const vertex = elements.find((element) => element.name === "vertex");
  const columns = (vertex?.properties ?? []).map(() => new Float32Array(vertex?.count ?? 0));
  const triangles: number[] = [];
  let line = 0;

  for (const element of elements) {
    for (let row = 0; row < element.count; row += 1) {
      const values = (lines[line] ?? "").trim().split(/\s+/u).map(Number);

      line += 1;

      if (element.name === "vertex") {
        for (const [index, column] of columns.entries()) {
          column[row] = values[index] ?? 0;
        }
      } else if (element.name === "face") {
        fanTriangles(values.slice(1, 1 + (values[0] ?? 0)), triangles);
      }
    }
  }

  return { columns, triangles };
};

const readBinary = (
  bytes: Uint8Array,
  end: number,
  elements: readonly Element[],
  little: boolean,
) => {
  const reader = new BinaryReader(bytes.subarray(end), little);
  const cursor = { at: 0 };
  const vertex = elements.find((element) => element.name === "vertex");
  const columns = (vertex?.properties ?? []).map(() => new Float32Array(vertex?.count ?? 0));
  const triangles: number[] = [];

  for (const element of elements) {
    if (element.name === "vertex" && isTable(element)) {
      reader.readTable(cursor, element, columns);
    } else if (element.name === "vertex" || element.name === "face") {
      reader.readElement(cursor, element, element.name === "vertex" ? columns : [], triangles);
    } else if (isTable(element)) {
      cursor.at += element.count * strideOf(element);
    } else {
      reader.readElement(cursor, element, [], []);
    }
  }

  return { columns, triangles };
};

export const readPly = (buffer: ArrayBuffer | Uint8Array): PlyTable => {
  const bytes = buffer instanceof Uint8Array ? buffer : new Uint8Array(buffer);
  const { end, text } = headerEnd(bytes);
  const { elements, encoding } = parseHeader(text);
  const vertex = elements.find((element) => element.name === "vertex");

  if (vertex === undefined) {
    throw new GeometryUnreadable({ message: "PLY has no vertex element" });
  }

  const { columns, triangles } =
    encoding === "ascii"
      ? readAscii(bytes, end, elements)
      : readBinary(bytes, end, elements, encoding === "little");

  return {
    columns: new Map(
      vertex.properties.map((property, index) => [
        property.name,
        columns[index] ?? new Float32Array(0),
      ]),
    ),
    count: vertex.count,
    triangles: triangles.length === 0 ? undefined : Uint32Array.from(triangles),
  };
};
