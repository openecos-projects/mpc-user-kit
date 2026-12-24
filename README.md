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

设计可用 73 位双向 IO，只接一个 `clock`，工作时钟由 SoC 在复位期间选择。见[工作时钟](docs/cn/macro-interface.md)。

`make init` 无需名称参数。项目说明可填写在 `macro.json.describe` 中，默认空字符串，也可以省略。源码顶层由 `macro.json.top` 指定，默认 `MacroTop`；导出顶层名称见 `artifact.json.cell`，不受说明文字影响。

`make export` 在全部 RTL 测试通过后生成 `dist/<uid>-<摘要>/` 和同名 tar。提交完整的 tar 包，保留模板顶层 `MacroTop` 和初始化生成的 UID。集成方负责统一命名和独立的宏后端实现。

需要测试返回的信号网表时，可选配置 `netlist.sources` 与外部功能模型 `dependencies`，执行 `make netlist-check`。

[接入指南](docs/cn/user-guide.md) · [接口](docs/cn/macro-interface.md) · [RTL 导出](docs/cn/macro-export.md)

[仓库维护](docs/cn/development.md)
