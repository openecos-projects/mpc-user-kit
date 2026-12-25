"""SystemVerilog parsing, macro interface checks, and syntax-aware namespacing."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .macro_contract import IO_WIDTH, MacroError, PORTS, child

try:
    import pyslang as slang
    from pyslang import ast, parsing, syntax
except ImportError as exc:
    raise SystemExit("pyslang is required; run make setup in the User Kit") from exc

DECLARATIONS = {syntax.SyntaxKind.ModuleDeclaration, syntax.SyntaxKind.InterfaceDeclaration,
                syntax.SyntaxKind.PackageDeclaration}
UNSUPPORTED = {syntax.SyntaxKind.BindDirective, syntax.SyntaxKind.ConfigDeclaration,
               syntax.SyntaxKind.DefParam, syntax.SyntaxKind.ProgramDeclaration,
               syntax.SyntaxKind.UdpDeclaration}


def errors(tree, diagnostics, *, functional_library: bool = False) -> None:
    # This diagnostic does not prevent parsing the full specify AST. It is
    # tolerated only before removing timing blocks from an explicit functional
    # library view; ordinary RTL and timing-preserving libraries remain strict.
    # Slang treats duplicate modules as warnings and may silently choose one.
    # Independent design/library inputs must never depend on that choice.
    failures = [item for item in diagnostics if (item.isError() or item.code == slang.Diags.DuplicateDefinition)
                and not (functional_library and item.code == slang.Diags.IfNoneEdgeSensitive)]
    if failures:
        raise MacroError(slang.DiagnosticEngine.reportAll(tree.sourceManager, failures))


def parse_group(root: Path, group: dict, *, functional_library: bool = False):
    manager = slang.SourceManager()
    options = parsing.PreprocessorOptions()
    options.additionalIncludePaths = [str(child(root, value, directory=True))
                                      for value in group.get("include_dirs", [])]
    options.predefines = [name if value is None else f"{name}={value}"
                          for name, value in sorted(group.get("defines", {}).items())]
    paths = [str(child(root, value)) for value in group["sources"]]
    tree = syntax.SyntaxTree.fromFiles(paths, manager, slang.Bag([options]))
    errors(tree, tree.diagnostics, functional_library=functional_library)
    # Every included file must be in the package; dependencies have their own group.
    files = {}
    for buffer in manager.getAllBuffers():
        path = Path(manager.getFullPath(buffer))
        if path.is_absolute() and path.is_file():
            path = path.resolve()
            if not path.is_relative_to(root.resolve()):
                raise MacroError(f"include escapes package: {path}")
            files[path] = manager.getSourceText(buffer).removesuffix("\0")
    if not any("`__FILE__" in manager.getSourceText(buffer) for buffer in manager.getAllBuffers()):
        # Preserve existing normalized bytes and fingerprints for unaffected designs.
        return tree
    # Give the preprocessor portable logical filenames before expanding __FILE__,
    # including uses in headers, nested macros, and stringification. Keep physical
    # paths in the source manager for include resolution and source snapshots.
    # Discovery uses the same source text and options as this second pass.
    anchor = Path(os.path.commonpath([str(path.parent) for path in files]))
    manager = slang.SourceManager()
    buffers = {}
    for path, text in files.items():
        logical = path.relative_to(anchor).as_posix()
        buffers[path] = manager.assignText(str(path), f'`line 1 {json.dumps(logical, ensure_ascii=False)} 0\n' + text)
    tree = syntax.SyntaxTree.fromBuffers([buffers[Path(path)] for path in paths], manager,
                                         slang.Bag([options]))
    errors(tree, tree.diagnostics, functional_library=functional_library)
    for buffer in manager.getAllBuffers():
        path = Path(manager.getFullPath(buffer))
        if path.is_absolute() and path.is_file() and path.resolve() not in files:
            raise MacroError("include selection must not depend on physical source filenames")
    return tree


def parse_text(text: str):
    tree = syntax.SyntaxTree.fromText(text)
    errors(tree, tree.diagnostics)
    return tree


def compile_tree(tree, top: str, libraries: list[str] | None = None):
    options = ast.CompilationOptions()
    options.topModules = {top}
    options.defaultTimeScale = slang.TimeScale.fromString("1ns/1ps")
    compilation = ast.Compilation(slang.Bag([options]))
    compilation.addSyntaxTree(tree)
    for text in libraries or []:
        library = syntax.SyntaxTree.fromText(text, tree.sourceManager)
        errors(library, library.diagnostics)
        compilation.addSyntaxTree(library)
    compilation.getRoot()
    errors(tree, compilation.getAllDiagnostics())
    return compilation


def check_source_tasks(tree, *, testbench: bool = False) -> None:
    """Inspect expanded tokens, including tasks in otherwise unused modules."""
    def visit(token):
        if token.kind != parsing.TokenKind.SystemIdentifier:
            return
        if token.valueText in {"$readmemh", "$readmemb"}:
            raise MacroError(f"{token.valueText} requires external memory data that is not packaged. "
                             "Use self-contained SystemVerilog constants instead.")
        if (not testbench and token.valueText in {"$finish", "$finish_and_return", "$stop", "$exit"}):
            raise MacroError(f"{token.valueText} is not allowed in macro RTL or netlists. "
                             "Move simulation control to the testbench.")

    tree.root.visit(visit)


def interface(text: str, top: str, libraries: list[str] | None = None) -> dict:
    tree = parse_text(text)
    check_source_tasks(tree)
    compilation = compile_tree(tree, top, libraries)
    instance = next((item for item in compilation.getRoot().topInstances if item.name == top), None)
    if instance is None:
        raise MacroError(f"top module not found: {top}")
    if any(not parameter.isLocalParam for parameter in instance.body.parameters):
        raise MacroError(f"{top}: macro boundary parameters must be fixed before hardening")
    ports = {}
    for port in instance.body.portList:
        if port.kind != ast.SymbolKind.Port:
            raise MacroError(f"{top}: interface ports are not allowed at the macro boundary")
        typ = port.type.canonicalType
        direction = str(port.direction).rsplit(".", 1)[-1]
        width = typ.bitWidth
        if not typ.isSimpleBitVector:
            raise MacroError(f"{top}.{port.name}: expected a scalar or packed logic vector")
        if width == 1 and not typ.isScalar:
            raise MacroError(f"{top}.{port.name}: expected a scalar, not a one-bit vector")
        if width > 1 and (typ.fixedRange.left != width - 1 or typ.fixedRange.right != 0):
            raise MacroError(f"{top}.{port.name}: expected descending [{width - 1}:0] bit order")
        ports[port.name] = (direction, width)
    if ports != PORTS:
        raise MacroError(f"{top}: port contract mismatch; expected {PORTS}, got {ports}")
    return ports


def io_read_mask(text: str, top: str, libraries: list[str] | None = None) -> int:
    """Collect constant io_in selects on the elaborated macro boundary.

    Verilator can merge distinct bits at a packed port. Only close a pad loop
    if the DUT can read that pin. Keep every pin for whole-bus, dynamic or
    otherwise unresolved accesses, including a bus forwarded to a child.
    """
    full = (1 << IO_WIDTH) - 1
    compilation = compile_tree(parse_text(text), top, libraries)
    body = next(item.body for item in compilation.getRoot().topInstances if item.name == top)
    port = body.findPort("io_in")
    if port.internalExpr is not None or port.internalSymbol is None:
        return full
    pin = port.internalSymbol
    mask = 0

    def visit(node):
        nonlocal mask
        if isinstance(node, (ast.ElementSelectExpression, ast.RangeSelectExpression)):
            if not isinstance(node.value, ast.ValueExpressionBase) or node.value.symbol != pin:
                return
            if isinstance(node, ast.ElementSelectExpression):
                bounds = [node.selector.constant]
            elif node.selectionKind == ast.RangeSelectionKind.Simple:
                bounds = [node.left.constant, node.right.constant]
            else:
                bounds = []
            if bounds and all(v is not None and not v.hasUnknown() for v in bounds):
                indices = [int(v.value) for v in bounds]
                lo, hi = min(indices), max(indices)
                if 0 <= lo <= hi < IO_WIDTH:
                    mask |= ((1 << (hi - lo + 1)) - 1) << lo
                    # Do not count the base of this select as a whole-bus read.
                    return ast.VisitAction.Skip
        elif not isinstance(node, ast.ValueExpressionBase) or node.symbol != pin:
            return
        mask = full
        return ast.VisitAction.Interrupt

    body.visit(visit)
    return mask or full


def declarations(tree, *, allow_udp: bool = False) -> dict:
    found = {}

    def visit(node):
        if not isinstance(node, syntax.SyntaxNode):
            return
        if allow_udp and node.kind == syntax.SyntaxKind.UdpDeclaration:
            name = node.name.valueText
            if name in found:
                raise MacroError(f"duplicate definition within one library: {name}")
            found[name] = node
            return
        if node.kind in UNSUPPORTED:
            raise MacroError(f"unsupported cross-hierarchy/language construct in macro v1: {node.kind}")
        if node.kind in DECLARATIONS:
            if node.parent is not None and node.parent.kind != syntax.SyntaxKind.CompilationUnit:
                raise MacroError("nested module/interface/package definitions are unsupported")
            name = node.header.name.valueText
            if name in found:
                raise MacroError(f"duplicate definition within one macro: {name}")
            found[name] = node
        elif node.parent is not None and node.parent.kind == syntax.SyntaxKind.CompilationUnit:
            if node.kind != syntax.SyntaxKind.EmptyMember:
                raise MacroError(f"compilation-unit declarations/imports must be inside a named scope: {node.kind}")

    tree.root.visit(visit)
    return found


def emit(tree, renames: dict[str, str], *, definition_settings: dict | None = None,
         allow_udp: bool = False, functional_library: bool = False) -> str:
    """Rewrite declaration/type/package tokens, never arbitrary identifier text."""
    if definition_settings is None:
        compilation = ast.Compilation()
        compilation.addSyntaxTree(tree)
        definition_settings = {}
        for definition in [*compilation.getDefinitions(), *compilation.getPackages()]:
            nettype = definition.defaultNetType.name
            definition_settings[definition.name] = (str(definition.timeScale or "1ns/1ps"),
                                                     "none" if nettype == "<error>" else nettype,
                                                     getattr(definition, "cellDefine", False))
            if (hasattr(definition, "unconnectedDrive")
                    and str(definition.unconnectedDrive).rsplit(".", 1)[-1] != "None_"):
                raise MacroError("unconnected_drive directives are unsupported in macro v1")
    # Printing expands includes and macros. Reparse to get offsets in one buffer,
    # including names that originally came from macro expansions.
    text = str(tree.root)
    if functional_library:
        timing_tree = syntax.SyntaxTree.fromText(text)
        errors(timing_tree, timing_tree.diagnostics, functional_library=True)
        removals = []

        def remove_timing(node):
            if isinstance(node, syntax.SyntaxNode) and node.kind == syntax.SyntaxKind.SpecifyBlock:
                first, last = node.getFirstToken(), node.getLastToken()
                removals.append((first.location.offset, last.location.offset + len(last.rawText.encode())))

        timing_tree.root.visit(remove_timing)
        encoded = text.encode()
        for start, end in sorted(removals, reverse=True):
            encoded = encoded[:start] + b'/* specify omitted in functional library view */' + encoded[end:]
        text = encoded.decode()
    parsed = parse_text(text)
    if allow_udp:
        # Vendor threshold libraries may repeat identical shared UDP tables.
        # Only equivalent primitives can be coalesced; conflicting tables fail.
        primitives, removals = {}, []
        for node in parsed.root.members:
            if node.kind != syntax.SyntaxKind.UdpDeclaration:
                continue
            name = node.name.valueText
            if name in primitives:
                if not node.isEquivalentTo(primitives[name]):
                    raise MacroError(f"conflicting external primitive: {name}")
                first, last = node.getFirstToken(), node.getLastToken()
                removals.append((first.location.offset, last.location.offset + len(last.rawText.encode())))
            else:
                primitives[name] = node
        encoded = text.encode()
        for start, end in reversed(removals):
            encoded = encoded[:start] + encoded[end:]
        text = encoded.decode()
        parsed = parse_text(text)
    replacements: dict[int, tuple[int, str]] = {}
    inserts: dict[int, str] = {}
    declared = declarations(parsed, allow_udp=allow_udp)
    packages = {name for name, node in declared.items()
                if node.kind == syntax.SyntaxKind.PackageDeclaration}
    interfaces = {name for name, node in declared.items()
                  if node.kind == syntax.SyntaxKind.InterfaceDeclaration}
    # Extra mappings are used for testbench references to the design's packages.
    packages.update(renames)

    def rename(token):
        if token.valueText in renames:
            replacements[token.location.offset] = (len(token.rawText.encode("utf-8")), renames[token.valueText])

    def visit(node):
        if not isinstance(node, syntax.SyntaxNode):
            return
        if node.kind in DECLARATIONS:
            rename(node.header.name)
            if node.blockName is not None:
                rename(node.blockName.name)
            settings = definition_settings.get(node.header.name.valueText, ("1ns/1ps", "wire", False))
            inserts[node.getFirstToken().location.offset] = (
                f"\n`timescale {settings[0]}\n`default_nettype {settings[1]}\n"
                + ("`celldefine\n" if settings[2] else "`endcelldefine\n")
            )
        elif node.kind == syntax.SyntaxKind.HierarchyInstantiation:
            rename(node.type)
        elif node.kind == syntax.SyntaxKind.PackageImportItem:
            rename(getattr(node, "package"))
        elif node.kind == syntax.SyntaxKind.InterfacePortHeader:
            rename(node.nameOrKeyword)
        elif node.kind == syntax.SyntaxKind.NamedType:
            # An interface port without a modport (bus x) is parsed as a named
            # type, including the equivalent non-ANSI port declaration.
            if (node.name.kind == syntax.SyntaxKind.IdentifierName
                    and node.name.identifier.valueText in interfaces):
                rename(node.name.identifier)
        elif node.kind == syntax.SyntaxKind.ScopedName:
            if node.left.kind == syntax.SyntaxKind.IdentifierName:
                rename(node.left.identifier)
        elif node.kind in {syntax.SyntaxKind.ClassDeclaration, syntax.SyntaxKind.TypedefDeclaration,
                           syntax.SyntaxKind.TypeAssignment}:
            if node.name.valueText in packages:
                raise MacroError(f"local type shadows a global definition: {node.name.valueText}")
        elif node.kind == syntax.SyntaxKind.VirtualInterfaceType:
            raise MacroError("virtual interfaces are unsupported in macro v1")

    parsed.root.visit(visit)
    # Slang offsets count UTF-8 bytes, not Python Unicode characters.
    encoded = text.encode("utf-8")
    for offset in sorted(set(replacements) | set(inserts), reverse=True):
        length, replacement = replacements.get(offset, (0, ""))
        encoded = (encoded[:offset] + (inserts.get(offset, "") + replacement).encode("utf-8")
                   + encoded[offset + length:])
    result = encoded.decode("utf-8").rstrip() + "\n`endcelldefine\n`default_nettype wire\n"
    if allow_udp and primitives:
        # Foundry UDP libraries intentionally contain implicit gate nets and
        # undriven timing notifiers. Scope these diagnostics to the models;
        # user RTL and imported netlists retain their normal lint checks.
        rules = ('IMPLICIT', 'UNDRIVEN', 'BLKSEQ', 'SPECIFYIGN')
        result = ('\n'.join(f'/* verilator lint_off {rule} */' for rule in rules) + '\n'
                  + result + '\n'.join(f'/* verilator lint_on {rule} */' for rule in reversed(rules)) + '\n')
    return result


def normalize(root: Path, group: dict, top: str,
              libraries: list[str] | None = None) -> tuple[str, list[str]]:
    tree = parse_group(root, group)
    own = declarations(tree)
    if top not in own or own[top].kind != syntax.SyntaxKind.ModuleDeclaration:
        raise MacroError(f"macro top module not found: {top}")
    check_source_tasks(tree)
    compile_tree(tree, top, libraries)
    result = emit(tree, {})
    interface(result, top, libraries)
    return result, sorted(own)


def check_synthesis_view(root: Path, group: dict, expected: str, *, view: str = "rtl") -> None:
    """A single published design view must match the synthesis expansion."""
    label = "RTL" if view == "rtl" else "netlist"
    # Re-run the preprocessor so nested headers and indirect defines are
    # checked too. The normalized text already consumed all directives.
    defines = {**group.get("defines", {}), "SYNTHESIS": 1}
    try:
        synthesis = emit(parse_group(root, {**group, "defines": defines}), {})
    except MacroError as exc:
        raise MacroError(f"cannot expand {label} with SYNTHESIS=1: {exc}") from exc
    if synthesis != expected:
        raise MacroError(f"SYNTHESIS=1 changes the exported {label}. Set {view}.defines.SYNTHESIS "
                         "to 1 and retest the synthesis view, or move simulation-only logic "
                         "into the testbench.")


def check_test_dut(testbench: str, top: str, cell: str, sources: list[str]) -> None:
    """Check the resolved direct child, not a name in a comment or a nested scope."""
    tree = parse_text(testbench)
    check_source_tasks(tree, testbench=True)
    compilation = compile_tree(tree, top, sources)
    instance = next((item for item in compilation.getRoot().topInstances if item.name == top), None)
    if instance is None:
        raise MacroError(f"test top not found: {top}")
    children = [item for item in instance.body if item.name == "dut" and item.kind == ast.SymbolKind.Instance]
    if len(children) != 1:
        raise MacroError(f"{top}: expected a single direct instance {cell} dut")
    actual = children[0].definition.name
    if actual != cell:
        raise MacroError(f"{top}.dut: expected {cell}, got {actual}")
    if not any(item.name == "test_passed" and item.kind == ast.SymbolKind.Variable
               and item.type.canonicalType.isScalar for item in instance.body):
        raise MacroError(f"{top}: declare bit test_passed and set it to 1 after the last "
                         "successful check, before $finish")


def test_group(rtl: dict, test: dict) -> dict:
    """Share user parameters and include paths without suppressing simulation checks."""
    defines = {k: v for k, v in rtl.get("defines", {}).items() if k != "SYNTHESIS"}
    return {**rtl, "sources": test["sources"], "defines": defines}


def normalized_tests(root: Path, manifest: dict, definitions: list[str]) -> list[dict]:
    result = []
    for test in manifest["tests"]:
        tree = parse_group(root, test_group(manifest["rtl"], test))
        check_source_tasks(tree, testbench=True)
        own = declarations(tree)
        if set(own) & set(definitions):
            raise MacroError("testbench must not redefine design modules or packages")
        if test["top"] not in own:
            raise MacroError(f"test top not found: {test['top']}")
        result.append({"name": test["name"], "top": test["top"], "text": emit(tree, {})})
    return result


ICS55_STANDARD_LIBRARY = "ics55-9t-basic"


def _ics55_functional(text: str) -> str:
    # $setuphold and $recrem normally drive delayed_* nets. After removing
    # specify blocks, forward the real pins at zero delay. Select only nets
    # whose suffix names an input of this cell (never derived __bar nets).
    tree = parse_text(text)
    edits = []
    members = tree.root.members if tree.root.kind == syntax.SyntaxKind.CompilationUnit else [tree.root]
    for cell in members:
        if cell.kind != syntax.SyntaxKind.ModuleDeclaration:
            continue
        inputs = {d.name.valueText for port in cell.members
                  if port.kind == syntax.SyntaxKind.PortDeclaration and str(port.header).strip() == 'input'
                  for d in port.declarators if hasattr(d, 'name')}
        for net in cell.members:
            if net.kind != syntax.SyntaxKind.NetDeclaration:
                continue
            links = []
            for decl in net.declarators:
                if not hasattr(decl, 'name'):
                    continue
                name = decl.name.valueText
                if name.startswith('delayed_') and not name.endswith('__bar'):
                    pin = name.removeprefix('delayed_')
                    if pin not in inputs:
                        raise MacroError(f'unknown timing input {cell.header.name.valueText}.{pin}')
                    links.append(f'\n\tassign {name} = {pin};')
            if links:
                token = net.getLastToken()
                edits.append((token.location.offset + len(token.rawText.encode()), ''.join(links)))
    source = text.encode()
    parts = []
    start = 0
    for offset, links in edits:
        parts.extend((source[start:offset], links.encode()))
        start = offset
    return (b''.join(parts) + source[start:]).decode()


def library_texts(root: Path, dependencies: list[dict]) -> list[tuple[str, str]]:
    result = []
    for dep in dependencies:
        functional = dep.get("functional", False)
        if type(functional) is not bool:
            raise MacroError("library functional must be a boolean")
        tree = parse_group(root, dep, functional_library=functional)
        text = emit(tree, {}, allow_udp=True, functional_library=functional)
        if dep["name"] == ICS55_STANDARD_LIBRARY:
            if not functional:
                raise MacroError("ICsprout55 9T simulation requires functional=true")
            text = _ics55_functional(text)
        result.append((dep["name"], text))
    return result


def check_netlist(root: Path, manifest: dict, libraries: list[str]) -> str:
    from .macro_contract import cell_name
    if not manifest.get("netlist"):
        raise MacroError("netlist-check requires netlist.sources in macro.json")
    return netlist_text(root, manifest["netlist"], cell_name(manifest), libraries)


def netlist_text(root: Path, group: dict, cell: str, libraries: list[str]) -> str:
    tree = parse_group(root, group)
    own = declarations(tree)
    if cell not in own:
        raise MacroError(f"netlist does not define the declared macro cell: {cell}")
    text = emit(tree, {})
    check_synthesis_view(root, group, text, view="netlist")
    interface(text, cell, libraries)
    return text
