"""Public, versioned single-macro contract. No chip assembly information lives here."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

FORMAT = 1
ARTIFACT_FORMAT = 3
INTERFACE = "mpc66-v1"
PORTS = {"clock": ("In", 1), "reset": ("In", 1), "io_in": ("In", 66),
         "io_out": ("Out", 66), "io_oe": ("Out", 66)}
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*\Z")
UID = re.compile(r"[0-9a-f]{32}\Z")


class MacroError(ValueError):
    pass


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MacroError(f"{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise MacroError(f"{path}: expected a JSON object")
    return data


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def object_digest(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def child(root: Path, value: str, *, directory: bool = False) -> Path:
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise MacroError(f"expected a relative path without whitespace: {value!r}")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise MacroError(f"path must stay inside its package: {value}")
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise MacroError(f"path escapes package: {value}")
    if not (path.is_dir() if directory else path.is_file()):
        raise MacroError(f"missing {'directory' if directory else 'file'}: {path}")
    return path


def fields(data: dict, allowed: set[str], required: set[str], context: str) -> None:
    if not isinstance(data, dict):
        raise MacroError(f"{context}: expected an object")
    if set(data) - allowed or required - set(data):
        raise MacroError(f"{context}: unknown fields {sorted(set(data) - allowed)}; "
                         f"missing fields {sorted(required - set(data))}")


def source_group(root: Path, group: dict, context: str) -> dict:
    fields(group, {"sources", "include_dirs", "defines"}, {"sources"}, context)
    sources = group["sources"]
    if not isinstance(sources, list) or not sources:
        raise MacroError(f"{context}.sources: expected non-empty list")
    for value in sources:
        if child(root, value).suffix.lower() not in {".v", ".sv"}:
            raise MacroError(f"{context}: expected Verilog/SystemVerilog source: {value}")
    includes = group.get("include_dirs", [])
    if not isinstance(includes, list):
        raise MacroError(f"{context}.include_dirs: expected list")
    for value in includes:
        child(root, value, directory=True)
    defines = group.get("defines", {})
    if not isinstance(defines, dict):
        raise MacroError(f"{context}.defines: expected object")
    for name, value in defines.items():
        if not IDENTIFIER.fullmatch(name):
            raise MacroError(f"invalid macro identifier: {name}")
        if value is not None and (not isinstance(value, (str, int)) or isinstance(value, bool)):
            raise MacroError(f"{context}.defines.{name}: expected string, integer or null")
        if isinstance(value, str) and any(c in value for c in "\n\r"):
            raise MacroError(f"{context}.defines.{name}: multiline definitions are unsupported")
    return {"sources": sources, "include_dirs": includes, "defines": defines}


def clock_config(data: dict) -> dict:
    """Resolve a fixed clock contract without assigning the design to a slot."""
    clock = data.get("clock", {"source": "board"})
    fields(clock, {"source", "frequency_mhz"}, {"source"}, "clock")
    source = clock["source"]
    if source not in ("board", "pll"):
        raise MacroError("clock.source must be board or pll")
    mhz = 100 if source == "pll" else 50
    freq = clock.get("frequency_mhz", mhz)
    if type(freq) is not int or freq != mhz:
        raise MacroError(f"clock.frequency_mhz must be {mhz} for {source}")
    return {"source": source, "frequency_mhz": mhz}


def clocked_group(manifest: dict) -> dict:
    """Use the same frequency in the DUT, all benches and the source snapshot."""
    rtl = manifest["rtl"]
    defines = {**rtl["defines"], "MPC_CLOCK_MHZ": clock_config(manifest)["frequency_mhz"]}
    return {**rtl, "defines": defines}


def load_manifest(root: Path) -> dict:
    data = read_json(root / "macro.json")
    allowed = {"format", "interface", "uid", "describe", "top", "rtl", "tests", "netlist",
               "dependencies", "clock"}
    fields(data, allowed, {"uid", "rtl"}, "macro.json")
    data.setdefault("format", FORMAT)
    data.setdefault("interface", INTERFACE)
    data.setdefault("top", "MacroTop")
    data.setdefault("tests", [{"name": "smoke", "top": "MacroTb", "sources": ["tests/MacroTb.sv"]}])
    if type(data["format"]) is not int or data["format"] != FORMAT or data["interface"] != INTERFACE:
        raise MacroError("unsupported macro format or interface version")
    if not isinstance(data["uid"], str) or not UID.fullmatch(data["uid"]):
        raise MacroError("uid must be 32 lowercase hexadecimal digits; run make init once")
    if not isinstance(data.setdefault("describe", ""), str):
        raise MacroError("describe must be a string")
    if not isinstance(data["top"], str) or not IDENTIFIER.fullmatch(data["top"]):
        raise MacroError("top must be a SystemVerilog identifier")
    data["rtl"] = source_group(root, data["rtl"], "rtl")
    data["clock"] = clock_config(data)
    if "MPC_CLOCK_MHZ" in data["rtl"]["defines"]:
        raise MacroError("MPC_CLOCK_MHZ is supplied by clock.source")
    tests = data["tests"]
    if not isinstance(tests, list) or not tests:
        raise MacroError("at least one boundary test is required")
    names = set()
    for test in tests:
        fields(test, {"name", "top", "sources"}, {"name", "top", "sources"}, "test")
        if not isinstance(test["name"], str) or not re.fullmatch(r"[A-Za-z0-9_-]+", test["name"]):
            raise MacroError("test name must contain letters, numbers, '_' or '-'")
        if test["name"] in names or not isinstance(test["top"], str) or not IDENTIFIER.fullmatch(test["top"]):
            raise MacroError("duplicate test name or invalid test top")
        names.add(test["name"])
        source_group(root, {"sources": test["sources"]}, "test")
    if data.get("netlist") is not None:
        data["netlist"] = source_group(root, data["netlist"], "netlist")
    dependencies = data.setdefault("dependencies", [])
    if not isinstance(dependencies, list):
        raise MacroError("dependencies must be a list")
    dep_names = set()
    for dep in dependencies:
        fields(dep, {"name", "sources", "include_dirs", "defines", "functional"}, {"name", "sources"}, "dependency")
        name = dep["name"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in dep_names:
            raise MacroError("invalid or duplicate dependency name")
        dep_names.add(name)
        if type(dep.get("functional", False)) is not bool:
            raise MacroError("dependency functional must be a boolean")
        source_group(root, {k: v for k, v in dep.items() if k not in {"name", "functional"}}, f"dependency {name}")
    return data


def namespace(manifest: dict) -> str:
    # Full 128-bit UID, compacted to 25 base36 characters, preserves identity
    # while leaving room for owned definitions within a 32-character cell name.
    value = int(manifest['uid'], 16)
    encoded = ""
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyz"
    while value:
        value, remainder = divmod(value, 36)
        encoded = alphabet[remainder] + encoded
    return "m" + encoded.rjust(25, "0") + "_"


def owned_name(prefix: str, original: str) -> str:
    return prefix + hashlib.sha256(original.encode()).hexdigest()[:5]


def valid_owned_name(manifest: dict, name: str) -> bool:
    return bool(re.fullmatch(re.escape(namespace(manifest)) + r"[A-Za-z0-9_]{1,5}", name))


def cell_name(manifest: dict) -> str:
    return manifest["top"]
