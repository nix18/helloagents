"""Regression tests for Codex config.toml notify parsing and replacement.

Regression context: Codex Desktop's computer-use plugin wraps existing ``notify``
entries into ``--previous-notify`` as an escaped JSON array string containing
``]``. The old ``\\[[^\\]]*\\]`` regex stopped at that inner ``]`` and left stray
fragments (such as ``" ]`` or ``\\"]"]``) in ``config.toml``, preventing Codex
from starting.
"""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None

from helloagents.core import codex_config, status


def _parse_toml(content: str) -> dict:
    if tomllib is None:  # pragma: no cover
        return {}
    return tomllib.loads(content)


class CodexNotifyConfigTest(unittest.TestCase):
    """_configure_codex_notify, _remove_codex_notify, and status notify matching."""

    def test_configure_replaces_codex_desktop_wrapped_notify_without_residue(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            config_path = dest / "config.toml"
            config_path.write_text(
                'project_doc_max_bytes = 131072\n'
                'developer_instructions = """\nHelloAGENTS\n"""\n'
                'notify = [ '
                '"C:\\\\Program Files\\\\WindowsApps\\\\OpenAI.Codex\\\\codex-computer-use.exe", '
                '"turn-ended", '
                '"--previous-notify", '
                '"[\\"python\\",\\"C:/Users/Test/.codex/helloagents/scripts/codex_notify.py\\"]" '
                ']\n'
                '[model_providers]\n',
                encoding="utf-8",
            )

            with contextlib.redirect_stdout(io.StringIO()):
                codex_config._configure_codex_notify(dest)
                codex_config._configure_codex_developer_instructions(dest)

            result = config_path.read_text(encoding="utf-8")
            parsed = _parse_toml(result)
            if tomllib is not None:
                self.assertIsInstance(parsed["notify"], list)
                self.assertIn("codex_notify.py", parsed["notify"][-1])
            self.assertNotIn('" ]', result)
            self.assertFalse((dest / "notify.bak").exists())

    def test_configure_handles_nested_escaped_quotes_and_brackets(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            config_path = dest / "config.toml"
            config_path.write_text(
                'project_doc_max_bytes = 131072\n'
                'notify = ["wrapper.exe", "--arg", '
                '"[\\"nested\\",\\"[\\\\\\"python\\\\\\",\\\\\\"helloagents/codex_notify.py\\\\\\"]\\"]"]\n'
                '[agents]\n'
                'max_threads = 64\n',
                encoding="utf-8",
            )

            with contextlib.redirect_stdout(io.StringIO()):
                codex_config._configure_codex_notify(dest)

            result = config_path.read_text(encoding="utf-8")
            parsed = _parse_toml(result)
            if tomllib is not None:
                self.assertEqual(parsed["agents"]["max_threads"], 64)
                self.assertIn("codex_notify.py", parsed["notify"][-1])

    def test_configure_handles_literal_strings_and_multiline_array_with_comments(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            config_path = dest / "config.toml"
            config_path.write_text(
                'project_doc_max_bytes = 131072\n'
                'notify = [\n'
                "  'C:\\tools\\[v1]\\wrapper.exe', # comment with ] and \"quote\"\n"
                '  "C:/Users/Test/.codex/helloagents/scripts/codex_notify.py",\n'
                ']\n'
                '[tui]\n'
                'notification_method = "osc9"\n',
                encoding="utf-8",
            )

            with contextlib.redirect_stdout(io.StringIO()):
                codex_config._configure_codex_notify(dest)

            result = config_path.read_text(encoding="utf-8")
            parsed = _parse_toml(result)
            if tomllib is not None:
                self.assertEqual(parsed["tui"]["notification_method"], "osc9")
                self.assertIn("codex_notify.py", parsed["notify"][-1])

    def test_configure_backs_up_full_user_defined_notify_containing_brackets(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            config_path = dest / "config.toml"
            original_line = 'notify = ["my-notifier", "--payload", "[1, 2, 3]"]'
            config_path.write_text(
                f'project_doc_max_bytes = 131072\n{original_line}\n[tui]\n',
                encoding="utf-8",
            )

            with contextlib.redirect_stdout(io.StringIO()):
                codex_config._configure_codex_notify(dest)

            backup = (dest / "notify.bak").read_text(encoding="utf-8")
            self.assertEqual(backup, original_line)
            parsed = _parse_toml(config_path.read_text(encoding="utf-8"))
            if tomllib is not None:
                self.assertIn("codex_notify.py", parsed["notify"][-1])

    def test_remove_deletes_wrapped_helloagents_notify_without_residue(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            config_path = dest / "config.toml"
            config_path.write_text(
                'project_doc_max_bytes = 131072\n'
                'notify = [ "codex-computer-use.exe", "--previous-notify", '
                '"[\\"python\\",\\"C:/Users/Test/.codex/helloagents/scripts/codex_notify.py\\"]" ]\n'
                '[tui]\n'
                'notification_method = "osc9"\n',
                encoding="utf-8",
            )

            with contextlib.redirect_stdout(io.StringIO()):
                removed = codex_config._remove_codex_notify(dest)

            self.assertTrue(removed)
            result = config_path.read_text(encoding="utf-8")
            parsed = _parse_toml(result)
            if tomllib is not None:
                self.assertNotIn("notify", parsed)
                self.assertEqual(parsed["tui"]["notification_method"], "osc9")

    def test_section_notify_key_is_not_treated_as_top_level(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            config_path = dest / "config.toml"
            config_path.write_text(
                'project_doc_max_bytes = 131072\n'
                '[custom_section]\n'
                'notify = ["helloagents-unrelated"]\n',
                encoding="utf-8",
            )

            with contextlib.redirect_stdout(io.StringIO()):
                removed = codex_config._remove_codex_notify(dest)

            self.assertFalse(removed)
            parsed = _parse_toml(config_path.read_text(encoding="utf-8"))
            if tomllib is not None:
                self.assertEqual(parsed["custom_section"]["notify"], ["helloagents-unrelated"])

    def test_status_detects_helloagents_after_bracketed_element(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            (dest / "config.toml").write_text(
                'notify = ["[wrapper]", "C:/Users/Test/.codex/helloagents/scripts/codex_notify.py"]\n',
                encoding="utf-8",
            )
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                status._show_codex_cli_details(dest)

            self.assertIn("notify: helloagents", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
