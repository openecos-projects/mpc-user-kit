#!/usr/bin/env python3
"""Remove rebuildable outputs without following directory symlinks."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import os
import shutil
from pathlib import Path

SKIP = {'.git', '.venv', '.tools', 'node_modules', 'build', 'dist'}


@contextmanager
def workspace_lock(root: Path):
    # Keep the inode outside build/, and never unlink it: removing a locked
    # file would let another process lock a different inode at the same path.
    descriptor = os.open(root / '.mpc-workspace.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'r+') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('another User Kit command is using this workspace; retry after it finishes') from exc
        yield


def checked_path(root: Path, relative: str) -> Path:
    path = root / relative
    if Path(relative).is_absolute() or '..' in Path(relative).parts or path == root:
        raise ValueError(f'unsafe cleanup path: {relative}')
    # The target itself may be a symlink: unlink it, never its destination.
    for parent in path.parents:
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError(f'cleanup parent must not be a symlink: {parent}')
    return path


def clean_generated(root: Path, builds: tuple[str, ...], sources: tuple[str, ...], *, dry_run=False) -> list[Path]:
    root = root.resolve()
    targets = [checked_path(root, name) for name in builds]
    for name in sources:
        source = checked_path(root, name)
        if source.is_symlink():
            raise ValueError(f'cleanup source must not be a symlink: {source}')
        for directory, dirs, _ in os.walk(source, followlinks=False):
            for child in list(dirs):
                path = Path(directory) / child
                if child == '__pycache__':
                    targets.append(path)
                    dirs.remove(child)
                elif child in SKIP or path.is_symlink():
                    dirs.remove(child)
    # Resolve the complete deletion plan before changing anything.
    targets = sorted(set(path for path in targets if path.exists() or path.is_symlink()))
    for path in targets:
        print(f'{"Would remove" if dry_run else "Removing"}: {path.relative_to(root)}')
        if not dry_run:
            if path.is_symlink() or not path.is_dir():
                path.unlink()
            else:
                shutil.rmtree(path)
    if not targets:
        print('No generated files to clean.')
    return targets


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        with workspace_lock(args.root.resolve()):
            clean_generated(args.root, ('build',), ('src', 'scripts', 'tests'), dry_run=args.dry_run)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'error: {exc}\n')


if __name__ == '__main__':
    main()
