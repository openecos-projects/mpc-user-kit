# 仿真与波形

[English](../en/simulation-regression.md)

## 模板裸仿真

在 Kit 根目录运行 `make bare` 或 `make bare-verilator`，只需 make 和对应仿真工具链。两个入口直接编译 `rtl/MacroTop.sv` 和 `tests/MacroTb.sv`，不读取 `macro.json`，无需 Python、框架、PLL 或 PDK。默认测试成功时显示 `MACRO SMOKE PASS`。也可以直接执行以下两组命令中的一组。

```sh
iverilog -g2012 -s MacroTb -o smoke.vvp rtl/MacroTop.sv tests/MacroTb.sv
vvp smoke.vvp

verilator --binary --timing --assert --top-module MacroTb rtl/MacroTop.sv tests/MacroTb.sv
./obj_dir/VMacroTb
```

裸仿真不会加载依赖、检查逐位反馈或自动插入外部驱动争用监视器。提交前请使用完整流程。

## 设计验证

`make check` 重新准备 RTL、检查接口、运行 Verilator lint，并运行所有边界测试。`make check TEST=smoke` 选择指定测试。每个测试独立编译和运行。

`make lint`、`make check`、`make trace` 和 `make export` 会逐位模拟引脚回读，检查输入到输出数据或使能的组合反馈。允许输入位 2 驱动输出位 1 等单向路径。若输出又组合依赖同一引脚，或多根引脚构成组合环，应断开反馈或插入寄存器。`make netlist-check` 对网表执行相同检查。查看 `build/io-lint.log` 中的 `MacroIoLint.io_in[n]` 定位引脚。

工具根据展开后的设计识别可能读回的输入位。动态下标、整条总线传递和无法确定的位选会保守地检查所有引脚。

每项测试都要在测试顶层直接实例化一个名为 `dut` 的宏。工具展开实际参与仿真的设计，检查 `dut` 指向 `macro.json` 的 `top`（默认 `MacroTop`）。修改顶层时要同时修改测试台。导出和框架接入会重新检查，RTL 与网表各自使用相同的约定。

`make trace` 自动生成 `build/waves/rtl-<test>.fst`；`make wave TEST=smoke` 使用 GTKWave 打开。测试无需自己写 `$dumpfile`。

每个边界测试顶层都要声明 `bit test_passed;`，保持初值 0。先让 `dut.reset` 有效，最后一项检查通过后执行 `test_passed = 1;`，再调用 `$finish;`。失败用 `$fatal`。验收同时要求显式结束和成功标志。提前退出、事件耗尽或进程超时均失败。用户 RTL 和返回网表禁止调用 `$finish`、`$finish_and_return`、`$stop` 或 `$exit`，这些操作可能终止整个芯片的仿真。

公共监控器检查 `test_io_oe & dut.io_oe`，重叠即失败。仿真开始以及复位或输出使能变化后，监控器等待 1 ps 让零延时逻辑稳定。复位有效时，全部 109 位 `dut.io_oe` 必须为零，即使时钟已停。测试结束前必须至少采样到一次有效复位。RTL 和返回网表使用相同规则。用户仍需检查功能与 IO 协议，双态仿真不覆盖四态或电气验证。

完成 RTL 验证后执行 `make export`，提交导出 RTL 给团队后端工具。

如需测试返回的信号网表，可选在 `macro.json` 中增加以下配置，再运行 `make netlist-check`：

```json
{
  "netlist": {"sources": ["netlist/macro.v"]},
  "dependencies": [{"name": "process-cells", "sources": ["models/cells.v"]}]
}
```

网表顶层应与导出 cell 名一致，顶层五端口保持一致；内部逻辑可由综合展平或重命名；`dependencies` 提供标准单元等外部 Verilog 功能模型。网表使用同一组边界测试，可用 `TEST=smoke` 选择。该入口只做功能测试，测试通过不等于形式等价证明。网表测试不是 RTL 导出的前置条件。

网表单独使用 `netlist.defines`。如果默认展开与 `SYNTHESIS=1` 不一致，请确认待验收的信号网表，在 `netlist.defines` 加入 `"SYNTHESIS": 1` 后重跑 `make netlist-check`，并将同一配置交给集成方。

日志在 `build/lint.log` 和 `build/tests/<rtl|netlist>-<test>/{compile,run}.log`。默认每个编译／运行进程超时 180 秒，可用 `TIMEOUT=600` 调整。`make clean-dry-run` 预览待清理目录；`make clean` 删除 build 和工具／测试目录中的 Python 缓存，保留 macro.json、设计源文件、dist 中的导出结果及工具环境。清理前停止正在运行的仿真。make 入口默认禁止写入 Python 字节码缓存。
