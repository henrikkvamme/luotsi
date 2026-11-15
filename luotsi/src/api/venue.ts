import { createServerFn } from "@tanstack/react-start";

import { MapUnavailable } from "#/domain/venue.ts";
import { Venue } from "#/server/venue.ts";
import { runApi } from "#/server/runtime.ts";

export const loadVenue = createServerFn({ method: "GET" }).handler(() =>
  runApi(MapUnavailable)(Venue.use((venue) => venue.map)),
);
