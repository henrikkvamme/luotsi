import { createFileRoute } from "@tanstack/react-router";

import { findWorld } from "#/api/world.ts";

export const Route = createFileRoute("/api/world/find")({
  server: {
    handlers: {
      GET: ({ request }) => findWorld(request),
    },
  },
});
