# Get the User Kit

[中文说明](../cn/user-kit.md)

Clone the User Kit repository provided for the project. Use a fresh directory for each new design.

```sh
git clone https://github.com/openecos-projects/mpc-user-kit.git user-kit
cd user-kit
make setup
make init
make doctor
make check
```

Requirements: Python 3.11+, pyslang 12.2.0, Verilator, a C++ compiler, make, and zlib/lz4 development packages for waveform builds. CI pins Verilator 5.050. `doctor` reports local versions without upgrading tools.

Run `make init` once to create a persistent UID. Commit `macro.json`, RTL, tests, and dependency configuration. A new independent design needs a new UID; revisions of the same macro retain their UID. Update kit tools and documentation while preserving your manifest and design, then rerun all tests.

[User guide](user-guide.md) · [RTL export](macro-export.md)

Optionally describe the project in `macro.json`, for example `"describe": "UART controller"`. Empty or omitted descriptions are valid. `top` selects the source module, defaulting to `MacroTop`. Editing the description does not change the UID, top cell name, or RTL fingerprint.
