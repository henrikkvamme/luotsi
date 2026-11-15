import { Config, Context, Effect, Layer, Schema } from "effect";
import { HttpClient, HttpClientRequest } from "effect/http";

import {
  Found,
  Localized,
  Objects,
  Reached,
  WorldFailed,
  WorldUnavailable,
} from "#/domain/world.ts";
import type { LocalizeInput } from "#/domain/world.ts";

type Failure = WorldUnavailable | WorldFailed;

export class World extends Context.Service<
  World,
  {
    readonly localize: (
      jpeg: Uint8Array,
      query: LocalizeInput,
    ) => Effect.Effect<Localized, Failure>;
    readonly find: (q: string, top?: number, map?: string) => Effect.Effect<Found, Failure>;
    readonly reach: (jpeg: Uint8Array, label: string) => Effect.Effect<Reached, Failure>;
    readonly objects: (
      label?: string,
      nearKeyframe?: number,
      map?: string,
    ) => Effect.Effect<Objects, Failure>;
  }
>()("luotsi/server/world") {
  static readonly layer = Layer.effect(
    World,
    Effect.gen(function* world() {
      const base = yield* Config.String("LUOTSI_WORLD_URL").pipe(Config.withDefault(""));
      const mapId = yield* Config.String("LUOTSI_MAP").pipe(Config.withDefault("stub"));
      const http = (yield* HttpClient.HttpClient).pipe(HttpClient.filterStatusOk);

      const request = Effect.fn("World.request")(function* request<A, I>(
        path: string,
        schema: Schema.Codec<A, I>,
        params: Record<string, string | number | undefined>,
        jpeg?: Uint8Array,
      ) {
        if (base.trim() === "") {
          return yield* new WorldUnavailable();
        }

        const url = `${base.replace(/\/+$/u, "")}${path}`;

        const query = Object.fromEntries(
          Object.entries(params).filter((entry) => entry[1] !== undefined),
        );

        const outgoing =
          jpeg === undefined
            ? HttpClientRequest.get(url)
            : HttpClientRequest.post(url).pipe(
                HttpClientRequest.bodyUint8Array(jpeg, "image/jpeg"),
              );

        return yield* Effect.gen(function* answer() {
          const response = yield* http.execute(
            outgoing.pipe(HttpClientRequest.setUrlParams(query)),
          );

          const json = yield* response.json;

          return yield* Schema.decodeUnknownEffect(schema)(json);
        }).pipe(
          Effect.timeout(8000),
          Effect.mapError((error) => new WorldFailed({ message: String(error) })),
        );
      });

      return World.of({
        find: Effect.fn("World.find")(function* find(q: string, top?: number, map?: string) {
          return yield* request(`/maps/${encodeURIComponent(map ?? mapId)}/find`, Found, {
            q,
            top,
          });
        }),
        localize: Effect.fn("World.localize")(function* localize(
          jpeg: Uint8Array,
          query: LocalizeInput,
        ) {
          return yield* request(
            "/localize",
            Localized,
            {
              map: query.map ?? mapId,
              t: query.t,
              to: query.to,
              to_keyframe: query.toKeyframe,
              yaw: query.yaw,
            },
            jpeg,
          );
        }),
        reach: Effect.fn("World.reach")(function* reach(jpeg: Uint8Array, label: string) {
          return yield* request("/reach", Reached, { label }, jpeg);
        }),
        objects: Effect.fn("World.objects")(function* objects(
          label?: string,
          nearKeyframe?: number,
          map?: string,
        ) {
          return yield* request(`/maps/${encodeURIComponent(map ?? mapId)}/objects`, Objects, {
            label,
            near_keyframe: nearKeyframe,
          });
        }),
      });
    }),
  );
}
