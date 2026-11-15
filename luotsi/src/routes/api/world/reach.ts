import { createFileRoute } from "@tanstack/react-router";

import { reachWorld } from "#/api/world.ts";

export const Route = createFileRoute("/api/world/reach")({
  server: {
    handlers: {
      POST: ({ request }) => reachWorld(request),
    },
  },
});
