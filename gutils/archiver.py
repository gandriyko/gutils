from django.conf import settings
from django.utils.encoding import force_str
import subprocess
import tempfile
import os
import shlex
import shutil
import glob
import re


def check_result(value):
    if not value:
        return False
    return ('Everything is Ok' in value) or ('All OK' in value)


def _run(args):
    """Run a program without a shell, so that file names and passwords cannot contain commands."""
    try:
        return force_str(subprocess.run(args, stdout=subprocess.PIPE).stdout or b'', errors='replace')
    except OSError:  # the program is not installed
        return ''


def _path_argument(path):
    """Return the path in the form that a program cannot take for an option or a list file."""
    return os.path.join(os.curdir, path) if path.startswith(('-', '@')) else path


def _get_result_path(destination, name):
    result = os.path.join(destination, name)
    root = os.path.join(os.path.abspath(destination), '')
    if not os.path.abspath(result).startswith(root):
        raise Exception('File "%s" is outside the target folder' % name)
    return result


def unpack_file(filename, destination, force_name='', **kwarg):
    password = kwarg.get('password', '')
    result = None
    ext = os.path.splitext(filename)[1].lower()
    if not os.path.exists(filename):
        raise Exception('File %s does not exists' % filename)
    tmp_dir = tempfile.mkdtemp()
    password = ['-p%s' % password] if password else []
    if ext in ('.zip', '.7z', '.zip_'):
        command = ['7z', 'e', '-y'] + password + ['-o%s' % tmp_dir, _path_argument(filename)]
    elif ext in ('.rar', '.rar_'):
        command = ['unrar', 'e', '-y'] + (password or ['-p-']) + [_path_argument(filename), tmp_dir]
    elif ext in ('.gz', '.gzip'):
        _filename = re.sub(r'\.gz^', '', filename, flags=re.I)
        _ext = os.path.splitext(_filename.replace('.gz', ''))[1].lower() or '.csv'
        result = _get_result_path(destination, '%s%s' % (force_name, _ext))
        with open(result, 'wb') as output:
            try:
                code = subprocess.run(['gunzip', '-c', _path_argument(filename)], stdout=output).returncode
            except OSError:  # the program is not installed
                code = None
        if code not in (0, 2):  # 2 is a warning: the data is complete
            os.remove(result)
            raise Exception('Error unpack "%s"' % filename)
        return result
    else:
        raise Exception('Wrong archive format')
    if not check_result(_run(command)):
        raise Exception('Error unpack "%s"' % filename)
    # A link in the archive can point to any file of the server.
    files = [f for f in glob.glob(os.path.join(tmp_dir, '*.*')) if os.path.isfile(f) and not os.path.islink(f)]
    if files:
        name = os.path.basename(files[0])
        if force_name:
            name = '%s%s' % (force_name, os.path.splitext(name)[1])
        result = _get_result_path(destination, name)
        shutil.move(files[0], result)
    try:
        shutil.rmtree(tmp_dir)  # delete directory
    except OSError:
        pass
    return result


def pack_file(filename):
    if not os.path.exists(filename):
        raise Exception('File "%s" does not exists.' % filename)
    destination = u"%s.zip" % filename
    if os.path.exists(destination):
        os.remove(destination)
    command = shlex.split(settings.GUTILS_ARCHIVER_NAME) + ['a', '-tzip', '-y', '-mx1']
    if not check_result(_run(command + [_path_argument(destination), _path_argument(filename)])):
        raise Exception('Error creating "%s"' % destination)
    return destination
