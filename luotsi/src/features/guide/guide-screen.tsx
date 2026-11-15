import { Button } from "@ui-sdk/react/button";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import type { ReactNode } from "react";

import { loadVenue } from "#/api/venue.ts";
import { Lockup } from "#/components/brand.tsx";
import type { VenueMap } from "#/domain/venue.ts";
import { useLiveState } from "#/features/venue/use-venue.ts";
import { VenueScene } from "#/features/venue/venue-scene.tsx";

import { DotField } from "./dot-field.tsx";
import type { FieldMode } from "./dot-field.tsx";
import { previewOf, spokenOf, viewOf } from "./view.ts";
import type { DemoState, GuideView, PlaceRow } from "./view.ts";

type MapLoad =
  | { readonly status: "loading" }
  | { readonly reason: string; readonly status: "failed" }
  | { readonly map: VenueMap; readonly status: "ready" };

const motionQuery = "(prefers-reduced-motion: reduce)";

const watchMotion = (notify: () => void) => {
  const media = window.matchMedia(motionQuery);

  media.addEventListener("change", notify);

  return () => {
    media.removeEventListener("change", notify);
  };
};

const prefersStill = () => window.matchMedia(motionQuery).matches;

const assumeMotion = () => false;

const fetchMap = async (): Promise<MapLoad> => {
  const result = await loadVenue();

  return result.ok
    ? { map: result.value, status: "ready" }
    : { reason: result.error.reason, status: "failed" };
};

const useMap = () => {
  const [load, setLoad] = useState<MapLoad>({ status: "loading" });

  useEffect(() => {
    let current = true;

    const run = async () => {
      const loaded = await fetchMap().catch((error: unknown): MapLoad => ({
        reason: String(error),
        status: "failed",
      }));

      if (current) {
        setLoad(loaded);
      }
    };

    void run();

    return () => {
      current = false;
    };
  }, []);

  return load;
};

const select = async (destination: string | null) => {
  const response = await fetch("/api/live", {
    body: JSON.stringify({ destination, mode: "assist" }),
    headers: { "Content-Type": "application/json" },
    method: "POST",
  });

  return response.ok;
};

const say = (text: string) => {
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
};

const metresOf = (metres: number) => String(Math.round(metres));

const Arrow = ({ turn }: { readonly turn: number }) => (
  <svg
    aria-hidden="true"
    className="size-[104px] transition-transform duration-500 ease-out"
    fill="none"
    strokeLinecap="round"
    strokeLinejoin="round"
    strokeWidth="9"
    style={{ transform: `rotate(${String(turn)}deg)` }}
    viewBox="0 0 100 100"
  >
    <defs>
      <linearGradient id="guide-arrow" x1="0" x2="0" y1="1" y2="0">
        <stop offset="0.45" stopColor="#f5f5f3" />
        <stop offset="1" stopColor="var(--luotsi-tint)" />
      </linearGradient>
    </defs>
    <path d="M50 88V14M20 44 50 14l30 30" stroke="url(#guide-arrow)" />
  </svg>
);

const Pause = () => (
  <svg aria-hidden="true" className="size-16" fill="#f5f5f3" viewBox="0 0 100 100">
    <rect height="56" rx="7" width="14" x="28" y="22" />
    <rect height="56" rx="7" width="14" x="58" y="22" />
  </svg>
);

const Here = () => (
  <span aria-hidden="true" className="guide-here block size-[52px] rounded-full bg-tint" />
);

const Chevron = () => (
  <svg
    aria-hidden="true"
    className="size-3.5"
    fill="none"
    stroke="currentColor"
    strokeLinecap="round"
    strokeLinejoin="round"
    strokeWidth="1.6"
    viewBox="0 0 12 12"
  >
    <path d="M7.5 2 3.5 6l4 4" />
  </svg>
);

const pill =
  "guide-glass h-12 rounded-full px-6 font-brand text-[16px] font-medium text-paper hover:text-white";

const Bar = ({ onBack, title }: { readonly onBack: () => void; readonly title: string }) => (
  <header className="relative flex h-12 items-center justify-center">
    <Button
      aria-label="Stop and go back"
      className="guide-glass absolute left-0 size-12 rounded-full p-0 text-paper"
      onClick={onBack}
    >
      <Chevron />
    </Button>
    <p className="font-brand text-[15px] font-medium tracking-[-0.01em]">{title}</p>
  </header>
);

const Field = ({
  children,
  mode,
  still,
}: {
  readonly children?: ReactNode;
  readonly mode: FieldMode;
  readonly still: boolean;
}) => (
  <div className="relative h-[34dvh] max-h-[300px] min-h-[190px] w-full">
    <DotField className="absolute inset-0 size-full" mode={mode} still={still} />
    <div className="absolute inset-0 grid place-items-center">{children}</div>
  </div>
);

const Big = ({ children }: { readonly children: ReactNode }) => (
  <p className="text-center font-brand text-[clamp(46px,14vw,60px)] leading-none tracking-[-0.045em]">
    {children}
  </p>
);

const Line = ({ text }: { readonly text: string }) => (
  <p className="mx-auto mt-3 max-w-[26ch] text-center font-brand text-[17px] leading-snug text-balance text-paper/60">
    {text}
  </p>
);

const Sheet = ({ label, text }: { readonly label: string; readonly text: string }) => (
  <aside className="guide-sheet mt-auto -mb-6 rounded-t-[30px] px-6 pt-5 pb-12">
    <p className="font-brand text-[13px] text-paper/55">{label}</p>
    <p className="mt-1 font-brand text-[22px] leading-tight tracking-[-0.025em]">{text}</p>
  </aside>
);

const Distance = ({ metres }: { readonly metres: number | undefined }) =>
  metres === undefined ? (
    <span className="text-paper/30">-</span>
  ) : (
    <>
      {metresOf(metres)}
      <span className="text-paper/30"> m</span>
    </>
  );

const Places = ({
  chosen,
  onChoose,
  places,
}: {
  readonly chosen: string | undefined;
  readonly onChoose: (id: string) => void;
  readonly places: readonly PlaceRow[];
}) => (
  <ul className="mt-3 flex flex-col">
    {places.map((place) => (
      <li className="border-b border-dotted border-paper/25 last:border-0" key={place.id}>
        <Button
          aria-pressed={place.id === chosen}
          className="group flex h-auto w-full items-baseline justify-between rounded-none border-0 bg-transparent px-0.5 py-4 font-brand text-[19px] font-normal text-paper hover:bg-transparent hover:text-white data-dim:text-paper/45"
          data-dim={chosen === undefined || place.id === chosen ? undefined : ""}
          onClick={() => {
            onChoose(place.id);
          }}
        >
          <span className="flex items-center gap-3">
            <span
              aria-hidden="true"
              className="size-2 rounded-full border border-paper/40 transition-colors duration-200 group-aria-pressed:border-tint group-aria-pressed:bg-tint"
            />
            {place.label}
          </span>
          <span className="tabular-nums">
            <Distance metres={place.metres} />
          </span>
        </Button>
      </li>
    ))}
  </ul>
);

type HomeView = Extract<GuideView, { kind: "home" }>;

const HomeHead = ({ view }: { readonly view: HomeView }) => (
  <>
    <header className="flex h-12 items-center">
      <h1 className="text-[22px]">
        <Lockup />
      </h1>
    </header>
    <h2 className="mt-6 font-brand text-[40px] leading-none tracking-[-0.045em]">
      Where to<span className="text-paper/30">?</span>
    </h2>
    <p className="mt-4 flex items-center gap-2.5 font-brand text-[15px] text-paper/60">
      <span
        aria-hidden="true"
        className="size-2 rounded-full data-on:bg-tint data-off:border data-off:border-paper/50"
        data-off={view.located ? undefined : ""}
        data-on={view.located ? "" : undefined}
      />
      {view.located ? `Glasses on, ${view.venue}` : `From ${view.origin}, ${view.venue}`}
    </p>
  </>
);

const HomeList = ({
  chosen,
  onChoose,
  onStart,
  view,
}: {
  readonly chosen: string | undefined;
  readonly onChoose: (id: string) => void;
  readonly onStart: (id: string) => void;
  readonly view: HomeView;
}) => {
  const place = view.places.find((candidate) => candidate.id === chosen);

  return (
    <>
      <Places chosen={place?.id} onChoose={onChoose} places={view.places} />
      {place === undefined ? (
        <p className="mt-5 font-brand text-[15px] text-paper/45">Choose a place to see the path.</p>
      ) : (
        <Button
          className="mt-5 h-12 w-full rounded-full bg-paper px-6 font-brand text-[16px] font-medium text-ink hover:bg-white"
          onClick={() => {
            onStart(place.id);
          }}
        >
          Guide me to {place.label}
        </Button>
      )}
    </>
  );
};

const titles = { arrived: "Arrived", go: "Guiding", wait: "Guiding" } as const;

const Guiding = ({
  onStop,
  still,
  view,
}: {
  readonly onStop: () => void;
  readonly still: boolean;
  readonly view: Exclude<GuideView, { kind: "home" }>;
}) => (
  <>
    <Bar onBack={onStop} title={titles[view.kind]} />
    <Field mode={view.kind} still={still}>
      {view.kind === "go" ? <Arrow turn={view.turn} /> : null}
      {view.kind === "wait" ? <Pause /> : null}
      {view.kind === "arrived" ? <Here /> : null}
    </Field>
    <div aria-live="assertive">
      <Big>
        {view.kind === "go" ? <Distance metres={view.metres} /> : null}
        {view.kind === "wait" ? "Wait" : null}
        {view.kind === "arrived" ? "You are here" : null}
      </Big>
      <Line text={view.line} />
    </div>
    <div className="mt-6 flex justify-center">
      {view.kind === "arrived" ? (
        <Button
          className="h-12 rounded-full bg-paper px-6 font-brand text-[16px] font-medium text-ink hover:bg-white"
          onClick={onStop}
        >
          Done
        </Button>
      ) : (
        <Button
          className={pill}
          onClick={() => {
            say(spokenOf(view));
          }}
        >
          Repeat
        </Button>
      )}
    </div>
    {view.kind === "arrived" ? null : <Sheet label="Guiding to" text={view.destination} />}
  </>
);

const Notice = ({
  action,
  children,
}: {
  readonly action?: ReactNode;
  readonly children: ReactNode;
}) => (
  <div className="m-auto flex flex-col items-center gap-5 text-center font-brand text-[17px] text-paper/70">
    <p className="max-w-[30ch]">{children}</p>
    {action}
  </div>
);

const Guide = ({
  demo,
  onRetry,
}: {
  readonly demo: DemoState | undefined;
  readonly onRetry: () => void;
}) => {
  const [failed, setFailed] = useState(false);
  const [chosen, setChosen] = useState<string>();
  const load = useMap();
  const live = useLiveState();
  const still = useSyncExternalStore(watchMotion, prefersStill, assumeMotion);

  const choose = (destination: string | null) => {
    const send = async () => {
      setFailed(!(await select(destination).catch(() => false)));
    };

    void send();
  };

  const map = load.status === "ready" ? load.map : undefined;
  const view = map === undefined ? undefined : viewOf(map, live, demo);

  const shown = useMemo(
    () => (map === undefined ? undefined : previewOf(map, live, chosen)),
    [map, live, chosen],
  );

  return (
    <main className="guide-shell flex min-h-dvh justify-center text-paper lg:justify-start">
      <div className="flex min-h-dvh w-full max-w-[430px] flex-col overflow-hidden px-5 pt-[max(20px,env(safe-area-inset-top))] pb-6">
        {load.status === "loading" ? <Notice>Reading the map</Notice> : null}
        {load.status === "failed" ? (
          <Notice
            action={
              <Button className={pill} onClick={onRetry}>
                Retry
              </Button>
            }
          >
            {load.reason}
          </Notice>
        ) : null}
        {view?.kind === "home" ? <HomeHead view={view} /> : null}
        {shown === undefined ? null : (
          <div
            className="guide-map relative -mx-5 mt-5 h-[38dvh] min-h-[230px] shrink-0 data-tucked:max-lg:hidden lg:fixed lg:inset-y-0 lg:right-0 lg:left-[430px] lg:m-0 lg:h-auto"
            data-tucked={view?.kind === "home" ? undefined : ""}
          >
            <VenueScene clean={false} embed={shown} routeKey={undefined} seek={undefined} />
          </div>
        )}
        {view?.kind === "home" ? (
          <HomeList
            chosen={chosen}
            onChoose={(id) => {
              setChosen(id === chosen ? undefined : id);
            }}
            onStart={choose}
            view={view}
          />
        ) : null}
        {view === undefined || view.kind === "home" ? null : (
          <Guiding
            onStop={() => {
              choose(null);
            }}
            still={still}
            view={view}
          />
        )}
        {failed ? (
          <p className="mt-4 text-center font-brand text-[15px] text-paper/70" role="alert">
            The server did not answer. Try again.
          </p>
        ) : null}
      </div>
    </main>
  );
};

export const GuideScreen = ({ demo }: { readonly demo: DemoState | undefined }) => {
  const [attempt, setAttempt] = useState(0);

  return (
    <Guide
      demo={demo}
      key={attempt}
      onRetry={() => {
        setAttempt(attempt + 1);
      }}
    />
  );
};
