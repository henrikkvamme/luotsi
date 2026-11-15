# luotsi

The server and the 3D venue page for **Luotsi Health**, our entry for Meta's "AI Glasses for Everyone, Everyday" challenge.

- The iOS app on the glasses is in `../meta-glasses/ios/`. It sends frames to this server and plays the answers on the glasses.
- This app replaces the Next.js server that was in `meta-glasses/`. The paths and the JSON did not change.
- Stack: the team starter (TanStack Start, Effect 4, XState 6, Vite+). Read `AGENTS.md` for the rules and the gate.

## What it does

| Path                 | For          | What                                                                                                                                              |
| -------------------- | ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `POST /api/look`     | glasses      | One frame and a request. A vision model (Verda first if set, then Claude) returns what to press, reach or find, with boxes, and a sentence to say |
| `POST /api/check`    | glasses      | One frame: is the object in the hand (`hold`), or did the wearer arrive (`arrive`)                                                                |
| `POST /api/log`      | glasses      | Short text events from the phone, written to the server log                                                                                       |
| `POST /api/live/fix` | localizer    | Where the wearer is on the venue map                                                                                                              |
| `GET /api/live`      | 3D page      | Live state as Server-Sent Events: wearer, destination, route                                                                                      |
| `POST /api/live`     | phone, later | Choose a destination and a mode                                                                                                                   |
| `/`                  | demo screen  | 3D venue map: the reconstructed room, the mapping walk, places, the live wearer and the route                                                     |
| `/app`               | phone        | The guidance screen: pick a place, then the arrow, the distance and the arrival                                                                   |

The venue data contract between the mapping pipeline, this server and the 3D page is in [docs/CONTRACT.md](docs/CONTRACT.md).

The 3D page does not know which model made the map. `src/domain/scan.ts` reads a GLB mesh (what our Python mapping service writes), or any PLY point cloud, mesh or Gaussian splat, with an optional `geometry.transform` into the floor frame, and gives the page one `Scan`. To try another model, write its file next to `map.json` and run `pnpm j verify map <dir>`.

The default map, `public/maps/lounge`, is a real RGB-D scan: the Stanford lounge sequence (Zhou and Koltun, from the Open3D datasets), with its real camera walk and frames. `py/lounge_sample.py` builds it the way the mapping service will: it colours the mesh from the camera frames and records the first keyframe that saw each vertex. Read [py/README.md](py/README.md).

## Brand

- Black and white, made of points like the venue scan. One tint marks what is live: `--luotsi-tint` in `src/styles.css`.
- The mark is a map pointer made of points: `Mark` and `Lockup` in `src/components/brand.tsx`. Files for decks and stores are in `public/brand/`. The iOS app icon is an Icon Composer file, `../meta-glasses/ios/CameraAccess/Fingertip/Luotsi.icon`.
- Type is Geist: light for numbers, regular for sentences, medium for labels. Units are faint so the number reads first.
- Each guidance state has its own shape, not only a colour: an arrow for go, a closed ring for wait, one large point for arrived.
- `/app` is the phone screen. It follows the live state, and `/app?state=home|go|wait|arrived` shows each state with sample data.
- The home state of `/app` shows the 3D map. A click on a place draws the path to it, from the wearer or, when the glasses have no fix, from our table. On a wide screen the map fills the space to the right of the phone column.

## Run it

```sh
pnpm install
cp .env.example .env.local    # put ANTHROPIC_API_KEY in it
pnpm dev                      # port 3210, the port the iOS app already uses
```

The dev server listens on port 3210, the same port as the old Next.js server, so the iOS app's saved address `http://<laptop>:3210` still works. The Docker image for hosting still listens on 3000.

For live data without glasses, start the server, then run `pnpm j sim http://localhost:3210 --to red-bull`.

## Commands

- `pnpm j check`: the gate. It also checks the stub map against the contract.
- `pnpm j contract`: write the contract as JSON Schema to `contract/`.
- `pnpm j stub-map`: write the synthetic venue to `public/maps/stub/`.
- `pnpm j verify map [dir]`: check a map directory against the contract.
- `pnpm j verify scan`: check that the scan adapter gives the same scene from the PLY shapes that MASt3R-SLAM, Depth Anything 3, a Gaussian splat and our stub write, and from the lounge mesh as GLB and as PLY.
- `pnpm j sim [url] --to <place> --map <id>`: walk a fake wearer along a map (default map `lounge`; the place ids are in its `map.json`).

## State

- Done: the vision routes are ported from Next.js with the same requests and answers. Checked with curl: a bad body gives 400, no key gives 503 `no_key`, a wrong key gives "rejected", the log gives 204.
- Done: the venue contract, the stub map, routing on the walk graph, live state over SSE, and a first 3D page.
- Not checked: a real Claude or Verda answer (no key on this machine), and the iOS app against this server.
- Done (Sat 14 Nov, `py/`): the mapping pipeline and the localizer as a Python service, `luotsi_world`. Read `py/README.md`.
  - A walk (video, frames, or the glasses recording the iOS app writes) becomes a map directory that passes `pnpm j verify map`. Reconstruction is Depth Anything 3 streaming on chili's RTX 5090: 227 frames in about 2 minutes, metric scale with no reference object.
  - What is where: Claude reads the keyframes and proposes `places` and `hazards` (exits, toilets, stairs, stages), with a caption and the printed text of each keyframe. Free-text search finds any item ("a teddy bear") and places it in 3D; Claude confirms the hit or says it is not there. An object inventory (chairs, doors, screens) is built with OWLv2.
  - Live: `POST /localize` answers with a `Fix`, the head heading from the glasses' gyro, and the next instruction to a place (card, sentence, bearing for the ping).
- Measured on walks of the venue recorded with the glasses (Ray-Ban Meta Gen 2, 360 x 640):
  - A two-storey map from two walks (E5 down to level 3 and back, 198 s, 594 frames): 173 keyframes, 115 m of walk, 49 crossings, built in about 3 minutes. Claude proposed the stairs, the staff lift and three emergency exits as places and read the level signs (E5, E3), "STAFF ONLY", "SIIVOUS" and the labels of the recycling bins.
  - Localizing a walk the map has not seen, in the opposite direction (the hard case): keyframe retrieval alone 2.8 m median and 21 % within 1 m. With pose refinement, an acceptance test (the keyframe's depth must confirm the pose), a second and third candidate and the position filter: 0.55 m median, 77 % within 1 m, 97 % within 2 m, every frame answered, 0.34 s per frame, head heading within 1 degree.
  - A recorded walk replayed through the live service to "Stairs" on one floor (24 s): every frame located, the distance fell from 18 m to arrival with no step back, 7 sentences spoken, no instruction that flipped.
  - Frames of the mapping walks themselves: 0.20 m median, 91 % within 1 m.
  - Head yaw from the glasses' gyro and accelerometer agrees with the camera to 10 degrees over a 222 degree turn, with a drift of about 24 degrees per minute that the camera fixes remove.
- Running: the service on chili, `http://chili.taildcc59b.ts.net:8110` (tailnet; the short `http://chili:8110` resolves only on Aapo's laptop), maps `yoga` and `corridor`. Henrik's machines reach it (checked Sat 14 Nov). A frame posted to `/localize?map=venue&to=staff-lift` answers with the fix, the pose and "Turn around. 20 metres to Staff lift."
- Known limit: a stairwell of identical flights folds in the reconstruction. Two storeys of descent (about 55 s of stairs) came out as 2.7 m of height going up and down, with and without loop closure, so routes through the stairs are too short and gave one false arrival. Corridors are fine. Keep live guidance on one floor, or add height from the phone's barometer.
- Not checked: the phone calling the service; anyone walking with live guidance; the "someone is in the way" check on a frame where someone is (it runs, on frames where nobody was within 2.5 m); the proposed places by hand; the object inventory by eye; frames at a higher resolution; the main hall.
- Not built: assist mode, the guidance state machine on the server, hosting on Hostinger.
