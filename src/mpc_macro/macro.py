#!/usr/bin/env python3
"""Single-macro development, simulation and RTL export."""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from .simulation import io_lint_args, run, simulate, verilator_flags
from .clean import workspace_lock
from .doctor import doctor
from .macro_contract import (ARTIFACT_FORMAT, INTERFACE, MacroError, cell_name, child, digest,
                            load_manifest, read_json, write_json)
from .macro_package import archive, seal, verify
from .svtools import (check_netlist, check_synthesis_view, check_test_dut, library_texts,
                      normalize, normalized_tests, parse_group)


def initialize(root: Path) -> None:
    if (root / "macro.json").exists():
        raise MacroError("macro.json already exists; keep its UID stable through backend and handoff")
    data = read_json(root / "macro.json.in")
    data.update(uid=uuid.uuid4().hex)
    write_json(root / "macro.json", data)
    print(f"Initialized macro; cell name: {cell_name({**data, 'top': data.get('top', 'MacroTop')})}")


def prepare(root: Path) -> tuple[dict, Path]:
    manifest = load_manifest(root)
    libraries = library_texts(root, manifest["dependencies"])
    design, definitions = normalize(root, manifest["rtl"], manifest["top"],
                                [text for _, text in libraries])
    tests = normalized_tests(root, manifest, definitions)
    output = root / "build/prepared"
    output.mkdir(parents=True, exist_ok=True)
    (output / "design.sv").write_text(design, encoding="utf-8")
    for test in tests:
        (output / f"test-{test['name']}.sv").write_text(test.pop("text"), encoding="utf-8")
    dependencies = []
    for index, (name, text) in enumerate(libraries):
        source = output / f"library-{index}.sv"
        source.write_text(text, encoding="utf-8")
        dependencies.append({"name": name, "sha256": digest(source), "local_source": str(source)})
    state = {"cell": cell_name(manifest), "uid": manifest["uid"], "interface": INTERFACE,
             "rtl_sha256": digest(output / "design.sv"), "definitions": definitions,
             "dependencies": dependencies, "tests": tests}
    write_json(output / "prepared.json", state)
    print(f"Prepared {state['cell']} ({state['rtl_sha256'][:12]})")
    return state, output


def lint(root: Path, state: dict, prepared: Path, verilator: str, timeout: int,
         *, view: str = "rtl") -> None:
    source = "design.sv" if view == "rtl" else "netlist.sv"
    inputs = [str(prepared / source), *[dep["local_source"] for dep in state["dependencies"]]]
    common = [verilator, "--lint-only", *verilator_flags()]
    run([*common, "--top-module", state["cell"], *inputs], root, root / "build/lint.log", timeout)
    log = root / "build/io-lint.log"
    try:
        run([*common, *io_lint_args(state["cell"]), *inputs], root, log, timeout)
    except MacroError as exc:
        if "UNOPTFLAT" in log.read_text(errors="replace"):
            raise MacroError(f"check combinational pad feedback in {log}. "
                             "Run make doctor to verify per-pin lint support (CI uses Verilator 5.050).") from exc
        raise


def netlist(root: Path, state: dict, prepared: Path) -> None:
    manifest = load_manifest(root)
    libraries = [Path(dep["local_source"]).read_text(encoding="utf-8") for dep in state["dependencies"]]
    text = check_netlist(root, manifest, libraries)
    (prepared / "netlist.sv").write_text(text, encoding="utf-8")


def export_rtl(root: Path, state: dict, prepared: Path) -> Path:
    manifest = load_manifest(root)
    # A check/export can run long enough for an editor to save a new design.
    # Never combine previously tested RTL with a different source snapshot.
    libraries = library_texts(root, manifest["dependencies"])
    current_design, current_definitions = normalize(
        root, manifest["rtl"], manifest["top"], [text for _, text in libraries])
    current_tests = normalized_tests(root, manifest, current_definitions)
    expected_deps = [{"name": name, "sha256": hashlib.sha256(text.encode()).hexdigest()}
                     for name, text in libraries]
    if (state["uid"] != manifest["uid"] or state["cell"] != cell_name(manifest)
            or state["definitions"] != current_definitions
            or state["rtl_sha256"] != hashlib.sha256(current_design.encode()).hexdigest()
            or (prepared / "design.sv").read_text(encoding="utf-8") != current_design
            or [{k: v for k, v in dep.items() if k != "local_source"}
                for dep in state["dependencies"]] != expected_deps
            or [{k: v for k, v in test.items() if k != "text"} for test in current_tests] != state["tests"]
            or any((prepared / f"test-{test['name']}.sv").read_text(encoding="utf-8") != test["text"]
                   for test in current_tests)
            or any(Path(dep["local_source"]).read_text(encoding="utf-8") != text
                   for dep, (_, text) in zip(state["dependencies"], libraries))):
        raise MacroError("design, tests or dependencies changed after prepare; rerun make export")
    check_synthesis_view(root, manifest["rtl"], current_design)
    # The Python export API can also be called independently of the CLI.
    for test in current_tests:
        check_test_dut(test["text"], test["top"], state["cell"],
                       [current_design, *(text for _, text in libraries)])
    destination_root = root / "dist"
    destination_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".rtl-export-", dir=destination_root) as temp:
        staging = Path(temp)
        (staging / "rtl").mkdir()
        shutil.copy2(prepared / "design.sv", staging / "rtl/design.sv")
        views = {"rtl": "rtl/design.sv"}
        (staging / "rtl.f").write_text("rtl/design.sv\n", encoding="utf-8")
        tests = []
        for test in state["tests"]:
            destination = f"tests/{test['name']}.sv"
            (staging / "tests").mkdir(exist_ok=True)
            shutil.copy2(prepared / f"test-{test['name']}.sv", staging / destination)
            tests.append({**test, "source": destination})
        # Retain the editable source, but never bundle proprietary dependency models.
        source_paths = set(manifest["rtl"]["sources"])
        source_paths.update(path for test in manifest["tests"] for path in test["sources"])
        # Capture files actually read by the preprocessor, including headers next to sources.
        groups = [manifest["rtl"]] + [{**manifest["rtl"], "sources": test["sources"]}
                                     for test in manifest["tests"]]
        for group in groups:
            tree = parse_group(root, group)
            for buffer in tree.sourceManager.getAllBuffers():
                path = Path(tree.sourceManager.getFullPath(buffer))
                if path.is_absolute() and path.is_file():
                    source_paths.add(path.resolve().relative_to(root.resolve()).as_posix())
        for relative in sorted(source_paths):
            source = child(root, relative)
            target = staging / "source" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        # Tar archives contain files only. Preserve otherwise empty include
        # search directories so the editable snapshot remains reproducible.
        for relative in manifest["rtl"]["include_dirs"]:
            target = staging / "source" / relative
            if not target.exists():
                target.mkdir(parents=True)
                (target / ".mpc-include-dir").write_text("")
        write_json(staging / "source/macro.json", {**manifest, "netlist": None})
        # Validate the actual copied snapshot, not only the live files read
        # before copying. An editor may save a header while export is running.
        snapshot_design, snapshot_definitions = normalize(
            staging / "source", manifest["rtl"], manifest["top"], [text for _, text in libraries])
        snapshot_tests = normalized_tests(staging / "source", manifest, snapshot_definitions)
        if (snapshot_design != current_design or snapshot_tests != current_tests
                or (staging / "rtl/design.sv").read_text(encoding="utf-8") != current_design
                or any((staging / "tests" / f"{test['name']}.sv").read_text(encoding="utf-8") != test["text"]
                       for test in current_tests)):
            raise MacroError("source snapshot changed during export; rerun make export")
        check_synthesis_view(staging / "source", manifest["rtl"], snapshot_design)
        metadata = seal(staging, {
            "format": ARTIFACT_FORMAT, "kind": "rtl-export", "interface": INTERFACE, "uid": manifest["uid"],
            "describe": manifest["describe"], "cell": state["cell"], "views": views,
            "rtl_sha256": state["rtl_sha256"], "tests": tests,
            "dependencies": [{k: v for k, v in dep.items() if k != "local_source"}
                             for dep in state["dependencies"]],
        })
        stem = f"{manifest['uid']}-{metadata['content_sha256'][:16]}"
        destination = destination_root / f"{stem}.tar"
        directory = destination_root / stem
        if directory.exists():
            if verify(directory) != metadata:
                raise MacroError(f"existing RTL export differs: {directory}")
        # Check the existing release before replacing its matching archive.
        archive(staging, destination)
        if not directory.exists():
            staging.rename(directory)
    print(f"Exported RTL: {directory / 'rtl/design.sv'}")
    print(f"Top cell: {state['cell']}; manifest: {directory / 'artifact.json'}")
    print(f"RTL archive: {destination}")
    return destination


def execute(root: Path, args) -> None:
    if args.command == "doctor":
        doctor(root, args.verilator, args.timeout)
        return
    if args.command == "init":
        initialize(root)
        return
    state, output = prepare(root)
    if args.command in {"lint", "check", "trace", "export"}:
        lint(root, state, output, args.verilator, args.timeout)
    if args.command in {"check", "trace", "export", "netlist-check"}:
        view = "netlist" if args.command == "netlist-check" else "rtl"
        if view == "netlist":
            netlist(root, state, output)
            lint(root, state, output, args.verilator, args.timeout, view=view)
        simulate(root, state, output, verilator=args.verilator, timeout=args.timeout,
                 selected=getattr(args, "test", None), trace=args.command == "trace", view=view)
    if args.command == "export":
        export_rtl(root, state, output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--verilator", default="verilator")
    parser.add_argument("--timeout", type=int, default=180)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("doctor")
    for name in ("prepare", "lint", "check", "trace", "netlist-check", "export"):
        command = sub.add_parser(name)
        if name in ("check", "trace", "netlist-check"):
            command.add_argument("--test")
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        if args.timeout <= 0:
            raise MacroError("timeout must be positive")
        with workspace_lock(root):
            execute(root, args)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('interrupted; build processes stopped', file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
