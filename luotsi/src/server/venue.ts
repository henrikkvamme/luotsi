import type { Stream } from "effect";
import {
  Clock,
  Config,
  Context,
  Effect,
  FileSystem,
  Layer,
  Path,
  Schema,
  SubscriptionRef,
} from "effect";

import { shortestRoute } from "#/domain/route.ts";
import { MapUnavailable, VenueMap, idleLiveState, mapProblems } from "#/domain/venue.ts";
import type { Card, Fix, LiveState } from "#/domain/venue.ts";

export interface Selection {
  readonly destination: string | null;
  readonly mode: LiveState["mode"];
}

const withRoute = (map: VenueMap, state: LiveState): LiveState => {
  const place = map.places.find((candidate) => candidate.id === state.destination);

  if (place === undefined || state.fix === null) {
    return { ...state, route: [] };
  }

  return { ...state, route: shortestRoute(map, state.fix.keyframe, place.keyframe) };
};

export class Venue extends Context.Service<
  Venue,
  {
    readonly card: (card: Card) => Effect.Effect<LiveState, MapUnavailable>;
    readonly changes: Stream.Stream<LiveState>;
    readonly fix: (fix: Fix) => Effect.Effect<LiveState, MapUnavailable>;
    readonly live: Effect.Effect<LiveState>;
    readonly map: Effect.Effect<VenueMap, MapUnavailable>;
    readonly select: (selection: Selection) => Effect.Effect<LiveState, MapUnavailable>;
  }
>()("luotsi/server/venue") {
  static readonly layer = Layer.effect(
    Venue,
    Effect.gen(function* venue() {
      const fs = yield* FileSystem.FileSystem;
      const path = yield* Path.Path;
      const mapId = yield* Config.String("LUOTSI_MAP").pipe(Config.withDefault("hype"));

      const mapsDirs = yield* Config.String("LUOTSI_MAPS_DIR").pipe(
        Config.map((dir) => [dir]),
        Config.withDefault(["public/maps", "dist/client/maps"]),
      );

      const state = yield* SubscriptionRef.make(idleLiveState);

      const loadMap = Effect.fn("Venue.loadMap")(
        function* loadMap() {
          for (const dir of mapsDirs) {
            const file = path.resolve(dir, mapId, "map.json");

            if (yield* fs.exists(file).pipe(Effect.orElseSucceed(() => false))) {
              const text = yield* fs.readFileString(file);
              const map = yield* Schema.decodeEffect(Schema.fromJsonString(VenueMap))(text);
              const problems = mapProblems(map);

              if (problems.length > 0) {
                return yield* new MapUnavailable({ reason: problems.join("; ") });
              }

              return map;
            }
          }

          return yield* new MapUnavailable({
            reason: `No map.json for map ${mapId} in ${mapsDirs.join(" or ")}`,
          });
        },
        Effect.mapError((error) =>
          Schema.is(MapUnavailable)(error) ? error : new MapUnavailable({ reason: String(error) }),
        ),
      );

      const map = yield* Effect.cached(loadMap());

      const updateWith = Effect.fn("Venue.updateWith")(function* updateWith(
        change: (current: LiveState) => LiveState,
      ) {
        const loaded = yield* map;
        const now = yield* Clock.currentTimeMillis;

        return yield* SubscriptionRef.updateAndGet(state, (current) =>
          withRoute(loaded, { ...change(current), updatedAt: now / 1000 }),
        );
      });

      return Venue.of({
        card: Effect.fn("Venue.card")(function* card(next: Card) {
          return yield* updateWith((current) => ({ ...current, card: next }));
        }),
        changes: SubscriptionRef.changes(state),
        fix: Effect.fn("Venue.fix")(function* fix(next: Fix) {
          return yield* updateWith((current) => ({ ...current, fix: next }));
        }),
        live: SubscriptionRef.get(state),
        map,
        select: Effect.fn("Venue.select")(function* select(selection: Selection) {
          return yield* updateWith((current) => ({
            ...current,
            destination: selection.destination,
            mode: selection.mode,
          }));
        }),
      });
    }),
  );
}
