"""Reproducible, verified handoff archives shared by producer and importer."""
from __future__ import annotations

import re
import shutil
import tarfile
import tempfile
from pathlib import Path

from .macro_contract import (ARTIFACT_FORMAT, INTERFACE, UID, IDENTIFIER, MacroError, child, clock_config, digest, fields,
                            namespace, owned_name, valid_owned_name, object_digest, read_json, write_json)


def seal(directory: Path, metadata: dict) -> dict:
    metadata = dict(metadata)
    metadata["files"] = {path.relative_to(directory).as_posix(): digest(path)
                         for path in sorted(directory.rglob("*")) if path.is_file()
                         and path != directory / "artifact.json"}
    metadata["content_sha256"] = object_digest(metadata)
    write_json(directory / "artifact.json", metadata)
    return metadata


def verify(directory: Path) -> dict:
    metadata = read_json(directory / "artifact.json")
    keys = {"format", "kind", "interface", "uid", "describe", "cell", "views", "rtl_sha256",
            "tests", "dependencies", "files", "content_sha256"}
    legacy = type(metadata.get("format")) is int and metadata["format"] == 2
    if legacy:
        keys.add("renames")
    fields(metadata, keys if legacy else keys | {"clock"}, keys - {"describe"}, "artifact")
    expected = metadata.get("content_sha256")
    if object_digest({k: v for k, v in metadata.items() if k != "content_sha256"}) != expected:
        raise MacroError("artifact manifest checksum mismatch")
    if type(metadata["format"]) is not int or metadata["format"] not in (2, ARTIFACT_FORMAT) or metadata["interface"] != INTERFACE:
        raise MacroError("unsupported artifact format/interface")
    if metadata["kind"] not in ("rtl-export", "netlist-import"):
        raise MacroError("unsupported artifact kind")
    if not isinstance(metadata.get("uid"), str) or not UID.fullmatch(metadata["uid"]):
        raise MacroError("invalid artifact UID")
    if not isinstance(metadata.get("describe", ""), str):
        raise MacroError("artifact describe must be a string")
    cell = metadata.get("cell")
    if not isinstance(cell, str) or not IDENTIFIER.fullmatch(cell):
        raise MacroError("artifact cell must be a SystemVerilog identifier")
    if legacy:
        if not valid_owned_name(metadata, cell):
            raise MacroError("artifact cell is outside its UID namespace")
        renames = metadata["renames"]
        if (not isinstance(renames, dict)
                or (bool(renames) and cell not in renames.values())
                or any(not isinstance(value, str) for value in renames.values())
                or len(set(renames.values())) != len(renames)
                # Escaped SV identifiers have arbitrary printable non-whitespace
                # characters. Keys store their valueText, without the escape marker.
                or any(not name or any(not 33 <= ord(char) <= 126 for char in name)
                       or value != owned_name(namespace(metadata), name)
                       for name, value in renames.items())):
            raise MacroError("invalid frozen rename map")
    files = metadata.get("files")
    if not isinstance(files, dict):
        raise MacroError("artifact files must be a checksum map")
    actual = set()
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise MacroError(f"artifact symlinks are unsupported: {path}")
        if path.is_file() and path != directory / "artifact.json":
            actual.add(path.relative_to(directory).as_posix())
    if actual != set(files):
        raise MacroError("artifact file set differs from its manifest")
    for relative, checksum in files.items():
        if digest(child(directory, relative)) != checksum:
            raise MacroError(f"artifact checksum mismatch: {relative}")
    clock = clock_config(metadata)
    if "source/macro.json" in files and clock_config(read_json(directory / "source/macro.json")) != clock:
        raise MacroError("artifact clock does not match source/macro.json")
    views = metadata.get("views", {})
    if not isinstance(views, dict) or not views or set(views) - {"rtl", "netlist"}:
        raise MacroError("artifact must declare RTL or netlist views")
    if metadata["kind"] == "rtl-export" and set(views) != {"rtl"}:
        raise MacroError("RTL export must contain only an RTL view")
    if metadata["kind"] == "netlist-import" and "netlist" not in views:
        raise MacroError("netlist import requires a netlist view")
    for relative in views.values():
        if not isinstance(relative, str) or relative not in files:
            raise MacroError(f"view is not checksummed: {relative}")
    if metadata.get("rtl_sha256") != (files[views["rtl"]] if "rtl" in views else None):
        raise MacroError("prepared RTL digest differs from the RTL view")
    if legacy and "rtl" in views and not renames:
        raise MacroError("RTL view requires its frozen rename map")
    tests = metadata.get("tests")
    if not isinstance(tests, list) or (metadata["kind"] == "rtl-export" and not tests):
        raise MacroError("RTL export requires boundary tests")
    names = set()
    for test in tests:
        if (not isinstance(test, dict) or set(test) != {"name", "top", "source"}
                or not isinstance(test["name"], str) or not re.fullmatch(r"[A-Za-z0-9_-]+", test["name"])
                or test["name"] in names or not isinstance(test["top"], str)
                or not IDENTIFIER.fullmatch(test["top"]) or not isinstance(test["source"], str)
                or test["source"] not in files):
            raise MacroError("invalid or duplicate artifact test")
        names.add(test["name"])
    deps = metadata.get("dependencies")
    if not isinstance(deps, list):
        raise MacroError("dependencies must be a list")
    names = set()
    for dep in deps:
        if (not isinstance(dep, dict) or set(dep) != {"name", "sha256"}
                or not isinstance(dep["name"], str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", dep["name"])
                or dep["name"] in names or not isinstance(dep["sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", dep["sha256"])):
            raise MacroError("invalid or duplicate dependency")
        names.add(dep["name"])
    return metadata


def archive(directory: Path, destination: Path) -> None:
    verify(directory)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temp:
        temporary = Path(temp.name)
    try:
        # Plain tar gives byte-for-byte reproducibility without gzip timestamps.
        with tarfile.open(temporary, "w", format=tarfile.PAX_FORMAT) as tar:
            for path in sorted(directory.rglob("*")):
                if not path.is_file():
                    continue
                info = tar.gettarinfo(str(path), arcname=path.relative_to(directory).as_posix())
                info.uid = info.gid = info.mtime = 0
                info.uname = info.gname = ""
                info.mode = 0o644
                with path.open("rb") as stream:
                    tar.addfile(info, stream)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def unpack(source: Path, destination: Path) -> dict:
    """Extract into an empty staging directory, never into a live artifact store."""
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise MacroError("archive destination must be empty")
    with tarfile.open(source, "r:*") as tar:
        seen = set()
        for member in tar:
            relative = Path(member.name)
            if (not member.isfile() or relative.is_absolute() or ".." in relative.parts
                    or relative.as_posix() in seen or not relative.parts
                    or any(c.isspace() for c in member.name)):
                raise MacroError(f"invalid archive entry: {member.name}")
            seen.add(relative.as_posix())
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as incoming, target.open("wb") as outgoing:
                shutil.copyfileobj(incoming, outgoing)
    return verify(destination)
