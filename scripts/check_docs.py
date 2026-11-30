#!/usr/bin/env python3
"""Validate locale-first bilingual documentation and counterpart links."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
DOC_TREES = (ROOT / "docs",)
LINK_SCAN_LINES = 10
HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
CHINESE_LINK_RE = re.compile(r"\[中文说明\]\([^)]+\)")
MARKDOWN_LINK_RE = re.compile(r'!?\[[^\]\n]*\]\(<?([^\s)>]+)>?(?:\s+"[^"\n]*")?\)')


def markdown_files(root: Path) -> dict[Path, Path]:
    return {
        path.relative_to(root): path
        for path in root.rglob("*.md")
        if "qa" not in path.relative_to(root).parts
        and not path.name.endswith("-qa.md")
    }


def relative_link(source: Path, target: Path) -> str:
    return Path(os.path.relpath(target, source.parent)).as_posix()


def top_text(path: Path) -> str:
    return "\n".join(path.read_text(encoding="utf-8").splitlines()[:LINK_SCAN_LINES])


def has_link(text: str, label: str, target: str) -> bool:
    pattern = rf"\[{re.escape(label)}\]\(<?{re.escape(target)}>?\)"
    return re.search(pattern, text) is not None


def check_links(path: Path, root: Path) -> list[str]:
    # Examples in fenced code blocks are not documentation links.
    text = re.sub(r'^```[^\n]*\n.*?^```\s*$', '', path.read_text(encoding='utf-8'),
                  flags=re.M | re.S)
    errors = []
    for link in MARKDOWN_LINK_RE.findall(text):
        url = urlsplit(link)
        if url.scheme or url.netloc or not url.path:
            continue
        target = (path.parent / unquote(url.path)).resolve()
        if not target.is_relative_to(root.resolve()) or not target.exists():
            errors.append(f'{path.relative_to(root)}: broken local link: {link}')
    return errors


def check_pair(cn: Path, en: Path) -> list[str]:
    errors = []
    for path in (cn, en):
        if not path.is_file():
            errors.append(f'{path.relative_to(ROOT)}: missing bilingual document')
    if errors:
        return errors
    cn_content, en_content = cn.read_text(encoding='utf-8'), en.read_text(encoding='utf-8')
    if not cn_content.strip() or not en_content.strip():
        errors.append(f'{cn.relative_to(ROOT)}: document is empty')
    if not HAN_RE.search(cn_content):
        errors.append(f'{cn.relative_to(ROOT)}: Chinese document contains no Chinese text')
    if HAN_RE.search(CHINESE_LINK_RE.sub('', en_content)):
        errors.append(f'{en.relative_to(ROOT)}: English document contains Chinese body text')
    for source, target, label in ((cn, en, 'English'), (en, cn, '中文说明')):
        link = relative_link(source, target)
        if not has_link(top_text(source), label, link):
            errors.append(f'{source.relative_to(ROOT)}: expected [{label}]({link}) near the top')
        errors.extend(check_links(source, ROOT))
    return errors


def main() -> int:
    errors: list[str] = []
    count = 0
    for docs in DOC_TREES:
        if not (docs / "cn").is_dir() or not (docs / "en").is_dir():
            errors.append(f"{docs.relative_to(ROOT)}: missing locale directories")
            continue
        cn_root = docs / "cn"
        en_root = docs / "en"
        cn_files = markdown_files(cn_root)
        en_files = markdown_files(en_root)

        root_markdown = sorted(docs.glob("*.md"))
        for path in root_markdown:
            errors.append(f"{path.relative_to(ROOT)}: documents must live below docs/cn or docs/en")

        for relative in sorted(set(cn_files) | set(en_files)):
            cn = cn_files.get(relative)
            en = en_files.get(relative)
            if cn is None:
                errors.append(f"{docs.relative_to(ROOT)}/en/{relative}: missing counterpart {docs.relative_to(ROOT)}/cn/{relative}")
                continue
            if en is None:
                errors.append(f"{docs.relative_to(ROOT)}/cn/{relative}: missing counterpart {docs.relative_to(ROOT)}/en/{relative}")
                continue

            errors.extend(check_pair(cn, en))
        count += len(cn_files)

    cn_paths = {ROOT / 'README.md'}
    for cn in sorted(cn_paths):
        errors.extend(check_pair(cn, cn.with_suffix('.en.md')))
        count += 1

    if errors:
        print("Documentation check failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print(f"Documentation check passed: {count} locale pairs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
