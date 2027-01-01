#!/usr/bin/env python3
"""Copy bundled robot models into the wrapper after setup, preserving existing files."""
import argparse
from pathlib import Path
import os
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
MODEL_SOURCE = ROOT / 'assets/robot_models/rokae_urdf'
MODEL_TARGET = ROOT / 'rokae_python_wrapper/src/rokae_python_wrapper/rokae_kinematics/rokae_urdf'


def validate_urdf(data):
    root = ET.fromstring(data)
    if root.tag != 'robot':
        raise ValueError('Expected a robot URDF, not an unexpanded xacro')
    for element in root.iter():
        if str(element.tag).startswith('{http://www.ros.org/wiki/xacro}') or any(
            '${' in value or '$(' in value for value in element.attrib.values()
        ):
            raise ValueError('Expand xacro expressions before importing the URDF')
    links = [link.get('name') for link in root.findall('link')]
    if not links or any(not name for name in links) or len(set(links)) != len(links):
        raise ValueError('URDF needs uniquely named links')
    for joint in root.findall('joint'):
        for relation in ('parent', 'child'):
            element = joint.find(relation)
            if element is None or element.get('link') not in links:
                raise ValueError(f'Invalid {relation} link in joint {joint.get("name")}')
    # Match the pinned wrapper's urdf_presets.find_end_effector_frame priority.
    for suffix in ('_tcp', '_flan_link'):
        matches = [name for name in links if name.endswith(suffix)]
        if len(matches) > 1:
            raise ValueError(f'Ambiguous end-effector links for {suffix}: {matches}')
        if matches:
            return matches[0]
    raise ValueError('Expected one *_tcp or *_flan_link; bare flan_link can be normalized by import_urdf.py')


def collect_tree(source, prefix=Path()):
    source = Path(source)
    if not source.is_dir() or source.is_symlink():
        raise ValueError(f'Missing model directory or unsupported symlink: {source}')
    files = {}
    for path in sorted(source.rglob('*')):
        if path.is_symlink():
            raise ValueError(f'Model assets must be regular files, not symlinks: {path}')
        if path.is_file():
            files[prefix / path.relative_to(source)] = path.read_bytes()
    return files


def install_files(files, destination, *, dry_run=False):
    """Preflight every conflict; identical files are skipped and differing files never replaced."""
    destination = Path(destination)
    if not destination.is_dir():
        raise ValueError(f'Wrapper model directory is missing: {destination}. Initialize the submodule first.')
    missing, unchanged = [], 0
    for relative, data in files.items():
        relative = Path(relative)
        target = destination / relative
        if relative.is_absolute() or '..' in relative.parts or target.is_symlink():
            raise ValueError(f'Invalid model destination: {relative}')
        if not target.resolve().is_relative_to(destination.resolve()):
            raise ValueError(f'Model destination escapes the wrapper directory: {relative}')
        if target.exists():
            if not target.is_file() or target.read_bytes() != data:
                raise FileExistsError(f'Existing file differs: {target}. Back it up and resolve the conflict; nothing was replaced.')
            unchanged += 1
        else:
            # Catch a file where a package subdirectory is expected before writing anything.
            for parent in target.parents:
                if parent == destination:
                    break
                if parent.exists() and not parent.is_dir():
                    raise FileExistsError(f'Expected a directory: {parent}')
            missing.append((target, data))
    if not dry_run:
        for target, data in missing:
            target.parent.mkdir(parents=True, exist_ok=True)
            # Publish a complete file without ever replacing an existing destination.
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(data)
                temporary.chmod(0o644)
                os.link(temporary, target)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
    return len(missing), unchanged


def install_bundled(source=MODEL_SOURCE, destination=MODEL_TARGET, *, dry_run=False):
    files = collect_tree(source)
    entries = [path for path in files if len(path.parts) == 1 and path.suffix == '.urdf']
    if not entries:
        raise ValueError(f'No wrapper-ready URDFs found in {source}')
    for entry in entries:
        validate_urdf(files[entry])
    return install_files(files, destination, dry_run=dry_run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true', help='Validate and report without copying')
    args = parser.parse_args()
    try:
        added, unchanged = install_bundled(dry_run=args.dry_run)
    except (ValueError, OSError, ET.ParseError) as error:
        parser.exit(1, f'{error}\n')
    print(f'{"Would install" if args.dry_run else "Installed"} {added} model files; {unchanged} unchanged.')


if __name__ == '__main__':
    main()
