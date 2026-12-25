# 获取 User Kit

[English](../en/user-kit.md)

从项目提供的 User Kit 仓库克隆工程，每个新设计使用一个新目录。

```sh
git clone https://github.com/openecos-projects/mpc-user-kit.git user-kit
cd user-kit
make setup
make init
make doctor
make check
```

环境为 Python 3.11+、pyslang 12.2.0、Verilator、C++ 编译器、make，以及波形编译需要的 zlib/lz4 开发包。CI 固定 Verilator 5.050；`doctor` 输出本机版本，不会自动升级工具。

`make doctor` 独立编译并运行一个 FST 示例，检查编译、链接和波形输出，再检查逐位引脚回读。日志在 `build/doctor/`。缺少波形依赖时，仍可使用 `make check` 和 `make export`。在 Ubuntu 上可安装 `build-essential zlib1g-dev liblz4-dev`。多套工具共存时，使用 `export VERILATOR=/path/to/verilator` 选择 5.050。5.034 可以运行模板裸仿真，但其逐位检查可能把合法的跨位路径误报为组合环。

项目说明在 `macro.json` 的可选 `describe` 字段中填写，例如 `"describe": "串口控制器"`；留空或省略都可以。源码顶层由 `top` 指定，默认 `MacroTop`。修改说明不会改变 UID、顶层名称或 RTL 指纹。

`make init` 仅运行一次，生成持久 UID。提交 `macro.json`、RTL、测试和依赖配置到自己的仓库。复制旧项目开始新设计时必须生成新 UID；同一宏的修订保留原 UID。升级 Kit 时只更新工具和文档，保留自己的 `macro.json` 与设计文件，重新运行全部测试。

[用户指南](user-guide.md) · [RTL 导出](macro-export.md)
