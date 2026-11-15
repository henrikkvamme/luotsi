# Luotsi demo video: plan

Status: draft for Henrik, 14 November 2026. Deadline: Sunday 15 November 10:00. Target: final file on Sunday 06:00.

## The film in one line

A blind man at a hackathon table wants an energy drink. He puts on his glasses and asks. A gold line finds the way through a map of dots, and the same gold line takes him across the hall, stops him for a person, and puts his hand on the can.

- Length: 78 s. Hard limit: 120 s.
- Frame: 1920x1080, 30 fps, H.264, stereo.
- The gold route line is on screen from 0:14 to 1:10 without a break. Each transition is a move along that line.
- Spoken words: about 95. All lines have captions.

## What I found in the material

| File                           | Content                                                                                           | Use                                        |
| ------------------------------ | ------------------------------------------------------------------------------------------------- | ------------------------------------------ |
| `IMG_0524.jpg`, `IMG_0526.jpg` | The actor at the table, grey hoodie, silver headphones, no glasses. 1500x2000.                    | Start frames for the generated actor shots |
| `IMG_0527.MOV` 0.0-1.5 s       | The actor at the table, from the side                                                             | Start of the real part, 1 s                |
| `IMG_0527.MOV` 1.5-5.0 s       | Whip turn into the hall                                                                           | Not used (blur). The dot map replaces it   |
| `IMG_0527.MOV` 5.0-15.5 s      | Walk to the coolers. A man in black walks ahead in the centre. At 9.5-11 s a person crosses close | POV walk and the "wait" beat               |
| `IMG_0527.MOV` 15.5-31.5 s     | Cooler, shelves, a hand takes a can                                                               | Cooler and hand guidance                   |
| `IMG_0528.MOV`, `IMG_0529.MOV` | The actor stands and smiles at the camera                                                         | Identity reference only                    |

Three facts change the brief:

1. **The drink is Hell Energy, not Red Bull.** The coolers in the footage hold Hell cans. The viz session changed the map target to "HELL ENERGY" in commit `9a9fff55`. The script says "energy drink".
2. **The walk is portrait (1080x1920) and a man in black walks ahead in the frame.** See "The POV walk" for the two ways to show it.
3. **The actor's voice is not recorded.** His one line needs a real recording from the team, or a generated voice.

## Shot list

| #   | Time      | Shot                                                                                                                                   | Source                                                                                                                                                                   | Transition in                                                                                                                                                | Audio                                                                                                                    | Overlay                                                                                                                                                                                                            |
| --- | --------- | -------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | 0:00-0:05 | The actor at the table in the neon hall. He works by touch. Slow push-in                                                               | Generated: Kling 4.0 image-to-video from `IMG_0526.jpg`                                                                                                                  | Cold open from black, 8 frames                                                                                                                               | Hall noise, low drone starts                                                                                             | Caption: "He cannot see this room." then "His glasses can."                                                                                                                                                        |
| 2   | 0:05-0:11 | He finds the Ray-Ban Meta glasses and puts them on. He touches the temple                                                              | Generated: Kling 4.0 image-to-video, same start frame family                                                                                                             | Cut on his hand movement                                                                                                                                     | His line: "Hey Luotsi. Find me an energy drink." Assistant chime                                                         | Caption of his line, white                                                                                                                                                                                         |
| 3   | 0:11-0:14 | A gold ring spreads from the glasses. The hall turns into dots. The camera rises through the ceiling                                   | Composite: real frame turned into dots in ffmpeg and Python, then a cross-dissolve to the three.js render. A Kling start-and-end-frame clip is the alternative (test T4) | The ring starts on the frame where he touches the temple                                                                                                     | Riser, sub hit on the ceiling pass                                                                                       | None                                                                                                                                                                                                               |
| 4   | 0:14-0:27 | Dot map: the hall from above, the search wave runs over the walkable paths, the gold route draws to the cooler, "HELL ENERGY" lights   | three.js render of the app film, Atlas fine, `t` = 5.5 to 16 s, at 1.0x to 1.3x speed                                                                                    | Continues the rise from shot 3                                                                                                                               | Assistant: "Energy drink cooler. Thirty metres. I will guide you." Music enters                                          | Caption of the assistant line in gold. Small tag: "The glasses' map of the room"                                                                                                                                   |
| 5   | 0:27-0:30 | The map camera dives down onto the route and flies along it at head height                                                             | three.js render, film glide, `t` = 16 to 19 s                                                                                                                            | Same shot as 4                                                                                                                                               | Whoosh that follows the dive                                                                                             | None                                                                                                                                                                                                               |
| 6   | 0:30-0:44 | POV walk. The gold line lies on the real floor and bends to the cooler. A direction arc at the frame edge shows where the sound cue is | Real: `IMG_0527.MOV` 5.0-9.3 s and 11.5-15.5 s, with a drawn overlay                                                                                                     | Match cut: the gold line in the map and the gold line on the floor have the same position and direction in the frame. 4-frame directional blur on both sides | Assistant: "Walk forward." then "A little left." A soft tick, panned to the direction (HRTF), 2 per second. Music ducked | Gold line, direction arc, distance ("24 m"), captions. Tag once: "Visualisation of what the glasses compute. Guidance is audio." Small "headphones on" icon                                                        |
| 7   | 0:44-0:52 | A person crosses close. The line turns amber and stops in front of him                                                                 | Real: `IMG_0527.MOV` 9.3-11.5 s, slowed to 60 %. Cut-in of 1.5 s: the map with the "WAIT" tag, film `t` near the stop                                                    | The line colour change is the transition. The cut-in is a hard cut on the alert tone                                                                         | Alert tone. Assistant: "Wait. Someone is crossing." Music drops to the drone. Then: "Clear. Go on."                      | Amber line, a stop bar across the path, caption                                                                                                                                                                    |
| 8   | 0:52-0:57 | The coolers come close. The line ends at the door                                                                                      | Real: `IMG_0527.MOV` 15.5-18.5 s                                                                                                                                         | Cut on the beat                                                                                                                                              | Assistant: "The cooler is in front of you." Ticks get faster                                                             | Gold line ends in a ring on the cooler door. Distance counts down to 0                                                                                                                                             |
| 9   | 0:57-1:08 | Shelves. A gold ring marks the can. His hand comes in. A short gold line joins the hand to the can and gets shorter                    | Real: `IMG_0527.MOV` 25.5-29.5 s (hand to the red can), with 1 s of the shelves before it                                                                                | Cut                                                                                                                                                          | Assistant: "Top shelf. Right. A little higher. You have it." A tone rises in pitch as the hand gets near. Can sound      | Ring on the can, hand-to-can line, captions                                                                                                                                                                        |
| 10  | 1:08-1:13 | He holds the can, glasses on, and opens it. A small smile. Ordinary moment                                                             | Generated: Kling 4.0 image-to-video from the last frame of shot 2, or a Kling edit of `IMG_0528.MOV` that adds the glasses and the can                                   | Cut on the can sound                                                                                                                                         | Can opens. Music resolves                                                                                                | None                                                                                                                                                                                                               |
| 11  | 1:13-1:18 | End card on the slowly turning dot map with the full gold route                                                                        | three.js render, film `t` near 11 s, plus text                                                                                                                           | 12-frame dissolve                                                                                                                                            | Last chord                                                                                                               | "Luotsi", "Indoor guidance for blind people, on Ray-Ban Meta glasses", team names, "Junction 2026". Small line: "Actor shots are AI-generated from real photos. The map and the route are rendered by our system." |

Total: 78 s.

## The gold line as the thread

- Shot 3: the gold ring starts at the glasses. It is the same gold as the route.
- Shot 4: the ring becomes the search wave of the app film, and the route draws in gold.
- Shot 5 to 6: the camera goes down onto the line. The cut to the real floor keeps the line in the same place in the frame.
- Shot 6 to 8: a small map (the chase view of the app film, in step with the walk) stays in a corner, so the two views show one route.
- Shot 7: the line is amber in the POV and in the map at the same time.
- Shot 9: the line is short: from his hand to the can.
- Shot 11: the full line again, from above.

## The POV walk: two ways

The walk is portrait and has a man in black ahead in the centre.

- **A (baseline, real pixels): split frame.** Left: the real portrait walk, 608x1080, with the gold line. Right: the dot map chase view, 1312x1080, in step with the walk. The man in black stays. This is honest and safe, and it shows the route in both views.
- **B (upgrade, test T3): full frame.** Kling 4.0 video edit removes the man in black and extends the picture to 16:9. Then the POV fills the frame and the map is a small corner view. Use B only if the edit keeps the hall true and stable.

Henrik picks after he sees T3.

## How the overlay is made

- Tool: Python with OpenCV and NumPy, in `scripts/`. Output: PNG frames with alpha, composed with ffmpeg.
- I track the cooler in the walk clip (OpenCV tracker, corrected by hand at 1 s keys). The line is a ribbon on an estimated floor plane from the bottom centre of the frame to the tracked target. It is made of dots with the Atlas fine gold, with a glow.
- The direction arc comes from the horizontal angle to the target. The same angle drives the stereo position of the tick.
- The can ring and the hand line use hand-set keys every 0.5 s.

## The dot map render

- Source: the app at `http://fry:3210/?clean=1&t=<s>`, Atlas fine, floor 3. I do not edit `luotsi/src/features/venue` or `luotsi-studio`.
- Today each frame is a page load of 5 to 8 s. The film needs about 900 frames: 90 minutes or more on fry, which is overloaded.
- Request to the viz session (needs Henrik's yes): a hook to step time in the page, such as `window.__luotsiSeek(t)`, and a flag to hide the 3D tags. With the hook, the render takes about 5 minutes and can run on a Verda VM.
- Optional request: camera keys for an eye-height start at "our-table", so shot 3 ends on the same view as shot 2. Without it, shot 3 uses the ceiling pass to hide the join.

## Generated shots

| Shot            | Model and endpoint                               | Input                       | Length       | Price    |
| --------------- | ------------------------------------------------ | --------------------------- | ------------ | -------- |
| 1, 2            | Kling 4.0, `kling/v4/image-to-video`, 1080p      | 16:9 crop of `IMG_0526.jpg` | 5 s and 8 s  | $0.235/s |
| 3 (alternative) | Kling 4.0 image-to-video with `end_image_url`    | Table frame to a map still  | 5 s          | $0.235/s |
| 6 (way B)       | Kling 4.0, `kling/v4/video-to-video/edit`, 1080p | Real walk clip              | 8 s per part | $0.235/s |
| 10              | Kling 4.0 image-to-video or video edit           | Last frame of shot 2        | 5 s          | $0.235/s |

- Prices checked on fal on 14 November: $0.157/s at 720p. The 1080p price of $0.235/s is from the research and is the number in the ledger.
- Each job is a JSON file in `prompts/`. `scripts/fal_gen.py` runs it and writes the cost to `gen/ledger.jsonl`.
- Budget: tests about $7. Finals with 3 takes per shot: about $30. I ask before the total passes $50.
- Rules: start from a real photo, small motion, no head turn, 5 to 8 s, no text in the generation. Grade, blur a little and add grain so real and generated shots match.

## Audio

- **Assistant voice:** ElevenLabs, model **Eleven v4** (`eleven_v4`), the newest text-to-speech model in the ElevenLabs docs on 14 November 2026. Voice: **River** (`SAz9YHcvj6GT2YYXdXww`: relaxed, neutral, informative). Sarah and Alice are the other two tests in `gen/voice/`.
- **Key:** the "ElevenLabs API key" item in the 1Password Agents vault. The account is on the paid Starter plan, with about 19 000 characters left this month. The script is about 600 characters per take.
- **The actor's line:** a real recording of him on a phone is best (one sentence). The fallback is an ElevenLabs voice.
- **Spatial cues:** a soft tick, placed with HRTF (`sofalizer` in ffmpeg, or a simple pan with a level and delay difference if `libmysofa` is missing). The on-screen arc carries the direction for laptop speakers.
- **Music:** one track, about 80 s, slow pulse, no melody that asks for pity. Source: ElevenLabs Music on the same paid key, cut to the picture. Fallback: a track from the YouTube Audio Library.
- **Sound effects:** riser, whoosh, alert tone, can. ElevenLabs sound effects on the same key.
- **Mix:** voice at -16 LUFS, music ducked 10 dB under voice with `sidechaincompress`, final at -14 LUFS.

## Assistant script

| Time | Line                                                    |
| ---- | ------------------------------------------------------- |
| 0:08 | Actor: "Hey Luotsi. Find me an energy drink."           |
| 0:17 | "Energy drink cooler. Thirty metres. I will guide you." |
| 0:31 | "Walk forward."                                         |
| 0:38 | "A little left."                                        |
| 0:45 | "Wait. Someone is crossing."                            |
| 0:50 | "Clear. Go on."                                         |
| 0:53 | "The cooler is in front of you."                        |
| 0:58 | "Top shelf. Right."                                     |
| 1:03 | "A little higher."                                      |
| 1:06 | "You have it."                                          |

## Honesty

- The overlay is for the audience. The glasses have no screen. A tag says so once.
- The POV is the camera's view, never a black screen.
- The actor shots are generated from real photos. The end card says so.
- He has an ordinary goal and he does the task himself. No pity music.
- I show only what the system does. Open point for the team: which of the spoken lines does the app produce today? I change the script to match.

## Edit and tools

- Edit: ffmpeg with a script (`scripts/build.sh`) and an edit decision list (`edl.json`). Each shot is rendered to `render/shots/` and then joined.
- Heavy render (the dot map frames) runs on Verda. The ffmpeg edit runs local.
- In git: `PLAN.md`, `scripts/`, `prompts/`, `edl.json`. Not in git: `source/`, `render/`, `gen/`.

## Schedule

| When           | What                                     |
| -------------- | ---------------------------------------- |
| Saturday 20:00 | Plan and tests to Henrik                 |
| Saturday 22:00 | Final actor shots, voice, dot map render |
| Sunday 00:30   | Overlay for the walk and the cooler      |
| Sunday 02:00   | First full cut to Henrik                 |
| Sunday 04:00   | Sound mix, grade, fixes                  |
| Sunday 06:00   | Final file, 4 hours before the deadline  |

## Tests in this round

Run on 14 November, Kling 4.0 on fal, 1080p. Cost: $6.34. Files in `gen/`.

| Test                    | Question                                                                    | Result                                                                                                                                   |
| ----------------------- | --------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| T1 `t1-glasses-on-0526` | Does Kling keep his face while he puts on the glasses? Start: he looks down | Yes. Same face, hoodie, lanyard and headphones. He finds the glasses, puts them on and touches the temple. Candidate for shots 1 and 2   |
| T2 `t2-glasses-on-0524` | The same, start: he faces the camera                                        | Face kept. He looks into the camera and speaks, so he reads as sighted. Not used                                                         |
| T3 `t3-walk-clean-169`  | Can a video edit remove the man in black and make the walk 16:9?            | Half. The frame is 16:9 and stable, but the man in black stays, the floor is cropped, and the sides are invented (new people and tables) |
| T4 `t4-table-to-map`    | Can a start-and-end-frame clip go from the real table to the dot map?       | Yes. Gold ring from the actor, fast rise, and the last frame is the real three.js still, so the cut into the real render has no join     |
| Voice                   | River, Sarah and Alice on Eleven v4                                         | All three work on `eleven_v4`. River is the pick                                                                                         |

Changes to the plan from the tests:

- Shot 3 uses the T4 method: a Kling clip from the last frame of shot 2 to the first frame of the real map render. Only the 2 s of the rise are generated. The map itself stays three.js.
- Shot 6 stays on way A (real pixels) unless Henrik picks way B.
