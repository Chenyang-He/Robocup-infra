# Robot microphone and LAN ASR repair

The current XFM-DP microphone has USB identity `2207:0001`, serial
`1c00142575854692090`. The previous sound rules and resolver expected
`bc00144082118722410`, so microphone aliases were absent and device provisioning
skipped capture. `/dev/wheeltec_mic` is a control serial port, not ALSA audio.

`99-nankai-robot-devices.rules` and `robot_audio_devices.py` now select the
observed microphone. The Dockerfile includes `alsa-utils` in the full toolchain
and an optional `audio-runtime` layer on V10. Build the layer without replacing
the shared container:

```bash
cd /srv/dev-workspace/infra
docker build --network=host --target audio-runtime \
  -t nku/robot-dev:jp6.2-humble-isaac3.2-piper-v11-audio - < Dockerfile
```

On 2026-10-02 the audio image was built and inspected as
`sha256:b3881cd89338e3352aacfcf8b768d8f5129a57d57a04b2ab057f76da067a099d`.
Package comparison against V10 showed only three additions: `alsa-utils`,
`libatopology2:arm64`, `libfftw3-single3:arm64`; existing package versions were
unchanged. A disposable container passed a one-second 16 kHz mono capture and
Humble rclpy import using account 1007 plus supplementary host audio group 29.
This does not certify the shared container's final device permissions.
The 35 device/mode unit tests passed. Following administrator desktop
authorization, host sound rules were applied and microphone aliases verified.
The shared container was migrated to V11 after the camera/tracking applications
had exited. In the actual shared container, the normal wangshaobo account
(devteam membership, no extra audio group) passed the one-second capture and
device permission checks. LAN Qwen3-ASR health remained ready.

The ALSA microphone-only launch is running with microphone and industrial
diagnostics ready. The audio topic has one microphone publisher and one ASR
subscriber, both BEST_EFFORT. `SetCapture(enabled=false)` returned success and
microphone health reported `capture stopped`. The user deferred the spoken
recognition test; no Transcribe goal was sent during this repair. Actual
transcription, live-frame continuity, and partial output remain unverified.

Apply the host sound rules from an administrator's terminal. First inspect
`diff -u /etc/udev/rules.d/99-nankai-robot-devices.rules
/srv/dev-workspace/infra/99-nankai-robot-devices.rules`: the intended difference
is only the two microphone serial matches. Back up the installed rules before
installing. Trigger sound events only; do not run unrelated CAN/network setup.

```bash
cd /srv/dev-workspace/infra
sudo cp -p /etc/udev/rules.d/99-nankai-robot-devices.rules \
  /etc/udev/rules.d/99-nankai-robot-devices.rules.before-asr.bak
sudo install -m 0644 99-nankai-robot-devices.rules \
  /etc/udev/rules.d/99-nankai-robot-devices.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --action=change --subsystem-match=sound
sudo udevadm settle
ls -l /dev/robot/audio/mic_control /dev/robot/audio/mic_capture
python3 robot_audio_devices.py
```

After the aliases and normal-user permissions are verified, generate the robot
device plan using `ROBOT_DEV_VERIFY_USER=wangshaobo ./robot-dev-start plan --mode
robot`. This does not replace the container. Set only
`services.robot-dev.image` in that generated JSON to
`nku/robot-dev:jp6.2-humble-isaac3.2-piper-v11-audio`, and validate with
`docker compose --project-name infra -f <generated-config> config --quiet`.
Check that microphone control/capture devices are present, the existing
devices/mounts/runtime settings are retained, and no application startup was
added.

Coordinate interruption of current camera/tracking and other workloads before
applying `docker compose --project-name infra -f <generated-config> up -d
--force-recreate robot-dev`. Record and verify the new image ID before the
switch. Preserve a copy of the pre-migration configuration for rollback.
`robot-dev-start up` preserves the running image, so it alone does not migrate
to V11. Rollback also requires coordinating a shared-container interruption.

Prepared and Compose-validated configurations are stored outside this repo:

- `/srv/dev-workspace/tmp/lan-asr-wheeltec-20261002/robot-dev.audio.compose.json`
- `/srv/dev-workspace/tmp/lan-asr-wheeltec-20261002/robot-dev.before-audio.compose.json`

These were derived from the running container with its existing device list
retained. The only differences between them are the image and two identified
microphone devices. The ordinary robot plan reported the D405 unavailable;
the prepared audio migration retains the existing camera mappings to avoid
changing camera provisioning during this repair. Refresh and revalidate the
configuration if hardware or the running container changes before migration.
Before migration, verify both microphone aliases resolve to the planned
devices and that the normal developer account can read/write them. Do not
apply a plan merely because Compose validation passed.

Verify in the replacement container, as the normal developer account:
`command -v arecord`, `arecord -l`, access to both microphone device nodes, and
a bounded 16 kHz mono capture from `plughw:CARD=XFMDPV0018,DEV=0`. Stop the
capture probe before starting the microphone node.

The repository-external role YAML is
`/srv/dev-workspace/local-config/robocup/industrial_pc.alsa.yaml`. It copies the
industrial role parameters and sets `audio.backend: alsa`,
`audio.device: plughw:CARD=XFMDPV0018,DEV=0`, 16 kHz mono, 20 ms frames.

Run the microphone-only role from the project container environment:

```bash
cd /srv/dev-workspace/repos/wangshaobo/NankaiRoboCup2026
./scripts/dev.sh bash -lc '
  source /opt/ros/humble/setup.bash &&
  source install/ai-industrial/setup.bash &&
  source /srv/dev-workspace/local-config/robocup/network.env &&
  ros2 launch robocup_ai_bringup industrial_pc.launch.py \
    robot_namespace:=/robot1 enable_microphone:=true \
    enable_speaker:=false enable_orchestrator:=false \
    role_config:=/srv/dev-workspace/local-config/robocup/industrial_pc.alsa.yaml \
    release_id:=dev git_commit:="$(git rev-parse HEAD)"
'
```

Then follow the project's `docs/ai/lan-asr-llm.md`: check ASR/microphone health,
send a fresh Transcribe goal, wait for acceptance and the first feedback, start
SetCapture with the same ID, speak, stop capture, and inspect final status,
text and error code. Health alone does not verify the microphone device: it
opens when capture starts. Always stop capture after the test, including errors
and cancellation. This workflow verifies final transcription; partial output
and recognition accuracy require separate evidence.
