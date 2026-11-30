#!/usr/bin/env python3
"""Assemble locale-first docs and the VitePress theme into a generated site."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path

from generated_output import output_transaction


def resolve_child(root: Path, value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or '..' in path.parts:
        raise ValueError(f"invalid relative path: {value}")
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"path escapes root: {value}")
    return resolved


def published_target(output: Path, locale: str, page: str) -> Path:
    if locale == "cn":
        return output / page
    return output / locale / page


def copy_published_docs(root: Path, output: Path) -> None:
    manifest = root / "scripts/config/docs.json"
    config = json.loads(manifest.read_text(encoding="utf-8"))
    pages = config.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError(f"{manifest}: pages must be a non-empty array")

    for locale in ("cn", "en"):
        for page in pages:
            if not isinstance(page, str) or not page.endswith(".md"):
                raise ValueError(f"{manifest}: invalid page entry: {page!r}")
            source = resolve_child(root / "docs" / locale, page)
            if not source.is_file():
                raise FileNotFoundError(f"published document does not exist: {source}")
            target = resolve_child(output if locale == 'cn' else output / locale, page)
            target.parent.mkdir(parents=True, exist_ok=True)

            content = source.read_text(encoding="utf-8")
            counterpart_locale = "en" if locale == "cn" else "cn"
            counterpart_source = root / "docs" / counterpart_locale / page
            source_link = Path(os.path.relpath(counterpart_source, source.parent)).as_posix()
            counterpart_target = published_target(output, counterpart_locale, page)
            target_link = Path(os.path.relpath(counterpart_target, target.parent)).as_posix()
            content = content.replace(f"({source_link})", f"({target_link})", 1)
            target.write_text(content, encoding="utf-8")


def prepare_docs_site(root: Path, output: Path) -> None:
    root = root.resolve()
    with output_transaction(root, output, ('build',), ('.vitepress/config.mts',)) as output:
        _prepare_docs_site(root, output)


def _prepare_docs_site(root: Path, output: Path) -> None:
    site = root / "scripts/docs-site"
    dependencies = site / "node_modules"
    if not dependencies.is_dir():
        raise ValueError("site dependencies are missing; run 'make docs-site-install'")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".docs-site-", dir=output.parent) as temp:
        staging = Path(temp) / "site"
        staging.mkdir()
        # Public Markdown and the page manifest also select the site pages.
        copy_published_docs(root, staging)
        shutil.copytree(site / ".vitepress", staging / ".vitepress")
        shutil.copytree(site / "public", staging / "public")
        (staging / "node_modules").symlink_to(dependencies, target_is_directory=True)
        previous = Path(temp) / "previous"
        if output.exists():
            output.rename(previous)
        try:
            staging.rename(output)
        except BaseException:
            if previous.exists():
                previous.rename(output)
            raise
        # NFS may retain open files of a running preview as .nfs* entries. Leave
        # those in a unique retired directory until the reader releases them.
        shutil.rmtree(previous, ignore_errors=True)
        if previous.exists():
            retired = Path(temp).with_name(Path(temp).name + "-retired")
            previous.rename(retired)
            print(f"Previous preview still has open files: {retired}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        prepare_docs_site(args.root, args.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    print(f"Prepared documentation site at {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
