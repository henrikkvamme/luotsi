import { routeMetres, shortestRoute } from "#/domain/route.ts";
import type { Card, LiveState, Place, VenueMap } from "#/domain/venue.ts";
import { demo as walk } from "#/features/venue/demo.ts";

export const demoStates = ["home", "go", "wait", "arrived"] as const;

export type DemoState = (typeof demoStates)[number];

export interface PlaceRow {
  readonly id: string;
  readonly label: string;
  readonly metres: number | undefined;
}

export type GuideView =
  | {
      readonly kind: "home";
      readonly located: boolean;
      readonly origin: string;
      readonly places: readonly PlaceRow[];
      readonly venue: string;
    }
  | {
      readonly destination: string;
      readonly kind: "go";
      readonly line: string;
      readonly metres: number | undefined;
      readonly turn: number;
    }
  | { readonly destination: string; readonly kind: "wait"; readonly line: string }
  | { readonly destination: string; readonly kind: "arrived"; readonly line: string };

const turns: Record<Card["icon"], number> = {
  arrow_left: -90,
  arrow_right: 90,
  arrow_up: 0,
  check: 0,
  reroute: 0,
  turn_around: 180,
};

export const startOf = (map: VenueMap): Place | undefined =>
  map.places.find((place) => place.id === walk.starts.get(walk.route)) ?? map.places[0];

const fixOf = (map: VenueMap, live: LiveState) => {
  const start = startOf(map);

  if (live.fix !== null || start === undefined) {
    return live.fix;
  }

  return {
    heading: start.facing ?? null,
    keyframe: start.keyframe,
    mapId: map.id,
    similarity: 1,
    t: 0,
  };
};

export const previewOf = (
  map: VenueMap,
  live: LiveState,
  chosen: string | undefined,
): LiveState => {
  if (live.fix !== null && live.route.length > 1) {
    return live;
  }

  const fix = fixOf(map, live);
  const target = map.places.find((place) => place.id === (live.destination ?? chosen));

  return {
    ...live,
    destination: target?.id ?? null,
    fix,
    route:
      fix === null || target === undefined ? [] : shortestRoute(map, fix.keyframe, target.keyframe),
  };
};

const placesOf = (map: VenueMap, live: LiveState): readonly PlaceRow[] => {
  const fix = fixOf(map, live);

  return map.places
    .filter((place) => place.keyframe !== fix?.keyframe)
    .map((place) => ({
      id: place.id,
      label: place.label,
      metres:
        fix === null
          ? undefined
          : routeMetres(map, shortestRoute(map, fix.keyframe, place.keyframe)),
    }));
};

const homeOf = (map: VenueMap, live: LiveState): GuideView => ({
  kind: "home",
  located: live.fix !== null,
  origin: startOf(map)?.label ?? map.name,
  places: placesOf(map, live),
  venue: map.name,
});

const demoView = (map: VenueMap, live: LiveState, state: DemoState): GuideView => {
  const destination = map.places.find((place) => place.id === "hell")?.label ?? "the cooler";

  if (state === "go") {
    return { destination, kind: "go", line: "Straight ahead", metres: 12, turn: 0 };
  }

  if (state === "wait") {
    return { destination, kind: "wait", line: "Someone is crossing in front of you" };
  }

  if (state === "arrived") {
    return { destination, kind: "arrived", line: `${destination} is in front of you.` };
  }

  return homeOf(map, live);
};

export const viewOf = (map: VenueMap, live: LiveState, demo: DemoState | undefined): GuideView => {
  if (demo !== undefined) {
    return demoView(map, live, demo);
  }

  const place = map.places.find((candidate) => candidate.id === live.destination);

  if (place === undefined) {
    return homeOf(map, live);
  }

  if (live.card?.icon === "check") {
    return { destination: place.label, kind: "arrived", line: live.card.heading };
  }

  return {
    destination: place.label,
    kind: "go",
    line: live.card?.heading ?? "Finding the way",
    metres: live.route.length > 1 ? routeMetres(map, live.route) : undefined,
    turn: live.card === null ? 0 : turns[live.card.icon],
  };
};

export const spokenOf = (view: GuideView) => {
  if (view.kind === "go") {
    const distance = view.metres === undefined ? "" : `, ${String(Math.round(view.metres))} metres`;

    return `${view.line}${distance}, to ${view.destination}`;
  }

  if (view.kind === "wait") {
    return `Wait. ${view.line}`;
  }

  return view.kind === "arrived" ? `You are here. ${view.line}` : "Where to?";
};
