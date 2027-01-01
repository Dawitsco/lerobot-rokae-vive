**English** | [简体中文](zh-CN/robot_models.md)

# Installing Rokae URDF models

## Bundled AR5-5_08R-W4C5C7-ZY2

The robot model used in our Vive teleoperation setup is now versioned in:

```text
assets/robot_models/rokae_urdf/
├── AR5-5_08R-W4C5C7-ZY2.urdf              # Wrapper-ready entry
├── AR5-5_08R-W4C5C7-ZY2.md               # Model provenance
└── AR5-5_0.8R-W4C5C7-ZY2_description/    # Original package + eight meshes
```

`./scripts/setup/install.sh` copies these files as its last installation step,
after all Python packages install successfully. The source assets stay in the
main repository, so another recursive clone receives them too. The destination is:

```text
rokae_python_wrapper/src/rokae_python_wrapper/rokae_kinematics/rokae_urdf/
```

Existing installations can install just the model without reinstalling Python
packages or starting hardware. Run from the repository root:

```bash
python scripts/setup/install_robot_models.py --dry-run
python scripts/setup/install_robot_models.py
```

Identical destination files are skipped. A conflicting file stops installation
before any model file is copied. Back up your local file and compare it with the
bundled source before resolving a conflict; there is no automatic overwrite flag.
A missing wrapper submodule produces an error: initialize it with
`git submodule update --init --recursive` first.

The wrapper matches the model reported by `robotInfo.type` automatically.
`AR5-5_0.8R-W4C5C7-ZY2` and `AR5-5_08R-W4C5C7-ZY2` resolve to the same entry.
Verify lookup without connecting to the robot:

```bash
source scripts/env.sh
python - <<'CHECK'
from rokae_python_wrapper.rokae_kinematics.urdf_presets import resolve_arm_kinematics
print(resolve_arm_kinematics('AR5-5_08R-W4C5C7-ZY2'))
CHECK
```

Meshes retain their `package://` paths. Visualization tools should use the wrapper's
`rokae_urdf` directory as a package search root. The installed ROS description
package folder must retain its package.xml name. Pink IK itself only needs the
kinematic URDF, not ROS or mesh loading. Setup does not choose robot endpoints,
enable homing, alter joint geometry or change tool/mounting transforms.

## Import another Rokae model locally

1. Obtain the correct model for your arm from Rokae. Confirm the exact robotInfo.type
   and joint count; a similar model name is not sufficient.
2. Use a concrete `.urdf` file. If the vendor supplies xacro, expand it to URDF with
   the vendor/ROS tools first; this importer does not expand xacro.
3. Import it using the robot-reported model name:

```bash
python scripts/setup/import_urdf.py /path/to/model.urdf \
  --model YOUR_ROBOT_MODEL --dry-run
python scripts/setup/import_urdf.py /path/to/model.urdf \
  --model YOUR_ROBOT_MODEL
```

To install a complete mesh/description package alongside the kinematic entry:

```bash
python scripts/setup/import_urdf.py /path/to/description/urdf/model.urdf \
  --model YOUR_ROBOT_MODEL --package-dir /path/to/description
```

`--package-dir` must contain the original package.xml and its referenced assets.
The folder is copied under the package name declared by package.xml, preserving
relative mesh paths. Only this supplied package is copied; external package://
references require their own packages. Source symlinks are rejected; provide a
self-contained directory of regular files. Omit build outputs and unrelated data.

The importer removes dots from the destination model filename to match wrapper
lookup. It normalizes a bare `flan_link` to `<model>_flan_link`, updating joint link
references. A model already having a unique `*_tcp` or `*_flan_link` is preserved.
The wrapper prioritizes `*_tcp`; ambiguous endpoint names are rejected. Other link
naming requires you to identify and name the actual intended end-effector correctly.
No joint axes, limits, inertias or numeric transforms are changed by the importer.

Both import and bundled installation are repeatable and refuse to overwrite a
different destination file. URDF parsing and model lookup are software checks;
validate joint ordering, forward kinematics, tool definition and physical frame
agreement before commanding your arm. Recorded homes must match that setup.

## Include another model in future repository setups

Local imports alone do not travel with the main repository: they live inside the
wrapper checkout. To bundle an additional model for others, copy the normalized
entry created above into `assets/robot_models/rokae_urdf/`. If meshes are needed,
copy its installed description package directory alongside that entry. Preserve
manufacturer notices and include a provenance note, using only files you can
redistribute. Commit the asset files in the main repository, not the installed
copies in the wrapper.

The bundled installer discovers every top-level `.urdf` in this asset directory
and copies the entire curated tree. No Python-code or wrapper-commit change is
needed when adding another entry. Validate with:

```bash
python scripts/setup/install_robot_models.py --dry-run
./scripts/test_offline.sh
```

The wrapper submodule can appear dirty because of installed untracked models;
that does not mean its pinned commit needs changing. Keep model source changes
under `assets/robot_models`, then commit and push those main-repository changes.
