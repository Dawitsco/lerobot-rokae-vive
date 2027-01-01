# Upstream attribution and source provenance

Integration source is based on https://github.com/KyonWan/lerobot_rokae,
commit `b1fdd2e0893fdf31b6d71d86b9ed5c4356d07e51`, with the locally developed
Vive/libsurvive backend, Orbbec adapter, recording hooks and offline tests.
Upstream LICENSE, NOTICE and file-level notices are retained.

Dependency licenses remain in their submodules. Native Rokae SDK binaries,
Orbbec SDK wheels, recordings and local robot models are not vendored by this
integration repository. Obtain them through the corresponding vendor/upstream
channels. A submodule pointer does not relicense its contents.

The previous machine-specific server configuration and custom robot model are
not public examples. Follow docs/rokae_setup.md to supply your own model and
network configuration. HIL-SERL intervention-server integration is planned;
it is not implemented in this release.
