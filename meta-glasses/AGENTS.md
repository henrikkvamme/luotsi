# Agent guide: meta-glasses (Luotsi Health)

Read this first. The project changed on Sat 14 Nov.

## The server moved to `../luotsi/`

- The Next.js app that was here (`src/`, `package.json`, `/api/look`, `/api/check`, `/api/log`) is gone. Do not restore it, and do not run `pnpm dev` in this directory.
- The server is now `../luotsi/`, built on the team starter: TanStack Start, Effect 4, XState 6. Read `../luotsi/AGENTS.md` before you change server code. Its gate is `pnpm j check`.
- The three routes kept the same paths, requests and answers. `LookClient.swift` and `RemoteLog.swift` need no change.
- The prompts are in `../luotsi/src/server/vision-prompts.ts`. The schemas the iOS app decodes (`LookReading`, `HoldCheck`) are in `../luotsi/src/domain/vision.ts`. Change both sides together.
- Keys go in `../luotsi/.env.local`: `ANTHROPIC_API_KEY`, and optionally `VERDA_API_KEY` with `LOOK_PROVIDER=verda`. See `../luotsi/.env.example`.

## Run the server for the phone

```sh
cd ../luotsi && pnpm install && pnpm dev
```

It listens on port **3210**, the same port as before, so the address saved in the app (`http://<laptop>:3210`) still works.

## What is here now

- `ios/`: the iOS app for the glasses (Meta's CameraAccess sample plus `ios/CameraAccess/Fingertip/`). This is the interface.
- `docs/`: prior art and the AI log. Add each session to `docs/AI-LOG.md`.

## Venue navigation

Venue mapping (walk the venue once with the glasses, then guide people to named places) is a new layer of Luotsi. Henrik builds the 3D map page in `../luotsi/`. The data contract between the mapping pipeline, the server and the map is `../luotsi/docs/CONTRACT.md`.
