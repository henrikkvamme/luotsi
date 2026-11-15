import { createFileRoute } from "@tanstack/react-router";

import { postFix } from "#/api/http.ts";

export const Route = createFileRoute("/api/live/fix")({
  server: {
    handlers: {
      POST: ({ request }) => postFix(request),
    },
  },
});
