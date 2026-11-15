import { Button } from "@ui-sdk/react/button";
import type { ReactNode } from "react";

import { Lockup, Mark } from "#/components/brand.tsx";

const tag = "font-mono text-[10px] uppercase tracking-[0.28em] sm:text-[11px] 2xl:text-[12px]";

export const Frame = ({
  action,
  children,
  name,
}: {
  readonly action: ReactNode;
  readonly children: ReactNode;
  readonly name: string | undefined;
}) => (
  <div className="pointer-events-none absolute inset-0 flex flex-col justify-between overflow-hidden">
    <div className="absolute inset-x-0 bottom-0 h-[34%] bg-linear-to-t from-black/70 via-black/25 to-transparent" />
    <div className="absolute inset-x-0 top-0 h-28 bg-linear-to-b from-black/60 to-transparent" />
    <header className="relative flex items-center justify-between gap-4 px-5 py-5 sm:px-10 sm:py-8">
      <h1 className="flex items-baseline gap-3 text-[20px] text-paper sm:text-[22px]">
        <Lockup />
        {name === undefined ? null : (
          <span className="font-brand text-[13px] text-paper/50 sm:text-[14px]">{name}</span>
        )}
      </h1>
      {action}
    </header>
    <div className="relative flex flex-col items-center gap-4 px-6 pb-[4dvh] text-center sm:gap-5 sm:pb-[5dvh]">
      {children}
    </div>
  </div>
);

export const TitleCard = ({
  children,
  shown,
}: {
  readonly children: ReactNode;
  readonly shown: boolean;
}) => (
  <div
    className="pointer-events-none absolute inset-0 flex items-center justify-center px-5"
    inert={!shown}
  >
    <section
      className="venue-glass venue-card flex w-full max-w-[440px] flex-col items-center gap-3 rounded-[22px] px-7 pt-9 pb-7 text-center sm:px-10 sm:pt-11 sm:pb-8"
      data-shown={shown ? "" : undefined}
    >
      <Mark className="h-7 w-auto text-paper" />
      <h2 className="mt-1 font-brand text-[46px] leading-none font-medium tracking-[-0.05em] text-paper sm:text-[56px]">
        Luotsi
      </h2>
      <p className="max-w-[28ch] font-brand text-[16px] leading-[1.4] text-balance text-paper/70 sm:text-[17px]">
        Smart glasses that know the building, and guide you through it.
      </p>
      <div
        className={`${tag} mt-4 flex w-full flex-col items-center gap-3 border-t border-white/10 pt-5 text-white/55`}
      >
        {children}
      </div>
    </section>
  </div>
);

const progressDots = [0, 1, 2, 3, 4, 5, 6, 7, 8];

export const Progress = () => (
  <span aria-hidden="true" className="venue-progress flex gap-2">
    {progressDots.map((dot) => (
      <i key={dot} style={{ "--i": dot }} />
    ))}
  </span>
);

export const Caption = ({ text }: { readonly text: string }) => (
  <p
    className="venue-line max-w-[26ch] font-brand text-[20px] leading-[1.2] tracking-[-0.03em] text-balance text-paper sm:max-w-[40ch] sm:text-[25px] 2xl:text-[29px]"
    key={text}
  >
    {text}
  </p>
);

export const Lines = ({ children }: { readonly children: ReactNode }) => (
  <div aria-live="polite" className="flex flex-col items-center gap-3 sm:gap-4">
    {children}
  </div>
);

export const Tags = ({ children }: { readonly children: ReactNode }) => (
  <p className={`${tag} flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-white/55`}>
    {children}
  </p>
);

export const LiveDot = () => (
  <span aria-hidden="true" className="venue-live-dot inline-block size-1.5 rounded-full bg-tint" />
);

const pill =
  "venue-glass pointer-events-auto h-auto rounded-full px-4 py-2.5 font-brand text-[13px] font-medium text-paper/75 transition-[color,opacity] duration-300 hover:text-white focus-visible:text-white data-on:text-white sm:px-5 sm:text-[14px]";

export interface Action {
  readonly label: string;
  readonly run: () => void;
}

export const Controls = ({ actions }: { readonly actions: readonly Action[] }) => (
  <div className="flex items-center gap-2">
    {actions.map((action) => (
      <Button
        className={pill}
        key={action.label}
        onClick={() => {
          action.run();
        }}
      >
        {action.label}
      </Button>
    ))}
  </div>
);

export const Levels = ({
  chosen,
  count,
  onChoose,
}: {
  readonly chosen: number;
  readonly count: number;
  readonly onChoose: (level: number) => void;
}) => (
  <fieldset className="flex items-center gap-2">
    <legend className="sr-only">Level</legend>
    {Array.from({ length: count }, (_, level) => (
      <Button
        aria-pressed={level === chosen}
        className={pill}
        data-on={level === chosen ? "" : undefined}
        key={level}
        onClick={() => {
          onChoose(level);
        }}
      >
        Level {String(level + 1)}
      </Button>
    ))}
  </fieldset>
);

export const Cut = ({ mark }: { readonly mark: number }) => (
  <div aria-hidden="true" className="venue-cut pointer-events-none absolute inset-0" key={mark} />
);
