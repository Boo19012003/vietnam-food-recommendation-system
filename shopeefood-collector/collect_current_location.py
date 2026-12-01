"""Run all configured categories using the location already set in ShopeeFood."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from config_loader import PATHS, SECTIONS, read_yaml


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--config', type=Path)
    mode.add_argument('--resume', type=Path)
    parser.add_argument('--restaurants', type=int)
    parser.add_argument('--max-reviews', type=int)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    command = [sys.executable, str(Path(__file__).with_name('task_manager.py')), '--auto-recover']
    env = {**os.environ, 'PYTHONUTF8': '1'}

    try:
        if args.resume:
            if args.restaurants is not None or args.max_reviews is not None or args.dry_run:
                parser.error('--resume uses the saved batch settings')
            return subprocess.run([*command, '--resume', str(args.resume)], env=env).returncode

        source = (args.config or Path(__file__).with_name('config.yaml')).resolve()
        config = read_yaml(source)
        if not isinstance(config, dict):
            raise ValueError('Invalid YAML sections')
        config.pop('location', None)

        # Preserve paths relative to the original config after moving it to temp storage.
        project = config.setdefault('project', {})
        if isinstance(project, dict):
            project.setdefault('output_dir', 'data')
        for section, keys in SECTIONS.items():
            values = config.get(section)
            if isinstance(values, dict):
                for key, destination in keys.items():
                    value = values.get(key)
                    if destination in PATHS and isinstance(value, str) and value.strip():
                        values[key] = str((source.parent / value).resolve())

        with TemporaryDirectory(prefix='shopeefood-current-location-') as directory:
            config_path = Path(directory) / 'config.yaml'
            config_path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
            command.extend(['--config', str(config_path)])
            if args.restaurants is not None:
                command.extend(['--restaurants', str(args.restaurants)])
            if args.max_reviews is not None:
                command.extend(['--max-reviews', str(args.max_reviews)])
            if args.dry_run:
                command.append('--dry-run')
            return subprocess.run(command, env=env).returncode
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError) as exc:
        print('[BATCH_STOP]', exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
