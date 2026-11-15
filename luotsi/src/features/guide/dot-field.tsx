import { useEffect, useRef } from "react";

export type FieldMode = "arrived" | "go" | "home" | "wait";

const count = 300;

const golden = Math.PI * (3 - Math.sqrt(5));

const white = "245,245,243";

interface Dot {
  readonly alpha: number;
  readonly size: number;
  readonly x: number;
  readonly y: number;
}

const domeDot = (index: number, time: number, spread: number): Dot => {
  const height = (index + 0.5) / count;
  const radius = Math.sqrt(1 - height * height);
  const angle = index * golden + time * 0.12;
  const depth = (Math.sin(angle) * radius + 1) / 2;
  const twinkle = 0.55 + 0.45 * Math.sin(index * 12.9 + time * 1.3) ** 2;

  return {
    alpha: (0.12 + 0.75 * depth) * (1 - height * 0.35) * twinkle,
    size: 0.5 + depth * 1.1,
    x: Math.cos(angle) * radius * spread,
    y: spread * 0.45 - height * spread * 1.06 + Math.sin(angle) * radius * spread * 0.24,
  };
};

const ringDot = (index: number, spread: number): Dot => {
  const ring = index % 3;
  const angle = (index / count) * Math.PI * 6 + ring * 0.4;
  const radius = spread * (0.56 + ring * 0.12);

  return {
    alpha: ring === 0 ? 0.95 : 0.4 - ring * 0.1,
    size: ring === 0 ? 1.7 : 1,
    x: Math.cos(angle) * radius,
    y: Math.sin(angle) * radius,
  };
};

const discDot = (index: number, time: number, spread: number): Dot => {
  const angle = index * golden + time * 0.05;
  const radius = Math.sqrt(index / count);
  const near = 1 - radius;

  return {
    alpha: 0.1 + 0.5 * near,
    size: 0.6 + near * near * 1.2,
    x: Math.cos(angle) * radius * spread * 0.95,
    y: Math.sin(angle) * radius * spread * 0.95,
  };
};

const dotOf = (mode: FieldMode, index: number, time: number, spread: number) => {
  if (mode === "wait") {
    return ringDot(index, spread);
  }

  return mode === "arrived" ? discDot(index, time, spread) : domeDot(index, time, spread);
};

const paint = (canvas: HTMLCanvasElement, mode: FieldMode, time: number) => {
  const context = canvas.getContext("2d");

  if (context === null) {
    return;
  }

  const box = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio;

  if (canvas.width !== Math.round(box.width * ratio)) {
    canvas.width = Math.round(box.width * ratio);
    canvas.height = Math.round(box.height * ratio);
  }

  const spread = Math.min(box.width * 0.45, box.height * 0.6);

  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, box.width, box.height);

  for (let index = 0; index < count; index += 1) {
    const dot = dotOf(mode, index, time, spread);

    context.fillStyle = `rgba(${white},${dot.alpha.toFixed(3)})`;
    context.beginPath();
    context.arc(box.width / 2 + dot.x, box.height / 2 + dot.y, dot.size, 0, Math.PI * 2);
    context.fill();
  }
};

export const DotField = ({
  className,
  mode,
  still,
}: {
  readonly className?: string;
  readonly mode: FieldMode;
  readonly still: boolean;
}) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;

    if (canvas === null) {
      return;
    }

    let frame = 0;

    const draw = (millis: number) => {
      paint(canvas, mode, still ? 0 : millis / 1000);

      if (!still) {
        frame = requestAnimationFrame(draw);
      }
    };

    const redraw = () => {
      paint(canvas, mode, 0);
    };

    frame = requestAnimationFrame(draw);
    window.addEventListener("resize", redraw);

    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", redraw);
    };
  }, [mode, still]);

  return <canvas aria-hidden="true" className={className} ref={canvasRef} />;
};
