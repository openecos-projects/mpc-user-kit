# Macro User Kit

[中文说明](README.md)

[Online documentation](https://openecos-projects.github.io/mpc-user-kit/)

Connect your design, simulate it with Verilator, and export RTL for the team's backend tools.

Run the [two-file example](docs/en/simulation-regression.md) immediately with `make bare` (Icarus) or `make bare-verilator` (Verilator). For full checks and export, prepare Python 3.11+, Verilator 5.050, a C++ compiler and make. Waveforms require the zlib and lz4 development packages.

```sh
make setup
make init
make doctor
# Update RTL, tests, and macro.json.
make check
make trace
make export
```

User designs have 109 bidirectional IO bits and one `clock`. The SoC selects a slot and its [operating clock](docs/en/macro-interface.md) using dedicated pins or the management UART.

`make init` takes no name argument. Optionally fill in `macro.json.describe`; it defaults to an empty string and may be omitted. `macro.json.top` selects the source top, defaulting to `MacroTop`. The exported top is recorded in `artifact.json.cell` and does not depend on the description.

After all RTL tests pass, `make export` writes `dist/<uid>-<digest>/` and a matching tar archive. Submit the complete tar archive. Keep the template top `MacroTop` and the UID from `make init`. The integration team handles naming and physical implementation of each macro.

Optionally test a returned signal netlist by configuring `netlist.sources` and external functional models in `dependencies`, then running `make netlist-check`.

[User guide](docs/en/user-guide.md) · [Interface](docs/en/macro-interface.md) · [RTL export](docs/en/macro-export.md)

[Repository maintenance](docs/en/development.md)
