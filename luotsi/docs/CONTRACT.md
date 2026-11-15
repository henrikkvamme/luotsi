# The venue contract

This is the data contract between three parts of Luotsi:

| Part                                     | Owner            | Writes                                            | Reads                          |
| ---------------------------------------- | ---------------- | ------------------------------------------------- | ------------------------------ |
| Mapping pipeline (`py/`, on a Verda GPU) | mapping teammate | a map directory, then a `Fix` for each live frame | glasses frames                 |
| Server (`src/server`, `src/api`)         | shared           | `LiveState`                                       | the map directory, each `Fix`  |
| 3D page (`src/features/venue`)           | Henrik           | nothing                                           | the map directory, `LiveState` |

The source of truth is `src/domain/venue.ts`. Do not edit the JSON Schemas by hand. To write them again, run `pnpm j contract`. It writes `contract/*.schema.json`, so Python can validate with the `jsonschema` package.

## 1. The map directory (written once per mapping walk)

Put it in `public/maps/<id>/`. The server routes on the map that `LUOTSI_MAP` names (default `lounge`, a real scan; `stub` is the synthetic hall). This is contract version 2: version 1 had `cloud` with a fixed PLY layout.

```
public/maps/<id>/
  map.json          VenueMap: contract/venue-map.schema.json
  geometry.glb      the reconstruction: a mesh (preferred) or a point cloud, GLB or PLY
  keyframes/0000.jpg one frame per keyframe (optional)
```

Rules for `map.json`:

- **Units and axes.** Every position is in metres in the floor frame: `x` and `y` on the floor plane, `z` up, the floor at `z = 0`. The pipeline does the SVD floor fit and the 10 m scale (build guide, step 5). The server and the 3D page do no alignment.
- **Keyframes.** `keyframes[i].id` is `i`, in walk order. `position` is the camera centre, so `z` is about 1.6. `rotation` is the quaternion `qx, qy, qz, qw` from the camera frame (OpenCV: x right, y down, z forward) to the floor frame. `heading` is the camera's forward direction on the floor, radians counter-clockwise from `+x`. `image` is a path relative to `map.json`, or `null`.
- **Edges.** One `walk` edge between each pair of consecutive keyframes. A `crossing` edge where two parts of the walk pass within 0.8 m of each other. A `manual` edge for stairs, lifts or fixes. `metres` is the floor distance. Edges have no direction.
- **Places.** These are the destinations after the hand review (build guide, step 6). `id` is a slug such as `main-stage`. `label` is the button text. `keyframe` is where a visitor arrives.
- **Hazards.** Use `hazards` to give the keyframes where the voice warns about stairs, a door, a step or a narrow passage.
- **Bounds.** `bounds` holds the minimum and maximum corners of the geometry in the floor frame.

Rules for the geometry file (`geometry.file`):

The geometry is the part that changes most between models, so the contract accepts what each model already writes. `src/domain/scan.ts` is the adapter: it reads the file and gives the 3D page one `Scan` (points in the floor frame, true colours 0 to 1, and `seenAt` 0 to 1 for the replay). A mesh is sampled over its surface, weighted by triangle area, with colours blended between the corners, so the page shows a dense photoreal room. The 3D page reads only `Scan`, so a new model needs no change to the visual.

The preferred output of the mapping microservice is a **GLB mesh** (binary glTF 2.0), written by `py/luotsi_map.py`:

- One or more meshes in the scene graph. Node transforms are applied. Triangles (mode 4) and points (mode 0) are read.
- `POSITION`: float VEC3. glTF is y up, so write the floor frame `(x, y, z)` as `(x, z, -y)`. The adapter turns it back.
- `COLOR_0`, optional: vertex colour as float, normalized `uchar` or normalized `ushort`, VEC3 or VEC4. Without it, a material `baseColorFactor` is used. Textures are not read: bake them to vertex colours.
- `_KEYFRAME`, optional: float or uint SCALAR, the first keyframe that saw the vertex.
- No Draco or meshopt compression. No sparse accessors.

A **PLY** works too (point cloud, mesh or Gaussian splat):

- ASCII or binary, little- or big-endian, any numeric property types. `face` elements with `vertex_indices` make it a mesh; polygons are split into triangles.
- Required: vertex `x`, `y`, `z`, in the floor frame (z up).
- Colour, optional: `red`, `green`, `blue` as `uchar` (0 to 255) or `float` (0 to 1), or Gaussian splat `f_dc_0`, `f_dc_1`, `f_dc_2`. A splat's `opacity` drops near-transparent Gaussians. With no colour, the page draws its own colours.
- Reveal order, optional: `keyframe`, `frame`, `frame_id`, `view`, `view_id` or `timestamp`.

For both:

- Without a reveal order, the adapter uses the nearest keyframe on the floor. With one, the replay shows the map build up the way the glasses saw it, with no recorded video.
- When the file is in another frame, such as the first camera's frame in OpenCV axes, keep the file unchanged and put the row-major 4x4 matrix from file coordinates (after the glTF y-up turn) to the floor frame in `geometry.transform`.
- Size: about 0.3 to 1 million triangles, or 0.5 to 2 million points. The browser loads the whole file. The adapter draws at most 1.5 million points.
- Keyframe images (`keyframes[i].image`, 640 x 480 JPEG) are shown on the 3D page as "what the glasses see".

What each model gives, as far as we know:

| Model                               | Writes                                                     | What to set                                                      |
| ----------------------------------- | ---------------------------------------------------------- | ---------------------------------------------------------------- |
| Our microservice (`py/`)            | GLB mesh, `COLOR_0`, `_KEYFRAME`, floor frame              | nothing                                                          |
| MASt3R-SLAM                         | binary PLY, `x y z` + `red green blue`, first camera frame | `geometry.transform` from the floor fit, or transform the points |
| VGGT-SLAM, Depth Anything 3         | PLY or GLB with colour                                     | `geometry.transform`                                             |
| TSDF fusion (Open3D), Poisson       | PLY or GLB mesh with vertex colours                        | the floor frame, or `geometry.transform`                         |
| Gaussian splat (gsplat, splatfacto) | `x y z`, `f_dc_*`, `opacity`, `scale_*`, `rot_*`           | the splat file as it is; the page draws the centres as points    |
| Our stub                            | binary PLY, `uchar` colour and `uint keyframe`             | nothing                                                          |

`pnpm j verify scan` writes the stub room in four PLY shapes, and the lounge mesh as GLB and as PLY with faces, and checks that the adapter gives the same scene from each.

To check a map directory before you hand it over:

```sh
pnpm j verify map public/maps/<id>
```

It checks the schema, the ids, the images, that the adapter can read the geometry and that at most 5% of its points are outside `bounds` (a wrong frame or a GLB that is not y up), and that each place can be reached. `pnpm j check` runs it on the stub and the lounge.

## 2. A fix (written for each live frame)

The localizer (DINOv2 retrieval with the continuity prior, build guide step 7) sends one `Fix` for each frame it matches:

```http
POST /api/live/fix
Content-Type: application/json

{"mapId": "stub", "keyframe": 42, "similarity": 0.71, "heading": null, "t": 1794621294.8}
```

- `keyframe` is the matched keyframe. Send nothing when the match is below the threshold ("lost").
- `heading` is in radians on the floor plane, or `null` to use the heading of the keyframe.
- The answer is the new `LiveState`.

## 3. Live state (read by the 3D page and, later, the phone)

```http
GET /api/live          Server-Sent Events, one LiveState per change
POST /api/live         {"destination": "stage", "mode": "sighted" | "assist"}
```

`LiveState` holds the last `fix`, the `destination`, the `mode`, the `route` (keyframe ids from the wearer to the destination, computed by the server on the walk graph) and the current `card`. See `contract/live-state.schema.json`.

## 4. Phone world requests

The phone talks only to the Luotsi server. Set `LUOTSI_WORLD_URL` to the Python world service base URL (for example `http://chili.taildcc59b.ts.net:8110`). All three routes use `LUOTSI_MAP` (default `stub`) unless the optional `map` query parameter overrides it.

- `POST /api/world/localize?t=<seconds>[&yaw=<radians>][&to=<place>][&to_keyframe=<id>][&map=<id>]`: raw JPEG body. Returns `{fix, pose, guidance, forwarded}` from Python. A non-null fix updates `LiveState` through the same path as `/api/live/fix`; guidance updates its card, including the arrival card. Null guidance leaves the current card alone. A known `to` place becomes the live destination without changing the mode.
- `GET /api/world/find?q=<text>[&top=<1..10>][&map=<id>]`: returns `{query, found, hits}` with the matching images and positions.
- `GET /api/world/objects[?label=<text>][&near_keyframe=<id>][&map=<id>]`: returns `{objects}` with the known inventory, optionally filtered by label and ranked near a keyframe.

Invalid queries return 400. An unset world URL returns 503 with `{error: "no_world"}`. An upstream failure, invalid response or eight-second timeout returns 502 with `{error: "world_failed", message}`. Responses are not cached.

## Without glasses or a GPU

- `pnpm j stub-map` writes a synthetic venue to `public/maps/stub/` that follows this contract.
- `pnpm j sim <url> --to <place>` walks a fake wearer along the stub map, which gives the 3D page live data.

## Decided

- The phone posts live frames to the Luotsi server at `/api/world/localize`, which forwards them to the Python service and updates `LiveState`.

## Not decided yet

- How the phone presents `card`, `say` and `video` messages (build guide, protocol table). World guidance now writes `LiveState.card`.
- Where large real maps live. The lounge GLB is 14 MB, which Git still holds. A real venue can be larger: then put it on the host, not in Git.
