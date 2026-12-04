"""Git clone/fetch progress is live only for interactive terminals."""

import io
import subprocess
import unittest
from unittest.mock import patch

import pytest

from odoo_devops_tools import odoo_compose


class GitProgress(unittest.TestCase):
    def test_clone_and_fetch_stream_progress_on_tty(self):
        for action in ("clone", "fetch"):
            with self.subTest(action=action):
                def spawn(*args, **kwargs):
                    kwargs["stdout"].write("ok\n")
                    proc = process.return_value.__enter__.return_value
                    proc.stderr = iter(["Cloning https://user:git-secret@example.com/repo.git\n"])
                    proc.wait.return_value = 0
                    return process.return_value

                with patch.object(odoo_compose.sys, "stderr") as stderr, \
                        patch.object(odoo_compose.subprocess, "Popen") as process:
                    process.side_effect = spawn
                    stderr.isatty.return_value = True
                    self.assertEqual(odoo_compose._run(["git", action, "origin"]), "ok")
                args, kwargs = process.call_args
                self.assertEqual(args[0][:5], ["git", "-c", "maintenance.auto=false", action, "--progress"])
                self.assertEqual(kwargs["stderr"], subprocess.PIPE)
                stderr.write.assert_called_once_with("Cloning https://******@example.com/repo.git\n")
                stderr.flush.assert_called_once()

    def test_noninteractive_git_is_captured(self):
        result = subprocess.CompletedProcess([], 0, "ok\n", "finished\n")
        with patch.object(odoo_compose.sys, "stderr") as stderr, \
                patch.object(odoo_compose.subprocess, "run", return_value=result) as run:
            stderr.isatty.return_value = False
            self.assertEqual(odoo_compose._run(["git", "fetch", "origin"]), "ok")
        args, kwargs = run.call_args
        self.assertNotIn("--progress", args[0])
        self.assertEqual(kwargs["stderr"], subprocess.PIPE)

    def test_other_git_operations_stay_captured_on_tty(self):
        result = subprocess.CompletedProcess([], 0, "deadbeef\n", "")
        with patch.object(odoo_compose.sys, "stderr") as stderr, \
                patch.object(odoo_compose.subprocess, "run", return_value=result) as run:
            stderr.isatty.return_value = True
            self.assertEqual(odoo_compose._run(["git", "rev-parse", "HEAD"]), "deadbeef")
        args, kwargs = run.call_args
        self.assertNotIn("--progress", args[0])
        self.assertEqual(kwargs["stderr"], subprocess.PIPE)


def test_git_error_output_is_redacted(monkeypatch, caplog):
    url = "https://user:git-secret@example.com/repo.git"
    cmd = ["git", "clone", url, "target"]
    monkeypatch.setenv("ODT_GIT_PROGRESS", "0")
    monkeypatch.setattr(odoo_compose.sys, "stderr", io.StringIO())
    monkeypatch.setattr(odoo_compose.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        cmd, 1, f"Fetching {url}", f"fatal: failed {url}"))
    with caplog.at_level("INFO", logger="odoo-compose"):
        with pytest.raises(Exception) as exc:
            odoo_compose._run(cmd)
    assert "git-secret" not in str(exc.value)
    assert "git-secret" not in caplog.text
    assert "https://******@example.com/" in caplog.text


if __name__ == "__main__":
    unittest.main()
