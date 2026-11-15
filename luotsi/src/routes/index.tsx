import { createFileRoute } from "@tanstack/react-router";
import { Option, Schema } from "effect";
import { useMemo } from "react";

import { styleFrom } from "#/features/venue/style-param.ts";
import { VenueScene } from "#/features/venue/venue-scene.tsx";

const Flag = Schema.Union([Schema.Finite, Schema.String, Schema.Boolean]);

const Search = Schema.Struct({
  clean: Schema.optional(Flag),
  route: Schema.optional(Flag),
  style: Schema.optional(Schema.String),
  t: Schema.optional(Flag),
  tags: Schema.optional(Flag),
});

const decodeSearch = Schema.decodeUnknownOption(Search);

const secondsOf = (value: typeof Flag.Type | undefined) => {
  const seconds = value === undefined ? Number.NaN : Number(value);

  return Number.isFinite(seconds) ? Math.max(0, seconds) : undefined;
};

const Home = () => {
  const search = Route.useSearch();
  const style = useMemo(() => styleFrom(search.style), [search.style]);

  return (
    <main className="bg-[#030304]">
      <VenueScene
        clean={search.clean === true || String(search.clean) === "1"}
        routeKey={search.route === undefined ? undefined : String(search.route)}
        seek={secondsOf(search.t)}
        style={style}
        tags={!["0", "false"].includes(String(search.tags))}
      />
    </main>
  );
};

export const Route = createFileRoute("/")({
  component: Home,
  validateSearch: (search): typeof Search.Type =>
    Option.getOrElse(decodeSearch(search), () => ({})),
});
