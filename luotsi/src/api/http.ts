import { Effect, Option, Schema, Stream } from "effect";

import { CheckRequest, LookRequest, VisionFailed, httpStatusOf } from "#/domain/vision.ts";
import type { VisionFailure } from "#/domain/vision.ts";
import { Fix, GuidanceMode, MapUnavailable } from "#/domain/venue.ts";
import { Venue } from "#/server/venue.ts";
import { Vision } from "#/server/vision.ts";
import { runApi, runReadable } from "#/server/runtime.ts";

const noStore = { "Cache-Control": "no-store" };

const refused = (error: VisionFailure, message: string) =>
  Response.json({ error, message }, { headers: noStore, status: httpStatusOf[error] });

const bodyOf = (request: Request) => request.json().catch(() => null);

const answered = (
  result:
    | { readonly ok: true; readonly value: unknown }
    | {
        readonly ok: false;
        readonly error: { readonly error: VisionFailure; readonly message: string };
      },
) =>
  result.ok
    ? Response.json(result.value, { headers: noStore })
    : refused(result.error.error, result.error.message);

export const look = async (request: Request) => {
  const input = Schema.decodeUnknownOption(LookRequest)(await bodyOf(request));

  if (Option.isNone(input)) {
    return refused("bad_request", "Missing image or request.");
  }

  return answered(await runApi(VisionFailed)(Vision.use((vision) => vision.look(input.value))));
};

export const check = async (request: Request) => {
  const input = Schema.decodeUnknownOption(CheckRequest)(await bodyOf(request));

  if (Option.isNone(input)) {
    return refused("bad_request", "Missing image, request or label.");
  }

  return answered(await runApi(VisionFailed)(Vision.use((vision) => vision.check(input.value))));
};

export const phoneLog = async (request: Request) => {
  const body = await request.text();
  const text = body.slice(0, 500);

  await Effect.runPromise(Effect.logInfo(`[phone] ${text}`));

  return new Response(null, { status: 204 });
};

const mapRefused = (reason: string) => Response.json({ reason }, { headers: noStore, status: 503 });

const liveAnswer = (
  result:
    | { readonly ok: true; readonly value: unknown }
    | { readonly ok: false; readonly error: { readonly reason: string } },
) =>
  result.ok ? Response.json(result.value, { headers: noStore }) : mapRefused(result.error.reason);

export const postFix = async (request: Request) => {
  const input = Schema.decodeUnknownOption(Fix)(await bodyOf(request));

  if (Option.isNone(input)) {
    return Response.json(
      { reason: "Expected a Fix: see contract/fix.schema.json." },
      { status: 400 },
    );
  }

  return liveAnswer(await runApi(MapUnavailable)(Venue.use((venue) => venue.fix(input.value))));
};

const Selection = Schema.Struct({
  destination: Schema.NullOr(Schema.String),
  mode: GuidanceMode,
});

export const postSelection = async (request: Request) => {
  const input = Schema.decodeUnknownOption(Selection)(await bodyOf(request));

  if (Option.isNone(input)) {
    return Response.json({ reason: "Expected { destination, mode }." }, { status: 400 });
  }

  return liveAnswer(await runApi(MapUnavailable)(Venue.use((venue) => venue.select(input.value))));
};

const encoder = new TextEncoder();

export const liveEvents = async () => {
  const events = Stream.unwrap(Venue.use((venue) => Effect.succeed(venue.changes))).pipe(
    Stream.map((state) => encoder.encode(`data: ${JSON.stringify(state)}\n\n`)),
  );

  return new Response(await runReadable(events), {
    headers: { ...noStore, "Content-Type": "text/event-stream", "X-Accel-Buffering": "no" },
  });
};
