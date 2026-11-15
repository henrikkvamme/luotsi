import { Effect, Option, Predicate, Schema } from "effect";

import {
  FindQuery,
  LocalizeQuery,
  ObjectsQuery,
  ReachQuery,
  WorldError,
  WorldFailed,
} from "#/domain/world.ts";
import { runApi } from "#/server/runtime.ts";
import { Venue } from "#/server/venue.ts";
import { World } from "#/server/world.ts";

const noStore = { "Cache-Control": "no-store" };

const queryOf = (request: Request) => Object.fromEntries(new URL(request.url).searchParams);

const badQuery = () => Response.json({ error: "bad_request" }, { headers: noStore, status: 400 });

const answer = async <A>(effect: Effect.Effect<A, typeof WorldError.Type, World | Venue>) => {
  const result = await runApi(WorldError)(effect);

  if (result.ok) {
    return Response.json(result.value, { headers: noStore });
  }

  return Predicate.isTagged(result.error, "WorldFailed")
    ? Response.json(
        { error: "world_failed", message: result.error.message },
        { headers: noStore, status: 502 },
      )
    : Response.json({ error: "no_world" }, { headers: noStore, status: 503 });
};

export const localizeWorld = async (request: Request) => {
  const input = Schema.decodeUnknownOption(LocalizeQuery)(queryOf(request));

  if (Option.isNone(input)) {
    return badQuery();
  }

  return await answer(
    Effect.gen(function* localize() {
      const query = input.value;

      const jpeg = yield* Effect.tryPromise({
        catch: (error) => new WorldFailed({ message: String(error) }),
        try: () => request.arrayBuffer().then((body) => new Uint8Array(body)),
      });

      const world = yield* World;

      const reply = yield* world.localize(jpeg, {
        map: query.map,
        t: query.t,
        to: query.to,
        toKeyframe: query.to_keyframe,
        yaw: query.yaw,
      });

      const venue = yield* Venue;

      if (query.to !== undefined) {
        const map = yield* venue.map;
        const live = yield* venue.live;

        if (live.destination !== query.to && map.places.some((place) => place.id === query.to)) {
          yield* venue.select({ destination: query.to, mode: live.mode });
        }
      }

      if (reply.fix !== null) {
        yield* venue.fix(reply.fix);
      }

      if (reply.guidance !== null) {
        yield* venue.card(reply.guidance.card);
      }

      return reply;
    }).pipe(
      Effect.mapError((error) =>
        Predicate.isTagged(error, "MapUnavailable")
          ? new WorldFailed({ message: error.reason })
          : error,
      ),
    ),
  );
};

export const findWorld = async (request: Request) => {
  const input = Schema.decodeUnknownOption(FindQuery)(queryOf(request));

  if (Option.isNone(input)) {
    return badQuery();
  }

  const { q, top, map } = input.value;

  return await answer(World.use((world) => world.find(q, top, map)));
};

export const reachWorld = async (request: Request) => {
  const input = Schema.decodeUnknownOption(ReachQuery)(queryOf(request));

  if (Option.isNone(input)) {
    return badQuery();
  }

  return await answer(
    Effect.gen(function* reach() {
      const jpeg = yield* Effect.tryPromise({
        catch: (error) => new WorldFailed({ message: String(error) }),
        try: () => request.arrayBuffer().then((body) => new Uint8Array(body)),
      });

      const world = yield* World;

      return yield* world.reach(jpeg, input.value.label);
    }),
  );
};

export const objectsWorld = async (request: Request) => {
  const input = Schema.decodeOption(ObjectsQuery)(queryOf(request));

  if (Option.isNone(input)) {
    return badQuery();
  }

  const { label, near_keyframe: nearKeyframe, map } = input.value;

  return await answer(World.use((world) => world.objects(label, nearKeyframe, map)));
};
