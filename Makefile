.DEFAULT_GOAL := help
SHELL := /bin/bash
export PYTHONDONTWRITEBYTECODE := 1
PYTHON ?= $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)
VERILATOR ?= verilator
IVERILOG ?= iverilog
VVP ?= vvp
GTKWAVE ?= gtkwave
TIMEOUT ?= 180
TOOL = $(PYTHON) -m mpc_macro.macro --root "$(CURDIR)" --verilator "$(VERILATOR)" --timeout $(TIMEOUT)
TEST_ARG = $(if $(TEST),--test "$(TEST)",)
.PHONY: help setup init prepare lint check trace netlist-check export wave clean clean-dry-run doctor bare bare-verilator
help:
	@printf '%s\n' 'Single-macro User Kit' '  bare | bare-verilator (two-file template, no setup)' '  setup | init | doctor' '  check | trace | wave | export' '  prepare | lint | netlist-check' '  clean-dry-run | clean (keeps dist/ and macro.json)' 'Optional project description: macro.json describe. Source top: macro.json top (default MacroTop).'
setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -e .
init:
	$(TOOL) init
doctor:
	$(TOOL) doctor
# Standalone two-file example. Use check for manifest sources and monitors.
bare:
	@mkdir -p build/bare
	"$(IVERILOG)" -g2012 -s MacroTb -o build/bare/smoke.vvp rtl/MacroTop.sv tests/MacroTb.sv
	"$(VVP)" build/bare/smoke.vvp
bare-verilator:
	@mkdir -p build/bare
	"$(VERILATOR)" --binary --timing --assert --top-module MacroTb --Mdir build/bare/obj rtl/MacroTop.sv tests/MacroTb.sv
	build/bare/obj/VMacroTb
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
