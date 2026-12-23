# Macro User Kit

[中文说明](README.md)

[Online documentation](https://openecos-projects.github.io/mpc-user-kit/)

Connect your design, simulate it with Verilator, and export RTL for the team's backend tools.

```sh
make setup
make init
make doctor
# Update RTL, tests, and macro.json.
make check
make trace
make export
```

For 100 MHz add `"clock": {"source":"pll","frequency_mhz":100}` to `macro.json`. Omitting the field selects the 50 MHz board clock. See [Clock selection](docs/en/macro-interface.md).

`make init` takes no name argument. Optionally fill in `macro.json.describe`; it defaults to an empty string and may be omitted. `macro.json.top` selects the source top, defaulting to `MacroTop`. The exported top is recorded in `artifact.json.cell` and does not depend on the description.

After all RTL tests pass, `make export` writes `dist/<uid>-<digest>/` and a matching tar archive. Give its `rtl/design.sv`, `rtl.f`, and `artifact.json` to the team's backend tools. Exports preserve source module names. Before backend work, choose a team-approved unique top name and update the RTL, testbench instance type, and macro.json.top together. artifact.json.cell equals top. The UID identifies deliveries without changing module names.

Optionally test a returned signal netlist by configuring `netlist.sources` and external functional models in `dependencies`, then running `make netlist-check`.

[User guide](docs/en/user-guide.md) · [Interface](docs/en/macro-interface.md) · [RTL export](docs/en/macro-export.md)

[Repository maintenance](docs/en/development.md)
