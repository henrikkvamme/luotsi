import { createFileRoute } from "@tanstack/react-router";

import { localizeWorld } from "#/api/world.ts";

export const Route = createFileRoute("/api/world/localize")({
  server: {
    handlers: {
      POST: ({ request }) => localizeWorld(request),
    },
  },
});
