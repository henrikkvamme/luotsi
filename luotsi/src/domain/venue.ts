import { Schema } from "effect";

export const contractVersion = 2;

const Metres = Schema.Finite.annotate({ description: "Metres in the floor frame" });

export const Vec3 = Schema.Tuple([Metres, Metres, Metres]).annotate({
  description: "x, y on the floor plane, z up, floor at z = 0, in metres",
});

export type Vec3 = typeof Vec3.Type;

export const Quaternion = Schema.Tuple([
  Schema.Finite,
  Schema.Finite,
  Schema.Finite,
  Schema.Finite,
]).annotate({
  description:
    "qx, qy, qz, qw: rotation from the camera frame (OpenCV: x right, y down, z forward) to the floor frame",
});

const KeyframeId = Schema.Int.check(Schema.isGreaterThanOrEqualTo(0)).annotate({
  description: "Keyframe index, 0 to keyframes.length - 1, in walk order",
});

const Slug = Schema.String.check(
  Schema.isPattern(/^[a-z0-9]+(?:-[a-z0-9]+)*$/u, {
    message: "Expected a slug such as main-stage",
  }),
);

export const Keyframe = Schema.Struct({
  heading: Schema.Finite.annotate({
    description:
      "Direction the camera faces on the floor plane, radians, counter-clockwise from +x",
  }),
  id: KeyframeId,
  image: Schema.NullOr(Schema.String).annotate({
    description:
      "Path of the keyframe JPEG, relative to map.json, such as keyframes/0007.jpg, or null when no frame was saved",
  }),
  position: Vec3,
  rotation: Quaternion,
  t: Schema.Finite.annotate({ description: "Seconds since the start of the mapping walk" }),
});

export type Keyframe = typeof Keyframe.Type;

export const EdgeKind = Schema.Literals(["walk", "crossing", "manual"]).annotate({
  description:
    "walk: consecutive keyframes. crossing: two parts of the walk that pass close to each other. manual: added by hand, such as stairs or a lift",
});

export const Edge = Schema.Struct({
  from: KeyframeId,
  kind: EdgeKind,
  metres: Schema.Finite.check(Schema.isGreaterThanOrEqualTo(0)),
  to: KeyframeId,
});

export type Edge = typeof Edge.Type;

export const Hazard = Schema.Literals(["stairs", "door", "step", "narrow passage"]);

export type Hazard = typeof Hazard.Type;

export const Place = Schema.Struct({
  hazards: Schema.Array(Hazard),
  id: Slug,
  keyframe: KeyframeId.annotate({ description: "The keyframe where a visitor arrives" }),
  label: Schema.String.check(Schema.isMinLength(1), Schema.isMaxLength(40)).annotate({
    description: "The name a visitor would use, shown as a destination button",
  }),
  facing: Schema.optional(
    Schema.Finite.annotate({
      description: "The heading in radians of a visitor who sits at this place, such as a chair",
    }),
  ),
  signs: Schema.Array(Schema.String),
});

export type Place = typeof Place.Type;

export const HazardMark = Schema.Struct({
  hazard: Hazard,
  keyframe: KeyframeId,
});

export const Geometry = Schema.Struct({
  file: Schema.String.annotate({
    description:
      "The reconstruction, relative to map.json: a mesh or a point cloud. Binary glTF (.glb, y up as glTF says, COLOR_0 vertex colours, optional _KEYFRAME vertex attribute) or PLY (ASCII or binary, z up, optional faces, colour as red/green/blue or Gaussian splat f_dc_0..2, optional opacity and keyframe)",
  }),
  transform: Schema.optional(
    Schema.Array(Schema.Finite).check(Schema.isMinLength(16), Schema.isMaxLength(16)).annotate({
      description:
        "Row-major 4x4 matrix from the file's coordinates (after the glTF y-up turn) to the floor frame. Leave it out when the file is already in the floor frame",
    }),
  ),
});

export const VenueMap = Schema.Struct({
  bounds: Schema.Struct({ max: Vec3, min: Vec3 }),
  cloud: Schema.optional(
    Schema.Struct({ file: Schema.String, points: Schema.optional(Schema.Finite) }).annotate({
      description: "Contract version 1: a PLY point cloud. Version 2 maps use geometry",
    }),
  ),
  geometry: Schema.optional(Geometry),
  createdAt: Schema.String.annotate({ description: "ISO 8601 time the map was built" }),
  edges: Schema.Array(Edge),
  hazards: Schema.Array(HazardMark),
  id: Slug,
  keyframes: Schema.Array(Keyframe).check(Schema.isMinLength(2)),
  name: Schema.String,
  places: Schema.Array(Place),
  source: Schema.Struct({
    device: Schema.String.annotate({ description: "Camera that recorded the walk" }),
    reconstruction: Schema.String.annotate({
      description: "Method that made the poses, such as mast3r-slam or stub",
    }),
    walk: Schema.String.annotate({ description: "Name of the recorded walk" }),
  }),
  version: Schema.Literals([1, contractVersion]),
});

export type VenueMap = typeof VenueMap.Type;

export const geometryOf = (map: VenueMap): typeof Geometry.Type =>
  map.geometry ?? { file: map.cloud?.file ?? "cloud.ply" };

export const mapProblems = (map: VenueMap): readonly string[] => {
  const count = map.keyframes.length;
  const known = (id: number) => id >= 0 && id < count;

  return [
    ...(map.geometry === undefined && map.cloud === undefined
      ? ["the map needs geometry (version 2) or cloud (version 1)"]
      : []),
    ...map.keyframes.flatMap((keyframe, index) =>
      keyframe.id === index ? [] : [`keyframes[${index}] has id ${keyframe.id}, expected ${index}`],
    ),
    ...map.edges.flatMap((edge, index) =>
      known(edge.from) && known(edge.to)
        ? []
        : [`edges[${index}] joins ${edge.from} and ${edge.to}, outside 0..${count - 1}`],
    ),
    ...map.places.flatMap((place) =>
      known(place.keyframe)
        ? []
        : [`place ${place.id} points at missing keyframe ${place.keyframe}`],
    ),
    ...map.hazards.flatMap((mark, index) =>
      known(mark.keyframe) ? [] : [`hazards[${index}] points at missing keyframe ${mark.keyframe}`],
    ),
    ...map.places.flatMap((place, index) =>
      map.places.findIndex((other) => other.id === place.id) === index
        ? []
        : [`place id ${place.id} is used twice`],
    ),
  ];
};

export const Fix = Schema.Struct({
  heading: Schema.NullOr(Schema.Finite).annotate({
    description:
      "Wearer heading on the floor plane, radians counter-clockwise from +x, or null to use the keyframe heading",
  }),
  keyframe: KeyframeId.annotate({ description: "The keyframe nearest to the wearer" }),
  mapId: Slug,
  similarity: Schema.Finite.annotate({ description: "Cosine similarity of the match, 0 to 1" }),
  t: Schema.Finite.annotate({ description: "Unix time of the frame, in seconds" }),
});

export type Fix = typeof Fix.Type;

export const GuidanceMode = Schema.Literals(["sighted", "assist"]);

export const Card = Schema.Struct({
  heading: Schema.String,
  icon: Schema.Literals([
    "arrow_up",
    "arrow_left",
    "arrow_right",
    "turn_around",
    "check",
    "reroute",
  ]),
  image: Schema.NullOr(Schema.String),
  meta: Schema.String,
});

export type Card = typeof Card.Type;

export const LiveState = Schema.Struct({
  card: Schema.NullOr(Card),
  destination: Schema.NullOr(Slug),
  fix: Schema.NullOr(Fix),
  mode: GuidanceMode,
  route: Schema.Array(KeyframeId).annotate({
    description: "Keyframes from the wearer to the destination, empty when not guiding",
  }),
  updatedAt: Schema.Finite,
});

export type LiveState = typeof LiveState.Type;

export const idleLiveState: LiveState = {
  card: null,
  destination: null,
  fix: null,
  mode: "sighted",
  route: [],
  updatedAt: 0,
};

export class MapUnavailable extends Schema.TaggedError<MapUnavailable>()("MapUnavailable", {
  reason: Schema.String,
}) {}
