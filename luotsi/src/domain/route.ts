import type { VenueMap } from "./venue.ts";

interface Neighbour {
  readonly metres: number;
  readonly to: number;
}

const neighbours = (map: VenueMap): readonly (readonly Neighbour[])[] => {
  const lists: Neighbour[][] = map.keyframes.map(() => []);

  for (const edge of map.edges) {
    lists[edge.from]?.push({ metres: edge.metres, to: edge.to });
    lists[edge.to]?.push({ metres: edge.metres, to: edge.from });
  }

  return lists;
};

const closestOpen = (open: ReadonlySet<number>, distance: readonly number[]) => {
  let best = -1;

  for (const node of open) {
    if (best === -1 || (distance[node] ?? Infinity) < (distance[best] ?? Infinity)) {
      best = node;
    }
  }

  return best;
};

export const shortestRoute = (map: VenueMap, from: number, to: number): readonly number[] => {
  const graph = neighbours(map);
  const distance = map.keyframes.map(() => Infinity);
  const previous = map.keyframes.map(() => -1);
  const open = new Set([from]);

  distance[from] = 0;

  while (open.size > 0) {
    const node = closestOpen(open, distance);

    open.delete(node);

    if (node === to) {
      break;
    }

    for (const next of graph[node] ?? []) {
      const through = (distance[node] ?? Infinity) + next.metres;

      if (through < (distance[next.to] ?? Infinity)) {
        distance[next.to] = through;
        previous[next.to] = node;
        open.add(next.to);
      }
    }
  }

  if (distance[to] === Infinity) {
    return [];
  }

  const route = [to];

  while (route[0] !== from) {
    route.unshift(previous[route[0] ?? from] ?? from);
  }

  return route;
};

export const routeMetres = (map: VenueMap, route: readonly number[]) => {
  let metres = 0;

  for (const [index, node] of route.slice(1).entries()) {
    const a = map.keyframes[route[index] ?? node]?.position ?? [0, 0, 0];
    const b = map.keyframes[node]?.position ?? [0, 0, 0];

    metres += Math.hypot(b[0] - a[0], b[1] - a[1]);
  }

  return metres;
};

export interface RouteEdge {
  readonly from: number;
  readonly metres: number;
  readonly to: number;
}

export interface RouteSearch {
  readonly route: readonly number[];
  readonly visited: readonly { readonly keyframe: number; readonly metres: number }[];
}

const adjacency = (edges: readonly RouteEdge[], keyframeCount: number) => {
  const lists: Neighbour[][] = Array.from({ length: keyframeCount }, () => []);

  for (const edge of edges) {
    lists[edge.from]?.push({ metres: edge.metres, to: edge.to });
    lists[edge.to]?.push({ metres: edge.metres, to: edge.from });
  }

  return lists;
};

const walkBack = (previous: readonly number[], from: number, to: number) => {
  const route = [to];

  while (route[0] !== from && route.length <= previous.length) {
    route.unshift(previous[route[0] ?? from] ?? from);
  }

  return route;
};

export const searchRoute = (
  edges: readonly RouteEdge[],
  keyframeCount: number,
  from: number,
  to: number,
): RouteSearch => {
  const graph = adjacency(edges, keyframeCount);
  const distance: number[] = Array.from({ length: keyframeCount }, () => Infinity);
  const previous: number[] = Array.from({ length: keyframeCount }, () => -1);
  const settled = new Set<number>();
  const visited: { keyframe: number; metres: number }[] = [];
  const open = new Set([from]);

  distance[from] = 0;

  while (open.size > 0) {
    const node = closestOpen(open, distance);

    open.delete(node);
    settled.add(node);
    visited.push({ keyframe: node, metres: distance[node] ?? 0 });

    if (node === to) {
      return { route: walkBack(previous, from, to), visited };
    }

    for (const next of graph[node] ?? []) {
      const through = (distance[node] ?? Infinity) + next.metres;

      if (!settled.has(next.to) && through < (distance[next.to] ?? Infinity)) {
        distance[next.to] = through;
        previous[next.to] = node;
        open.add(next.to);
      }
    }
  }

  return { route: [], visited };
};
