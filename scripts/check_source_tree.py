#!/usr/bin/env python3
"""Reject generated files in the Git index, including files added with -f."""
from __future__ import annotations

import argparse
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys


GENERATED_DIRS = {
    'build', 'dist', 'obj_dir', '__pycache__', 'node_modules', '.venv',
    '.tools', '.cache', '.pytest_cache', '.mypy_cache', '.ruff_cache',
    '.codex', '.agents', 'tmp', 'temp', 'qa',
}
GENERATED_NAMES = {
    'artifact.json', 'prepared.json', 'assembly.lock.json',
    '.mpc-workspace.lock',
}
GENERATED_SUFFIXES = {
    '.pyc', '.pyo', '.o', '.a', '.so', '.elf', '.bin', '.hex', '.dump', '.map',
    '.vvp', '.vcd', '.fst', '.fsdb', '.log', '.rpt', '.spef', '.sdf', '.odb',
    '.def', '.gds', '.lef', '.lib', '.tar', '.gz', '.tgz', '.zip',
    '.whl', '.tmp', '.bak', '.orig', '.rej', '.swp', '.swo',
}
BOOT_IMAGES = set()
EXTERNAL_INPUT_DIRS = ()


def generated_reason(name: str) -> str | None:
    path = PurePosixPath(name)
    if any(part in GENERATED_DIRS or part.startswith('obj_dir_') or part.endswith('.egg-info') for part in path.parts[:-1]):
        return 'generated directory or local environment'
    if name.startswith(EXTERNAL_INPUT_DIRS):
        return 'external macro input/cache'
    if path.name in GENERATED_NAMES or path.name.endswith('-qa.md'):
        return 'generated metadata or review notes'
    if path.suffix.lower() in GENERATED_SUFFIXES and name not in BOOT_IMAGES:
        return 'build output, archive, or temporary file'
    return None


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(['git', '-C', str(root), *args])


def check_index(root: Path) -> tuple[int, list[str]]:
    records = git(root, 'ls-files', '--stage', '-z').split(b'\0')
    errors = []
    count = 0
    for record in filter(None, records):
        metadata, raw_name = record.split(b'\t', 1)
        mode, _, stage = metadata.decode('ascii').split()
        name = os.fsdecode(raw_name)
        count += 1
        if stage != '0':
            errors.append(f'{name}: unresolved merge conflict')
        if mode not in ('100644', '100755'):
            errors.append(f'{name}: source must be a regular file, not a symlink or submodule')
        reason = generated_reason(name)
        if reason:
            errors.append(f'{name}: {reason}')
    # Ignoring a path does not remove it from the index. Audit forced additions too.
    ignored = git(root, 'ls-files', '--cached', '--ignored', '--exclude-standard', '-z')
    errors.extend(f'{os.fsdecode(name)}: tracked despite an ignore rule'
                  for name in ignored.split(b'\0') if name)
    return count, sorted(set(errors))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        count, errors = check_index(args.root)
    except (OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'error: cannot inspect Git index: {exc}\n')
    if errors:
        print('Source tree check failed:', file=sys.stderr)
        for error in errors:
            print(f'  - {error}', file=sys.stderr)
        return 1
    print(f'Source tree check passed: {count} indexed files; no generated outputs or local environments')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
