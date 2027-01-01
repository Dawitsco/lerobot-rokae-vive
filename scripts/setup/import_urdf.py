#!/usr/bin/env python3
"""Install another user-supplied Rokae URDF, optionally with its ROS description package."""
import argparse
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from install_robot_models import MODEL_TARGET, collect_tree, install_files, validate_urdf


def normalize_urdf(data, model):
    model = model.strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', model):
        raise ValueError('Model must contain letters, digits, underscore, dot or hyphen')
    model = model.replace('.', '')  # Same normalization as wrapper robotInfo.type lookup.
    root = ET.fromstring(data, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    if any(link.get('name') == 'flan_link' for link in root.findall('link')):
        normalized = model + '_flan_link'
        for link in root.findall('link'):
            if link.get('name') == 'flan_link':
                link.set('name', normalized)
        for joint in root.findall('joint'):
            for relation in ('parent', 'child'):
                element = joint.find(relation)
                if element is not None and element.get('link') == 'flan_link':
                    element.set('link', normalized)
        # Preserve other names, joint axes, limits, transforms and inertial values.
        data = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    validate_urdf(data)
    return Path(model + '.urdf'), data


def prepare_import(source, model, package_dir=None):
    name, data = normalize_urdf(Path(source).read_bytes(), model)
    files = {name: data}
    if package_dir is not None:
        package_dir = Path(package_dir)
        package_name = ET.parse(package_dir / 'package.xml').getroot().findtext('name')
        if not package_name or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', package_name):
            raise ValueError('Description package.xml must contain a valid package name')
        files.update(collect_tree(package_dir, prefix=Path(package_name)))
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--model', required=True, help='Exact model reported by robotInfo.type')
    parser.add_argument('--package-dir', type=Path, help='Optional ROS description folder containing package.xml and meshes')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        files = prepare_import(args.source, args.model, args.package_dir)
        added, unchanged = install_files(files, MODEL_TARGET, dry_run=args.dry_run)
    except (ValueError, OSError, ET.ParseError) as error:
        parser.exit(1, f'{error}\n')
    print(f'{"Would install" if args.dry_run else "Installed"} {added} model files; {unchanged} unchanged.')
    if args.package_dir is None:
        print('Kinematic URDF only; supply --package-dir when visualization needs package:// mesh assets.')


if __name__ == '__main__':
    main()
