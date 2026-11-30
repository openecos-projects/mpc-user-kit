"""Validate ownership before replacing a generated directory."""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path


def check_output(root: Path, output: Path, locations: tuple[str, ...], owned_files: tuple[str, ...]) -> Path:
    if output.is_symlink():
        raise ValueError('output must not be a symlink')
    root, output = root.resolve(), output.resolve()
    if not any(output != root / location and output.is_relative_to(root / location)
               for location in locations):
        raise ValueError(f'output must be a child directory of {", ".join(locations)}')
    for parent in (output, *output.parents):
        if parent == root:
            break
        if any((parent / marker).exists() for marker in ('artifact.json',)):
            raise ValueError(f'output must not overwrite or modify an existing handoff: {parent}')
    if output.exists():
        if not output.is_dir() or (any(output.iterdir()) and not all(
                (output / name).is_file() and not (output / name).is_symlink() for name in owned_files)):
            raise ValueError('output contains files not owned by this generator; choose an empty directory')
    return output


@contextmanager
def output_transaction(root: Path, output: Path, locations: tuple[str, ...], owned_files: tuple[str, ...]):
    output = check_output(root, output, locations, owned_files)
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(output.with_name(output.name + '.lock'),
                         os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'r+') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f'another generator is updating this output: {output}') from exc
        # An earlier writer may have completed between the first check and lock.
        check_output(root, output, locations, owned_files)
        yield output
