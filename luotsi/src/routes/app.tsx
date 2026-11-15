import { createFileRoute } from "@tanstack/react-router";
import { Option, Schema } from "effect";

import { GuideScreen } from "#/features/guide/guide-screen.tsx";
import { demoStates } from "#/features/guide/view.ts";

const Search = Schema.Struct({
  state: Schema.optional(Schema.Literals(demoStates)),
});

const decodeSearch = Schema.decodeUnknownOption(Search);

const App = () => {
  const search = Route.useSearch();

  return <GuideScreen demo={search.state} />;
};

export const Route = createFileRoute("/app")({
  component: App,
  validateSearch: (search): typeof Search.Type =>
    Option.getOrElse(decodeSearch(search), () => ({})),
});
