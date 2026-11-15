# meta-glasses: Luotsi Health

> The server is now in `../luotsi/`. This directory keeps the iOS app for the glasses and the research.

Our second challenge at Junction 2026: **AI Glasses for Everyone, Everyday** (Meta).

Prize: one pair of Ray-Ban Meta glasses per member of the winning team. No cash.

**Status: concept confirmed, web prototype and iOS app for the glasses scaffolded.** The product is called **Luotsi Health** (a *luotsi* is a harbour pilot, who guides ships in); "Fingertip" was the working name and remains in file and code names. It builds and its unit tests pass. The camera, hand tracking, guidance and pings have not been tried on a real camera yet, and Claude has not been called with a real API key.

## What it does

One assistant, two scales: it gets a blind person to the door, then to the button.

| You say | It does |
|---|---|
| "A cappuccino" (something on a panel within reach) | Reads the panel once, then guides your fingertip to the right button with short words and a rising tone |
| "Where is the door?" "How do I get out?" | Answers in one sentence, then points at it with quiet pings: left or right in the stereo field, faster as it gets closer, two notes when it is straight ahead |
| The same, with "Keep looking for it as I move" on | Stays on as you walk, for example through a metro station. It looks again every few seconds and starts pinging when the thing comes into view. No talking |
| "What does this sign say?" | Answers in one sentence |

Claude decides which of these a request is. The pings are deliberately sparse and quiet, with a volume setting: see [docs/prior-art.md](docs/prior-art.md) for the existing products and research this is based on, and the design rules we took from them.

It is not a mobility aid. It points at things; it does not detect obstacles, steps or traffic.

## Server: moved to `../luotsi/`

On Sat 14 Nov the Next.js server and the browser version of Luotsi moved out of this directory. The server is now `../luotsi/`, built on the team starter (TanStack Start, Effect 4, XState 6). `/api/look`, `/api/check` and `/api/log` keep the same requests and answers, so the iOS app needs only the new server address. The browser version (`fingertip.tsx`) was dropped: the iOS app on the glasses is the interface. Git history has the old code.

`luotsi/` also holds the 3D venue map for the demo and the data contract for venue mapping: see `../luotsi/README.md` and `../luotsi/docs/CONTRACT.md`.

This directory now holds the iOS app (`ios/`) and the research (`docs/`).

## iOS app for the glasses (`ios/`)

Meta's CameraAccess sample (DAT SDK 1.0.1, see `ios/LICENSE-meta-sample`) with our code in `ios/CameraAccess/Fingertip/`. The phone receives the glasses' camera stream, sends one frame per look to `/api/look` on the Luotsi server (`../luotsi/`), and plays speech and pings through the glasses' speakers.

- Open `ios/CameraAccess.xcodeproj`, pick your team under Signing & Capabilities, run on an iPhone (iOS 17.2+). In the Meta AI app, turn on Developer Mode (Settings > App Info, tap the version number five times).
- In the app: Connect, Start Session, Preview. Then press **Speak** and ask, or use the preset buttons. The server address is under Settings in the panel; phone and laptop must be on the same network.
- Changes from Meta's sample: removed two Wi-Fi entitlements that a free Apple account cannot sign (the stream then runs over Bluetooth); added the external-accessory entries Meta's guide lists; stream at 15 fps for sharper frames.
- Tested on Meta Ray-Ban Display glasses on Fri 13 Nov: the camera stream arrives, "What is in front of me?" is answered through the glasses, and "Where is the exit?" found the exit and the ping followed head turns. Speech input and finger guidance are built but not yet tried on the glasses.

### Venue navigation client

`ios/CameraAccess/Fingertip/WorldClient.swift` and `HeadYaw.swift` are the phone's side of venue navigation (the map and the service are in `../luotsi/py/`). They are written against the API and are not built or run yet: nobody has compiled them in Xcode. The project uses synchronized folders, so the two files are in the target as they are.

The loop, about once a second while guiding:

1. Feed every IMU sample to a `HeadYawIntegrator` (`add(timestamp:gyro:accel:)`, from the same `motion.samples` stream the dataset recorder reads).
2. Take the newest frame as JPEG and call `WorldClient.localize(jpeg:, yaw: integrator.yaw, to: "lockers", server:)`. The server needs `LUOTSI_WORLD_URL` and `LUOTSI_MAP` set.
3. Say `guidance.say` only when `guidance.speak` is true. The server decides when a sentence is new or due again.
4. Drive the stereo ping from `guidance.relativeBearing` (radians, 0 ahead, positive left). It is nil on stairs and on arrival.
5. `fix == nil` means lost: keep sending frames.

For a destination that is not a place on the map, `WorldClient.find(query:)` returns keyframes to pass as `toKeyframe`. After arrival, `WorldClient.reach(jpeg:label:)` answers "Move your hand a little left." from one frame, with no call to Claude: on the hall table it found a can at a score of 0.66 and correctly did not find a fire extinguisher.

Not built yet: the glasses' display (HUD) output, multi-step tasks (several presses in a row), confirming the result after the press, a spoken list of the panel's controls.

## The brief

Build the best everyday use case for AI glasses from Meta. Show how a first-person field of view enables new or better interactions, beyond mirroring a phone screen.

**Deliverables.** A functional prototype, and a deck that states the problem and the audience.

**Judging criteria.**

1. Creativity
2. Technical execution
3. Real-world impact
4. Inclusive interaction design for people with all abilities

**Rules of the brief.**

- Display experiences and audio-first experiences count equally.
- Web apps and Device Access Toolkit mobile integrations count equally.
- The prototype should handle permissions, errors, performance trade-offs, connectivity and device state changes, with consent and safe data practices.

## What is buildable this weekend

Meta offers two build paths. Sources are listed at the end of this section.

| | Device Access Toolkit (DAT) | Web Apps |
|---|---|---|
| What it is | Native SDK that connects a phone app to the glasses | A web page that runs in a Chromium browser on the glasses |
| Language | Swift (iOS) or Kotlin (Android) | HTML, CSS, JavaScript |
| Glasses | Ray-Ban Meta Gen 1 and 2, Oakley Meta HSTN and Vanguard, Meta Ray-Ban Display | Meta Ray-Ban Display only |
| Camera | Yes: video stream with selectable resolution and frame rate, and single photos | **No** |
| Microphone | Yes, over Bluetooth hands-free profile, 8 kHz mono | **No**. Speech arrives only as text dictated into a text field |
| Speaker | Yes, as a Bluetooth audio device | Text to speech only (a subset of `speechSynthesis`) |
| Display | Yes on Meta Ray-Ban Display: text, image, button, icon, flex layout, MP4 video | Yes: 600 × 600, additive (black is transparent), 30 Hz |
| Other inputs | Tap on the glasses pauses or stops a session | Neural Band D-pad focus and pinch, geolocation, motion and orientation, battery, local storage, service workers |
| Without glasses | **Mock Device Kit**: a phone camera or a video file stands in for the glasses camera. It simulates registration, permissions, and power, worn and unfolded states | Chrome extension simulator with a 600 × 600 frame; arrow keys and Enter stand in for the wristband |
| Install on glasses | Developer Mode in the Meta AI app, then register the app | Public HTTPS URL, installed through a QR code or the Meta AI app |

What this means for us:

- **First-person vision is only available through DAT.** Meta's docs say: "Only the Device Access Toolkit can use the glasses' camera or capture microphone audio." A Web App on the glasses cannot see.
- **A Web App is a heads-up display for a phone-sized task**, steered with a wristband. It suits glanceable output, not vision.
- **The Mock Device Kit covers the device states the brief asks for** (permission denied, glasses taken off, folded, powered off) without hardware. It does not simulate the display.
- **We have Xcode 27.2 on the M5 Mac**, so an iOS DAT app is possible. The phone camera feed needs a real iPhone; a video file feed should work in the iOS Simulator (not tested).

Not verified:

- Whether Meta lends glasses at the venue, and which models.
- Whether Finland counts as an "AI glasses supported country" for the Wearables Developer Center. Meta's FAQ says the SDK downloads anywhere but full capabilities are limited to supported countries. Finland got consumer Meta AI on the glasses in April 2025; that does not settle developer access.
- Camera resolution, frame rate and latency of the DAT stream. The docs we read give no numbers.
- Whether a Web App can use `fetch` or WebSockets freely. The build guide does not say.
- How the demo is judged (live on glasses, video, or laptop).
- Nothing was installed or run. All of the above comes from reading Meta's pages on Fri 13 Nov.

Sources:

- [Build for display glasses (Meta blog)](https://developers.meta.com/blog/build-for-display-glasses/)
- [Wearables FAQ](https://developers.meta.com/wearables/faq/)
- [DAT integration overview](https://wearables.developer.meta.com/docs/develop/dat/build-overview/)
- [Mock Device Kit](https://wearables.developer.meta.com/docs/develop/dat/mock-device-kit/)
- [Web Apps docs](https://wearables.developer.meta.com/docs/develop/webapps) and [build guide](https://wearables.developer.meta.com/docs/develop/webapps/build/overview/)
- [Web App starter kit and AI coding plugin](https://github.com/facebookincubator/meta-wearables-webapp)
- [Docs index for LLMs](https://wearables.developer.meta.com/llms.txt)
- SDK repos: [iOS](https://github.com/facebook/meta-wearables-dat-ios), [Android](https://github.com/facebook/meta-wearables-dat-android)

## Three concepts

Scores are our own estimate, 1 to 5.

| # | Concept | Creativity | Technical execution | Impact | Inclusive design | Total |
|---|---|---:|---:|---:|---:|---:|
| 1 | **Fingertip**: guides a finger to the right button on a touch panel | 5 | 4 | 4 | 5 | 18 |
| 2 | **Next Step**: watches a household task and prompts the next step | 4 | 3 | 5 | 4 | 16 |
| 3 | **Plain Letter**: look at a letter, hear what it wants from you | 2 | 5 | 4 | 4 | 15 |

### 1. Fingertip (chosen)

- **Problem.** Flat touch panels have replaced physical buttons on coffee machines, microwaves, washing machines, payment terminals, lifts and ticket machines. A blind or low-vision person cannot feel where the buttons are. Today's glasses can describe the panel ("there is a cappuccino button on the right") but cannot get the finger onto it.
- **Target user.** Blind and low-vision people first. Also anyone facing a panel in a language they cannot read, and older people facing an unfamiliar machine.
- **Why first-person view.** The camera sits where the eyes are and sees the panel and the user's hand in one frame, with both hands free. A phone would take one hand and has to be aimed by someone who cannot see the screen.
- **What the prototype does.** The user says what they want ("a cappuccino"). The app reads the panel once with a vision model and picks the target control. It then tracks the fingertip on-device and guides it with short speech and a tone that rises as the finger gets closer: "right… a little down… there, press." It confirms the result by reading the panel again.
- **Demo without glasses.** A phone worn at head height (headband or held at the temple) or a laptop webcam over a printed or real panel. The coffee machine at the venue is the ideal prop. A volunteer wears a blindfold.
- **Prior art.** Research prototypes exist: VizLens (phone, 2016), blindAR (HoloLens), FetchAid (parcel lockers). We found no evidence that Meta AI or Be My Eyes on Meta glasses does closed-loop finger guidance; one search, not exhaustive.
- **Main risk.** The head moves, so the target must be re-located in each frame. See architecture.

### 2. Next Step

- **Problem.** People with memory impairment, intellectual disability or brain injury lose track in the middle of multi-step tasks such as taking medication, cooking or laundry. Home care visits are short and scarce.
- **Target user.** People living at home with cognitive support needs, and their carers.
- **Why first-person view.** The glasses see the hands and the workspace, so they can check that a step was actually done ("the Tuesday morning slot is still full") without the user reporting it.
- **What the prototype does.** A carer writes a task as plain steps. The glasses prompt one step at a time by voice, verify it from the camera, and move on or repeat. A carer page shows what was completed.
- **Demo without glasses.** Laptop webcam over a table with a pill organiser filled with sweets, or making a cup of tea.
- **Weaknesses.** Step verification from vision is unreliable in 40 hours, and a wrong "done" on medication is a safety problem we would have to scope out. Camera on all day at home raises harder consent questions.

### 3. Plain Letter

- **Problem.** Official letters, bills and forms are hard for people with low vision, dyslexia, limited Finnish, or low literacy.
- **Target user.** The groups above, and older people.
- **Why first-person view.** Hold the letter and look at it; no scanning, no aiming a phone.
- **What the prototype does.** Reads the page, then says in plain language who it is from, what they want, by when, and how much. On display glasses it shows three lines. Follow-up questions by voice.
- **Demo without glasses.** Phone or laptop camera and a fictional letter.
- **Weaknesses.** Closest to what Meta AI already does (read and translate text). Low creativity score. Easiest to build and the safest fallback.

### Decision

**Fingertip**, confirmed by the team on Fri 13 Nov. It is the only one of the three where the first-person view does something a phone cannot: close a loop between what the eyes would see and what the hand does. It answers the inclusive-design criterion directly, it is audio-first, and the demo (a blindfolded person ordering a coffee) explains itself in ten seconds. If finger tracking proves too fragile by Saturday 15:00, Plain Letter reuses the same capture and speech layers and is the fallback.

## Architecture (for Fingertip)

```
capture  ──►  panel reader  ──►  guidance loop  ──►  audio out
(swappable)   (cloud, once)      (on-device, every frame)
```

- **Capture, swappable.**
  - Web: `getUserMedia` on a phone or laptop. This is the demo that always works.
  - iOS DAT app: frames from the glasses, or from the Mock Device Kit. Thin shell that feeds the same logic. Built only if mentors confirm glasses or if time allows.
- **Panel reader.** One still frame goes to Claude through a Next.js route (`@anthropic-ai/sdk`, model from `CLAUDE_MODEL`, as in sibling projects). It returns the controls on the panel with labels and positions, and which one matches the request.
- **Guidance loop.** Runs in the browser at camera frame rate: hand landmark model for the fingertip, visual tracking to keep the target located as the head moves. No network needed once the panel is read.
- **Audio.** Short spoken directions plus a proximity tone. Everything spoken is also shown as large text for hard-of-hearing users and for the judges.
- **Performance trade-off to show.** Cloud model once per panel (seconds, accurate); on-device tracking per frame (milliseconds, works offline).
- **States to handle.** Camera permission denied; no hand in view; panel out of view; low light; network lost before or after the panel is read; glasses taken off or folded (pause, then resume); model refusal or timeout.
- **Consent and data.** Capture starts only on an explicit command and stops by itself after the task. Frames are not stored. One frame per task leaves the device, and the app says so. No faces are processed; if a person fills the frame, the app asks the user to look at the panel.

Open technical risks:

1. Keeping the target located while the head moves. First attempt: track image features of the panel between frames. Fallback: re-read the panel every second and give coarser directions.
2. Accuracy of control positions from the vision model. Fallback: text detection for labelled buttons.
3. Speech input in a loud hall. Fallback: a large on-screen list of the panel's controls, also reachable by keyboard and screen reader.

## Demo plan

1. One sentence on the problem, with a photo of a flat touch panel.
2. A team member, blindfolded, asks for a coffee and gets one. Live, on glasses if we have them, otherwise on a head-worn phone. Screen shows the camera view with target and fingertip marked.
3. Failure cases, ten seconds each: cover the camera, take the glasses off, switch off Wi-Fi after the panel is read.
4. Deck: problem and audience, why first-person view, how it works, data practices, what is next.

Keep a recorded video of step 2 as backup.

## Questions for Meta's mentors

1. Can we borrow glasses? Which models, for how long, and is Developer Mode already on?
2. Does the Wearables Developer Center work with a Finnish account this weekend?
3. How is the demo judged: live on glasses, on a phone or laptop, or a video? Is a phone camera standing in for the glasses acceptable?
4. What resolution, frame rate and latency does the DAT camera stream give in practice?
5. Is a DAT app valued above a browser prototype that uses the same logic, or are they equal as the brief says?
6. Can a third-party app start from a voice command on the glasses, or only from the phone?
7. Is there anything Meta AI or Be My Eyes already does for touch panels that we should know about?

## Deadlines

- Platform submissions open: Sat 14 Nov, 12:00
- Platform final submission: Sun 15 Nov, 10:00
