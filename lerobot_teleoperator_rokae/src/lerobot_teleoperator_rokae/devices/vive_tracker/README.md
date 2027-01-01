# Vive tracker backend

Uses libsurvive's `survive-cli` POSE stream; no Pico SDK is needed for Vive.
See the repository's [Vive installation guide](../../../../../docs/vive_tracker_setup.md)
and [recording guide](../../../../../docs/recording.md).
WM0/WM1 and dual-arm modes are supported. Gripper commands are disabled.
The public examples disable homing; their zero home poses are placeholders.
