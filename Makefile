.DEFAULT_GOAL := help
SHELL := /bin/bash
export PYTHONDONTWRITEBYTECODE := 1
PYTHON ?= $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)
VERILATOR ?= verilator
GTKWAVE ?= gtkwave
TIMEOUT ?= 180
TOOL = $(PYTHON) -m mpc_macro.macro --root "$(CURDIR)" --verilator "$(VERILATOR)" --timeout $(TIMEOUT)
TEST_ARG = $(if $(TEST),--test "$(TEST)",)
.PHONY: help setup init prepare lint check trace netlist-check export wave clean clean-dry-run doctor
help:
	@printf '%s\n' 'Single-macro User Kit' '  setup | init | doctor' '  check | trace | wave | export' '  prepare | lint | netlist-check' '  clean-dry-run | clean (keeps dist/ and macro.json)' 'Optional project description: macro.json describe. Source top: macro.json top (default MacroTop).'
setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -e .
init:
	$(TOOL) init
doctor:
	$(PYTHON) -c 'import sys, pyslang; assert sys.version_info >= (3, 11); print("Python", sys.version.split()[0], "pyslang", pyslang.__version__)'
	$(VERILATOR) --version
	@printf '%s\n' 'CI baseline: Verilator 5.050; C++ compiler and make are required.'
prepare lint:
	$(TOOL) $@
check trace netlist-check:
	$(TOOL) $@ $(TEST_ARG)
export:
	$(TOOL) export
wave:
	$(GTKWAVE) build/waves/rtl-$(if $(TEST),$(TEST),smoke).fst
clean clean-dry-run:
	$(PYTHON) -B -m mpc_macro.clean --root "$(CURDIR)" $(if $(filter clean-dry-run,$@),--dry-run,)

# Repository maintenance (not needed for a user design).
.PHONY: unit-test source-tree-check docs-check docs-site-install docs-site-prepare docs-site-dev docs-site-build docs-site-preview docs-site-check
unit-test:
	$(PYTHON) -m unittest discover -s tests/python -p 'test_*.py'
source-tree-check:
	$(PYTHON) scripts/check_source_tree.py --root "$(CURDIR)"
docs-check:
	$(PYTHON) scripts/check_docs.py
docs-site-install:
	npm --prefix scripts/docs-site ci
docs-site-prepare:
	$(PYTHON) scripts/prepare_docs_site.py --root "$(CURDIR)" --output "$(CURDIR)/build/docs-site"
docs-site-dev: docs-site-prepare
	npm --prefix scripts/docs-site run dev
docs-site-build: docs-site-prepare
	npm --prefix scripts/docs-site run build
docs-site-preview:
	npm --prefix scripts/docs-site run preview
docs-site-check: docs-check docs-site-build

.PHONY: smoke-test
smoke-test:
	$(PYTHON) scripts/test_template.py --verilator "$(VERILATOR)"
