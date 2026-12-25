import copy
import io
import shutil
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from pyslang import syntax

from fixtures import ROOT, fixture, gate_netlist
from mpc_macro.macro import initialize, prepare, export_rtl, netlist
from mpc_macro.macro_contract import MacroError, cell_name, load_manifest, object_digest, read_json, write_json
from mpc_macro.macro_package import archive, unpack, verify
from mpc_macro.simulation import simulate
from mpc_macro.svtools import check_test_dut, interface, io_read_mask, library_texts, parse_group, parse_text, compile_tree, emit


class MacroContractTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.user = self.root / 'user'
        fixture(self.user, 'a' * 32, 23)


    def test_version_errors_report_received_and_expected_values(self):
        from mpc_macro.macro_package import seal
        from mpc_macro.macro_contract import read_json
        package = self.root / "export"
        meta = unpack(export_rtl(self.user, *prepare(self.user)), package)
        meta.pop("content_sha256")
        for key, value, message in (("interface", "mpc94-v1", "mpc94-v1.*expected 'mpc109-v1'.*109-bit"),
                                    ("format", 99, "format 99, expected 2 or 3")):
            seal(package, {**meta, key: value})
            with self.assertRaisesRegex(MacroError, message):
                verify(package)
        path = self.user / "macro.json"
        write_json(path, {**read_json(path), "interface": "mpc94-v1"})
        with self.assertRaisesRegex(MacroError, "macro.json interface 'mpc94-v1'.*mpc109-v1"):
            load_manifest(self.user)

    def test_dut_must_be_the_declared_top_for_both_views(self):
        rtl = self.user / 'rtl/design.sv'
        design = rtl.read_text()
        rtl.write_text(design + design[design.index('module MacroTop'):].replace('MacroTop', 'NewTop'))
        manifest = read_json(self.user / 'macro.json')
        manifest['top'] = 'NewTop'
        write_json(self.user / 'macro.json', manifest)
        state, prepared = prepare(self.user)
        shutil.copyfile(prepared / 'design.sv', prepared / 'netlist.sv')
        with self.assertRaisesRegex(MacroError, 'MacroTb.dut: expected NewTop, got MacroTop'):
            export_rtl(self.user, state, prepared)
        for view in ('rtl', 'netlist'):
            with self.subTest(view=view), patch('mpc_macro.simulation.run') as run:
                with self.assertRaisesRegex(MacroError, 'expected NewTop, got MacroTop'):
                    simulate(self.user, state, prepared, view=view, verilator='verilator', timeout=30)
                run.assert_not_called()

    def test_simulation_termination_is_reserved_for_the_bench(self):
        rtl = self.user / 'rtl/design.sv'
        original = rtl.read_text()
        for task in ('$finish', '$finish(1)', '$stop', '$exit', '$finish_and_return(0)'):
            with self.subTest(task=task):
                rtl.write_text('`define QUIT ' + task + '\n' + original.replace(
                    'module MacroTop', 'module Unused; initial `QUIT; endmodule\nmodule MacroTop'))
                with self.assertRaisesRegex(MacroError, 'not allowed in macro RTL'):
                    prepare(self.user)
        rtl.write_text(original + '// $finish\nmodule Note; initial $display("$stop"); endmodule\n')
        prepare(self.user)
        gate_netlist(self.user, 'a' * 32, 23)
        path = self.user / 'backend/design.v'
        path.write_text(path.read_text().replace('endmodule', 'initial #2 $finish; endmodule'))
        with self.assertRaisesRegex(MacroError, 'not allowed in macro RTL'):
            netlist(self.user, *prepare(self.user))

    def test_memory_initializers_require_packaged_data(self):
        gate_netlist(self.user, 'a' * 32, 23)
        for name in ('rtl/design.sv', 'tests/tb.sv', 'backend/design.v'):
            path = self.user / name
            original = path.read_text()
            for task in ('$readmemh', '$readmemb'):
                with self.subTest(source=name, task=task):
                    path.write_text('`define LOAD ' + task + '\n' + original.replace(
                        'endmodule', 'reg [7:0] mem [0:1]; initial `LOAD("table.hex", mem); endmodule'))
                    with self.assertRaisesRegex(MacroError, 'external memory data'):
                        netlist(self.user, *prepare(self.user))
            path.write_text(original + '// $readmemh\nmodule Note; initial $display("$readmemb"); endmodule\n')
            if name != 'backend/design.v':
                prepare(self.user)
            path.write_text(original)

    def test_recheck_normalized_bench_for_memory_dependencies(self):
        with self.assertRaisesRegex(MacroError, 'external memory data'):
            check_test_dut('module TB; bit test_passed; Chip dut(); reg mem [0:1]; '
                           'initial $readmemb("data", mem); endmodule', 'TB', 'Chip', ['module Chip; endmodule'])

    def test_pad_feedback_tracks_elaborated_input_selects(self):
        full = (1 << 109) - 1
        header = ('module Sink(input wire [108:0] a); endmodule '
                  'module Chip(input wire [108:0] io_in, input wire [6:0] idx); '
                  'localparam integer BIT = 2; wire q = io_in[BIT]; ')
        for body, expected in [
            ('wire y = io_in[108];', 4 | (1 << 108)),
            ('wire [7:0] y = io_in[15:8];', 0xff04),
            ('logic y; always_comb y = io_in[3];', 12),
            ('function logic f(); return io_in[4]; endfunction wire y = f();', 20),
            ('for (genvar i=0; i<2; ++i) begin : g wire y = io_in[i]; end', 7),
            ('Sink sink(.a(io_in[6]));', 68),
            ('Sink sink(.a(io_in));', full),
            ('wire y = io_in[idx];', full),
            ('wire y = io_in[io_in[6:0]];', full),
            ("wire y = io_in['x];", full),
            ('wire [3:0] y = io_in[idx +: 4];', full),
        ]:
            with self.subTest(body=body):
                self.assertEqual(io_read_mask(header + body + ' endmodule', 'Chip'), expected)

    def test_only_a_direct_dut_qualifies(self):
        sources = ['module Chip; endmodule']
        for body in ('Chip other(); // Chip dut()\n', 'if (1) begin : nested Chip dut(); end',
                     'Chip dut[1:0]();', 'logic dut;'):
            with self.subTest(body=body), self.assertRaisesRegex(MacroError, 'direct instance Chip dut'):
                check_test_dut(f'module TB; {body} endmodule', 'TB', 'Chip', sources)
        with self.assertRaisesRegex(MacroError, 'declare bit test_passed'):
            check_test_dut('module TB; Chip dut(); endmodule', 'TB', 'Chip', sources)
        check_test_dut('module TB; bit test_passed; Chip dut(); endmodule', 'TB', 'Chip', sources)

    def test_ics55_forwarding_is_process_specific(self):
        model = self.user / 'ff.v'
        raw = """// 触发器
module ff(D, Q);
input D;
output Q;
wire delayed_D, delayed_D__bar;
not (delayed_D__bar, delayed_D);
assign Q = delayed_D__bar;
endmodule
"""
        model.write_text(raw)
        group = {'name': 'ics55-9t-basic', 'functional': True, 'sources': ['ff.v']}
        text = library_texts(self.user, [group])[0][1]
        self.assertEqual(text.count('assign delayed_D = D;'), 1)
        self.assertNotIn('assign delayed_D__bar', text)
        self.assertEqual(model.read_text(), raw)
        generic = library_texts(self.user, [{**group, 'name': 'generic'}])[0][1]
        self.assertNotIn('assign delayed_D', generic)
        with self.assertRaisesRegex(MacroError, 'functional=true'):
            library_texts(self.user, [{**group, 'functional': False}])
        model.write_text(raw.replace('delayed_D', 'delayed_unknown'))
        with self.assertRaisesRegex(MacroError, 'unknown timing input'):
            library_texts(self.user, [group])

    def test_minimal_template_defaults_preserve_export_and_identity(self):
        project = self.root / 'minimal'
        project.mkdir()
        for name in ('macro.json.in', 'rtl', 'tests/MacroTb.sv'):
            source = ROOT / name
            target = project / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        initialize(project)
        minimal = read_json(project / 'macro.json')
        self.assertEqual(set(minimal), {'uid', 'describe', 'rtl'})
        original = (project / 'macro.json').read_bytes()
        state, output = prepare(project)
        self.assertEqual(state['cell'], cell_name({**minimal, 'top': 'MacroTop'}))
        first = export_rtl(project, state, output).read_bytes()
        self.assertEqual((project / 'macro.json').read_bytes(), original)
        write_json(project / 'macro.json', load_manifest(project))
        second = export_rtl(project, *prepare(project)).read_bytes()
        self.assertEqual(first, second)
        with self.assertRaisesRegex(MacroError, 'already exists'):
            initialize(project)


    def test_manifest_defaults_do_not_mask_invalid_explicit_values(self):
        original = read_json(self.user / 'macro.json')
        for key, value in [('format', True), ('interface', 'unknown'), ('top', None),
                           ('tests', []), ('tests', None), ('dependencies', None)]:
            with self.subTest(key=key, value=value):
                write_json(self.user / 'macro.json', {**original, key: value})
                with self.assertRaises(MacroError):
                    load_manifest(self.user)


    def test_uid_change_after_prepare_requires_new_export_validation(self):
        state, output = prepare(self.user)
        data = read_json(self.user / 'macro.json')
        write_json(self.user / 'macro.json', {**data, 'uid': 'b' * 32})
        with self.assertRaisesRegex(MacroError, 'changed after prepare'):
            export_rtl(self.user, state, output)
        updated, _ = prepare(self.user)
        self.assertEqual(updated['cell'], state['cell'])
        self.assertEqual(updated['rtl_sha256'], state['rtl_sha256'])


    def test_original_names_headers_macros_and_reproducibility(self):
        state, output = prepare(self.user)
        source = (output / 'design.sv').read_text()
        self.assertEqual(state['cell'], 'MacroTop')
        self.assertEqual(state['definitions'], ['MacroTop', 'common_pkg', 'fifo', 'uart'])
        self.assertIn('wire [7:0] fifo;', source)  # Local signal must not be renamed.
        self.assertIn('common_pkg' + '::VALUE', source)
        self.assertIn('endpackage : ' + 'common_pkg', source)
        self.assertIn('`timescale 10ns / 1ps', source)
        self.assertNotIn('`include', source)
        self.assertNotIn('`VALUE', source)
        original = syntax.SyntaxTree.fromFiles([str(self.user / 'rtl/design.sv')])
        self.assertEqual(source, emit(original, {}))
        first = export_rtl(self.user, state, output).read_bytes()
        second = export_rtl(self.user, *prepare(self.user)).read_bytes()
        self.assertEqual(first, second)
        package = self.root / 'package'
        path = next((self.user / 'dist').glob('*.tar'))
        unpack(path, package)
        self.assertTrue((package / 'source/rtl/config.svh').is_file())
        relocated = self.root / 'moved'
        shutil.copytree(self.user, relocated)
        self.assertEqual(prepare(relocated)[0]['rtl_sha256'], state['rtl_sha256'])


    def test_export_checks_synthesis_even_inside_included_headers(self):
        header = self.user / "rtl/config.svh"
        header.write_text("`ifdef SYNTHESIS\n`define VALUE 8'd12\n`else\n"
                          "`define VALUE 8'd23\n`endif\n")
        with self.assertRaisesRegex(MacroError, "rtl.defines.SYNTHESIS"):
            export_rtl(self.user, *prepare(self.user))
        self.assertFalse((self.user / "dist").exists())
        manifest = read_json(self.user / "macro.json")
        manifest["rtl"]["defines"] = {"SYNTHESIS": 1}
        write_json(self.user / "macro.json", manifest)
        package = export_rtl(self.user, *prepare(self.user))
        rtl = (package.with_suffix("") / "rtl/design.sv").read_text()
        self.assertIn("8'd12", rtl)
        self.assertNotIn("8'd23", rtl)

    def test_testbench_keeps_checks_and_headers_when_rtl_selects_synthesis(self):
        manifest = read_json(self.user / 'macro.json')
        manifest['rtl']['defines'] = {'SYNTHESIS': 1, 'WIDTH': 109}
        write_json(self.user / 'macro.json', manifest)
        header = self.user / 'tests/check.svh'
        header.write_text('initial if (`WIDTH != 109) $fatal(1, "wrong width");\n')
        tb = self.user / 'tests/tb.sv'
        tb.write_text(tb.read_text().replace('  logic clock;',
            '`ifndef SYNTHESIS\n`include "check.svh"\n`endif\n  logic clock;'))
        package = export_rtl(self.user, *prepare(self.user))
        target = self.root / 'unpacked'
        meta = unpack(package, target)
        self.assertEqual((target / 'source/tests/check.svh').read_bytes(), header.read_bytes())
        self.assertIn('if (109 != 109)', (target / meta['tests'][0]['source']).read_text())

    def test_netlist_must_match_synthesis_expansion(self):
        gate_netlist(self.user, 'a' * 32, 23)
        path = self.user / 'backend/design.v'
        path.write_text(path.read_text().replace("8'd23", "`VALUE"))
        path.write_text("`ifdef SYNTHESIS\n`define VALUE 8'd42\n`else\n"
                        "`define VALUE 8'd23\n`endif\n" + path.read_text())
        with self.assertRaisesRegex(MacroError, "netlist.defines.SYNTHESIS"):
            netlist(self.user, *prepare(self.user))
        manifest = read_json(self.user / 'macro.json')
        manifest['netlist']['defines'] = {'SYNTHESIS': 1}
        write_json(self.user / 'macro.json', manifest)
        state, prepared = prepare(self.user)
        netlist(self.user, state, prepared)
        self.assertIn("8'd42", (prepared / 'netlist.sv').read_text())

    def test_missing_synthesis_include_fails_before_publication(self):
        header = self.user / "rtl/config.svh"
        header.write_text(header.read_text() + '\n`ifdef SYNTHESIS\n`include "missing.svh"\n`endif\n')
        with self.assertRaisesRegex(MacroError, "SYNTHESIS=1"):
            export_rtl(self.user, *prepare(self.user))
        self.assertFalse((self.user / "dist").exists())

    def test_export_rejects_edits_after_preparation_without_overwriting_release(self):
        state, output = prepare(self.user)
        released = export_rtl(self.user, state, output)
        archive_bytes = released.read_bytes()
        for relative, changed in (
                ('rtl/config.svh', "`define VALUE 8'd99\n"),
                ('tests/tb.sv', (self.user / 'tests/tb.sv').read_text().replace('#12;', '#13;'))):
            path = self.user / relative
            original = path.read_bytes()
            path.write_text(changed)
            with self.assertRaisesRegex(MacroError, 'changed after prepare'):
                export_rtl(self.user, state, output)
            self.assertEqual(released.read_bytes(), archive_bytes)
            self.assertEqual(len(list((self.user / 'dist').glob('*.tar'))), 1)
            path.write_bytes(original)


    def test_export_rejects_changed_dependency_model(self):
        gate_netlist(self.user, 'a' * 32, 23)
        state, output = prepare(self.user)
        model = self.user / 'models/cells.v'
        model.write_text(model.read_text().replace('A^B', 'A&B'))
        with self.assertRaisesRegex(MacroError, 'changed after prepare'):
            export_rtl(self.user, state, output)
        self.assertFalse((self.user / 'dist').exists())


    def test_export_rejects_source_edit_during_snapshot_copy(self):
        state, prepared = prepare(self.user)
        package = export_rtl(self.user, state, prepared)
        original_archive = package.read_bytes()
        original_copy = shutil.copy2

        def edit_during_copy(source, destination, *args, **kwargs):
            if Path(destination).name == 'config.svh':
                Path(source).write_text("`define VALUE 8'd99\n")
            return original_copy(source, destination, *args, **kwargs)

        with patch('mpc_macro.macro.shutil.copy2', side_effect=edit_during_copy):
            with self.assertRaisesRegex(MacroError, 'snapshot changed during export'):
                export_rtl(self.user, state, prepared)
        self.assertEqual(package.read_bytes(), original_archive)
        self.assertEqual(len(list((self.user / 'dist').glob('*.tar'))), 1)


    def test_existing_corrupt_export_does_not_replace_its_archive(self):
        state, prepared = prepare(self.user)
        package = export_rtl(self.user, state, prepared)
        source = package.with_suffix('') / 'rtl/design.sv'
        source.write_text(source.read_text() + '\n// unexpected edit\n')
        original = package.read_bytes()
        with patch('mpc_macro.macro.archive', wraps=archive) as write_archive:
            with self.assertRaisesRegex(MacroError, 'checksum mismatch'):
                export_rtl(self.user, state, prepared)
            write_archive.assert_not_called()
        self.assertEqual(package.read_bytes(), original)


    def test_duplicate_source_and_library_definitions_fail_before_renaming(self):
        config = read_json(self.user / 'macro.json')
        (self.user / 'cells.v').write_text('module fifo(input [7:0] a, output [7:0] y); assign y=~a; endmodule')
        config['dependencies'] = [{'name': 'external', 'sources': ['cells.v']}]
        write_json(self.user / 'macro.json', config)
        with self.assertRaisesRegex(MacroError, 'duplicate definition'):
            prepare(self.user)


    def test_duplicate_definitions_between_libraries_fail_even_when_unused(self):
        config = read_json(self.user / 'macro.json')
        for name in ('one', 'two'):
            (self.user / f'{name}.v').write_text('module unused_cell; endmodule')
        config['dependencies'] = [{'name': name, 'sources': [f'{name}.v']} for name in ('one', 'two')]
        write_json(self.user / 'macro.json', config)
        with self.assertRaisesRegex(MacroError, 'duplicate definition'):
            prepare(self.user)


    def test_exported_snapshot_preserves_unused_include_directories(self):
        (self.user / 'rtl/unused').mkdir()
        manifest = read_json(self.user / 'macro.json')
        manifest['rtl']['include_dirs'] = ['rtl/unused']
        write_json(self.user / 'macro.json', manifest)
        state, output = prepare(self.user)
        exported = export_rtl(self.user, state, output)
        unpack(exported, self.root / 'unpacked')
        snapshot = self.root / 'unpacked/source'
        self.assertTrue((snapshot / 'rtl/unused').is_dir())
        self.assertEqual(prepare(snapshot)[0]['rtl_sha256'], state['rtl_sha256'])


    def test_unicode_comments_and_literals_preserve_token_offsets(self):
        source = self.user / 'rtl/design.sv'
        source.write_text('// 用户设计：输入与输出\n' + source.read_text().replace(
            'wire [7:0] fifo;', 'initial $display("宏仿真开始");\n  wire [7:0] fifo;'))
        tb = self.user / 'tests/tb.sv'
        tb.write_text('// 边界测试\n' + tb.read_text())
        state, output = prepare(self.user)
        design = (output / 'design.sv').read_text()
        test = (output / 'test-smoke.sv').read_text()
        self.assertIn('// 用户设计：输入与输出', design)
        self.assertIn('"宏仿真开始"', design)
        self.assertIn('// 边界测试', test)
        compile_tree(parse_text(design + test), 'MacroTb')
        self.assertIn(state['cell'] + ' dut', test)


    def test_duplicate_definition_and_global_typedef_rejected(self):
        source = self.user / 'rtl/design.sv'
        original = source.read_text()
        for suffix in ('\nmodule fifo; endmodule', '\ntypedef logic unit_type;', '\nimport common_pkg::*;'):
            source.write_text(original + suffix)
            with self.assertRaises(MacroError):
                prepare(self.user)


    def test_interface_rejects_width_order_and_extra_power_pins(self):
        source = self.user / 'rtl/design.sv'
        original = source.read_text()
        for old, new in (('[108:0] io_in', '[93:0] io_in'),
                         ('[108:0] io_in', '[0:108] io_in'),
                         ('input wire clock, reset', 'input wire [0:0] clock, input wire reset'),
                         ('input wire clock, reset', 'input wire [2:2] clock, input wire reset'),
                         ('input wire clock, reset', 'input wire VDD, clock, reset')):
            source.write_text(original.replace(old, new))
            with self.assertRaises(MacroError):
                prepare(self.user)


    def test_boundary_rejects_overridable_value_and_type_parameters(self):
        ports = ('input wire clock, reset, input wire [108:0] io_in, '
                 'output wire [108:0] io_out, io_oe')
        for header, body in (('#(parameter MODE=1)', ''), ('', 'parameter MODE=1;'),
                             ('#(parameter type T=logic)', ''), ('', 'parameter type T=logic;')):
            with self.subTest(header=header, body=body):
                text = f'module MacroTop {header} ({ports}); {body} endmodule'
                with self.assertRaisesRegex(MacroError, 'boundary parameters'):
                    interface(text, 'MacroTop')
        for header, body in (('#(localparam WIDTH=109)', ''),
                             ('', 'localparam WIDTH=109; localparam type T=logic;')):
            interface(f'module MacroTop {header} ({ports}); {body} endmodule', 'MacroTop')


    def test_external_include_escape_rejected(self):
        (self.root / 'outside.svh').write_text('`define EXTERNAL 1\n')
        (self.user / 'rtl/design.sv').write_text('`include "../../outside.svh"\nmodule MacroTop; endmodule\n')
        with self.assertRaisesRegex(MacroError, 'escapes'):
            prepare(self.user)


    def test_optional_netlist_check_requires_a_netlist(self):
        with self.assertRaisesRegex(MacroError, 'requires netlist.sources'):
            netlist(self.user, *prepare(self.user))


    def test_nested_artifact_filename_is_included_in_checksums(self):
        shutil.copy2(self.user / 'rtl/config.svh', self.user / 'rtl/artifact.json')
        source = self.user / 'rtl/design.sv'
        source.write_text(source.read_text().replace('config.svh', 'artifact.json'))
        package = export_rtl(self.user, *prepare(self.user))
        meta = unpack(package, self.root / 'unpacked')
        self.assertIn('source/rtl/artifact.json', meta['files'])


    def test_archive_traversal_and_duplicate_entries_rejected(self):
        for index, names in enumerate((['../escape'], ['same', 'same'], ['/absolute'],
                                       ['a/file', 'a//file'], ['same', './same'])):
            path = self.root / f'bad-{index}.tar'
            with tarfile.open(path, 'w') as tar:
                for name in names:
                    member = tarfile.TarInfo(name)
                    member.size = 1
                    tar.addfile(member, io.BytesIO(b'x'))
            with self.assertRaisesRegex(MacroError, 'invalid archive entry'):
                unpack(path, self.root / f'bad-{index}')


    def test_testbench_timescale_preserved(self):
        source = self.user / 'tests/time.sv'
        source.write_text('`timescale 100ns/10ps\nmodule TimeTb; initial #2 $finish; endmodule\n')
        text = emit(parse_group(self.user, {'sources': ['tests/time.sv']}), {})
        self.assertIn('`timescale 100ns / 10ps', text)


    def test_export_is_rtl_only_and_rejects_physical_configuration(self):
        gate_netlist(self.user, 'a' * 32, 23)
        manifest = read_json(self.user / 'macro.json')
        manifest['physical'] = {'gds': ['missing.gds']}
        write_json(self.user / 'macro.json', manifest)
        with self.assertRaisesRegex(MacroError, 'unknown fields'):
            prepare(self.user)
        del manifest['physical']
        write_json(self.user / 'macro.json', manifest)
        package = export_rtl(self.user, *prepare(self.user))
        directory = self.root / 'export'
        metadata = unpack(package, directory)
        self.assertEqual(metadata['kind'], 'rtl-export')
        self.assertEqual(set(metadata['views']), {'rtl'})
        self.assertNotIn('physical', metadata)
        self.assertFalse((directory / 'source/backend').exists())
        self.assertIsNone(read_json(directory / 'source/macro.json')['netlist'])
        self.assertEqual((directory / 'rtl.f').read_text(), 'rtl/design.sv\n')
        self.assertTrue(package.with_suffix('').is_dir())


    def test_package_time_literal_semantics_preserved(self):
        original = '`timescale 100ns/10ps\npackage p; parameter time T=100ns; endpackage\nmodule top;endmodule'
        before = compile_tree(parse_text(original), 'top').getPackage('p').find('T').value
        after = emit(parse_text(original), {'p': 'prefixed_p'})
        actual = compile_tree(parse_text(after), 'top').getPackage('prefixed_p').find('T').value
        self.assertEqual(str(before), str(actual))


    def test_internal_interfaces_keep_source_names(self):
        source = self.user / 'rtl/design.sv'
        source.write_text('''interface channel;
          logic [7:0] data; modport producer(output data);
        endinterface
        module fifo(channel.producer bus, input wire [7:0] a);
          assign bus.data = a;
        endmodule
        module MacroTop(input wire clock, reset, input wire [108:0] io_in,
          output wire [108:0] io_out, io_oe);
          channel bus(); fifo u_fifo(.bus(bus), .a(io_in[7:0]));
          assign io_out = {101'b0, bus.data}; assign io_oe = 109'hff;
        endmodule
        ''')
        state, output = prepare(self.user)
        self.assertIn('channel', state['definitions'])
        interface((output / 'design.sv').read_text(), state['cell'])


    def test_private_isolation_rejects_ambiguous_type_parameter_shadow(self):
        source = '''interface channel; logic data; endinterface
        module helper #(parameter type channel = logic) (input channel a); endmodule
        module Top; helper u(1'b0); endmodule'''
        compile_tree(parse_text(source), 'Top')
        with self.assertRaisesRegex(MacroError, 'local type shadows'):
            emit(parse_text(source), {'channel': 'private_channel', 'helper': 'private_helper'})
