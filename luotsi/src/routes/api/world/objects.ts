import { createFileRoute } from "@tanstack/react-router";

import { objectsWorld } from "#/api/world.ts";

export const Route = createFileRoute("/api/world/objects")({
  server: {
    handlers: {
      GET: ({ request }) => objectsWorld(request),
    },
  },
});
