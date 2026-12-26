"""Build a local test FPK without copying installed app state."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fnpack', default='fnpack')
    parser.add_argument('--runtime', type=Path, help='Prepared Linux Python dependencies')
    parser.add_argument('--cli', type=Path, help='Linux x86-64 fnos-cli')
    parser.add_argument('--voice', type=Path, help='Folder with libvosk.so, pysilk and model')
    args = parser.parse_args()
    tool = shutil.which(args.fnpack)
    if not tool:
        parser.error('fnpack not found')
    tool = Path(tool).resolve()
    with tempfile.TemporaryDirectory() as scratch:
        app = Path(scratch) / 'fnos'
        shutil.copytree(ROOT / 'fnos', app, ignore=shutil.ignore_patterns(
            '__pycache__', '*.pyc', '*.fpk', '*.sqlite*', 'state.json',
            '*.token', 'runtime-home', 'fnos-profile', '.DS_Store'))
        for folder in ('app/www', 'wizard'):
            (app / folder).mkdir(exist_ok=True)
        server = app / 'app/server'
        if args.runtime:
            for name in ('deepseek_harness', 'deepseek_harness_runtime',
                         'annotated_types', 'pydantic', 'pydantic_core', 'typing_extensions.py',
                         'typing_inspection', 'qrcode', 'pypdf', 'cryptography', 'cffi',
                         '_cffi_backend', 'pycparser'):
                for path in args.runtime.glob(name + '*'):
                    if path.name != name and not (name == '_cffi_backend' and path.suffix == '.so'):
                        continue
                    if path.is_dir():
                        shutil.copytree(path, server / path.name,
                                        ignore=shutil.ignore_patterns('__pycache__'))
                    else:
                        shutil.copy2(path, server / path.name)
            for path in args.runtime.glob('*.dist-info'):
                if path.is_dir():
                    shutil.copytree(path, server / path.name)
        else:
            subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-compile',
                            '--target', str(server), '-r', str(ROOT / 'requirements.txt')], check=True)
        for name in ('deepseek_harness', 'deepseek_harness_runtime', 'qrcode', 'pypdf', 'pydantic'):
            if not (server / name).is_dir():
                parser.error('Missing Python dependency ' + name)
        if args.cli:
            shutil.copy2(args.cli, server / 'fnos-cli')
            (server / 'fnos-cli').chmod(0o755)
        if args.voice:
            shutil.copy2(args.voice / 'libvosk.so', server)
            for name in ('pysilk', 'vosk-model-small-cn-0.22'):
                shutil.copytree(args.voice / name, server / name)
        subprocess.run([str(tool), 'build', '--nosign'], cwd=app, check=True)
        out = ROOT / 'dist'
        out.mkdir(exist_ok=True)
        shutil.copy2(app / 'nestaskai.fpk', out / 'nestaskai.fpk')
        print('Local test only:', out / 'nestaskai.fpk')


if __name__ == '__main__':
    main()
