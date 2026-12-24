import gzip
import json
import os
import sys
import tempfile
import zipfile
from unittest import mock

from django.test import SimpleTestCase, override_settings

from gutils.archiver import pack_file, unpack_file

# Stands in for 7z and unrar: works as they do for these tests and writes its arguments to a log.
ARCHIVER = '''#!%s
import json, os, sys, zipfile
args = sys.argv[1:]
sys.stderr = open(os.devnull, 'w')
with open(os.environ['ARCHIVER_LOG'], 'w') as f:
    json.dump(args, f)
names = [a for a in args[1:] if not a.startswith('-')]
if args[0] == 'a':
    with zipfile.ZipFile(names[0], 'w') as z:
        z.write(names[1], os.path.basename(names[1]))
else:
    target = [a[2:] for a in args if a.startswith('-o')] or names[1:]
    with zipfile.ZipFile(names[0]) as z:
        for info in z.infolist():
            path = os.path.join(target[0], os.path.basename(info.filename))
            if info.external_attr >> 28 == 0xA:
                os.symlink(z.read(info).decode(), path)
            else:
                with open(path, 'wb') as f:
                    f.write(z.read(info))
print('Everything is Ok, All OK')
''' % sys.executable


@override_settings(GUTILS_ARCHIVER_NAME='7za')
class ArchiverTest(SimpleTestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = os.path.realpath(temp.name)
        for name in ('bin', 'work', 'target'):
            os.mkdir(self.path(name))
        for name in ('7z', '7za', 'unrar'):
            with open(self.path('bin', name), 'w') as f:
                f.write(ARCHIVER)
            os.chmod(self.path('bin', name), 0o755)
        env = mock.patch.dict(os.environ, PATH=self.path('bin') + os.pathsep + os.environ['PATH'],
                              ARCHIVER_LOG=self.path('log'))
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.path('work'))
        self.target = self.path('target')

    def path(self, *names):
        return os.path.join(self.root, *names)

    def read(self, path):
        with open(path) as f:
            return f.read()

    def zip(self, name, member='price.csv', link=None):
        with zipfile.ZipFile(name, 'w') as z:
            info = zipfile.ZipInfo(member)
            if link:
                info.create_system = 3
                info.external_attr = 0o120777 << 16
            z.writestr(info, link or 'data')
        return name

    # File names that a shell or an archiver would take for something else.
    NAMES = ('a b', 'a;touch hacked;', '$(touch hacked)', "it's", '-oother', '-p')

    def test_unpack_names(self):
        for ext in ('.zip', '.7z', '.rar'):
            for name in self.NAMES:
                with self.subTest(name + ext):
                    result = unpack_file(self.zip(name + ext), self.target, 'new')
                    self.assertEqual(result, self.path('target', 'new.csv'))
                    self.assertEqual(self.read(result), 'data')
                    os.remove(result)
                    self.assertFalse(os.path.exists('hacked'))

    def test_unpack_gz_names(self):
        for name in self.NAMES:
            with self.subTest(name):
                with gzip.open(name + '.csv.gz', 'wb') as f:
                    f.write(b'data')
                result = unpack_file(name + '.csv.gz', self.target, 'new')
                self.assertEqual(result, self.path('target', 'new.csv'))
                self.assertEqual(self.read(result), 'data')
                os.remove(result)
                self.assertFalse(os.path.exists('hacked'))

    def test_gz_target_name(self):
        with gzip.open('a.csv.gz', 'wb') as f:
            f.write(b'data')
        result = unpack_file('a.csv.gz', self.target, 'x;touch hacked;')
        self.assertEqual(self.read(result), 'data')
        self.assertFalse(os.path.exists('hacked'))

    def test_gz_error(self):
        with gzip.open('a.csv.gz', 'wb') as f:
            f.write(os.urandom(5000))
        with open('a.csv.gz', 'rb') as f:
            data = f.read()
        for name, content in (('truncated', data[:2000]), ('text', b'not an archive'), ('empty', b'')):
            with open(name + '.csv.gz', 'wb') as f:
                f.write(content)
            with self.subTest(name), self.assertRaises(Exception):
                unpack_file(name + '.csv.gz', self.target, 'new')
            self.assertEqual(os.listdir(self.target), [])

    def test_gz_without_program(self):
        with gzip.open('a.csv.gz', 'wb') as f:
            f.write(b'data')
        with mock.patch.dict(os.environ, PATH=self.path('bin')), self.assertRaises(Exception):
            unpack_file('a.csv.gz', self.target, 'new')
        self.assertEqual(os.listdir(self.target), [])

    def test_password(self):
        for ext, empty in (('.zip', None), ('.rar', '-p-')):
            for password, expected in (('a b;touch hacked', '-pa b;touch hacked'), ('', empty), (None, empty)):
                with self.subTest(ext=ext, password=password):
                    unpack_file(self.zip('a' + ext), self.target, 'new', password=password)
                    args = json.loads(self.read(self.path('log')))
                    self.assertEqual([a for a in args if a.startswith('-p')], [expected] if expected else [])
        self.assertFalse(os.path.exists('hacked'))

    def test_pack_names(self):
        for name in self.NAMES:
            with self.subTest(name):
                with open(name, 'w') as f:
                    f.write('data')
                self.assertEqual(pack_file(name), name + '.zip')
                with zipfile.ZipFile(name + '.zip') as z:
                    self.assertEqual(z.namelist(), [name])
                self.assertFalse(os.path.exists('hacked'))

    @override_settings(GUTILS_ARCHIVER_NAME='env 7za')
    def test_archiver_with_arguments(self):
        with open('a.csv', 'w') as f:
            f.write('data')
        self.assertEqual(pack_file(self.path('work', 'a.csv')), self.path('work', 'a.csv.zip'))

    def test_target_name_outside_target(self):
        self.zip('a.zip')
        with gzip.open('a.csv.gz', 'wb') as f:
            f.write(b'data')
        for name in ('a.zip', 'a.csv.gz'):
            for force_name in ('../new', self.path('new')):
                with self.subTest(name=name, force_name=force_name):
                    with self.assertRaises(Exception):
                        unpack_file(name, self.target, force_name)
                    self.assertFalse(os.path.exists(self.path('new.csv')))

    def test_link_in_archive(self):
        with open(self.path('secret'), 'w') as f:
            f.write('secret')
        self.assertIsNone(unpack_file(self.zip('a.zip', link=self.path('secret')), self.target))
        self.assertEqual(os.listdir(self.target), [])

    def test_errors(self):
        self.zip('a.zip')
        with mock.patch.dict(os.environ, PATH=self.path('empty')), self.assertRaisesMessage(Exception, 'Error unpack'):
            unpack_file('a.zip', self.target)
        with open('broken.zip', 'w') as f:
            f.write('not an archive')
        with self.assertRaisesMessage(Exception, 'Error unpack'):
            unpack_file('broken.zip', self.target)
