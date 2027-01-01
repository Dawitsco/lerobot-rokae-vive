# Upload this prepared repository to your GitHub

The prepared folder is a separate Git repository on branch `main`. Files are
staged for review; no initial commit, remote repository or push is created for
you. Replace YOUR_USERNAME and YOUR_REPO below with your choices.

## Review and create the first commit

Run these commands inside the prepared folder, not your working hardware repo:

```bash
git status --short
git diff --cached --stat
python scripts/setup/apply_patches.py --check
git ls-files --stage lerobot rokae_python_wrapper third_party/libsurvive
```

The last command must show mode `160000` for all three dependencies: these are
submodules, not uploaded source copies. Their URLs are public HTTPS addresses.
Local patches make the LeRobot and wrapper submodules appear modified after setup;
that is expected. Their base commit pointers remain pinned and the patches are
tracked in the main repository. Do not commit changes inside those dependencies
unless you intentionally maintain and publish your own fork.

Set your commit identity locally if it is not configured:

```bash
git config user.name "YOUR_NAME"
git config user.email "YOUR_GITHUB_COMMIT_EMAIL"
git add .
git commit -m "Add Rokae Vive teleoperation, Orbbec cameras and setup guides"
```

## Create and push (choose one method)

With GitHub CLI installed:

```bash
gh auth login
gh repo create YOUR_USERNAME/YOUR_REPO --private --source=. --remote=origin --push
```

Use `--public` instead if you want a public repository. Authentication is handled
by GitHub CLI; do not put tokens in scripts, remote URLs or configuration files.

Alternatively, create an EMPTY repository in the GitHub website. Do not initialize
it with a README, .gitignore or license, because those already exist locally:

```bash
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

Replace the clone URLs in README.md and docs/installation.md with your real URL,
then commit and push that documentation change. No wrapper or LeRobot fork is
needed for this initial layout: the public pins plus tracked patches are sufficient.

## Verify what other users receive

From a different directory:

```bash
git clone --recurse-submodules https://github.com/YOUR_USERNAME/YOUR_REPO.git verify-rokae
cd verify-rokae
python scripts/setup/apply_patches.py --check
python scripts/setup/apply_patches.py
```

Then follow the installation guide in a fresh conda environment. If Git LFS blobs
are unavailable, consult the wrapper/vendor SDK instructions; recording datasets
and vendor wheels are deliberately not part of the main Git repository.

For later updates, commit/push integration changes normally. To update a dependency,
select a reachable public commit, update its gitlink and dependencies.lock.json,
refresh/test patches, then commit those changes together. Never point the main
repository at an unpublished local dependency commit.
