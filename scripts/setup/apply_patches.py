#!/usr/bin/env python3
"""Verify pinned commits and apply integration patches idempotently, without hardware."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
PATCHES = {"lerobot": "lerobot-record.patch", "rokae_python_wrapper": "rokae-client-python311.patch"}

def run(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate without modifying source")
    args = parser.parse_args()
    lock = json.loads((ROOT / "dependencies.lock.json").read_text())
    pending = []
    for name, info in lock.items():
        repo = ROOT / name
        head = run(repo, "rev-parse", "HEAD")
        if head.returncode or head.stdout.strip() != info["commit"]:
            raise SystemExit(f"{name}: missing/wrong commit. Run git submodule update --init --recursive.")
        if name not in PATCHES:
            continue
        patch = str(ROOT / "patches" / PATCHES[name])
        if run(repo, "apply", "--reverse", "--check", patch).returncode == 0:
            print(f"{name}: patch already applied")
        elif run(repo, "apply", "--check", patch).returncode == 0:
            pending.append((repo, patch))
            print(f"{name}: patch can be applied")
        else:
            raise SystemExit(f"{name}: patch does not match; preserve and inspect your local edits.")
    if not args.check:
        for repo, patch in pending:
            result = run(repo, "apply", patch)
            if result.returncode:
                raise SystemExit(result.stderr)
            print(f"{repo.name}: applied")

if __name__ == "__main__":
    main()
