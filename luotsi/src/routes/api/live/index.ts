import { createFileRoute } from "@tanstack/react-router";

import { liveEvents, postSelection } from "#/api/http.ts";

export const Route = createFileRoute("/api/live/")({
  server: {
    handlers: {
      GET: () => liveEvents(),
      POST: ({ request }) => postSelection(request),
    },
  },
});
