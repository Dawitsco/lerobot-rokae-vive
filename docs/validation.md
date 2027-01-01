**English** | [简体中文](zh-CN/validation.md)

# Packaging validation

The recorder patch was checked against the downloaded public LeRobot v0.4.4
commit and reproduces the existing recorder source byte-for-byte. Source commits
for the wrapper and libsurvive were confirmed against public GitHub HEADs.

Validation uses the existing Python 3.11 software dependencies, with imports
redirected to this independent source checkout. It does not reinstall packages
into the working environment, start SDK servers, open cameras or move a robot.
Validation results (2027-01-01):

- 89 offline tests passed, including fake IPC gateways, single/dual IK pipelines,
  home unit conversion, recording lifecycle and camera preview behavior.
- A fresh recursive clone from local Git object caches resolved all three public
  pinned commits. Applying the patches twice succeeded idempotently.
- Five local distributions installed editably into a disposable Python 3.11 venv
  with existing dependencies inherited; the working conda environment was untouched.
- Both public recording YAMLs parsed after installed-plugin discovery; all three
  camera objects were created without opening hardware.
- Main Python files compile, shell scripts pass bash syntax checks, and local
  documentation links resolve. No recorded datasets, SDK wheels, machine camera
  serials or user home paths are included in the staged main repository.

The recursive clone check used local object caches, not a full fresh GitHub LFS
transfer. At the time of this packaging check, only a temporary validation repository had
been committed; the upload folder was staged on main for the user's initial commit
and remote selection.

A fresh conda dependency resolution/install, libsurvive compilation, vendor SDK
binary loading and physical camera/robot operation still require validation on
the target workstation. Environment specifications are not a complete lockfile.

## Bundled robot model update

The expanded suite passed 101 offline tests. The 12 added checks cover repeatable
installation, dry runs, conflict preservation, setup ordering, importing another
model/package, URDF normalization and complete mesh resolution. Pinocchio loaded
the bundled model with 7 configuration/velocity dimensions and all eight visual
and collision mesh objects. The original and adapted URDFs differ only in the
flange identifier. Both decimal and normalized robot model names resolve in the
wrapper. No robot motion or hardware connection was used for these checks.
