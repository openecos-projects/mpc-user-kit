# 仿真与波形

[English](../en/simulation-regression.md)

`make check` 重新准备 RTL、检查接口、运行 Verilator lint，并运行所有边界测试。`make check TEST=smoke` 选择指定测试。每个测试独立编译和运行。

`make trace` 自动生成 `build/waves/rtl-<test>.fst`；`make wave TEST=smoke` 使用 GTKWave 打开。测试无需自己写 `$dumpfile`。

工具自动检查 `test_io_oe & dut.io_oe`，重叠即失败。测试应覆盖复位、功能与 IO 协议；双态仿真通过不代表四态或电气验证完成。

完成 RTL 验证后执行 `make export`，提交导出 RTL 给团队后端工具。

如需测试返回的信号网表，可选在 `macro.json` 中增加以下配置，再运行 `make netlist-check`：

```json
{
  "netlist": {"sources": ["netlist/macro.v"]},
  "dependencies": [{"name": "process-cells", "sources": ["models/cells.v"]}]
}
```

网表顶层应与导出 cell 名一致，顶层五端口保持一致；内部逻辑可由综合展平或重命名；`dependencies` 提供标准单元等外部 Verilog 功能模型。网表使用同一组边界测试，可用 `TEST=smoke` 选择。该入口只做功能测试，测试通过不等于形式等价证明。网表测试不是 RTL 导出的前置条件。

日志在 `build/lint.log` 和 `build/tests/<rtl|netlist>-<test>/{compile,run}.log`。默认每个编译／运行进程超时 180 秒，可用 `TIMEOUT=600` 调整。`make clean-dry-run` 预览待清理目录；`make clean` 删除 build 和工具／测试目录中的 Python 缓存，保留 macro.json、设计源文件、dist 中的导出结果及工具环境。清理前停止正在运行的仿真。make 入口默认禁止写入 Python 字节码缓存。
