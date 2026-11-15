# Glasses dataset recordings

The iOS app records camera frames and IMU samples from the glasses for mapping and visual-inertial work. Press **Record dataset (video + IMU)** in the Luotsi panel after Start Session and Preview; press it again to stop.

## Layout (EuRoC MAV / ASL)

One folder per recording, `luotsi-<ISO time>/`:

| Path | Content |
|---|---|
| `cam0/video.mov` | the glasses' own HEVC stream, saved as it arrives without re-encoding; starts at the first keyframe |
| `cam0/data/<t_ns>.jpg` | one JPEG per frame (quality 0.9), decoded from the same stream |
| `cam0/data.csv` | `#timestamp [ns],filename` |
| `imu0/data.csv` | `#timestamp [ns],w_x,w_y,w_z [rad/s],a_x,a_y,a_z [m/s^2]` |
| `mag0/data.csv` | magnetometer, if the glasses send it |
| `orientation0/data.csv` | fused attitude quaternion `q_w,q_x,q_y,q_z`, if sent |
| `raw/cam0_times.csv` | phone receive time, SDK presentation time |
| `raw/imu0_times.csv` | phone receive time, the glasses' own IMU timestamp, source (`glasses`, `neural_band`, `unknown`) |
| `raw/video_frames.csv` | phone receive time and SDK time of each frame handed to `video.mov` |
| `phone/steps.csv` | the iPhone's pedometer: cumulative steps, distance and cadence since the start |
| `phone/barometer.csv` | the iPhone's barometer: pressure and relative altitude (a floor is about 3 to 4 m) |
| `meta.json` | image size, frame and sample counts, requested rates, notes |

ORB-SLAM3, VINS-Fusion, OpenVINS and Kalibr read this layout. Image-only models (MASt3R-SLAM, VGGT) can use `cam0/data/` as a frame folder.

## Recording a mapping walk

1. In the Luotsi panel, open Settings and turn on **Mapping walk: high resolution (720×1280)**. Stop and start the preview so it takes effect. Turn it off again for live guidance.
2. Walk the route **in both directions**. Place recognition depends on which way you face; a corridor seen only one way is hard to recognise when walking back.
3. **Move your head slowly** and pause briefly at turns and doors. Fast head turns blur the frames, and the pipeline can only keep a sharp frame if one exists.
4. Keep the phone in a pocket or hand on the body, not swinging in the hand, so the step count and pressure are clean.

## Clocks and limits

- The `phone/` files come from the iPhone, not the glasses. They use the same phone clock as the other files.

- `video.mov` is as raw as the SDK gives: the glasses compress the picture to HEVC before Bluetooth, so no uncompressed video exists on the phone. Its own timestamps start at 0; `raw/video_frames.csv` maps its frames to the phone clock.
- `imu0/` holds only samples from the glasses. Neural Band samples (Display glasses) are listed in `raw/imu0_times.csv` but kept out of the head-motion files.

- All timestamps in the EuRoC files are the phone's monotonic clock in nanoseconds when the sample reached the app. Camera and IMU share that clock, but it includes Bluetooth delay and jitter. `raw/` keeps the device timestamps for offline alignment.
- Requested rates: camera 15 fps at the stream's low resolution (Meta's guide: lower settings give sharper frames over Bluetooth), IMU 60 Hz. The SDK may deliver less.
- IMU access is experimental in the SDK. If the glasses do not offer it, the recording is video only and the panel says so.
- No calibration is included: camera intrinsics and camera-IMU extrinsics must be estimated, for example with Kalibr.

## Getting the files off the phone

- **Files app:** On My iPhone → Luotsi (shown as Camera Access) → `datasets`. Share or AirDrop the folder.
- **Mac with cable:** `xcrun devicectl device copy from --device <udid> --domain-type appDataContainer --domain-identifier com.bobthebuilders.fingertip --source Documents/datasets --destination ./datasets`
