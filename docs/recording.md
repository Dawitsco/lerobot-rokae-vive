**English** | [简体中文](zh-CN/recording.md)

# Recording

Start the robot server, calibrate the tracker and verify camera profiles first.
Then from the repository root in the recording environment:

```bash
source scripts/env.sh
cp config/record/single_vive_example.yaml config/record/single_vive.local.yaml
```

Edit the local copy: camera serials/profiles, tracker mode/alignment, server
endpoint and task text. Set `robot.cameras: {}` and `display_cameras: false` if
cameras are not ready. Keep initialization disabled until a real home pose has
been measured and validated; the public zero poses must never be used for homing.

```bash
./scripts/check_connections.sh --mode wm0
./scripts/record/rokae_record.sh \
  --config_path=config/record/single_vive.local.yaml \
  --dataset.root="./datasets/vive_$(date +%Y%m%d_%H%M%S)"
```

Recording moves the robot. The reference is captured at the current pose when
initialization is disabled; a new reference is established at episode boundaries.
Gripper control remains disabled. Robot mode is joint_position because
SolveArmProcessor converts Cartesian tracker motion into joint targets.

`dataset.num_episodes: 0` means unlimited episodes until stopped; positive values
cap the run. Episode duration and reset intervals still apply. Override with
`--dataset.num_episodes=1 --dataset.episode_time_s=15` for a bounded trial.
The recorder prints green START RECORDING after readiness/initialization.

## Keyboard controls

| Input | Effect |
| --- | --- |
| Escape | Stop recording; cancel initialization if active |
| Right arrow | End current episode or reset interval |
| Left arrow | Discard/re-record current episode |
| Ctrl+C in terminal | Interrupt and perform cleanup; partial episode may not be saved |
| Esc/q or window close in camera preview | Request session stop before the next action |

Global keyboard controls require a functioning desktop listener. Camera-window
controls require focus and GUI events to be processed; they may pause during
blocking encoding. These controls do not replace the hardware emergency stop.
The robot is stopped before episode saving on a stop request and before blocking
shutdown finalization. Hardware shutdown dynamics have not been certified by
mock-based software tests.

Camera windows remain available during reset intervals and are cleaned up on
exit. Disable them with `--display_cameras=false` if they affect loop timing.
Logs warn when the loop runs slower than dataset.fps. Use an unused dataset root
for a new run; use resume only for a compatible existing dataset.

For two arms, copy `dual_vive_example.yaml`, configure both robot endpoints and
mounting transforms, and verify both trackers before running. Dual-arm pipeline
behavior has offline test coverage; validate your actual paired hardware setup.
