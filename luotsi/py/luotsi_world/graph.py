"""Undirected floor-walk graph, with edge lengths in metres."""

import heapq
from collections.abc import Sequence

import numpy as np

from .types import Edge, WeightedEdge


def build_edges(
    position: np.ndarray, crossing_m: float = 0.8, min_gap_m: float = 3.0
) -> list[Edge]:
    """Connect consecutive cameras and sparse revisits in the xy floor plane.

    A revisit must also be on the same level (cameras within 0.6 m in height): the flights
    of a staircase lie above each other, and a link between them would be a hole in the floor.
    """
    lengths = np.linalg.norm(np.diff(position[:, :2], axis=0), axis=1)
    cumulative = np.r_[0.0, np.cumsum(lengths)]
    edges: list[Edge] = [
        {"from": i, "to": i + 1, "kind": "walk", "metres": round(float(d), 3)}
        for i, d in enumerate(lengths)
    ]
    crossings: list[tuple[int, int]] = []
    for i in range(len(position)):
        distances = np.linalg.norm(position[:, :2] - position[i, :2], axis=1)
        candidates = np.flatnonzero(
            (np.arange(len(position)) > i)
            & (distances < crossing_m)
            & (np.abs(position[:, 2] - position[i, 2]) < 0.6)
            & (cumulative - cumulative[i] >= min_gap_m)
        )
        if len(candidates) == 0:
            continue
        j = int(candidates[np.argmin(distances[candidates])])
        if any(abs(i - a) <= 2 and abs(j - b) <= 2 for a, b in crossings):
            continue
        crossings.append((i, j))
        edges.append(
            {"from": i, "to": j, "kind": "crossing", "metres": round(float(distances[j]), 3)}
        )
    return edges


def _dijkstra(edges: Sequence[WeightedEdge], n: int, start: int) -> tuple[np.ndarray, np.ndarray]:
    if not 0 <= start < n:
        raise ValueError("Start outside graph")
    adjacency: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    for edge in edges:
        a, b, d = edge["from"], edge["to"], edge["metres"]
        if not (0 <= a < n and 0 <= b < n) or not np.isfinite(d) or d < 0:
            raise ValueError("Invalid graph edge")
        adjacency[a].append((b, d))
        adjacency[b].append((a, d))
    distance = np.full(n, np.inf)
    previous = np.full(n, -1, dtype=int)
    distance[start] = 0
    queue = [(0.0, start)]
    while queue:
        cost, a = heapq.heappop(queue)
        if cost != distance[a]:
            continue
        for b, d in adjacency[a]:
            if cost + d < distance[b]:
                distance[b] = cost + d
                previous[b] = a
                heapq.heappush(queue, (cost + d, b))
    return distance, previous


def hop_metres(edges: Sequence[WeightedEdge], n: int, start: int) -> np.ndarray:
    """Shortest undirected graph distances in metres, infinity when unreachable."""
    return _dijkstra(edges, n, start)[0]


def route(edges: Sequence[WeightedEdge], n: int, start: int, goal: int) -> list[int]:
    """Shortest route inclusive of both endpoints; empty if disconnected."""
    if not 0 <= goal < n:
        raise ValueError("Goal outside graph")
    distance, previous = _dijkstra(edges, n, start)
    if not np.isfinite(distance[goal]):
        return []
    result = [goal]
    while result[-1] != start:
        result.append(int(previous[result[-1]]))
    return result[::-1]
