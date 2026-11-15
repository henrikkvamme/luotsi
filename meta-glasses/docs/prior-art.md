# Prior art and research

What exists, where it falls short, and the design rules we took from it. Gathered by web search on Fri 13 Nov. We read search summaries and abstracts, not the full papers, so treat numbers as leads to check before they go on a slide.

## Existing products

| Product | What it does | Weakness we can learn from |
|---|---|---|
| Meta AI on Ray-Ban Meta, with Be My Eyes | Answers spoken questions about what the camera sees; can call a sighted volunteer | A blind reviewer after 1.5 years: asking it to locate lifts or doorways "works sometimes but frequently doesn't", and it cannot be relied on for navigation. It answers once, in words; it does not keep pointing. [Review](https://www.blindcanadians.ca/post/a-year-and-a-half-with-smart-glasses-from-a-blindness-perspective) |
| Microsoft Soundscape (2018–2023) | Phone app. Places a 3D audio beacon on a map destination; the sound moves as you turn | Users valued that it was not verbose. Outdoor and map-based only: it cannot find a door it has no coordinates for. Shut down in 2023 and open-sourced; users pointed at the cost of the server side. [Thread](https://applevis.com/comment/142619), [Microsoft](https://news.microsoft.com/?p=404434) |
| Apple Door Detection (Magnifier) | Finds doors, reads distance and how the door opens | Needs a LiDAR iPhone held in the hand and pointed. One hands-on test found distance reliable but door type inconsistent. [Test](https://www.sir-apfelot.de/en/?p=46994), [AFB](https://afb.org/aw/22/5/17555) |
| Envision Glasses | Reading, scene description, video calls | About $2,000. Envision itself says not to use smart glasses as a primary navigation tool, because small errors have serious consequences. [AFP](https://tribune.com.pk/story/2585783/smart-glasses-find-purpose-among-blind-users), [Pratt](https://ixd.prattsi.org/2026/02/assistive-technology-envision-glasses-3/) |
| VizLens, blindAR, FetchAid (research) | Guide a finger on appliance panels and parcel lockers | Phone held in one hand, or HoloLens. Not on everyday glasses. |

Not checked: biped NOA, .lumen, OKO, Aira, Seeing AI, Google Lookout. The search returned nothing usable on them.

## Research findings

1. **Spatial sound holds up under load; spoken directions do not.** Giudice et al. (2008) guided people with spatialized audio or with spatial language while they did a second task. The second task did not hurt performance with spatialized audio but made homing errors significantly worse with language. Spatialized audio was also faster and more accurate along the route. [Paper](https://umaine.edu/vemi/publication/environmental-learning-without-vision-effects-cognitive-load-interface-design)
2. **Language can match sound when nothing else competes.** Loomis et al. found blind participants reached targets equally well from "o'clock" directions and from audio. So speech is fine for a one-off answer. [Summary](https://eurekalert.org/news-releases/604491)
3. **Beacon design.** Walker and Lindsay found a sonar-like ping and a human-scale capture radius (1.5 m) gave the best mix of safety and efficiency. A small radius made people overshoot and hunt. [Paper](https://typeset.io/pdf/navigation-performance-with-a-virtual-auditory-display-4nog9zo8jb.pdf)
4. **Users prefer sonification for continuous guidance.** A Georgia Tech study found better performance with, and a preference for, sonification over speech. Speech is too slow for fine, continuous guidance. [Paper](https://repository.gatech.edu/entities/publication/17be29d0-9564-4902-85d3-af1ac7ca6ad6)
5. **Audio costs cane users attention.** A KIT study measured much higher cognitive load from audio than from haptic feedback for white cane users (reported as 22 times), and none of that gap in blindfolded sighted users. The authors warn against testing only with blindfolded people. [Paper](https://cvhci.iar.kit.edu/~dkoester/publications/martinezICCHP2014tlx.pdf)
6. **Keep the ears open and the sound simple.** WatchOut (obstacle sonification) found bone-conduction headphones essential for hearing the surroundings, and that about three sound dimensions at once is the limit. Participants asked for vibration alongside sound. [Review](https://a11y-paradise.onrender.com/reviews/69cc71154ccda838b543d817)
7. **Blind users cannot easily check an AI's claim, and tools do not show confidence.** Alharbi et al. (ASSETS 2024) interviewed 26 blind users of AI visual assistants: they verify by testing in familiar places, using other senses, asking sighted people and switching apps. Commercial tools show no confidence ratings. [Paper](https://arxiv.org/abs/2408.06546)
8. **Assistants that assume sight lose trust.** In a 2025 study of live video assistance, trust dropped when the assistant asked users to check something visually. [Paper](https://arxiv.org/abs/2508.03651)
9. **Bad framing is common.** Blind users often capture blurry or partial subjects because they cannot check the frame. [VizWiz abstract](https://vizwiz.cs.colorado.edu/VizWiz_workshop/abstracts/agarwal_2024_vizwiz_CVPR.pdf)
10. **Mix fast and slow models.** WorldScribe (UIST 2024 best paper) uses a fast detector for things that pass quickly and a large model for detail. [Paper](https://arxiv.org/abs/2408.06627)

## Design rules we took

| Rule | From | In the prototype |
|---|---|---|
| Sound for continuous direction, speech for one-off answers | 1, 2, 4 | A question gets one spoken sentence. Following a door is a ping, not talk. |
| Short, sparse, quiet pings; never a continuous tone while walking | 5, 6, Soundscape | One soft ping every 0.5 to 1.4 s, volume set by the user. The glasses' open-ear speakers leave the ears free. |
| At most three sound dimensions | 6 | Left/right position, ping rate (how large the target looks), and a different sound when it is straight ahead. |
| Generous "straight ahead" zone | 3 | The centre zone is wide, so the user does not hunt left and right. |
| Say how sure it is | 7 | The model reports sure or unsure. Unsure answers start with "Possibly" and use a duller ping. |
| Never ask the user to look | 8 | Stated in the model's instructions. Directions are relative to where the head points. |
| Tell the user how to aim | 9 | If the thing is cut off or missing, the answer says which way to turn. |
| Cloud model seldom, on-device loop always | 10, Soundscape's server cost | Claude reads a frame every few seconds; tracking and sound run in the browser every frame. |
| Not a mobility aid | Envision, the Meta reviewer | It points at doors and buttons. It does not detect obstacles, steps or traffic, and says so. A cane or guide dog stays in charge. |
| Hands free, no special hardware | Apple, VizLens | Camera at eye level, both hands free, ordinary glasses. |

## What we could not settle

- Whether a quiet ping stays audible in a metro station, and whether it is still annoying after ten minutes. Needs real users.
- How well stereo left/right works on the glasses' speakers. Research used head-tracked 3D audio on headphones.
- Any of this with blind testers. Finding 5 says blindfolded teammates are not a substitute.
