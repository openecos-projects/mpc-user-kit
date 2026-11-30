# User Kit Repository Maintenance

[中文说明](../cn/development.md)

This repository owns the template, tools, tests, and user documentation. Make changes here and commit to main; users clone this repository directly. Python tools live in src/mpc_macro. make setup uses an editable installation so source edits take effect immediately. macro.json is a user input that should be committed in design repositories; this template repository only commits macro.json.in.

```sh
make setup
make unit-test smoke-test
make docs-site-install docs-site-check
git add -A
make source-tree-check
git diff --cached --check
```

smoke-test validates initialization, RTL tests, waves, export, and cleanup in a temporary project without modifying the current design. CI runs functional checks on main pushes and PRs. Python 3.11 or later is required; CI uses 3.12. The Verilator baseline is 5.050; documentation builds use Node 24.

User docs live in docs/cn and docs/en. scripts/config/docs.json selects site pages; this maintenance page is outside the user tutorial navigation. The theme lives in scripts/docs-site; make docs-site-dev starts local preview. To enable Pages in the public repository, select GitHub Actions under Settings → Pages. Documentation updates on main build and deploy automatically. The default site prefix is /mpc-user-kit/; set DOCS_BASE when using another repository name.

Do not commit build, dist, .venv, Python packaging outputs, or node_modules. make clean removes builds and Python caches while keeping configuration, sources, installed tools, and exports. Follow the user export guide for deliveries.
