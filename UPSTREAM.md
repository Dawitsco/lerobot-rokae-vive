# Upstream attribution and source provenance

Integration source is based on https://github.com/KyonWan/lerobot_rokae,
commit `b1fdd2e0893fdf31b6d71d86b9ed5c4356d07e51`, with the locally developed
Vive/libsurvive backend, Orbbec adapter, recording hooks and offline tests.
Upstream LICENSE, NOTICE and file-level notices are retained.

Dependency licenses remain in their submodules. Native Rokae SDK binaries,
Orbbec SDK wheels and recordings are not vendored by this
integration repository. Obtain them through the corresponding vendor/upstream
channels. A submodule pointer does not relicense its contents.

The supplied AR5-5_08R-W4C5C7-ZY2 URDF and original Rokae description package
are now bundled; its package.xml declares BSD. Original metadata and assets are
preserved. See assets/robot_models/README.md for provenance and license scope.
Machine-specific server configuration remains local. Follow docs/robot_models.md
to add models and docs/rokae_setup.md for network configuration. HIL-SERL intervention-server integration is planned;
it is not implemented in this release.
