#!/usr/bin/env python3
"""Install a user-supplied kinematic URDF locally; do not redistribute vendor assets."""
import argparse
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source", type=Path)
parser.add_argument("--model", required=True, help="Robot-reported model, e.g. AR5-5_08R-W4C5C7-ZY2")
args = parser.parse_args()
if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.model):
    parser.error("model must contain only letters, digits, underscore, dot or hyphen")
model = args.model.replace('.', '')
tree = ET.parse(args.source)
root = tree.getroot()
if root.tag != 'robot':
    parser.error('expected a robot URDF')
links = [link.attrib['name'] for link in root.findall('link')]
if 'flan_link' in links:
    for element in root.iter():
        for key in ('name', 'link'):
            if element.attrib.get(key) == 'flan_link':
                element.set(key, model + '_flan_link')
if not any(link.attrib['name'].endswith(('_flan_link', '_flange_link')) for link in root.findall('link')):
    parser.error('expected a flange link; verify the model with the wrapper URDF loader')
target = ROOT / 'rokae_python_wrapper/src/rokae_python_wrapper/rokae_kinematics/rokae_urdf' / (model + '.urdf')
if target.exists():
    parser.error(f'{target} already exists; refusing to overwrite')
tree.write(target, encoding='utf-8', xml_declaration=True)
print(f'Installed kinematic model: {target}')
print('Mesh files are not copied. This model is local to the dependency checkout; do not commit without redistribution rights.')
