import { OrbitControls } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import { Suspense, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { ReactNode, RefObject } from "react";

import type { Scan } from "#/domain/scan.ts";
import type { LiveState } from "#/domain/venue.ts";

import { Cloud } from "./cloud.tsx";
import { Director, formatCount } from "./director.tsx";
import type { Controls as OrbitHandle, Stage } from "./director.tsx";
import { Crowd, Wearer } from "./figures.tsx";
import { CaptureHook } from "./capture.tsx";
import { Graph, Guidance, Notice, Places, RouteLine } from "./markers.tsx";
import {
  Caption,
  Controls,
  Cut,
  Frame,
  Levels,
  Lines,
  LiveDot,
  Progress,
  Tags,
  TitleCard,
} from "./overlay.tsx";
import type { Action } from "./overlay.tsx";
import {
  crowdOf,
  feetOf,
  floorsOf,
  levelAt,
  metresText,
  placesOf,
  planOf,
  pointAt,
  scaleOf,
} from "./plan.ts";
import { Post } from "./post.tsx";
import { Sky } from "./sky.tsx";
import { defaultStyle } from "./style.ts";
import type { VenueStyle } from "./style.ts";
import { momentAt, stillsOf, timingOf } from "./timeline.ts";
import type { Beat, Playhead } from "./timeline.ts";
import { useLiveState, useVenue } from "./use-venue.ts";
import type { VenueLoad } from "./use-venue.ts";

const cameraPosition: [number, number, number] = [0, -12, 6];

const cameraUp: [number, number, number] = [0, 0, 1];

const camera = { far: 4000, fov: 34, near: 0.05, position: cameraPosition, up: cameraUp };

const pixelRatios: [number, number] = [1, 1.75];

const renderer = { antialias: false };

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

const onClient = () => true;

const onServer = () => false;

const showOf = (scan: Scan, routeKey: string | undefined) => {
  const scale = scaleOf(scan);
  const floors = floorsOf(scan);
  const plan = planOf(scan, floors, routeKey);
  const feet = feetOf(scan, floors);
  const crowd = crowdOf(scan, feet, plan, scale);
  const timing = timingOf(plan, crowd);

  return {
    cast: { crowd, floors, plan, scale, timing },
    feet,
    home: Math.max(0, floors.levels.indexOf(levelAt(floors, plan.target[2]))),
    nodes: scan.keyframes.length / 3,
    places: placesOf(scan, floors),
    stills: stillsOf(timing),
  };
};

type Show = ReturnType<typeof showOf>;

const World = ({
  clean,
  counterRef,
  level,
  lit,
  live,
  onBeat,
  onEnd,
  pausedAt,
  run,
  scan,
  show,
  stage,
  still,
  style,
  tags,
}: {
  readonly clean: boolean;
  readonly counterRef: RefObject<HTMLSpanElement | null>;
  readonly level: number;
  readonly lit: boolean;
  readonly live: LiveState;
  readonly onBeat: (beat: Beat) => void;
  readonly onEnd: () => void;
  readonly pausedAt: number | undefined;
  readonly run: number;
  readonly scan: Scan;
  readonly show: Show;
  readonly stage: Stage;
  readonly still: boolean;
  readonly style: VenueStyle;
  readonly tags: boolean;
}) => {
  const controlsRef = useRef<OrbitHandle>(null);
  const interactedRef = useRef(false);
  const { cast, feet, places } = show;
  const { crowd, floors, plan, scale, timing } = cast;

  const playheadRef = useRef<Playhead>({
    ...momentAt(cast, 0, false),
    focus: scale.radius * 2,
    rim: 0,
    shutter: 0,
    time: 0,
  });

  const exploring = stage === "explore";
  const guiding = exploring && live.route.length > 1;

  const marked = useMemo(
    () =>
      places
        .filter((place) => place.id === plan.placeId)
        .map((place) => ({
          ...place,
          position: [plan.aim[0], plan.aim[1], plan.target[2]] as const,
        })),
    [places, plan],
  );

  const blocked = useMemo(
    () => (timing.stop === undefined ? undefined : pointAt(plan.path, timing.stop.metres)),
    [plan.path, timing.stop],
  );

  return (
    <>
      <Director
        bounds={scan.bounds}
        cast={cast}
        clean={clean}
        controlsRef={controlsRef}
        counterRef={counterRef}
        interactedRef={interactedRef}
        level={floors.levels[level] ?? levelAt(floors, plan.target[2])}
        onBeat={onBeat}
        onEnd={onEnd}
        pausedAt={pausedAt}
        playheadRef={playheadRef}
        run={run}
        stage={stage}
        still={still}
        style={style}
      />
      <Cloud
        dimmed={guiding && !lit}
        plan={plan}
        playheadRef={playheadRef}
        scale={scale}
        scan={scan}
        style={style}
      />
      <Graph
        feet={feet}
        mono={style.mono}
        plan={plan}
        playheadRef={playheadRef}
        scale={scale}
        scan={scan}
      />
      <Crowd crowd={crowd} playheadRef={playheadRef} style={style} />
      <RouteLine
        amberAt={timing.stop?.metres}
        colour={style.route}
        path={plan.path}
        playheadRef={playheadRef}
        scale={scale}
        style={style}
      />
      <Wearer colour={style.route} scale={scale} style={style} walkRef={playheadRef} />
      {pausedAt === undefined ? null : <CaptureHook cast={cast} />}
      <Suspense fallback={null}>
        {tags ? (
          <Places
            accent={style.accent}
            destination={exploring ? live.destination : (plan.placeId ?? null)}
            places={exploring ? places : marked}
            playheadRef={playheadRef}
            quiet={guiding}
          />
        ) : null}
        {blocked === undefined || !tags ? null : (
          <Notice at={blocked} colour={style.wait} playheadRef={playheadRef} text="WAIT" />
        )}
      </Suspense>
      {exploring ? (
        <Guidance feet={feet} floors={floors} live={live} scale={scale} scan={scan} style={style} />
      ) : null}
      <OrbitControls
        enableDamping
        enabled={exploring}
        makeDefault
        maxDistance={scale.radius * 7}
        maxPolarAngle={Math.PI * 0.56}
        minDistance={scale.radius * 0.06}
        onStart={() => {
          interactedRef.current = true;
        }}
        ref={controlsRef}
        rotateSpeed={0.6}
        zoomSpeed={0.7}
      />
      <Post playheadRef={playheadRef} still={still} style={style} />
    </>
  );
};

const ExploreLines = ({ live, show }: { readonly live: LiveState; readonly show: Show }) => {
  const destination = show.places.find((place) => place.id === live.destination);

  if (live.fix === null) {
    return <Caption text="Every place in the building, ready to guide to." />;
  }

  return (
    <>
      <Caption
        text={
          destination === undefined
            ? "The glasses know where the visitor is."
            : `Guiding a blind visitor to ${destination.label}.`
        }
      />
      <Tags>
        <span className="flex items-center gap-2 text-tint">
          <LiveDot />
          {live.card === null ? "Live" : live.card.heading}
        </span>
      </Tags>
    </>
  );
};

const FilmLines = ({
  beat,
  counterRef,
  points,
  show,
}: {
  readonly beat: Beat;
  readonly counterRef: RefObject<HTMLSpanElement | null>;
  readonly points: number;
  readonly show: Show;
}) => {
  const { plan } = show.cast;

  if (beat === "establish") {
    return (
      <>
        <Caption text="The building, as the glasses scanned it." />
        <Tags>
          <span className="tabular-nums">{formatCount(points)} points</span>
        </Tags>
      </>
    );
  }

  if (beat === "settle") {
    return <Caption text={`Luotsi knows where the wearer is: ${plan.startLabel}.`} />;
  }

  if (beat === "search") {
    return (
      <>
        <Caption text="It searches the walkable paths." />
        <Tags>
          <span className="tabular-nums">
            <span ref={counterRef}>0</span> of {formatCount(show.nodes)} map nodes
          </span>
        </Tags>
      </>
    );
  }

  if (beat === "reveal") {
    return <Caption text={`Route found: ${metresText(plan.path.metres)} to ${plan.label}.`} />;
  }

  if (beat === "wait") {
    return <Caption text="Someone crosses the path. Wait." />;
  }

  if (beat === "clear") {
    return <Caption text="The path is clear. Go on." />;
  }

  return (
    <Caption
      text={beat === "arrive" ? `${plan.label}, straight ahead.` : "Then it guides, step by step."}
    />
  );
};

const Status = ({ venue }: { readonly venue: VenueLoad }) => {
  if (venue.status === "loading") {
    return (
      <>
        <span>Reading the map</span>
        <Progress />
      </>
    );
  }

  if (venue.status === "failed") {
    return (
      <span className="max-w-[40ch] normal-case tracking-[0.06em] text-white/70">
        {venue.reason}
      </span>
    );
  }

  return (
    <span className="tabular-nums">
      {venue.map.name} / {formatCount(venue.scan.count)} points
    </span>
  );
};

const Stage3D = ({
  children,
  mounted,
  quiet,
  style,
}: {
  readonly children: ReactNode;
  readonly mounted: boolean;
  readonly quiet: boolean;
  readonly style: VenueStyle;
}) =>
  mounted ? (
    <Canvas camera={camera} dpr={pixelRatios} flat gl={renderer} legacy linear>
      <Sky still={quiet} style={style} />
      {children}
    </Canvas>
  ) : null;

interface Session {
  readonly beat: Beat;
  readonly ended: boolean;
  readonly level: number | undefined;
  readonly run: number;
  readonly stage: Stage;
  readonly still: number;
}

const opening: Session = {
  beat: "establish",
  ended: false,
  level: undefined,
  run: 0,
  stage: "film",
  still: 0,
};

const exploring: Session = { ...opening, stage: "explore" };

const actionsOf = (
  session: Session,
  stills: number | undefined,
  change: (next: Partial<Session>) => void,
): readonly Action[] => {
  const replay = {
    label: "Replay",
    run: () => {
      change({ ...opening, run: session.run + 1 });
    },
  };

  const map = {
    label: "Map",
    run: () => {
      change({ stage: "explore" });
    },
  };

  if (session.stage === "explore") {
    return [replay];
  }

  if (stills !== undefined && session.still < stills - 1) {
    return [
      {
        label: "Next",
        run: () => {
          change({ still: session.still + 1 });
        },
      },
      map,
    ];
  }

  return session.ended || stills !== undefined ? [map, replay] : [map];
};

const Chrome = ({
  change,
  counterRef,
  live,
  session,
  show,
  stepped,
  venue,
}: {
  readonly change: (next: Partial<Session>) => void;
  readonly counterRef: RefObject<HTMLSpanElement | null>;
  readonly live: LiveState;
  readonly session: Session;
  readonly show: Show | undefined;
  readonly stepped: boolean;
  readonly venue: VenueLoad;
}) => {
  const levels = show?.cast.floors.levels.length ?? 0;

  return (
    <>
      <Frame
        action={
          show === undefined ? null : (
            <Controls
              actions={actionsOf(session, stepped ? show.stills.length : undefined, change)}
            />
          )
        }
        name={venue.status === "ready" ? venue.map.name : undefined}
      >
        {show === undefined || venue.status !== "ready" ? null : (
          <>
            <Lines>
              {session.stage === "explore" ? (
                <ExploreLines live={live} show={show} />
              ) : (
                <FilmLines
                  beat={session.beat}
                  counterRef={counterRef}
                  points={venue.scan.count}
                  show={show}
                />
              )}
            </Lines>
            {session.stage === "explore" && levels > 1 ? (
              <Levels
                chosen={session.level ?? show.home}
                count={levels}
                onChoose={(level) => {
                  change({ level });
                }}
              />
            ) : null}
          </>
        )}
      </Frame>
      <TitleCard shown={show === undefined}>
        <Status venue={venue} />
      </TitleCard>
    </>
  );
};

interface SceneProps {
  readonly clean: boolean;
  readonly routeKey: string | undefined;
  readonly seek: number | undefined;
  readonly style?: VenueStyle;
  readonly tags?: boolean;
}

const Scene = ({
  bare,
  clean,
  embedded,
  initial,
  live,
  routeKey,
  seek,
  style = defaultStyle,
  tags = true,
}: SceneProps & {
  readonly bare: boolean;
  readonly embedded: "" | undefined;
  readonly initial: Session;
  readonly live: LiveState;
}) => {
  const venue = useVenue();
  const mounted = useSyncExternalStore(watchMotion, onClient, onServer);
  const still = useSyncExternalStore(watchMotion, prefersStill, assumeMotion);
  const [session, setSession] = useState(initial);
  const [located, setLocated] = useState(false);
  const counterRef = useRef<HTMLSpanElement>(null);
  const scan = venue.status === "ready" ? venue.scan : undefined;

  const show = useMemo(
    () => (scan === undefined ? undefined : showOf(scan, routeKey)),
    [scan, routeKey],
  );

  const stepped = still && seek === undefined;
  const frozen = still || seek !== undefined;

  const change = (next: Partial<Session>) => {
    setSession((held) => ({ ...held, ...next }));
  };

  if (located !== (live.fix !== null)) {
    setLocated(live.fix !== null);

    if (live.fix !== null && !clean) {
      change({ stage: "explore" });
    }
  }

  return (
    <div
      className="relative h-dvh w-full touch-none overflow-hidden bg-[#030304] data-clean:cursor-none data-embed:h-full"
      data-clean={clean ? "" : undefined}
      data-embed={embedded}
      data-ready={show === undefined ? undefined : ""}
    >
      <Stage3D mounted={mounted} quiet={frozen || show === undefined} style={style}>
        {scan === undefined || show === undefined ? null : (
          <World
            clean={clean}
            counterRef={counterRef}
            level={session.level ?? show.home}
            lit={embedded === ""}
            live={live}
            onBeat={(beat) => {
              change({ beat });
            }}
            onEnd={() => {
              change({ ended: true });
            }}
            pausedAt={seek ?? (still ? show.stills[session.still] : undefined)}
            run={session.run}
            scan={scan}
            show={show}
            style={style}
            stage={session.stage}
            still={frozen}
            tags={tags}
          />
        )}
      </Stage3D>
      {stepped && show !== undefined ? <Cut mark={session.still + session.run * 100} /> : null}
      {bare ? null : (
        <Chrome
          change={change}
          counterRef={counterRef}
          live={live}
          session={session}
          show={show}
          stepped={stepped}
          venue={venue}
        />
      )}
    </div>
  );
};

export const VenueScene = ({ embed, ...props }: SceneProps & { readonly embed?: LiveState }) => {
  const streamed = useLiveState();

  return embed === undefined ? (
    <Scene {...props} bare={props.clean} embedded={undefined} initial={opening} live={streamed} />
  ) : (
    <Scene {...props} bare embedded="" initial={exploring} live={embed} />
  );
};
