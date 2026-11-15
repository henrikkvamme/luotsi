import { Option, Schema } from "effect";
import { useEffect, useState } from "react";

import { loadVenue } from "#/api/venue.ts";
import { readGeometry, scanFromVenue } from "#/domain/scan.ts";
import type { Scan } from "#/domain/scan.ts";
import { LiveState, geometryOf, idleLiveState } from "#/domain/venue.ts";
import type { VenueMap } from "#/domain/venue.ts";

export type VenueLoad =
  | { readonly status: "loading" }
  | { readonly reason: string; readonly status: "failed" }
  | { readonly map: VenueMap; readonly scan: Scan; readonly status: "ready" };

const decodeLive = Schema.decodeUnknownOption(Schema.fromJsonString(LiveState));

const fetchVenue = async (): Promise<VenueLoad> => {
  const result = await loadVenue();

  if (!result.ok) {
    return { reason: result.error.reason, status: "failed" };
  }

  const response = await fetch(`/maps/${result.value.id}/${geometryOf(result.value).file}`);

  if (!response.ok) {
    return {
      reason: `The map geometry did not load: HTTP ${String(response.status)}`,
      status: "failed",
    };
  }

  const geometry = readGeometry(await response.arrayBuffer());

  const scan = scanFromVenue(result.value, geometry);

  return {
    map: result.value,
    scan: {
      ...scan,
      keyframeImages: scan.keyframeImages.map((image) =>
        image === null ? null : `/maps/${result.value.id}/${image}`,
      ),
    },
    status: "ready",
  };
};

interface SharedLoad {
  load: Promise<VenueLoad> | undefined;
}

const shared: SharedLoad = { load: undefined };

const loadOnce = async (): Promise<VenueLoad> => {
  const loaded = await fetchVenue().catch((error: unknown): VenueLoad => ({
    reason: String(error),
    status: "failed",
  }));

  if (loaded.status === "failed") {
    shared.load = undefined;
  }

  return loaded;
};

const sharedVenue = () => {
  const load = shared.load ?? loadOnce();

  shared.load = load;

  return load;
};

export const useVenue = () => {
  const [venue, setVenue] = useState<VenueLoad>({ status: "loading" });

  useEffect(() => {
    let current = true;

    const load = async () => {
      const loaded = await sharedVenue();

      if (current) {
        setVenue(loaded);
      }
    };

    void load();

    return () => {
      current = false;
    };
  }, []);

  return venue;
};

export const useLiveState = () => {
  const [live, setLive] = useState<LiveState>(idleLiveState);

  useEffect(() => {
    const events = new EventSource("/api/live");

    events.addEventListener("message", (event: MessageEvent<string>) => {
      Option.map(decodeLive(event.data), setLive);
    });

    return () => {
      events.close();
    };
  }, []);

  return live;
};
