# RTL export

[中文说明](../cn/macro-export.md)

After connecting and simulating your design, run `make export` and submit the output to the team's backend tools. Export first prepares RTL, checks the interface, runs Verilator lint, and executes every boundary test. `TEST=...` does not reduce export validation.

```sh
make export
# Increase the per-process compilation/runtime timeout for larger designs.
make export TIMEOUT=600
```

Outputs are `dist/<uid>-<first16-content-digest>/` and a matching `.tar`. Use the directory directly or transfer the archive.

| File | Purpose |
| --- | --- |
| `rtl/design.sv` | Canonical RTL containing the MacroTop boundary and user design, with includes/macros expanded and original names preserved |
| `rtl.f` | RTL file list; read with `-F` to resolve paths relative to the list |
| `artifact.json` | Top cell, UID, interface version, RTL fingerprint, dependencies, and file checksums |
| `tests/<name>.sv` | Boundary tests retaining source names |
| `source/` | Editable snapshots of user RTL, tests, and included files |

The exported `artifact.json.cell` equals `macro.json.top`. Keep the default `MacroTop`. The integration team tracks independent projects by UID and coordinates naming. Editing the optional `describe` changes the archive digest while leaving the top name and RTL fingerprint intact.

Submit the complete tar archive with format 3, kind `rtl-export` and interface `mpc109-v1`. Modules, interfaces and packages keep their names. The `rtl_sha256` field identifies canonical RTL and `content_sha256` identifies the complete revision. For an interface mismatch, check the Kit version and the 109-bit RTL and testbench ports, then export again.

The archive contains a single expanded RTL view. Export expands the design and headers with `SYNTHESIS=1` and requires a byte-for-byte match with the canonical RTL under test. If the views differ, export stops. To select the synthesis branch, add `"SYNTHESIS": 1` to `rtl.defines` in `macro.json` and rerun `make check` and `make export`. Testbenches inherit the RTL include paths and all other defines. The Kit removes `SYNTHESIS` from the testbench predefines to keep simulation assertions active. You can also move simulation-only logic to the testbench. The snapshot in `source/macro.json` records the selected defines. Backend flags cannot restore a branch removed during preprocessing.

Declare external functional cell models in `dependencies`. They keep their library names; exports record normalized model checksums, and models are supplied separately. `rtl.f` lists only user design RTL; configure external libraries in the consuming tools.

For cell models containing `specify` timing blocks, set `"functional": true` on the dependency to generate a functional simulation view with those blocks removed. Original files remain unchanged. This option defaults to false; verification here is functional, and model checksums depend on the selected view.

For ICsprout55, name the dependency `ics55-9t-basic`, set `"functional": true` and list the same BASIC signal models as the frame in 9THVT, 9TLVT, 9TSVT order. Only for this library, the shared tools connect `delayed_*` inputs previously driven by timing checks to their pins at zero delay and preserve internal inversions. The source files remain unchanged. Exercise sequential cells with `make netlist-check`. The frame checks the functional view SHA-256 on import, so verify model versions and order before export.

Identical contents produce the same directory and tar on repeated exports. After changing a design, rerun tests and export while retaining its UID. `build/prepared/` is a regenerable working directory; submit a fixed revision from `dist/`.

Netlist testing is an optional separate step described in the [simulation guide](simulation-regression.md). RTL export does not require a netlist and excludes any configured netlist from its outputs.

Before export, the tool checks that RTL, tests, and dependencies still match the prepared/simulated contents. Edits during simulation cause export to fail; rerun `make export`. Empty marker files preserve otherwise unused include directories in the editable source snapshot so the extracted directory structure remains usable.

After copying, the tool regenerates RTL and tests from the packaged source snapshot and compares them with the validated contents, catching edits during the copy. A failed check of an existing release directory preserves its matching tar and reports an error. Duplicate module definitions between design and dependency models, or between dependency libraries, are also errors.

Run one build, export, or cleanup command at a time in each workspace. A concurrent command reports an error and preserves the active files; retry once the first finishes. Ctrl-C stops the active tool process before releasing the workspace. The generated `.mpc-workspace.lock` is ignored by Git; leave it in place without editing or deleting it.
