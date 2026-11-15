import Anthropic, { AuthenticationError, RateLimitError } from "@anthropic-ai/sdk";
import { Config, Context, Effect, Layer, Option, Redacted, Schema } from "effect";
import { HttpClient, HttpClientRequest } from "effect/http";

import { HoldCheck, PanelReading, VisionFailed } from "#/domain/vision.ts";
import type { CheckRequest, LookRequest, Turn } from "#/domain/vision.ts";

import { arriveSystem, holdSystem, lookSystem } from "./vision-prompts.ts";

const strictJsonSchema = <A, I>(schema: Schema.Codec<A, I>) =>
  Schema.toJsonSchemaDocument(schema, { onExcessProperty: "error" }).schema;

const claudeTimeoutMs = 30_000;

const verdaTimeoutMs = 15_000;

const visionFailed = (error: VisionFailed["error"], message: string) =>
  new VisionFailed({ error, message });

const lookPrompt = (request: string, history: readonly Turn[]) => {
  if (history.length === 0) {
    return `The person said: ${request}`;
  }

  const lines = history.map((turn) => `${turn.fromUser ? "Person" : "You"}: ${turn.text}`);

  return `Conversation so far:\n${lines.join("\n")}\n\nThe person now says: ${request}`;
};

const checkPrompt = (request: CheckRequest) =>
  `The person said: ${request.request}\nThey were guided to: ${request.label}`;

const jsonObjectIn = (raw: string) => raw.slice(raw.indexOf("{"), raw.lastIndexOf("}") + 1);

const VerdaReply = Schema.Struct({
  choices: Schema.Array(
    Schema.Struct({ message: Schema.Struct({ content: Schema.String }) }),
  ).check(Schema.isMinLength(1)),
});

const claudeFailure = (cause: unknown) => {
  if (cause instanceof AuthenticationError) {
    return visionFailed("no_key", "The Claude API key was rejected.");
  }

  if (cause instanceof RateLimitError) {
    return visionFailed("rate_limited", "Too many requests. Wait a moment.");
  }

  return visionFailed(
    "upstream",
    "The vision service did not answer. Try again, or use manual mode.",
  );
};

interface Question<A, I> {
  readonly image: string;
  readonly schema: Schema.Codec<A, I>;
  readonly system: string;
  readonly text: string;
}

export class Vision extends Context.Service<
  Vision,
  {
    readonly check: (request: CheckRequest) => Effect.Effect<HoldCheck, VisionFailed>;
    readonly look: (request: LookRequest) => Effect.Effect<PanelReading, VisionFailed>;
  }
>()("luotsi/server/vision") {
  static readonly layer = Layer.effect(
    Vision,
    Effect.gen(function* vision() {
      const anthropicKey = yield* Config.option(Config.Redacted("ANTHROPIC_API_KEY"));
      const anthropicToken = yield* Config.option(Config.Redacted("ANTHROPIC_AUTH_TOKEN"));

      const claudeModel = yield* Config.String("CLAUDE_MODEL").pipe(
        Config.withDefault("claude-opus-5-5"),
      );

      const verdaKey = yield* Config.option(Config.Redacted("VERDA_API_KEY"));

      const verdaModel = yield* Config.String("VERDA_MODEL").pipe(
        Config.withDefault("kimi-k3-1-pro"),
      );

      const http = yield* HttpClient.HttpClient;
      const provider = yield* Config.String("LOOK_PROVIDER").pipe(Config.withDefault("claude"));
      const hasClaude = Option.isSome(anthropicKey) || Option.isSome(anthropicToken);

      const client = new Anthropic({
        apiKey: anthropicKey.pipe(
          Option.map((key) => Redacted.value(key)),
          Option.getOrNull,
        ),
        authToken: anthropicToken.pipe(
          Option.map((token) => Redacted.value(token)),
          Option.getOrNull,
        ),
      });

      const askVerda = Effect.fn("Vision.askVerda")(
        function* askVerda<A, I>(question: Question<A, I>) {
          if (provider !== "verda" || Option.isNone(verdaKey)) {
            return Option.none<A>();
          }

          const key = Redacted.value(verdaKey.value);

          const body = JSON.stringify({
            max_tokens: 2048,
            messages: [
              {
                content: `${question.system}\n\nAnswer with one JSON object only, no other text, matching this JSON Schema:\n${JSON.stringify(strictJsonSchema(question.schema))}`,
                role: "system",
              },
              {
                content: [
                  {
                    image_url: { url: `data:image/jpeg;base64,${question.image}` },
                    type: "image_url",
                  },
                  { text: question.text, type: "text" },
                ],
                role: "user",
              },
            ],
            model: verdaModel,
            thinking: { type: "disabled" },
          });

          const response = yield* http
            .execute(
              HttpClientRequest.post("https://inference.verda.com/v1/chat/completions").pipe(
                HttpClientRequest.bearerToken(key),
                HttpClientRequest.bodyText(body, "application/json"),
              ),
            )
            .pipe(Effect.timeout(verdaTimeoutMs));

          if (response.status >= 300) {
            return yield* Effect.fail(`Verda answered HTTP ${String(response.status)}`);
          }

          const reply = yield* response.text;

          const decoded = yield* Schema.decodeEffect(Schema.fromJsonString(VerdaReply))(reply);

          const answer = yield* Schema.decodeEffect(Schema.fromJsonString(question.schema))(
            jsonObjectIn(decoded.choices[0]?.message.content ?? ""),
          );

          yield* Effect.logInfo(`verda ${verdaModel} answered`);

          return Option.some(answer);
        },
        Effect.catch((error) =>
          Effect.logWarning("verda failed, falling back to Claude", error).pipe(
            Effect.as(Option.none()),
          ),
        ),
      );

      const askClaude = Effect.fn("Vision.askClaude")(function* askClaude<A, I>(
        question: Question<A, I>,
      ) {
        if (!hasClaude) {
          return yield* visionFailed(
            "no_key",
            "No Claude API key is set on the server. A helper can still click a target on the camera view.",
          );
        }

        const response = yield* Effect.tryPromise({
          catch: claudeFailure,
          try: () =>
            client.beta.messages.create(
              {
                betas: ["server-side-fallback-2026-07-01"],
                fallbacks: "default",
                max_tokens: 4000,
                messages: [
                  {
                    content: [
                      {
                        source: { data: question.image, media_type: "image/jpeg", type: "base64" },
                        type: "image",
                      },
                      { text: question.text, type: "text" },
                    ],
                    role: "user",
                  },
                ],
                model: claudeModel,
                output_config: {
                  effort: "low",
                  format: { schema: strictJsonSchema(question.schema), type: "json_schema" },
                },
                system: question.system,
              },
              { maxRetries: 1, timeout: claudeTimeoutMs },
            ),
        });

        if (response.stop_reason === "refusal") {
          return yield* visionFailed(
            "refused",
            "The model declined to read this image. Point the camera away from people and try again.",
          );
        }

        if (response.stop_reason === "max_tokens") {
          return yield* visionFailed(
            "truncated",
            "There is too much in view to read in one go. Move closer and try again.",
          );
        }

        const text = response.content.flatMap((block) =>
          block.type === "text" ? [block.text] : [],
        );

        return yield* Schema.decodeEffect(Schema.fromJsonString(question.schema))(
          text.join(""),
        ).pipe(
          Effect.mapError(() => visionFailed("unreadable", "Could not read the view. Try again.")),
        );
      });

      const ask = <A, I>(question: Question<A, I>) =>
        askVerda(question).pipe(
          Effect.flatMap((answer) =>
            Option.match(answer, {
              onNone: () => askClaude(question),
              onSome: Effect.succeed,
            }),
          ),
        );

      return Vision.of({
        check: Effect.fn("Vision.check")(function* check(request: CheckRequest) {
          const answer = yield* ask({
            image: request.image,
            schema: HoldCheck,
            system: request.mode === "arrive" ? arriveSystem : holdSystem,
            text: checkPrompt(request),
          });

          yield* Effect.logInfo(`check "${request.label}" -> ${answer.holding}: ${answer.spoken}`);

          return answer;
        }),
        look: Effect.fn("Vision.look")(function* look(request: LookRequest) {
          const answer = yield* ask({
            image: request.image,
            schema: PanelReading,
            system: lookSystem,
            text: lookPrompt(request.request, request.history),
          });

          yield* Effect.logInfo(
            `look "${request.request}" -> ${answer.intent}, ${String(answer.controls.length)} found, target ${String(answer.targetIndex)} ${answer.confidence}: ${answer.spoken}`,
          );

          return answer;
        }),
      });
    }),
  );
}
