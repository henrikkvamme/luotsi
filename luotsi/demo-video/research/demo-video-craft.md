# How to make the demo video, 14 November 2026

Research by a subagent (Opus) on 14 November 2026. Sources inline.

**Junction caps the pitch video at 2 minutes and will be strict** (`docs/junction/participant-guide.md`, lines 385 and 774). Deadline Sunday 15 November, 10:00. Aim for 60-90 s.

## 1. What strong demo and launch videos do

- Say what the product does in the first few seconds. Judges watch entries back to back. [Devpost](https://info.devpost.com/blog/6-tips-for-making-a-hackathon-demo-video)
- Product or result on screen within 2-3 s, no logo intro. [Klaivo](https://klaivo.co/blog/product-launch-video)
- Demo about half the runtime; narrate the hard part while it is on screen. [AngelHack](https://angelhack.com/blog/10-tips-to-help-you-rock-your-next-hackathon-demo/)
- 90 s template: hook and problem to 0:15, turn to 0:25, product to 1:05, proof to 1:15, close at 1:30. [Foxxy](https://foxxy.io/blogs/how-long-should-a-launch-video-be)
- 150-220 spoken words for 60-90 s. Alternate fast and slow parts, cut on the music, caption everything.
- Honesty is the biggest risk: Google's staged Gemini "Hands-on" video backlash ([Engadget](https://www.engadget.com/google-admits-that-a-gemini-ai-demo-video-was-staged-055718855.html)); Project Astra won trust with "single take, real time".
- Glasses POV convention: Meta Connect 2025 showed the camera feed with a small HUD panel on the right.
- Accessibility reference: Apple's "The Greatest" (2022), made with disabled people, subtitles on by default.

## 2. Showing a blind user's experience

- The path overlay is for the audience. Ray-Ban Meta (non-Display) has no screen. Present the overlay as a visualisation of what the glasses compute.
- Do not show the POV as black. Show the camera's view, framed as "what the glasses see". [RNIB](https://www.rnib.org.uk/news/new-chair-rnib-launches-how-i-see-film)
- Assistant voice: captions in a distinct style from narration. Spatial cues as on-screen direction markers (an arc or arrow at the sound's azimuth). [SpeechCompass](https://arxiv.org/pdf/2502.08848)
- Binaural audio only works on headphones: show "headphones on", but the on-screen markers must carry the direction alone, because judges may use laptop speakers.
- Pitfalls: inspiration porn, "supercrip" senses, helplessness, pity music, miracle framing. Give him an ordinary goal (the Red Bull is good) and let him make choices. A cane in shot shows the app adds to the cane, not replaces it.

## 3. Joining real footage and the dot map

- Whip pan: match direction, speed, lens and shutter on both sides; cut on pure blur, match blur brightness. [PremiumBeat](https://www.premiumbeat.com/blog/3-effects-whip-pan-transition/)
- Fake the whip on a render: position over 4 frames plus directional blur 0 to 20. [xere.my](https://xere.my/tutorials/whip-pan-transition/)
- Camera match: camera poses from the iPhone frames (COLMAP), then render the scan from the same pose.
- Three.js reveal: a `uProgress` scan plane moves points from scattered to target positions with a bright band at the front. [Codrops](https://tympanus.net/codrops/2024/12/19/crafting-a-dreamy-particle-effect-with-three-js-and-gpgpu/)
- "Dissolve into points": hold the last real frame, crossfade to a render from the same pose, then scatter or pull back.

## 4. Mixing AI video with real footage

- Shoot real footage first and use it as the reference. Prefer AI for environment and wides; keep AI clips short (about 4 s).
- Grade to one hero frame (shadow tint, highlights, black levels). Finish: light blur, then grain, then grade.
- Match motion blur and handheld shake; continue motion across the cut. Sound design over each AI insert hides seams. Speed changes save weak clips. [ekly](https://www.ekly.ai/guides/hybrid-ai-and-real-footage)

## 5. Tooling

- Remotion: free for teams up to 3. `@remotion/three` drives scenes with `useCurrentFrame()`. Captions via whisper.cpp then `createTikTokStyleCaptions()`. [docs](https://www.remotion.dev/docs/three)
- DaVinci Resolve scripting is Studio-only; free version imports FCPXML or EDL.
- ffmpeg ducking: `sidechaincompress` threshold 0.03-0.08, ratio 4-8, attack 5 ms, release 200-400 ms, then `amix normalize=0`.
- ffmpeg spatial audio: `sofalizer` (HRTF, needs libmysofa). Check `ffmpeg -h filter=sofalizer`.
- TTS: Kokoro (Apache-2.0, fast CPU) or Chatterbox (MIT, cloning). ElevenLabs free tier has no commercial licence.
- Music: YouTube Audio Library is safe from Content ID claims.

## Shot-list template (about 85 s)

| #   | Time    | Shot                                                                | Source                      | Transition in                         | Audio                                            |
| --- | ------- | ------------------------------------------------------------------- | --------------------------- | ------------------------------------- | ------------------------------------------------ |
| 1   | 0-4 s   | Close-up: he puts on / taps the glasses. Title line                 | real / AI                   | Cold open                             | Hall ambience, low synth                         |
| 2   | 4-9 s   | Wide neon hall                                                      | real or AI, max 4 s, graded | Hard cut                              | Ambience swells                                  |
| 3   | 9-14 s  | "Hey Meta, find me a Red Bull."                                     | real                        | Cut                                   | His voice, captioned                             |
| 4   | 14-28 s | Dot map: points assemble, camera pulls up, path draws to the fridge | three.js                    | Hold real frame, dissolve into points | Riser, assistant: "Fridge, 18 metres, 2 o'clock" |
| 5   | 28-38 s | Tech beat: scan, point cloud, path planner                          | render / motion graphics    | Whip from the map                     | Narration, ~25 words                             |
| 6   | 38-52 s | POV walk: live path overlay, direction arc, captions                | real or AI POV + overlay    | Whip pan, blur matched                | Binaural cues, "headphones on", music ducked     |
| 7   | 52-60 s | Person steps across: "Stop. Person ahead. Wait." then "Clear."      | real or AI                  | Cut                                   | Alert tone, a beat of silence                    |
| 8   | 60-72 s | Fridge: hand guided, "Left, lower, got it"                          | real or AI                  | Cut                                   | Cue pitch rises, can click                       |
| 9   | 72-80 s | He opens the can. Ordinary moment                                   | real                        | Cut                                   | Music resolves                                   |
| 10  | 80-85 s | End card: name, one line, team                                      | motion graphics             | Fade                                  | Sting                                            |

## The 10 most important rules

1. Stay under 2:00. Aim for about 85 s.
2. Show the product in the first 3 seconds.
3. Never fake a capability the product lacks. Label the overlay as a visualisation.
4. Show the user as competent. No pity, no miracle.
5. Do not show blindness as a black screen.
6. Caption every line; the assistant's voice in a different style.
7. Show spatial audio on screen too.
8. Keep AI clips short, matched in grade, grain and motion blur.
9. Hide each real-to-3D cut with a pose match, blur match or hold frame.
10. About 200 words, duck music under voice, upload hours before the deadline.
