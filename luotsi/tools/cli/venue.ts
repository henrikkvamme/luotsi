import { Console, Effect, FileSystem, Path, Schema } from "effect";
import { Argument, Command, Flag } from "effect/cli";
import { HttpClient, HttpClientRequest } from "effect/http";

import { shortestRoute } from "#/domain/route.ts";
import { GeometryUnreadable, shDc } from "#/domain/geometry.ts";
import type { Geometry } from "#/domain/geometry.ts";
import { readGeometry, scanFromVenue, scanProblems } from "#/domain/scan.ts";
import { Fix, LiveState, VenueMap, geometryOf, mapProblems } from "#/domain/venue.ts";

import { stubVenue } from "./stub-venue.ts";

export class VenueFailed extends Schema.TaggedError<VenueFailed>()("VenueFailed", {
  message: Schema.String,
}) {}

const appRoot = (path: Path.Path) => path.resolve(import.meta.dirname, "../..");

const schemaFile = (schema: Schema.Top) =>
  `${JSON.stringify(Schema.toJsonSchemaDocument(schema, { onExcessProperty: "error" }), null, 2)}\n`;

const writeContract = Effect.fn("cli.writeContract")(function* writeContract() {
  const fs = yield* FileSystem.FileSystem;
  const path = yield* Path.Path;
  const dir = path.join(appRoot(path), "contract");

  yield* fs.makeDirectory(dir, { recursive: true });
  yield* fs.writeFileString(path.join(dir, "venue-map.schema.json"), schemaFile(VenueMap));
  yield* fs.writeFileString(path.join(dir, "fix.schema.json"), schemaFile(Fix));
  yield* fs.writeFileString(path.join(dir, "live-state.schema.json"), schemaFile(LiveState));
  yield* Console.log(`wrote JSON Schemas to ${dir}`);
});

export const contract = Command.make("contract", {}, writeContract).pipe(
  Command.withDescription(
    "Write the venue contract as JSON Schema to contract/, for the Python pipeline. src/domain/venue.ts is the source",
  ),
);

export const stubMap = Command.make(
  "stub-map",
  {},
  Effect.fn("cli.stubMap")(function* stubMapCommand() {
    const fs = yield* FileSystem.FileSystem;
    const path = yield* Path.Path;
    const dir = path.join(appRoot(path), "public/maps/stub");
    const { map: built, ply } = stubVenue();

    const map = yield* Schema.decodeEffect(VenueMap)(built).pipe(
      Effect.mapError(
        (error) =>
          new VenueFailed({
            message: `stub-map built a map that breaks the contract: ${error.message}`,
          }),
      ),
    );

    yield* fs.makeDirectory(dir, { recursive: true });
    yield* fs.writeFileString(path.join(dir, "map.json"), `${JSON.stringify(map)}\n`);
    yield* fs.writeFile(path.join(dir, "cloud.ply"), ply);
    yield* Console.log(
      `wrote ${dir}: ${String(map.keyframes.length)} keyframes, ${String(map.edges.length)} edges, ${String(ply.length)} bytes of PLY`,
    );
  }),
).pipe(
  Command.withDescription("Write a synthetic venue to public/maps/stub/ that follows the contract"),
);

const readGeometryEffect = (bytes: Uint8Array) =>
  Effect.try({
    catch: (error) => (Schema.is(GeometryUnreadable)(error) ? error.message : String(error)),
    try: () => readGeometry(bytes),
  });

const geometryProblems = (map: VenueMap, bytes: Uint8Array) =>
  readGeometryEffect(bytes).pipe(
    Effect.map((geometry) => ({ geometry, problems: scanProblems(map, geometry) })),
    Effect.catch((error) =>
      Effect.succeed({
        geometry: undefined,
        problems: [`geometry ${geometryOf(map).file}: ${error}`],
      }),
    ),
  );

const describe = (geometry: Geometry) =>
  `${geometry.format} ${geometry.triangles === undefined ? "points" : "mesh"}, ${String(geometry.count)} vertices${geometry.triangles === undefined ? "" : `, ${String(geometry.triangles.length / 3)} triangles`}`;

export const verifyMap = Command.make(
  "map",
  {
    dir: Argument.String("dir").pipe(
      Argument.withDescription("Map directory with map.json. Default: public/maps/stub"),
      Argument.withDefault("public/maps/stub"),
    ),
  },
  Effect.fn("cli.verifyMap")(function* verifyMapCommand({ dir }) {
    const fs = yield* FileSystem.FileSystem;
    const path = yield* Path.Path;
    const root = path.resolve(appRoot(path), dir);
    const text = yield* fs.readFileString(path.join(root, "map.json"));

    const map = yield* Schema.decodeEffect(Schema.fromJsonString(VenueMap))(text).pipe(
      Effect.mapError(
        (error) =>
          new VenueFailed({
            message: `map.json does not match contract/venue-map.schema.json: ${error.message}`,
          }),
      ),
    );

    const images = map.keyframes.flatMap((keyframe) =>
      keyframe.image === null ? [] : [keyframe.image],
    );

    const missingImages: string[] = [];

    for (const image of images) {
      if (!(yield* fs.exists(path.join(root, image)))) {
        missingImages.push(image);
      }
    }

    const bytes = yield* fs.readFile(path.join(root, geometryOf(map).file));
    const { geometry, problems: geometryIssues } = yield* geometryProblems(map, bytes);

    const unreachable = map.places.filter(
      (place) => shortestRoute(map, 0, place.keyframe).length === 0,
    );

    const problems = [
      ...mapProblems(map),
      ...missingImages.slice(0, 5).map((image) => `missing keyframe image ${image}`),
      ...geometryIssues,
      ...unreachable.map((place) => `place ${place.id} cannot be reached from keyframe 0`),
    ];

    if (problems.length > 0) {
      return yield* new VenueFailed({ message: `map ${dir}:\n  ${problems.join("\n  ")}` });
    }

    yield* Console.log(
      `ok map ${map.id}: ${String(map.keyframes.length)} keyframes, ${String(map.edges.length)} edges, ${String(map.places.length)} places, ${geometry === undefined ? "" : describe(geometry)}`,
    );
  }),
).pipe(
  Command.withDescription(
    "Check a map directory against the contract: schema, ids, images, the geometry through the scan adapter, and routes",
  ),
);

export const sim = Command.make(
  "sim",
  {
    destination: Flag.String("to").pipe(
      Flag.withDescription("Place id to guide to"),
      Flag.withDefault("red-bull"),
    ),
    mapId: Flag.String("map").pipe(
      Flag.withDescription("Map in public/maps/ that the server runs (LUOTSI_MAP)"),
      Flag.withDefault("lounge"),
    ),
    url: Argument.String("url").pipe(
      Argument.withDescription("Running app. Default: the dev server"),
      Argument.withDefault("http://localhost:3210"),
    ),
  },
  Effect.fn("cli.sim")(function* simCommand({ destination, mapId, url }) {
    const fs = yield* FileSystem.FileSystem;
    const path = yield* Path.Path;

    const text = yield* fs.readFileString(
      path.join(appRoot(path), "public/maps", mapId, "map.json"),
    );

    const map = yield* Schema.decodeEffect(Schema.fromJsonString(VenueMap))(text);

    const http = yield* HttpClient.HttpClient;

    const post = (route: string, json: string) =>
      http
        .execute(
          HttpClientRequest.post(`${url}${route}`).pipe(
            HttpClientRequest.bodyText(json, "application/json"),
          ),
        )
        .pipe(
          Effect.mapError(
            (cause) => new VenueFailed({ message: `POST ${route} failed: ${String(cause)}` }),
          ),
        );

    const fixAt = (keyframe: number): Fix => ({
      heading: null,
      keyframe,
      mapId: map.id,
      similarity: 0.8,
      t: Date.now() / 1000,
    });

    yield* post("/api/live/fix", JSON.stringify(fixAt(0)));
    yield* post("/api/live", JSON.stringify({ destination, mode: "sighted" }));

    const target = map.places.find((place) => place.id === destination);
    const route = target === undefined ? [] : shortestRoute(map, 0, target.keyframe);

    for (const keyframe of route) {
      yield* post("/api/live/fix", JSON.stringify(fixAt(keyframe)));
      yield* Effect.sleep("400 millis");
    }

    yield* Console.log(`walked ${String(route.length)} keyframes to ${destination}`);
  }),
).pipe(
  Command.withDescription(
    "Walk a fake wearer along the stub map, posting fixes to the running app",
  ),
);

interface Column {
  readonly name: string;
  readonly type: "double" | "float" | "uchar" | "uint";
  readonly value: (row: number) => number;
}

const writers = {
  double: (view: DataView, at: number, value: number, little: boolean) => {
    view.setFloat64(at, value, little);
  },
  float: (view: DataView, at: number, value: number, little: boolean) => {
    view.setFloat32(at, value, little);
  },
  uchar: (view: DataView, at: number, value: number) => {
    view.setUint8(at, value);
  },
  uint: (view: DataView, at: number, value: number, little: boolean) => {
    view.setUint32(at, value, little);
  },
};

const byteSizes = { double: 8, float: 4, uchar: 1, uint: 4 };

const plyOf = (
  count: number,
  columns: readonly Column[],
  encoding: "ascii" | "binary_big_endian" | "binary_little_endian",
  triangles: Uint32Array = new Uint32Array(0),
) => {
  const header = new TextEncoder().encode(
    [
      "ply",
      `format ${encoding} 1.0`,
      "comment written by pnpm j verify scan",
      `element vertex ${String(count)}`,
      ...columns.map((column) => `property ${column.type} ${column.name}`),
      `element face ${String(triangles.length / 3)}`,
      "property list uchar int vertex_indices",
      "end_header",
      "",
    ].join("\n"),
  );

  if (encoding === "ascii") {
    const lines = Array.from({ length: count }, (_, row) =>
      columns.map((column) => String(column.value(row))).join(" "),
    );

    const faces = Array.from(
      { length: triangles.length / 3 },
      (_, face) =>
        `3 ${String(triangles[face * 3])} ${String(triangles[face * 3 + 1])} ${String(triangles[face * 3 + 2])}`,
    );

    return new Uint8Array([
      ...header,
      ...new TextEncoder().encode(`${[...lines, ...faces].join("\n")}\n`),
    ]);
  }

  const stride = columns.reduce((total, column) => total + byteSizes[column.type], 0);
  const bytes = new Uint8Array(header.length + stride * count + (triangles.length / 3) * 13);
  const view = new DataView(bytes.buffer);
  const little = encoding === "binary_little_endian";

  bytes.set(header, 0);

  for (let row = 0; row < count; row += 1) {
    let at = header.length + row * stride;

    for (const column of columns) {
      writers[column.type](view, at, column.value(row), little);
      at += byteSizes[column.type];
    }
  }

  const faceStart = header.length + stride * count;

  for (let face = 0; face < triangles.length / 3; face += 1) {
    const at = faceStart + face * 13;

    view.setUint8(at, 3);

    for (let corner = 0; corner < 3; corner += 1) {
      view.setInt32(at + 1 + corner * 4, triangles[face * 3 + corner] ?? 0, little);
    }
  }

  return bytes;
};

const maxDifference = (a: Float32Array, b: Float32Array) => {
  let worst = a.length === b.length ? 0 : Infinity;

  for (let index = 0; index < a.length; index += 31) {
    worst = Math.max(worst, Math.abs((a[index] ?? 0) - (b[index] ?? 0)));
  }

  return worst;
};

const meshRoundTrip = Effect.fn("cli.meshRoundTrip")(function* meshRoundTrip() {
  const fs = yield* FileSystem.FileSystem;
  const path = yield* Path.Path;
  const dir = path.join(appRoot(path), "public/maps/lounge");
  const text = yield* fs.readFileString(path.join(dir, "map.json"));
  const map = yield* Schema.decodeEffect(Schema.fromJsonString(VenueMap))(text);
  const glb = yield* readGeometryEffect(yield* fs.readFile(path.join(dir, geometryOf(map).file)));
  const triangles = glb.triangles ?? new Uint32Array(0);
  const vertex = (row: number, axis: number) => glb.positions[row * 3 + axis] ?? 0;
  const colour = (row: number, axis: number) => glb.colours?.[row * 3 + axis] ?? 0;

  const ply = plyOf(
    glb.count,
    [
      ...["x", "y", "z"].map((name, axis): Column => ({
        name,
        type: "float",
        value: (row) => vertex(row, axis),
      })),
      ...["red", "green", "blue"].map((name, axis): Column => ({
        name,
        type: "float",
        value: (row) => colour(row, axis),
      })),
      { name: "keyframe", type: "uint", value: (row) => glb.seen?.values[row] ?? 0 },
    ],
    "binary_little_endian",
    triangles,
  );

  const fromGlb = scanFromVenue(map, glb, { maxPoints: 100_000 });
  const fromPly = scanFromVenue(map, yield* readGeometryEffect(ply), { maxPoints: 100_000 });
  const name = "lounge mesh as GLB (y up, COLOR_0, _KEYFRAME) and as PLY with faces (z up)";

  const failures = [
    ...(triangles.length > 0 ? [] : ["the GLB has no triangles"]),
    ...(fromGlb.source.surface ? [] : ["the GLB was not sampled as a surface"]),
    ...(maxDifference(fromGlb.positions, fromPly.positions) < 0.0001
      ? []
      : ["sampled positions differ"]),
    ...(maxDifference(fromGlb.colours, fromPly.colours) < 0.001 ? [] : ["sampled colours differ"]),
    ...(maxDifference(fromGlb.seenAt, fromPly.seenAt) < 0.0001 ? [] : ["reveal order differs"]),
    ...scanProblems(map, glb),
  ];

  if (failures.length > 0) {
    return [`${name}: ${failures.join("; ")}`];
  }

  yield* Console.log(`ok ${name}`);

  return [];
});

const cameraFromFloor = [1, 0, 0, -16, 0, 0, -1, 1.6, 0, 1, 0, -10, 0, 0, 0, 1];

const floorFromCamera = [1, 0, 0, 16, 0, 0, 1, 10, 0, -1, 0, 1.6, 0, 0, 0, 1];

export const verifyScan = Command.make(
  "scan",
  {},
  Effect.fn("cli.verifyScan")(function* verifyScanCommand() {
    const { map, ply } = stubVenue();
    const reference = scanFromVenue(map, readGeometry(ply));
    const { count } = reference;
    const at = (row: number, axis: number) => reference.positions[row * 3 + axis] ?? 0;
    const rgb = (row: number, axis: number) => reference.colours[row * 3 + axis] ?? 0;

    const camera = (row: number, axis: number) =>
      (cameraFromFloor[axis * 4] ?? 0) * at(row, 0) +
      (cameraFromFloor[axis * 4 + 1] ?? 0) * at(row, 1) +
      (cameraFromFloor[axis * 4 + 2] ?? 0) * at(row, 2) +
      (cameraFromFloor[axis * 4 + 3] ?? 0);

    const xyz = (type: Column["type"]): Column[] =>
      ["x", "y", "z"].map((name, axis) => ({ name, type, value: (row) => at(row, axis) }));

    const variants = [
      {
        bytes: plyOf(
          count,
          [
            ...xyz("float"),
            ...["red", "green", "blue"].map((name, axis): Column => ({
              name,
              type: "uchar",
              value: (row) => Math.round(rgb(row, axis) * 255),
            })),
          ],
          "ascii",
        ),
        colour: true,
        name: "ascii, uchar colour, no keyframe",
        transform: undefined,
      },
      {
        bytes: plyOf(
          count,
          [
            ...["x", "y", "z"].map((name, axis): Column => ({
              name,
              type: "float",
              value: (row) => camera(row, axis),
            })),
            ...["red", "green", "blue"].map((name, axis): Column => ({
              name,
              type: "float",
              value: (row) => rgb(row, axis),
            })),
          ],
          "binary_little_endian",
        ),
        colour: true,
        name: "camera frame with cloud.transform, float colour (MASt3R-SLAM style)",
        transform: floorFromCamera,
      },
      {
        bytes: plyOf(
          count,
          [
            ...xyz("float"),
            ...["nx", "ny", "nz"].map((name): Column => ({ name, type: "float", value: () => 0 })),
            ...["f_dc_0", "f_dc_1", "f_dc_2"].map((name, axis): Column => ({
              name,
              type: "float",
              value: (row) => (rgb(row, axis) - 0.5) / shDc,
            })),
            { name: "opacity", type: "float", value: () => 3 },
            ...["scale_0", "scale_1", "scale_2"].map((name): Column => ({
              name,
              type: "float",
              value: () => -4,
            })),
            ...["rot_0", "rot_1", "rot_2", "rot_3"].map((name, index): Column => ({
              name,
              type: "float",
              value: () => (index === 0 ? 1 : 0),
            })),
          ],
          "binary_little_endian",
        ),
        colour: true,
        name: "Gaussian splat (f_dc, opacity, scale, rot)",
        transform: undefined,
      },
      {
        bytes: plyOf(
          count,
          [
            ...xyz("double"),
            {
              name: "frame",
              type: "uint",
              value: (row) => Math.round((reference.seenAt[row] ?? 0) * 186),
            },
          ],
          "binary_big_endian",
        ),
        colour: false,
        name: "big-endian doubles, frame index, no colour",
        transform: undefined,
      },
    ];

    const problems: string[] = [];

    for (const variant of variants) {
      const variantMap = {
        ...map,
        geometry:
          variant.transform === undefined
            ? geometryOf(map)
            : { ...geometryOf(map), transform: variant.transform },
      };

      const scan = yield* Effect.try({
        catch: (error) => new VenueFailed({ message: `${variant.name}: ${String(error)}` }),
        try: () => scanFromVenue(variantMap, readGeometry(variant.bytes)),
      });

      let positionError = 0;
      let colourError = 0;

      for (let row = 0; row < count; row += 97) {
        for (let axis = 0; axis < 3; axis += 1) {
          positionError = Math.max(
            positionError,
            Math.abs((scan.positions[row * 3 + axis] ?? 0) - at(row, axis)),
          );
          colourError = Math.max(
            colourError,
            Math.abs((scan.colours[row * 3 + axis] ?? 0) - rgb(row, axis)),
          );
        }
      }

      const early = scan.seenAt.filter((value) => value < 0.5).length / Math.max(1, scan.count);

      const failures = [
        ...(scan.count === count
          ? []
          : [`${String(scan.count)} points, expected ${String(count)}`]),
        ...(positionError < 0.001 ? [] : [`positions differ by ${positionError.toFixed(4)} m`]),
        ...(!variant.colour || colourError < 0.01
          ? []
          : [`colours differ by ${colourError.toFixed(3)}`]),
        ...(scan.hasColour === variant.colour ? [] : [`hasColour is ${String(scan.hasColour)}`]),
        ...(early > 0.1 && early < 0.9
          ? []
          : [`reveal order is flat: ${early.toFixed(2)} seen in the first half`]),
        ...scanProblems(variantMap, readGeometry(variant.bytes)),
      ];

      if (failures.length > 0) {
        problems.push(`${variant.name}: ${failures.join("; ")}`);
      } else {
        yield* Console.log(`ok ${variant.name}`);
      }
    }

    problems.push(...(yield* meshRoundTrip()));

    if (problems.length > 0) {
      return yield* new VenueFailed({ message: `scan adapter:\n  ${problems.join("\n  ")}` });
    }
  }),
).pipe(
  Command.withDescription(
    "Read the stub room from PLY files in the shapes other models write, and check the scan adapter gives the same scene",
  ),
);
