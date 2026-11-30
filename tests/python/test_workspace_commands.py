import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from fixtures import ROOT, fixture
from mpc_macro.clean import workspace_lock


class WorkspaceCommandsTest(unittest.TestCase):
    def test_concurrent_commands_and_clean_preserve_running_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture(root, 'a' * 32, 23)
            prepared = root / 'build/prepared/design.sv'
            prepared.parent.mkdir(parents=True)
            prepared.write_text('running simulation input')
            commands = [
                [sys.executable, '-B', '-m', 'mpc_macro.macro', '--root', str(root), 'prepare'],
                [sys.executable, '-B', '-m', 'mpc_macro.clean', '--root', str(root)],
            ]
            with workspace_lock(root):
                for command in commands:
                    result = subprocess.run(command, capture_output=True, text=True, timeout=20)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('another User Kit command', result.stderr)
                    self.assertEqual(prepared.read_text(), 'running simulation input')
            inode = (root / '.mpc-workspace.lock').stat().st_ino
            for command in commands:
                result = subprocess.run(command, capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((root / 'build').exists())
            self.assertEqual((root / '.mpc-workspace.lock').stat().st_ino, inode)

    def test_failed_command_releases_lock_for_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            command = [sys.executable, '-B', '-m', 'mpc_macro.macro', '--root', str(root), 'prepare']
            failed = subprocess.run(command, capture_output=True, text=True, timeout=20)
            self.assertNotEqual(failed.returncode, 0)
            fixture(root, 'a' * 32, 23)
            retry = subprocess.run(command, capture_output=True, text=True, timeout=20)
            self.assertEqual(retry.returncode, 0, retry.stderr)

    def test_interruption_stops_compiler_before_releasing_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture(root, 'a' * 32, 23)
            started = root / 'compiler.pid'
            compiler = root / 'fake-verilator'
            compiler.write_text(f'''#!{sys.executable}
import os, time
from pathlib import Path
Path({str(started)!r}).write_text(str(os.getpid()))
time.sleep(30)
''')
            compiler.chmod(0o755)
            command = [sys.executable, '-B', '-m', 'mpc_macro.macro', '--root', str(root),
                       '--verilator', str(compiler), 'lint']
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic() + 10
                while not started.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(started.exists(), 'compiler did not start')
                child = int(started.read_text())
                process.send_signal(signal.SIGINT)
                _, stderr = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 130, stderr)
                with self.assertRaises(ProcessLookupError):
                    os.kill(child, 0)
                with workspace_lock(root):
                    pass
            finally:
                if process.poll() is None:
                    process.kill()
                process.communicate(timeout=10)
