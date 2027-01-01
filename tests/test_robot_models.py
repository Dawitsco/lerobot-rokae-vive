"""Model packaging checks using temporary directories; no robot connections."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts/setup'))
from install_robot_models import collect_tree, install_bundled, install_files, validate_urdf
from import_urdf import normalize_urdf, prepare_import

MODEL = 'AR5-5_08R-W4C5C7-ZY2'
PACKAGE = 'AR5-5_0.8R-W4C5C7-ZY2_description'
ASSETS = ROOT / 'assets/robot_models/rokae_urdf'
SIMPLE = b'<robot name="sample"><link name="base"/><link name="flan_link"/><joint name="mount" type="fixed"><parent link="base"/><child link="flan_link"/><origin xyz="0 0 0.1" rpy="0 0 0"/></joint></robot>'


class ModelFilesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.target = self.root / 'installed'
        self.target.mkdir()

    def test_bundled_install_dry_run_and_repeat_preserve_exact_bytes(self):
        files = collect_tree(ASSETS)
        self.assertEqual(install_bundled(ASSETS, self.target, dry_run=True), (len(files), 0))
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertEqual(install_bundled(ASSETS, self.target), (len(files), 0))
        before = {path: (self.target / path).stat().st_mtime_ns for path in files}
        self.assertEqual(install_bundled(ASSETS, self.target), (0, len(files)))
        for path, data in files.items():
            self.assertEqual((self.target / path).read_bytes(), data)
            self.assertEqual((self.target / path).stat().st_mtime_ns, before[path])

    def test_conflict_is_reported_before_any_file_is_written(self):
        (self.target / 'z.txt').write_text('custom local file')
        with self.assertRaisesRegex(FileExistsError, 'Existing file differs'):
            install_files({Path('a.txt'): b'new', Path('z.txt'): b'bundled'}, self.target)
        self.assertFalse((self.target / 'a.txt').exists())
        self.assertEqual((self.target / 'z.txt').read_text(), 'custom local file')

    def test_missing_wrapper_and_invalid_sources_are_not_created(self):
        with self.assertRaisesRegex(ValueError, 'submodule'):
            install_bundled(ASSETS, self.root / 'missing_wrapper')
        self.assertFalse((self.root / 'missing_wrapper').exists())
        bad = self.root / 'bad'
        bad.mkdir()
        (bad / 'BAD.urdf').write_text('<robot>')
        with self.assertRaises(ET.ParseError):
            install_bundled(bad, self.target)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_parent_conflict_and_escaping_destination_are_rejected(self):
        (self.target / 'package').write_bytes(b'existing')
        with self.assertRaises(FileExistsError):
            install_files({Path('first.txt'): b'new', Path('package/model.urdf'): SIMPLE}, self.target)
        self.assertFalse((self.target / 'first.txt').exists())
        with self.assertRaises(ValueError):
            install_files({Path('../escape'): b'new'}, self.target)

    def test_symlink_assets_are_rejected(self):
        package = self.root / 'package'
        package.mkdir()
        (package / 'link').symlink_to(self.root / 'missing')
        with self.assertRaisesRegex(ValueError, 'symlink'):
            collect_tree(package)

    def test_model_normalization_preserves_joint_geometry(self):
        path, data = normalize_urdf(SIMPLE, 'AR5-5_0.8R-TEST')
        self.assertEqual(path.name, 'AR5-5_08R-TEST.urdf')
        root = ET.fromstring(data)
        self.assertEqual(root.find('joint').attrib, {'name': 'mount', 'type': 'fixed'})
        self.assertEqual(root.find('joint/origin').attrib, {'xyz': '0 0 0.1', 'rpy': '0 0 0'})
        self.assertEqual(root.find('joint/child').get('link'), 'AR5-5_08R-TEST_flan_link')
        self.assertEqual(validate_urdf(data), 'AR5-5_08R-TEST_flan_link')
        self.assertEqual(normalize_urdf(data, 'AR5-5_0.8R-TEST'), (path, data))
        with self.assertRaises(ValueError):
            normalize_urdf(SIMPLE, '../outside')

    def test_wrapper_end_effector_priority_and_validation(self):
        data = b'<robot name="r"><link name="r_tcp"/><link name="r_flan_link"/></robot>'
        self.assertEqual(validate_urdf(data), 'r_tcp')
        for data in (
            b'<robot><link name="a_tcp"/><link name="b_tcp"/></robot>',
            b'<robot><link name="r_flange_link"/></robot>',
            b'<robot><link name="r_tcp"/><link name="r_tcp"/></robot>',
            b'<robot><link name="r_tcp"/><joint name="bad"><parent link="missing"/><child link="r_tcp"/></joint></robot>',
            b'<robot><link name="r_tcp"/><origin xyz="${length} 0 0"/></robot>',
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                validate_urdf(data)

    def test_import_with_description_package_is_idempotent(self):
        source = self.root / 'source.urdf'
        source.write_bytes(SIMPLE)
        package = self.root / 'folder_name_differs'
        package.mkdir()
        (package / 'package.xml').write_text('<package><name>vendor_description</name></package>')
        (package / 'mesh.stl').write_bytes(b'sample mesh payload')
        files = prepare_import(source, 'TEST', package)
        self.assertEqual(install_files(files, self.target), (3, 0))
        self.assertEqual(install_files(prepare_import(source, 'TEST', package), self.target), (0, 3))
        self.assertEqual((self.target / 'vendor_description/mesh.stl').read_bytes(), b'sample mesh payload')
        self.assertEqual(source.read_bytes(), SIMPLE)

    def test_all_bundled_mesh_references_resolve(self):
        root = ET.parse(ASSETS / (MODEL + '.urdf')).getroot()
        references = {m.get('filename') for m in root.iter('mesh')}
        self.assertEqual(len(references), 8)
        for uri in references:
            self.assertTrue(uri.startswith('package://'))
            self.assertTrue((ASSETS / uri.removeprefix('package://')).is_file())
        self.assertEqual(ET.parse(ASSETS / PACKAGE / 'package.xml').getroot().findtext('license'), 'BSD')

    def test_model_only_renames_flange_compared_with_original(self):
        original = ET.parse(ASSETS / PACKAGE / 'urdf/AR5-5_0.8R-W4C5C7-ZY2.urdf').getroot()
        bundled = ET.parse(ASSETS / (MODEL + '.urdf')).getroot()
        for element in original.iter():
            for key in ('name', 'link'):
                if element.get(key) == 'flan_link':
                    element.set(key, MODEL + '_flan_link')
        self.assertEqual(ET.tostring(original), ET.tostring(bundled))

    def test_pinocchio_loads_seven_joints_and_both_mesh_geometries(self):
        import pinocchio as pin
        path = str(ASSETS / (MODEL + '.urdf'))
        model = pin.buildModelFromUrdf(path)
        self.assertEqual((model.nq, model.nv), (7, 7))
        self.assertTrue(model.existFrame(MODEL + '_flan_link'))
        for kind in (pin.GeometryType.VISUAL, pin.GeometryType.COLLISION):
            geometry = pin.buildGeomFromUrdf(model, path, kind, package_dirs=[str(ASSETS)])
            self.assertEqual(geometry.ngeoms, 8)

    def test_setup_installs_models_last_and_stops_after_package_failure(self):
        binary = self.root / 'bin'
        binary.mkdir()
        fake = binary / 'python'
        fake.write_text(f'#!{sys.executable}\n' + """import os, sys
with open(os.environ['MODEL_TEST_CALLS'], 'a') as output:
    output.write(' '.join(sys.argv[1:]) + '\\n')
if os.environ.get('MODEL_TEST_FAIL') and sys.argv[1:3] == ['-m', 'pip']:
    sys.exit(1)
""")
        fake.chmod(0o755)
        for fail in ('', '1'):
            log = self.root / ('calls' + fail)
            environment = dict(os.environ, PATH=str(binary) + os.pathsep + os.environ['PATH'],
                               MODEL_TEST_CALLS=str(log), MODEL_TEST_FAIL=fail)
            result = subprocess.run(['bash', str(ROOT / 'scripts/setup/install.sh')], env=environment,
                                    capture_output=True, text=True)
            calls = log.read_text().splitlines()
            if fail:
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('scripts/setup/install_robot_models.py', calls)
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls[-1], 'scripts/setup/install_robot_models.py')
