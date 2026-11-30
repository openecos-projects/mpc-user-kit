# User Kit 仓库维护

[English](../en/development.md)

本仓库是模板、工具、测试和用户文档的源码仓库。直接在这里修改并提交到 main，用户 clone 本仓库。Python 工具位于 src/mpc_macro，make setup 使用可编辑安装，修改后立即生效。设计配置 macro.json 是用户应提交的输入；模板仓库自身只提交 macro.json.in。

```sh
make setup
make unit-test smoke-test
make docs-site-install docs-site-check
git add -A
make source-tree-check
git diff --cached --check
```

smoke-test 在临时项目中验证初始化、RTL 测试、波形、导出和清理，不修改当前设计。CI 在 main 的 push 和 PR 时运行这些功能验证。Python 需要 3.11 以上，CI 使用 3.12；Verilator 基线为 5.050，文档站使用 Node 24。

用户文档位于 docs/cn 和 docs/en。scripts/config/docs.json 选择文档站页面；本维护页不属于用户教程导航。文档主题在 scripts/docs-site，make docs-site-dev 可本地预览。公开仓库启用 Pages 时，在 Settings → Pages 选择 GitHub Actions；main 的文档更新会自动构建并部署。默认站点前缀是 /mpc-user-kit/，更换仓库名时通过 DOCS_BASE 设置对应前缀。

build、dist、.venv、Python 打包产物和 node_modules 不提交。make clean 清理构建与 Python 缓存，保留自己的配置、源码、工具环境和导出结果。正式交付按用户导出文档执行。
