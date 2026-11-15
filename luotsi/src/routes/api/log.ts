import { createFileRoute } from "@tanstack/react-router";

import { phoneLog } from "#/api/http.ts";

export const Route = createFileRoute("/api/log")({
  server: {
    handlers: {
      POST: ({ request }) => phoneLog(request),
    },
  },
});
