# 用户接入指南

[English](../en/user-guide.md)

一个 User Kit 对应一个 macro。修改 `rtl/MacroTop.sv`，直接接入自己的设计；需要接口转换时只在这个边界做一次适配。测试直接实例化原始顶层，实例名固定为 `dut`，外部驱动使能向量固定为 `test_io_oe[108:0]`。测试顶层声明 `bit test_passed;`，在全部检查通过后、`$finish` 前置 1。

`make init` 生成的 `macro.json` 只保留 UID、可选说明和 RTL 源文件清单：

```json
{
  "uid": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "describe": "",
  "rtl": {"sources": ["rtl/MacroTop.sv"]}
}
```

示例 UID 仅作说明，实际使用 make init 自动生成的值并保持稳定。`rtl.sources` 按依赖顺序列出文件，不自动扫描目录。路径相对项目根目录，禁止越界路径和空白字符。

源码顶层默认 `MacroTop`；测试默认 `[{"name":"smoke","top":"MacroTb","sources":["tests/MacroTb.sv"]}]`，所以沿用模板时无需填写 top 和 tests。格式默认 1，接口默认 mpc109-v1；include_dirs、defines、dependencies 默认为空，不配置 netlist 即只使用 RTL。这些默认值只在读取时补齐，不会改写你的配置。

需要时再添加 `top`、`rtl.include_dirs`、`rtl.defines`、`dependencies` 或 `tests`。显式 tests 会替换默认列表，不能留空；每项包含 name、top、sources，并共享 RTL 的 include/define 配置。测试不能重复定义设计模块。

```sh
make check
make trace TEST=smoke
make export
```

`make prepare` 展开 include 和编译宏，保留 module、interface 和 package 原名。`build/prepared/prepared.json` 记录顶层、定义列表及 RTL 指纹。

`make export` 保留源码中的顶层名称，`artifact.json.cell` 与 `macro.json.top` 一致。沿用模板的 `MacroTop`，将 `dist/` 中的完整 tar 包交给集成方。标准单元、SRAM 等外部功能模型通过 `dependencies` 声明并保留库原名。

当前工具不支持 bind/config/defparam、嵌套设计声明、UDP、program、virtual interface 和 unconnected_drive 指令。全局类型应放进 package，import 应放在 module/interface/package 的作用域内。时间单位使用 timescale 指令或作用域内 timeunit，不在 compilation-unit 作用域声明。无法解析的跨层引用会报错。

测试需使用自包含的 SystemVerilog 源文件。当前不支持外部工作目录、未声明的数据文件、DPI、动态加载库或其他语言源。

提交的 RTL、测试台和返回网表均不允许使用 `$readmemh` 或 `$readmemb`。裸仿真能读取的本地文件不会随包交付。请用 SystemVerilog 常量或 `case` 表达 ROM 内容。

修改设计后重新测试并导出，保留 UID；导出内容摘要会随版本变化。
