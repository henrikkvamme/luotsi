import { Schema } from "effect";

import { Card, Fix, Quaternion, Vec3 } from "./venue.ts";
import { WorldUnavailable } from "./world-unavailable.ts";

export { WorldUnavailable } from "./world-unavailable.ts";

const Keyframe = Schema.Int.check(Schema.isGreaterThanOrEqualTo(0));

const Text = Schema.String.check(Schema.isMinLength(1));

const Numeric = Schema.String.check(Schema.isPattern(/\S/u)).pipe(
  Schema.decodeTo(Schema.FiniteFromString),
);

const Index = Numeric.pipe(Schema.decodeTo(Keyframe));

export const LocalizeQuery = Schema.Struct({
  map: Schema.optional(Text),
  t: Numeric,
  to: Schema.optional(Text),
  to_keyframe: Schema.optional(Index),
  yaw: Schema.optional(Numeric),
});

export const FindQuery = Schema.Struct({
  map: Schema.optional(Text),
  q: Text,
  top: Schema.optional(
    Numeric.pipe(Schema.decodeTo(Schema.Int.check(Schema.isBetween({ minimum: 1, maximum: 10 })))),
  ),
});

export const ObjectsQuery = Schema.Struct({
  label: Schema.optional(Text),
  map: Schema.optional(Text),
  near_keyframe: Schema.optional(Index),
});

export interface LocalizeInput {
  readonly t: number;
  readonly yaw?: number | undefined;
  readonly to?: string | undefined;
  readonly toKeyframe?: number | undefined;
  readonly map?: string | undefined;
}

export const Localized = Schema.Struct({
  blockedMetres: Schema.optional(Schema.NullOr(Schema.Finite)),
  camera: Schema.optional(Schema.NullOr(Schema.Struct({ position: Vec3, rotation: Quaternion }))),
  fix: Schema.NullOr(Fix),
  forwarded: Schema.Boolean,
  guidance: Schema.NullOr(
    Schema.Struct({
      arrived: Schema.Boolean,
      blockedMetres: Schema.optional(Schema.NullOr(Schema.Finite)),
      card: Card,
      floors: Schema.optional(Schema.Int),
      hazards: Schema.Array(Schema.String),
      onStairs: Schema.optional(Schema.Boolean),
      relativeBearing: Schema.NullOr(Schema.Finite),
      remainingMetres: Schema.Finite,
      route: Schema.Array(Keyframe),
      say: Schema.String,
      speak: Schema.optional(Schema.Boolean),
    }),
  ),
  people: Schema.optional(Schema.Array(Schema.Struct({ metres: Schema.Finite, x: Schema.Finite }))),
  pose: Schema.NullOr(
    Schema.Struct({
      heading: Schema.Finite,
      held: Schema.Boolean,
      keyframe: Keyframe,
      position: Vec3,
    }),
  ),
});

export type Localized = typeof Localized.Type;

export const Found = Schema.Struct({
  found: Schema.Boolean,
  hits: Schema.Array(
    Schema.Struct({
      box: Schema.Tuple([Schema.Finite, Schema.Finite, Schema.Finite, Schema.Finite]),
      caption: Schema.String,
      how: Schema.Literals(["look", "text", "caption"]),
      keyframe: Keyframe,
      position: Schema.NullOr(Vec3),
      query: Schema.String,
      score: Schema.Finite,
      seenFrom: Keyframe,
      verified: Schema.Boolean,
    }),
  ),
  query: Schema.String,
});

export type Found = typeof Found.Type;

export const ReachQuery = Schema.Struct({
  label: Text,
});

const Frame = Schema.Array(Schema.Finite);

export const Reached = Schema.Struct({
  box: Schema.NullOr(Frame),
  dx: Schema.NullOr(Schema.Finite),
  dy: Schema.NullOr(Schema.Finite),
  found: Schema.Boolean,
  hand: Schema.NullOr(Frame),
  onTarget: Schema.Boolean,
  say: Schema.String,
});

export type Reached = typeof Reached.Type;

export const Objects = Schema.Struct({
  objects: Schema.Array(
    Schema.StructWithRest(
      Schema.Struct({
        keyframe: Keyframe,
        label: Schema.String,
        metres: Schema.optional(Schema.Finite),
        position: Vec3,
        score: Schema.Finite,
        seen: Schema.Int,
      }),
      [Schema.Record(Schema.String, Schema.Unknown)],
    ),
  ),
});

export type Objects = typeof Objects.Type;

export class WorldFailed extends Schema.TaggedError<WorldFailed>()("WorldFailed", {
  message: Schema.String,
}) {}

export const WorldError = Schema.Union([WorldUnavailable, WorldFailed]);
