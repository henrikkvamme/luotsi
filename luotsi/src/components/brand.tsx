const points = [
  [32, 9.5, 4.5],
  [23, 18.5, 4],
  [32, 18.5, 4],
  [41, 18.5, 4],
  [23, 27.5, 3.5],
  [32, 27.5, 3.5],
  [41, 27.5, 3.5],
  [14, 36.5, 3],
  [23, 36.5, 3],
  [32, 36.5, 3],
  [41, 36.5, 3],
  [50, 36.5, 3],
  [14, 45.5, 2.5],
  [23, 45.5, 2.5],
  [41, 45.5, 2.5],
  [50, 45.5, 2.5],
  [5, 54.5, 2],
  [14, 54.5, 2],
  [50, 54.5, 2],
  [59, 54.5, 2],
] as const;

export const Mark = ({ className }: { readonly className?: string }) => (
  <svg aria-hidden="true" className={className} fill="currentColor" viewBox="2 4 60 54">
    {points.map(([x, y, radius]) => (
      <circle cx={x} cy={y} key={`${String(x)}-${String(y)}`} r={radius} />
    ))}
  </svg>
);

export const Lockup = ({ className }: { readonly className?: string }) => (
  <span className={`inline-flex items-center gap-[0.38em] ${className ?? ""}`}>
    <Mark className="h-[0.86em] w-auto" />
    <span className="font-brand font-medium tracking-[-0.045em]">Luotsi</span>
  </span>
);
