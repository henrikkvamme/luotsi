import { Schema } from "effect";

export class WorldUnavailable extends Schema.TaggedError<WorldUnavailable>()(
  "WorldUnavailable",
  {},
) {}
