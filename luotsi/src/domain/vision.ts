import { Effect, Schema } from "effect";

const Fraction = Schema.Finite.annotate({ description: "A fraction of the frame, 0 to 1" });

export const Box = Schema.Struct({
  h: Fraction.annotate({ description: "Height, as a fraction of image height" }),
  w: Fraction.annotate({ description: "Width, as a fraction of image width" }),
  x: Fraction.annotate({ description: "Left edge, as a fraction of image width (0 to 1)" }),
  y: Fraction.annotate({ description: "Top edge, as a fraction of image height (0 to 1)" }),
});

export type Box = typeof Box.Type;

export const Intent = Schema.Literals(["press", "reach", "locate", "answer"]).annotate({
  description:
    "press: guide a finger to a control within reach. reach: guide the hand to an object within reach to pick it up. locate: point the user towards something in the space, such as a door. answer: a question that only needs a spoken answer.",
});

export const PanelReading = Schema.Struct({
  confidence: Schema.Literals(["sure", "unsure"]).annotate({
    description:
      "unsure if the target is small, blurred, partly hidden, or could be something else",
  }),
  controls: Schema.Array(
    Schema.Struct({
      box: Box,
      label: Schema.String.annotate({ description: "Short name as a person would say it" }),
    }),
  ).annotate({
    description:
      "For press: the pressable controls. For locate: each matching thing in view. Empty for answer.",
  }),
  intent: Intent,
  spoken: Schema.String.annotate({ description: "One short sentence to say to the user" }),
  surface: Schema.Literals(["flat", "upright"]).annotate({
    description:
      "For press and reach: flat if the target lies on a table or other horizontal surface seen from above, so that higher in the image means further away; upright if it is on a wall, panel or shelf front. Use upright otherwise.",
  }),
  targetIndex: Schema.NullOr(Schema.Finite).annotate({
    description:
      "Index in controls of the one to guide the user to, or null if none is in view. For locate with several matches, the nearest or most direct one.",
  }),
});

export type PanelReading = typeof PanelReading.Type;

export const HoldCheck = Schema.Struct({
  holding: Schema.Literals(["right", "wrong", "nothing"]).annotate({
    description:
      "right: the hand holds what was asked for. wrong: it holds something else. nothing: not holding anything yet, or unclear.",
  }),
  spoken: Schema.String.annotate({ description: "One short sentence to say to the user" }),
});

export type HoldCheck = typeof HoldCheck.Type;

const Jpeg = Schema.String.check(Schema.isMinLength(100), Schema.isMaxLength(4_000_000));

const Request = Schema.Trimmed.check(Schema.isMinLength(1), Schema.isMaxLength(300));

export const Turn = Schema.Struct({
  fromUser: Schema.Boolean,
  text: Schema.String.check(Schema.isMaxLength(400)),
});

export type Turn = typeof Turn.Type;

export const LookRequest = Schema.Struct({
  history: Schema.Array(Turn)
    .check(Schema.isMaxLength(12))
    .pipe(Schema.withDecodingDefaultKey(Effect.succeed([]))),
  image: Jpeg,
  request: Request,
});

export type LookRequest = typeof LookRequest.Type;

export const CheckMode = Schema.Literals(["hold", "arrive"]);

export const CheckRequest = Schema.Struct({
  image: Jpeg,
  label: Schema.Trimmed.check(Schema.isMinLength(1), Schema.isMaxLength(100)),
  mode: CheckMode.pipe(Schema.withDecodingDefaultKey(Effect.succeed("hold" as const))),
  request: Request,
});

export type CheckRequest = typeof CheckRequest.Type;

export const VisionFailure = Schema.Literals([
  "no_key",
  "bad_request",
  "refused",
  "truncated",
  "rate_limited",
  "upstream",
  "unreadable",
]);

export type VisionFailure = typeof VisionFailure.Type;

export class VisionFailed extends Schema.TaggedError<VisionFailed>()("VisionFailed", {
  error: VisionFailure,
  message: Schema.String,
}) {}

export const httpStatusOf = {
  bad_request: 400,
  no_key: 503,
  rate_limited: 429,
  refused: 422,
  truncated: 502,
  unreadable: 502,
  upstream: 502,
} satisfies Record<VisionFailure, number>;
