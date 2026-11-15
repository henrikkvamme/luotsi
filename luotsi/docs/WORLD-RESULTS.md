# Venue navigation: what we measured

Numbers for the deck and for anyone who asks "does it work". Everything here was measured on
Sat 14 Nov 2026 with recordings from Ray-Ban Meta Gen 2 glasses (360 x 640 frames at 15 fps,
IMU at 60 Hz) and the service on one RTX 5090. The code is `luotsi/py/`; each number names the
command that produced it.

## In one line

A person walks a venue with the glasses, there and back. About three minutes later the venue is a 3D map with
named places, and a second person with glasses is told where they are to about half a metre
and which way to walk.

## Mapping

| What                                                                                                            | Result                                                                               |
| --------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| Two walks, 141 s, joined (Hype Yoga corridor to the lockers and back)                                           | 410 frames, 135 keyframes, 20 crossings, 870 000 points                              |
| Two long walks, 198 s, 594 frames: reconstruction, floor, keyframes, place and search indexes, object inventory | about 3 minutes                                                                      |
| A short walk (70 frames) streamed to the running service                                                        | 13 s                                                                                 |
| Scale                                                                                                           | metric with no reference object: a public test walk of about 16 m came out as 15.5 m |
| Camera height on a standing walk                                                                                | 1.44 to 1.52 m                                                                       |

The glasses' accelerometer levels the map. Without it the floor of a corridor walk with a
staircase came out tilted by 12 degrees, and heights drifted by 2 m along a level corridor. The
IMU is calibrated against the camera from the walk itself (276 frame pairs), with no
calibration step.

## What is where

| What                                                                | Result                                                                           |
| ------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| Places proposed by Claude from the keyframes (yoga map)             | lockers, Hype Move, praying room, stairs, benches, coat hooks, emergency exits   |
| Printed text read at 360 x 640                                      | HYPE YOGA, HYPE MOVE, B-PORRASHUONE, SIIVOUS, STAFF ONLY, E5, E3, locker numbers |
| Free-text search, a thing that is there                             | "a teddy bear": confirmed in two keyframes, placed 17 cm apart in 3D             |
| Free-text search, a thing that is not there                         | "a fire extinguisher": every candidate rejected                                  |
| Search by printed text                                              | "hype yoga" finds the two keyframes that show the sign                           |
| Things on a table in the hall (open-vocabulary detector, one frame) | laptop 0.73, bottles 0.24 to 0.45                                                |

Hand guidance from one frame (`POST /reach`): on a hall table "can" was found at a score of 0.66
with the wearer's hand in view, and the answer was "Move your hand left and up." A fire
extinguisher that was not there scored 0.22 and is reported as not seen (the limit is 0.3).

The one-step command (`python -m luotsi_world.demo`) ran end to end on two recordings: build
through the service, places and signs from Claude, a free-text search for "orange lockers"
confirmed by Claude and set as a place at a keyframe that shows the lockers, and the result
accepted by `verify map`.

The proposals need a person: the raw list had five "emergency exit" entries and two "Hype
Move". After the hand review each map has six places, each at the keyframe that shows it
largest.

## Where am I

The hard case: a map made from one walk, and a second walk in the opposite direction that the
map has never seen. 123 frames, true positions from a joint reconstruction of both walks
(`python -m luotsi_world.evaluate ... --second-walk-from ... --refine`).

| Method                                                                                                             | Answered | Median error | Within 1 m | Within 2 m | Worst tenth |
| ------------------------------------------------------------------------------------------------------------------ | -------- | ------------ | ---------- | ---------- | ----------- |
| Nearest keyframe by image similarity (DINOv2)                                                                      | 100 %    | 3.17 m       | 19 %       | 33 %       | 7.9 m       |
| The same with a place-recognition descriptor (SALAD)                                                               | 100 %    | 2.82 m       | 21 %       | 40 %       | 8.0 m       |
| + the frame's pose against the map (Depth Anything 3)                                                              | 80 %     | 0.76 m       | 61 %       | 78 %       | 6.4 m       |
| + accept a pose only when the map's depth confirms it, try the next candidates, steady with a walking-speed filter | 100 %    | 0.55 m       | 77 %       | 97 %       | 1.6 m       |

- Head heading from the same step: within 1 degree (median). Between frames the heading follows
  the glasses' gyro: within 9 degrees of the camera's (median) on a replayed walk, 4 to 8 in the
  corridors.
- Time per frame on the GPU: 0.34 s. From a laptop over the tailnet, end to end: 0.33 to 0.52 s.
- With both walking directions in the map the easy case is 0.2 m median, 99 % within 1 m. So a
  mapping walk should go both ways.

## Guidance

A recorded walk replayed through the live service, one frame a second
(`python -m luotsi_world.replay`).

| Walk                                                                | Located | Spoken per minute | Instructions that flipped | Distance to go                                                                                                     |
| ------------------------------------------------------------------- | ------- | ----------------- | ------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| Corridor to "Stairs", one floor, 24 s                               | 100 %   | 18                | 0                         | 18 m down to arrival, never up                                                                                     |
| Yoga corridor to "Lockers", through a door and a stair flight, 80 s | 92 %    | 8                 | 0                         | 36 m to arrival at 61 s. "Follow the stairs" in the stairwell. The number still rose by a few metres on the way in |

What the wearer hears on the corridor walk: "Straight ahead. 18 metres to Stairs." ...
"Careful: door ahead." ... "Turn right. 6 metres to Stairs." ... "You have arrived: Stairs."

## What does not work yet

- **Stairs, partly.** Identical flights fold onto each other in the reconstruction: two
  storeys of descent came out 2.7 m high, and two walks over the same flight disagree on its
  length by about 5 m. Guidance now works around it: Claude marks the keyframes inside a
  stairwell, routes do not cut across them, and the instruction there is "Follow the stairs".
  That removed the wrong "turn around" on the stairs. The distance to go is still a few
  metres off around a staircase. Height from the phone's barometer is the likely real fix.
- **"Someone is in the way."** The check runs (a person detector on the live frame, distance
  from the live depth map). Its only triggers so far were the wearer's own arm reaching for a
  door, now filtered out (nothing nearer than 0.8 m counts). It has not been seen with a real
  person in the path.
- **Sign reading** is limited by the stream resolution: nothing smaller than a door sign is
  readable at 360 x 640.
- **Not tested with a person walking.** Every guidance result is a replay of a recording, and
  the phone app does not call the service yet.
- **The main hall** has no map yet.
