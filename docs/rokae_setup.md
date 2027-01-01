# Rokae server and robot model

The server owns hardware access; the recording process uses its ZMQ interface.
Start them in separate terminals/environments. The vendor SDK included/referenced
by the pinned wrapper uses Python 3.10; the recording environment uses Python 3.11.

## Server environment

From the main repository root:

```bash
conda env create -f environment-server.yml
conda activate rokae-server
python -m pip install -e ./rokae_python_wrapper
git -C rokae_python_wrapper lfs install --local
git -C rokae_python_wrapper lfs pull
```

Follow the wrapper's README for native SDK dependencies, realtime configuration
and network setup. If the required binary is unavailable through LFS, obtain the
matching xCoreSDK binary and libraries from Rokae for your OS/architecture/Python
ABI; do not rename a cp310 binary to cp311. Server installation is separate from
the client metadata patch and remains Python 3.10.

Copy and edit the server example in the MAIN repository:

```bash
cp config/server/single.example.yaml config/server/single.local.yaml
```

Set robot_ip, host_ip, joint_num, measured payload/tool transforms, appropriate
CPU affinity, joint coupling settings and a validated reset_joint_pos in degrees.
The sample addresses and zero reset joint angles are placeholders, not a valid
robot setup. `end_effector.type: none` leaves gripper control disabled. Choose IPC
for same-host processes (default port 5556) or configure the wrapper/client TCP
endpoints consistently for separate hosts. IPC paths cannot cross machines.

Start from the main root, preserving an absolute config path because the wrapper
launcher changes directory:

```bash
./rokae_python_wrapper/scripts/rokae_run.sh --config "$PWD/config/server/single.local.yaml"
```

For two robots, adapt the wrapper's `config/server/dual.example.yaml` in an ignored
local copy. Match both endpoints with `config/record/dual_vive_example.yaml`.

## Model and coordinate conventions

The 7-axis IK path needs a URDF matching the exact robot-reported model. The user's
`AR5-5_08R-W4C5C7-ZY2` model was supplied separately and is not in the public wrapper
commit. Obtain the matching URDF from Rokae, then install the kinematic model:

```bash
python scripts/setup/import_urdf.py /path/to/your/model.urdf \
  --model AR5-5_08R-W4C5C7-ZY2
```

This copies a parsed URDF into the wrapper's model directory and, where needed,
renames `flan_link` to the model-qualified flange name. It refuses overwrites.
Mesh assets are not imported: the Pink kinematic loader does not need them;
visualization/collision tools need the original model package and mesh paths.
This does not establish agreement with the physical robot. Keep local models
out of dependency commits unless you have redistribution rights.

Cartesian robot feedback is xyz meters + extrinsic xyz Euler radians in robot
base coordinates. Configured home poses use xyz millimeters + extrinsic xyz Euler
degrees and are converted before IK. Tracker orientation is quaternion wxyz;
teleoperation rotational actions use rotation vectors in radians.

Robot mounting affects the world-to-base and tracker-frame alignment. Keep the
URDF joint geometry consistent with the manufacturer and configure frame
transforms; do not rotate arbitrary URDF joint axes to reverse tracker movement.
The server tool definition must match the definition used when capturing home.

## Read-only checks

In the recording environment, from the main root:

```bash
source scripts/env.sh
./scripts/check_connections.sh --mode wm0 --robot-address ipc:///tmp/rokae_server_5556
```

This prints tracker poses, robot info and joint/Cartesian state. A running robot
server does not provide tracker poses: libsurvive separately needs USB access,
pairing, calibration and lighthouse visibility. The connection checker does not
send robot movement commands. Recording does; test frame alignment with controlled
small motions and the hardware emergency stop available.
