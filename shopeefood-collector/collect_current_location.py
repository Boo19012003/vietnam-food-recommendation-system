"""Run all configured categories using the location already set in ShopeeFood."""

import argparse
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--config', type=Path)
    mode.add_argument('--resume', type=Path)
    parser.add_argument('--restaurants', type=int)
    parser.add_argument('--max-reviews', type=int)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    project_dir = Path(__file__).resolve().parent
    command = [sys.executable, '-m', 'shopeefood.batch', '--auto-recover']
    env = {**os.environ, 'PYTHONUTF8': '1'}

    try:
        if args.resume:
            if args.restaurants is not None or args.max_reviews is not None or args.dry_run:
                parser.error('--resume uses the saved batch settings')
            command.extend(['--resume', str(args.resume.resolve())])
            return subprocess.run(command, cwd=project_dir, env=env).returncode

        source = (args.config or project_dir / 'config.yaml').resolve()
        command.extend(['--config', str(source)])
        if args.restaurants is not None:
            command.extend(['--restaurants', str(args.restaurants)])
        if args.max_reviews is not None:
            command.extend(['--max-reviews', str(args.max_reviews)])
        if args.dry_run:
            command.append('--dry-run')
        return subprocess.run(command, cwd=project_dir, env=env).returncode
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError) as exc:
        print('[BATCH_STOP]', exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
