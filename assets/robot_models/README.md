# Bundled Rokae robot model

`rokae_urdf/AR5-5_08R-W4C5C7-ZY2.urdf` is the exact wrapper entry file used in the
existing teleoperation setup. The original `AR5-5_0.8R-W4C5C7-ZY2_description`
package is included alongside it, including its eight STL meshes, package.xml,
original URDF, materials and launch files (approximately 15.6 MB total).

The wrapper entry renames only the original `flan_link` identifier to
`AR5-5_08R-W4C5C7-ZY2_flan_link`. Joint geometry, transforms, limits and inertia
are unchanged. The manufacturer package uses `0.8R`; the wrapper lookup removes
dots from robotInfo.type and uses `08R`. No tool offset or mounting correction is
baked into this model.

Source: the user-supplied Rokae description package previously imported into the
working wrapper. Its package.xml declares **BSD** and identifies the upstream
maintainer. That metadata and the supplied files are preserved; the package did
not include a standalone license text. These assets are not relicensed under the
integration repository's Apache license.

The versioned source stays in this main repository. Setup copies it into the
wrapper submodule; repeated setup skips identical files and refuses conflicting
files. See [robot models](../../docs/robot_models.md) for installation and adding
other models. No Git LFS is required for these files; the largest mesh is under
5 MB. Future models may need a different storage strategy if individual assets
exceed GitHub's normal file-size limits.
