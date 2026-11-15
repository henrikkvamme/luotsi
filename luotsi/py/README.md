# luotsi_world: the mapping pipeline and the localizer

The Python side of Luotsi venue navigation. It turns one recorded walk into a map directory
that follows [`../docs/CONTRACT.md`](../docs/CONTRACT.md), and it tells the server where the
wearer is on that map.

```
walk video, frames, or a glasses recording (EuRoC layout from the iOS app)
  -> frames        the sharpest frame of each 1/fps window
  -> reconstruct   camera poses and a coloured point cloud (swappable backend)
  -> floor         fit the floor plane: z up, floor at z = 0, metres
  -> keyframes     one each 0.5 m or 35 degrees of turn; walk and crossing edges
  -> cloud         voxel filter, at most 1.5 million points, first-seen keyframe per point
  -> map.json + cloud.ply + keyframes/*.jpg + cameras.json
  -> index.npz     place descriptors (DINOv2) for localization
  -> search.npz    image-text vectors (SigLIP 2) of keyframe crops, for "find anything"
  -> spot          a vision model names exits, toilets, stairs, stages: places and hazards

live frame (+ IMU yaw) -> nearest keyframe with a continuity prior -> Fix (+ head heading)
                       -> the next instruction to a place: card, sentence, bearing for the ping
```

| Module                                                        | What                                                                                                                                                   |
| ------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `recon/`                                                      | reconstruction backends behind one `Reconstruction` shape                                                                                              |
| `floor.py`, `keyframes.py`, `graph.py`, `ply.py`, `mapdir.py` | geometry and the contract map directory                                                                                                                |
| `localize.py`, `embed*.py`                                    | where is the wearer: retrieval over keyframes                                                                                                          |
| `semantics.py`                                                | what is where: Claude reads keyframes, boxes are lifted to 3D, merged into landmarks, proposed as `places` and `hazards`; evidence in `landmarks.json` |
| `search.py`                                                   | any item by name: text against keyframe crops, lifted to 3D                                                                                            |
| `levels.py`                                                   | storeys from populated camera-height peaks, named from printed storey signs                                                                            |
| `guidance.py`                                                 | route + position + heading to "Turn left. 12 metres to Exit."                                                                                          |
| `imu.py`, `heading.py`                                        | head yaw from gyro and accelerometer (no calibration), kept on the map by camera fixes                                                                 |
| `evaluate.py`                                                 | localizer accuracy on frames with known positions                                                                                                      |
| `service.py`, `cli.py`                                        | the HTTP service and the `luotsi-world` command                                                                                                        |

## Backends

A backend returns one `Reconstruction` (`luotsi_world/recon/base.py`): poses, intrinsics and
points in its own frame. A new model is one new file in `luotsi_world/recon/`.

| `--backend` | What                                                                                                                                                      | Needs                                      |
| ----------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------ |
| `da3`       | Depth Anything 3 streaming: the nested giant model on overlapping chunks, Sim(3) chunk alignment, SALAD loop closure. Metric depth, so no scale reference | a GPU with 24 GB or more; `chili/setup.sh` |
| `synthetic` | A made-up hall with a known floor and a known crossing. For tests and for work without a GPU                                                              | nothing                                    |

Place descriptors (`--embedder`): `dinov2` (ViT-B/14 class token and patch mean, on the GPU box)
or `tiny` (a thumbnail and a colour histogram, for tests).

## Run it

Without a GPU (laptop):

```sh
cd luotsi/py && uv sync
uv run pytest -q
uv run luotsi-world synthetic-frames /tmp/walk
uv run luotsi-world build /tmp/walk --id synth --backend synthetic --embedder tiny
cd .. && pnpm j verify map public/maps/synth      # the contract check of the app
```

On chili (the 5090), from the monorepo root on the laptop. chili keeps the code in
`~/junction2026-mono/luotsi/py` (rsync it there first) and everything large in `/bulk/shared/luotsi`:

```sh
rsync -a --exclude .venv --exclude work luotsi/py/ chili:junction2026-mono/luotsi/py/
cj run -n luotsi-setup -c 4 -m 8G -t 60m -- bash luotsi/py/chili/setup.sh          # once
cj run -n luotsi-build -g -c 8 -m 24G -t 60m -w -- bash luotsi/py/chili/build.sh /bulk/shared/luotsi/walks/hall.mp4 hall --name "Dipoli hall"
rsync -a chili:/bulk/shared/luotsi/maps/hall/ luotsi/public/maps/hall/              # then LUOTSI_MAP=hall
```

The service (map builds and live localization, team port 8110 on chili):

```sh
cj run -n luotsi-world -g -c 6 -m 24G -t 12h -- bash luotsi/py/chili/serve.sh --luotsi-url http://<luotsi-host>:3210
```

| Path                                                                 | What                                                                                                    |
| -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `GET /health`                                                        | backend, embedder, maps, busy                                                                           |
| `POST /maps?id=&name=`                                               | multipart `video`: build a map, answers `{job}`                                                         |
| `POST /walks/{id}/frames?t=`                                         | raw JPEG: one frame of a walk the phone streams                                                         |
| `POST /walks/{id}/finish`                                            | build the map from those frames                                                                         |
| `GET /jobs/{job}`                                                    | state, stage, progress, log                                                                             |
| `GET /maps`, `GET /maps/{id}/map.json`, `/maps/{id}/cloud.ply`       | the map directories                                                                                     |
| `POST /maps/{id}/spot`                                               | propose places and hazards with Claude (needs Anthropic credentials on the host)                        |
| `PUT /maps/{id}/places`                                              | set the destinations after the hand review                                                              |
| `GET /maps/{id}/find?q=`                                             | where is `q`: `{found, hits: [{keyframe, position, box, score}]}`                                       |
| `POST /localize?map=&t=` (optional `yaw`, and `to` or `to_keyframe`) | raw JPEG: `{fix, pose, camera, guidance, blockedMetres, people}`; forwards the fix to the Luotsi server |
| `POST /reach?label=`                                                 | raw JPEG: where the thing is for the hand, `{found, say, box, hand, dx, dy, onTarget}`                  |
| `POST /detect?labels=a,b&threshold=`                                 | raw JPEG: open-vocabulary boxes with scores                                                             |
| `PUT /maps/{id}/hazards`, `PUT /maps/{id}/landmarks`                 | the landmark pass's results, when it ran on another machine                                             |

## For the phone

The service is on chili, on the tailnet. From a teammate's machine its address is
`http://chili.taildcc59b.ts.net:8110`: chili is shared from another tailnet, so the short name
`http://chili:8110` used in the examples below resolves only on Aapo's laptop.

One call per second is the whole loop. Send the newest frame as the raw JPEG body:

```sh
curl -X POST --data-binary @frame.jpg -H 'Content-Type: image/jpeg' \
  'http://chili:8110/localize?map=corridor&t=1794621294.8&yaw=0.42&to=emergency-exit'
```

```json
{
  "fix": {
    "mapId": "corridor",
    "keyframe": 31,
    "similarity": 0.52,
    "heading": 1.31,
    "t": 1794621294.8
  },
  "pose": { "position": [13.2, 3.4, 1.5], "heading": 1.31, "held": false, "keyframe": 31 },
  "guidance": {
    "card": {
      "heading": "Turn left",
      "icon": "arrow_left",
      "image": null,
      "meta": "6 metres to Emergency exit"
    },
    "say": "Turn left. 6 metres to Emergency exit.",
    "arrived": false,
    "remainingMetres": 6.0,
    "relativeBearing": 0.9,
    "route": [31, 32],
    "hazards": []
  },
  "forwarded": true
}
```

- `fix` and `pose` are null when the wearer is lost: nothing on the map matched, or no match
  was confirmed against the map for 3 seconds. `pose.held` is true when this frame gave no
  confirmed position and the answer is the last good one.
- Through the Luotsi server the same call is `POST /api/world/localize` (and `/api/world/find`,
  `/api/world/objects`): set `LUOTSI_WORLD_URL` there, and the phone needs one address only.
- `relativeBearing` is where to walk relative to the head, in radians: 0 ahead, positive to
  the left. It is what the stereo ping wants.
- `to` is a place id from `GET /maps/corridor/map.json` (`places`). For a thing that is not
  a place, ask `GET /maps/corridor/find?q=fire extinguisher` and pass the hit's `keyframe`
  as `to_keyframe`.
- `yaw` is optional: the head yaw in radians from the glasses' gyro and accelerometer. With
  it the heading follows the head between frames. It is the integral of the angular rate
  around the up axis, where up is the low-passed accelerometer direction; `imu.py`
  (`yaw_track`) is 15 lines to port. Counter-clockwise seen from above is positive, which is
  what the Ray-Ban Meta Gen 2 gave in our recordings.
- Record a mapping walk with the dataset recorder (`meta-glasses/docs/DATASET.md`), in both
  directions and with slow head turns. A map that saw a corridor one way localized the walk
  back to 3 m; with both ways in the map it is 0.2 m.

The same steps from the command line: `luotsi-world spot|search-index|find|guide|localize`,
`python -m luotsi_world.evaluate`, `python -m luotsi_world.imu`.

The gate is `./check.sh`: Ruff format and lint, ty, pytest.

## Storeys

The landmark pass detects storeys from populated 0.2 m camera-height bins (not floor
elevations), keeping peaks at least 1.2 m apart. Frames more than 0.45 m from every
landing height are on stairs. Printed labels such as `E3` name the storeys; otherwise
they are `level 1`, `level 2`, from bottom to top. `landmarks.json` records these levels
and the level index of every read frame and landmark.

Nearby destinations are fused only within a storey, with at most one stairs destination
per nearest level. Multi-storey place labels include the level name. A named storey also
gets its own destination at the middle keyframe that read its name. Proposed level places
are replaced on the next landmark pass, like other generated places.

For Python callers, `assign_levels(z)` returns `Levels(heights, level, on_stairs)`.
To name places, set `levels.texts_by_keyframe` to the readings and
`levels.names = name_levels(levels, levels.texts_by_keyframe)`, then pass `levels` to
`to_places`. Passing `levels` to `guide` adds signed `floors` and spoken/card floor
directions. Omit it for the previous guidance, with `floors` equal to zero.

## State

See the bottom of `../README.md` and the AI log in `../../meta-glasses/docs/AI-LOG.md`.

## Map writer without the pipeline

`luotsi_map.py` writes a contract version 2 map directory (`map.json`, `geometry.glb` mesh with `COLOR_0` and `_KEYFRAME`, keyframe JPEGs) from numpy arrays. `lounge_sample.py` uses it to build `public/maps/lounge` from the Stanford lounge RGB-D scan (Zhou and Koltun, Open3D datasets): `uv run lounge_sample.py <unzipped dir> ../public/maps/lounge`. The app reads version 1 (`cloud.ply`) and version 2 (`geometry`) maps.
