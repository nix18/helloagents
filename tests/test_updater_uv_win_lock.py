"""Regression tests for uv Windows exe lock handling during self-update."""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helloagents.core import updater, win_helpers


class UpdaterUvWinLockTest(unittest.TestCase):
    """uv update on Windows defers cleanly on exe lock and avoids bogus pip fallback."""

    def test_uv_exe_lock_schedules_deferred_uv_update_without_pip_fallback(self):
        uv_err = (
            "error: Failed to install entrypoint\n"
            "  Caused by: failed to copy file to C:\\Users\\Test\\.local\\bin\\helloagents.exe: "
            "另一个程序正在使用此文件，进程无法访问。 (os error 32)"
        )
        run_calls: list[list[str]] = []

        def fake_run(cmd, *args, **kwargs):
            run_calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 1, "", uv_err)

        buf = io.StringIO()
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(updater, "_cleanup_pip_remnants"),
            mock.patch.object(updater, "_win_cleanup_bak"),
            mock.patch.object(updater, "_detect_installed_targets", return_value=["codex"]),
            mock.patch.object(updater, "get_version", return_value="2.3.8.4"),
            mock.patch.object(updater, "_detect_channel", return_value="canary"),
            mock.patch.object(updater, "fetch_latest_version", return_value="2.3.8.5"),
            mock.patch.object(updater, "_detect_install_method", return_value="uv"),
            mock.patch.object(updater, "win_preemptive_unlock", return_value=None),
            mock.patch.object(updater, "win_finish_unlock") as finish_mock,
            mock.patch.object(updater, "_win_deferred_pip", return_value=True) as defer_mock,
            mock.patch("builtins.input", return_value="y"),
            mock.patch("subprocess.run", side_effect=fake_run),
            contextlib.redirect_stdout(buf),
        ):
            updater.update()

        self.assertEqual(len(run_calls), 1, "must not fall back to pip after uv lock")
        self.assertEqual(run_calls[0][:3], ["uv", "tool", "install"])
        defer_mock.assert_called_once()
        deferred_cmd = defer_mock.call_args.args[0]
        post_cmds = defer_mock.call_args.kwargs["post_cmds"]
        self.assertEqual(deferred_cmd, run_calls[0])
        self.assertEqual(post_cmds, [[sys.executable, "-m", "helloagents.cli", "_post_update", "canary"]])
        finish_mock.assert_called_once_with(None, False)
        self.assertNotIn("No module named pip", buf.getvalue())

    def test_uv_non_lock_failure_does_not_fallback_to_pip_and_prints_uv_hint(self):
        run_calls: list[list[str]] = []

        def fake_run(cmd, *args, **kwargs):
            run_calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 1, "", "error: network unreachable")

        buf = io.StringIO()
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(updater, "_cleanup_pip_remnants"),
            mock.patch.object(updater, "_win_cleanup_bak"),
            mock.patch.object(updater, "_detect_installed_targets", return_value=[]),
            mock.patch.object(updater, "get_version", return_value="2.3.8.4"),
            mock.patch.object(updater, "_detect_channel", return_value="canary"),
            mock.patch.object(updater, "fetch_latest_version", return_value="2.3.8.5"),
            mock.patch.object(updater, "_detect_install_method", return_value="uv"),
            mock.patch.object(updater, "win_preemptive_unlock", return_value=None),
            mock.patch.object(updater, "win_finish_unlock"),
            mock.patch.object(updater, "_win_deferred_pip") as defer_mock,
            mock.patch("builtins.input", return_value="y"),
            mock.patch("subprocess.run", side_effect=fake_run),
            contextlib.redirect_stdout(buf),
        ):
            updater.update()

        self.assertEqual(len(run_calls), 1, "must not run pip inside uv tool venv")
        defer_mock.assert_not_called()
        out = buf.getvalue()
        self.assertIn("uv tool install --from", out)
        self.assertNotIn("pip install --upgrade", out)


class WinHelpersBakAndDeferredTest(unittest.TestCase):
    """win_finish_unlock restores .exe cleanly and _win_deferred_pip avoids locking venv."""

    def test_win_finish_unlock_restores_original_exe_name(self):
        with tempfile.TemporaryDirectory() as td:
            bak = Path(td) / "helloagents.exe.bak"
            bak.write_bytes(b"stub")

            win_helpers.win_finish_unlock(bak, success=False)

            self.assertTrue((Path(td) / "helloagents.exe").exists())
            self.assertFalse((Path(td) / "helloagents.exe.exe").exists())
            self.assertFalse(bak.exists())

    def test_win_deferred_pip_prefers_base_prefix_pythonw(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base_dir = root / "base_python"
            venv_scripts = root / "uv" / "tools" / "helloagents" / "Scripts"
            base_dir.mkdir(parents=True)
            venv_scripts.mkdir(parents=True)
            base_pythonw = base_dir / "pythonw.exe"
            venv_python = venv_scripts / "python.exe"
            venv_pythonw = venv_scripts / "pythonw.exe"
            base_pythonw.write_bytes(b"")
            venv_python.write_bytes(b"")
            venv_pythonw.write_bytes(b"")

            captured_cmd: list[str] = []
            captured_script: list[str] = []

            def fake_popen(cmd, *args, **kwargs):
                captured_cmd.extend(cmd)
                script_file = Path(cmd[1])
                captured_script.append(script_file.read_text(encoding="utf-8"))
                script_file.unlink(missing_ok=True)
                return mock.MagicMock()

            with (
                mock.patch.object(sys, "base_prefix", str(base_dir)),
                mock.patch.object(sys, "executable", str(venv_python)),
                mock.patch("subprocess.Popen", side_effect=fake_popen),
            ):
                ok = win_helpers._win_deferred_pip(["uv", "tool", "install", "helloagents"])

            self.assertTrue(ok)
            self.assertEqual(Path(captured_cmd[0]), base_pythonw)
            self.assertIn('str(pid).encode() not in (r.stdout or b"")', captured_script[0])
            self.assertNotIn("text=True", captured_script[0])
            self.assertIn("break\n    time.sleep(1)\ntime.sleep(1)", captured_script[0])


if __name__ == "__main__":
    unittest.main()
