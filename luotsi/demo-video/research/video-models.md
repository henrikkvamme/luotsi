# AI video generation models, 14 November 2026

Research by a subagent (Opus) on 14 November 2026, checked against live pages. Treat UNVERIFIED items as open.

## Three facts that change the plan

- **Sora is gone.** OpenAI shut down the Sora API on 24 September 2026. [OpenAI help](https://help.openai.com/en/articles/20001152-what-to-know-about-the-sora-discontinuation)
- **Veo is being retired.** Google shut down the Veo 3.1 preview models in the Gemini API on 22 October 2026. Gemini Omni Flash replaces Veo. fal removes its Veo 3.1 endpoints on 17 November. [apiyi](https://help.apiyi.com/en/will-gemini-omni-replace-veo-analysis-en.html), [teamday](https://www.teamday.ai/blog/ai-image-video-api-providers-comparison-2026)
- **Two top models refuse real faces.** This matters most for the actor.
  - Seedance 2.0 and 2.5 refuse any reference image or video that shows a real human face. [seedrouter](https://seedrouter.ai/blog/seedance-real-person-error), [refvid](https://refvid.com/kling-4-vs-seedance-2-5)
  - Gemini Omni blocks "real people's names or likenesses", reportedly even on own footage. [Google forum](https://discuss.ai.google.dev/t/real-peoples-names-or-likenesses-block-on-own-footage-gemini-omni-flash-preview-skyhill-hq/179433)

## Leaderboards

**Artificial Analysis** (with audio):

- Image-to-video [AA I2V](https://artificialanalysis.ai/video/leaderboard/image-to-video): 1 Seedance 2.5 (1161), 2 Utopai X (no API), 3 Seedance 2.0, 4 MiniMax H3 (1134). Wan 3.0 #11, Gemini Omni Flash 1.2 #14.
- Text-to-video [AA T2V](https://artificialanalysis.ai/video/leaderboard/text-to-video): Wan 3.0 #1 (1175), MiniMax H3 #3, Seedance 2.5 #4, Gemini Omni 1.2 #5.
- Video editing [AA edit](https://artificialanalysis.ai/video/leaderboard/video-editing): Wan 3.0 #1 (1196), Gemini Omni 1.2 #2, Runway Aleph 2.0 #10.

**Arena, image-to-video, updated 8 November** [arena](https://arena.ai/leaderboard/video/image-to-video): 1 Gemini Omni 1.2 Flash (1503), 2 Seedance 2.5 (1494), 3 MiniMax H3 (1493), 4 Wan 3.0 (1482). Veo 3.1 ~#15, Kling 3.0 Pro #21, Luma Ray3 #39, LTX-2 #47.

Kling 4.0 has no score on either board yet.

## Candidate models

**Kling 4.0 (Kuaishou), released 15 October 2026**

- Text-to-video, image-to-video, reference-to-video, video-to-video edit. Start and end frame on fal (Kling claims up to 10 keyframes; fal exposes start and end).
- Up to 15 references (10 images, 5 videos, 7 elements). 3-30 s, 720p or 1080p, stereo audio with lip sync. No camera field: direct the camera in the prompt.
- fal: $0.157/s at 720p, $0.235/s at 1080p. [fal](https://fal.ai/learn/devs/kling-4-0-vs-kling-3-0). API opened 23 October.
- Real faces: third parties say it accepts real-face references. UNVERIFIED. [refvid](https://refvid.com/kling-4-vs-seedance-2-5)
- Strengths: kept a reviewer's own face, followed reference camera paths. Lock the camera when you use keyframes. [moelueker](https://moelueker.com/blog/kling-4-review)
- Latency UNVERIFIED (Kling 3.0 median about 2 min 21 s).

**Seedance 2.5 (ByteDance), 23 June 2026**

- T2V, I2V with end frame, reference-to-video (also edit and extend). Up to 50 references. 4-30 s, 480p or 720p, ~24 fps, audio.
- fal about $0.47/s at 720p. About 5 min per 5 s clip.
- Real faces blocked in references. #1 I2V on AA.

**Gemini Omni 1.2 Flash (Google), 5 November 2026**

- 3-15 s; 3-10 s with first and last frame. Draft 360p/720p, upscale to 1080p/4K. Native audio, conversational editing, FPV flythroughs. Up to 6 reference images.
- $0.07/s at 720p. About 35 s per clip (fastest).
- Weak: hands over ~30% of the frame fail, garbled text, a night scene did not relight. [failure modes](https://geminiomniprompts.org/blog/failure-modes/)
- Access: Gemini API / AI Studio, fal, Replicate. Check whether fal has a v1.2 image-to-video endpoint.

**Wan 3.0 (Alibaba), GA 24 August 2026, closed weights**

- T2V, first and last frame, Omni-Reference (up to 20 files), edit, extend. 2-30 s, 480p-1080p, 30 fps, audio.
- $0.10/s at 720p, $0.20/s at 1080p (fal, Alibaba Model Studio). 4-6 min median.
- Real-face policy UNVERIFIED. #1 for editing and T2V on AA. Can lose the face after a turn; adds unrequested camera cuts.

**MiniMax H3 / Hailuo 3.0, 31 July 2026**

- T2V, first and last frame, references (9 images, 3 videos, 3 audio), instruction editing. 4-15 s, up to 2K, 24 fps, stereo audio. $0.08/s. H3 Max on fal. Real-face policy UNVERIFIED.

**HeyGen Video 1 (late October 2026)**: built on MiniMax H3, reference-to-video keeps the same person. $0.035/s on AI/ML API.

**Lower priority**: Runway Gen-4.5 and Aleph 2.0 (~$0.12/s); Luma Ray3.2 (16 keyframes, ranks low); LTX-2.5 (open weights, ranks low); Pika H3 Flex; Higgsfield (reseller); FLUX 3 Max on fal (about 12 s for a 10 s 720p clip).

## Prompting best practice

- Write each shot as a short brief: subject, action, setting, camera (shot size, lens, one movement), light (source, direction, colour temperature), a named style. "Shot on Kodak Vision3 500T" beats "cinematic". [ltx](https://ltx.io/blog/ai-video-prompt-guide)
- Give each reference one job: "@image1 is the only identity reference: face, hair, jacket. Do not copy its background."
- Timed shot lists for long clips: "0-3s ..., 3-6s ...".
- Put dialogue in double quotes. Add on-screen text in the editor, not in the generation.

## Keeping the real actor's identity

- Start from a sharp real iPhone frame (image-to-video). Safer than references when one face matters.
- Use Kling 4.0 for the actor. Seedance and Gemini reject his face.
- Keep motion small; avoid big head turns and pans. Clips 5-8 s.
- Generated lip sync of a real person is the riskiest shot.

## First-person POV shots

- "first-person POV, eye height", hands entering from the bottom, natural head bob, "no body visible", name a camera ("chest-mounted GoPro, slight fisheye"), one continuous move, no cuts. [Kling](https://kling.ai/topics/pov-ai-video), [videoai.me](https://videoai.me/blog/seedance-2-0-pov-prompts)

## Not verified

- Kling, Wan and MiniMax real-face policies. Neon low-light quality. Kling 4.0 latency. Red Bull logo rendering and brand blocking.

## Recommendation

- **(a) Actor shots (puts on glasses):** Kling 4.0 image-to-video on fal from a real iPhone frame; reference-to-video with 2-3 photos as fallback. Backup HeyGen Video 1.
- **(b) POV walk:** Gemini Omni 1.2 for fast drafts, Seedance 2.5 image-to-video from a real hall photo for finals. Wan 3.0 backup. Blocking person seen from the back, no clear face.
- **(c) Hand in fridge:** Seedance 2.5 I2V, Kling 4.0 backup. Keep the hand medium size. Cut to a real insert if the logo garbles.
- **(d) Real to point cloud and back:** Kling 4.0 or Wan 3.0 start/end frame (`start_image_url`, `end_image_url`). Wan 3.0 edit for restyle. Lock the camera in the prompt.
- **Route:** one fal.ai account and `FAL_KEY` covers Kling 4.0, Seedance 2.5, Wan 3.0, Gemini Omni and MiniMax H3. Seedance on fal lists an `end_user_id` field.
