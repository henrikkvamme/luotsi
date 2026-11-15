import { NodeServices } from "@effect/platform-node";
import { ConfigProvider, Effect, Layer, ManagedRuntime, Schema, Stream } from "effect";
import { FetchHttpClient } from "effect/http";

import type { ApiResult } from "#/domain/api.ts";

import { Venue } from "./venue.ts";
import { Vision } from "./vision.ts";
import { World } from "./world.ts";

const localEnv = ConfigProvider.layerAdd(
  ConfigProvider.fromDotEnv({ path: ".env.local" }).pipe(
    Effect.orElseSucceed(() => ConfigProvider.fromEnvRecord({})),
  ),
);

const AppLayer = Layer.mergeAll(Vision.layer, Venue.layer, World.layer).pipe(
  Layer.provide(localEnv),
  Layer.provide([NodeServices.layer, FetchHttpClient.layer]),
);

const runtime = ManagedRuntime.make(AppLayer);

type AppServices = Layer.Success<typeof AppLayer>;

export const runApi =
  <E, EncodedError>(errors: Schema.Codec<E, EncodedError>) =>
  <A>(effect: Effect.Effect<A, E, AppServices>): Promise<ApiResult<A, EncodedError>> =>
    runtime.runPromise(
      effect.pipe(
        Effect.map((value): ApiResult<A, EncodedError> => ({ ok: true, value })),
        Effect.catch((error) =>
          Schema.encodeEffect(errors)(error).pipe(
            Effect.map((encoded): ApiResult<A, EncodedError> => ({ error: encoded, ok: false })),
            Effect.orDie,
          ),
        ),
      ),
    );

export const runReadable = <A>(stream: Stream.Stream<A, never, AppServices>) =>
  runtime.runPromise(Stream.toReadableStreamEffect(stream));
