"""Regression tests for _detect_install_method() under dual pip + uv installs.

Regression context: _detect_install_method() previously ran ``uv tool list``
globally. When both pip and uv had helloagents installed and pip appeared first
in PATH, ``helloagents update`` ran from pip, upgraded the uv copy, and then
re-executed ``sys.executable`` (the untouched old pip copy) to sync CLI configs.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helloagents import _common


class DetectInstallMethodTest(unittest.TestCase):
    """_detect_install_method() reflects the active runtime environment."""

    def test_detects_uv_from_receipt_file_even_in_custom_dir(self):
        with tempfile.TemporaryDirectory() as td:
            custom_prefix = Path(td) / "custom-tools" / "helloagents"
            custom_prefix.mkdir(parents=True)
            (custom_prefix / "uv-receipt.toml").write_text("[tool]\n", encoding="utf-8")

            with mock.patch.object(sys, "prefix", str(custom_prefix)):
                self.assertEqual(_common._detect_install_method(), "uv")

    def test_detects_uv_from_standard_uv_tools_path(self):
        with tempfile.TemporaryDirectory() as td:
            uv_prefix = Path(td) / "UV" / "Tools" / "helloagents"
            uv_prefix.mkdir(parents=True)

            with mock.patch.object(sys, "prefix", str(uv_prefix)):
                self.assertEqual(_common._detect_install_method(), "uv")

    def test_returns_pip_for_regular_python_env_without_probing_uv(self):
        with tempfile.TemporaryDirectory() as td:
            pip_prefix = Path(td) / "Python313"
            pip_prefix.mkdir(parents=True)

            with (
                mock.patch.object(sys, "prefix", str(pip_prefix)),
                mock.patch("subprocess.run", side_effect=AssertionError("must not probe uv tool list")),
            ):
                self.assertEqual(_common._detect_install_method(), "pip")


if __name__ == "__main__":
    unittest.main()
