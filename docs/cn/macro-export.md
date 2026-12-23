# RTL 导出

[English](../en/macro-export.md)

用户完成接入与仿真后，执行 `make export`，将导出结果提交团队后端工具。工具先重新准备 RTL，检查接口，运行 Verilator lint 和全部边界测试，通过后才导出。`TEST=...` 不会缩减导出前的测试范围。

```sh
make export
# 大型设计可延长每个编译／运行进程的超时
make export TIMEOUT=600
```

产物为 `dist/<uid>-<内容摘要前16位>/` 和同名 `.tar`。目录中的文件可直接使用，tar 用于传输。

| 文件 | 用途 |
| --- | --- |
| `rtl/design.sv` | 包含 MacroTop 边界和用户设计的规范 RTL，已展开 include／编译宏，保留源码名称 |
| `rtl.f` | RTL 文件清单，使用 `-F` 时路径相对清单所在目录 |
| `artifact.json` | 顶层 cell、UID、接口版本、RTL 指纹、依赖与文件摘要 |
| `tests/<name>.sv` | 保留源码名称的边界测试 |
| `source/` | 用户 RTL、测试及实际 include 的可编辑快照 |

板钟包省略 `artifact.json.clock`，接收方按 50 MHz 处理。PLL 包必须保留这个字段，其中记录 `pll` 和 100 MHz。可编辑快照 `source/macro.json` 保留完整时钟配置。团队后端按该频率实现用户设计，集成方从 tar 自动读取[时钟选择](macro-interface.md)。更改时钟后必须重新导出，用新 tar 配套新网表，不能只改组装配置。

`artifact.json.cell` 是团队后端工具应使用的顶层名称。它与 `macro.json.top` 相同，默认 `MacroTop`。提交后端前应与团队确定唯一顶层名，并同步修改 RTL、测试引用和 `top`；工具不会替用户改名。可选 `describe` 只保存项目说明，并写入导出元数据；修改说明不会改变 cell 名或 RTL 指纹，但会改变完整导出版本的内容摘要。

module、interface、package 保留原名，不追加 UID 或哈希。UID 仅区分宏身份，`rtl_sha256` 区分规范 RTL 内容，`content_sha256` 区分完整导出版本。导出格式为 3，类型为 `rtl-export`，不再包含 `renames`。已完成后端的旧交付应继续使用旧 cell 名及其配套视图，不要重新导出后混用。

外部单元功能模型通过 `dependencies` 声明，保留库原名；导出记录规范化模型摘要，模型单独提供。`rtl.f` 只列出用户设计 RTL，所需外部库由使用方配置。

若提供的单元模型包含 `specify` 时序块，可在对应 dependency 中设置 `"functional": true`，生成去掉时序块的功能仿真视图，原始模型文件保持不变。默认不启用该选项；这里仅进行功能验证，模型摘要取决于所选视图。

接入 ICsprout55 时，依赖名用 `ics55-9t-basic`，设置 `"functional": true`，按 9THVT、9TLVT、9TSVT 的顺序列出与框架一致的 BASIC 信号模型。共享工具会把时序检查原本驱动的 `delayed_*` 零延时接回输入，保留模型内部的反相信号。这个处理仅用于该命名库，不会修改原文件。可用 `make netlist-check` 验证带触发器的网表。导出前确认模型版本和顺序，框架会比对功能视图的 SHA-256。

同一份内容重复导出得到同一版本目录和 tar；修改设计后重新测试、导出，保留原 UID。`build/prepared/` 是可重新生成的工作目录，提交时使用 `dist/` 中的固定版本。

网表测试是可选的独立步骤，见[仿真说明](simulation-regression.md)。RTL 导出不要求先提供网表，也不会把已配置的网表放进导出结果。

导出前会再次核对 RTL、测试和依赖是否与本轮准备／仿真的内容一致。如果仿真期间修改了设计或测试，导出会报错，需要重新运行 `make export`。源码快照会用空标记文件保留配置中未使用的 include 目录，保证解包后的目录结构可复用。

复制完成后还会从包内源码快照重新生成 RTL 和测试，与已验证内容比较，防止复制期间保存文件导致交付版本不一致。已有版本目录若校验失败，会保留其对应 tar 并报错。用户设计与依赖库、不同依赖库之间的重复模块定义也会作为错误处理。

同一个工作目录一次运行一个构建／导出／清理命令；第二个命令会报错并保留正在使用的文件，等前一个结束后重试即可。按 Ctrl-C 会停止当前工具进程后释放工作目录。`.mpc-workspace.lock` 是自动生成、被 Git 忽略的运行锁，保留即可，无需手工填写或删除。
