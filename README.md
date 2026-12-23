# Macro User Kit

[English](README.en.md)

[在线文档](https://openecos-projects.github.io/mpc-user-kit/)

接入自己的设计，完成 Verilator 仿真，导出 RTL 后提交团队后端工具。

```sh
make setup
make init
make doctor
# 修改 RTL、测试和 macro.json
make check
make trace
make export
```

需要 100 MHz 时，在 `macro.json` 顶层添加 `"clock": {"source":"pll","frequency_mhz":100}`。省略时使用 50 MHz 板钟。见[时钟选择](docs/cn/macro-interface.md)。

`make init` 无需名称参数。项目说明可填写在 `macro.json.describe` 中，默认空字符串，也可以省略。源码顶层由 `macro.json.top` 指定，默认 `MacroTop`；导出顶层名称见 `artifact.json.cell`，不受说明文字影响。

`make export` 在全部 RTL 测试通过后生成 `dist/<uid>-<摘要>/` 和同名 tar。将其中的 `rtl/design.sv`、`rtl.f` 和 `artifact.json` 交给团队后端工具。导出保留源码中的模块名称。提交后端前确定团队认可的唯一顶层名，并同步修改 RTL、测试中的实例类型和 macro.json.top；artifact.json.cell 与 top 相同。UID 仅用于交付身份，不再参与模块命名。

需要测试返回的信号网表时，可选配置 `netlist.sources` 与外部功能模型 `dependencies`，执行 `make netlist-check`。

[接入指南](docs/cn/user-guide.md) · [接口](docs/cn/macro-interface.md) · [RTL 导出](docs/cn/macro-export.md)

[仓库维护](docs/cn/development.md)
