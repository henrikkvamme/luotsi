import { createFileRoute } from "@tanstack/react-router";

import { look } from "#/api/http.ts";

export const Route = createFileRoute("/api/look")({
  server: {
    handlers: {
      POST: ({ request }) => look(request),
    },
  },
});
