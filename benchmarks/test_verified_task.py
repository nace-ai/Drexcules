"""The collector must not require model credentials, the real dataset or the official grader."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import verified_task as adapter
from git_commands import git


class VerifiedTask(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.repo = self.folder / "clone"
        self.work = self.folder / "attempt"

    def checkout(self):
        self.repo.mkdir()
        git(self.repo, "init", "-q", "--template=", "-b", "main")
        (self.repo / "index.md").write_text("Initial\n")
        (self.repo / "remove.md").write_text("Remove\n")
        (self.repo / ".gitignore").write_text("*.tmp\n")
        git(self.repo, "add", "-A")
        git(self.repo, "-c", "user.email=fixture@example.invalid", "-c", "user.name=test", "commit", "-qm", "start")
        base = git(self.repo, "rev-parse", "HEAD")
        fixture = patch.object(adapter, "bases", return_value={"task": ("local/test", base)})
        fixture.start()
        self.addCleanup(fixture.stop)
        adapter.checkout("task", self.repo, self.work)

    def test_public_task_list_and_file_rejection(self):
        self.assertEqual(set(adapter.bases()), adapter.VERIFIED)
        empty = self.folder / "empty.parquet"
        empty.touch()
        with self.assertRaisesRegex(ValueError, "pinned"):
            adapter.grader(next(iter(adapter.VERIFIED)), empty)

    def test_new_attempt_requires_a_new_directory(self):
        self.checkout()
        changes = self.work / "my-edit"
        changes.write_text("never overwrite this")
        with self.assertRaises(FileExistsError):
            adapter.checkout("task", self.repo, self.work)
        self.assertEqual(changes.read_text(), "never overwrite this")
        with self.assertRaisesRegex(ValueError, "dedicated"):
            adapter.prediction("task", self.folder)

    def test_empty_then_committed_staged_untracked_and_binary_changes(self):
        self.checkout()
        self.assertEqual(adapter.prediction("task", self.work)[0]["model_patch"], "")
        self.assertEqual(git(self.work, "remote"), "")
        (self.work / "remove.md").unlink()
        git(self.work, "commit", "-qam", "removed")
        (self.work / "index.md").write_text("Staged\n")
        git(self.work, "add", "index.md")
        (self.work / "index.md").write_text("Final content\n")
        (self.work / "new.md").write_text("Added\n")
        (self.work / "image.dat").write_bytes(b"raw\x00bytes")
        (self.work / "skip.tmp").touch()
        index = self.work / ".git/index"
        old = index.read_bytes()
        with patch.dict(os.environ, GIT_DIR=str(self.repo / ".git")):
            [result] = adapter.prediction("task", self.work)
        self.assertEqual(result["instance_id"], "task")
        self.assertEqual(result["model_name_or_path"], "heval")
        diff = result["model_patch"]
        for fragment in ("-Remove", "+Added", "+Final content", "GIT binary patch"):
            self.assertIn(fragment, diff)
        self.assertNotIn("+Staged", diff)
        self.assertNotIn("skip.tmp", diff)
        self.assertTrue(diff.endswith("\n"))
        self.assertEqual(old, index.read_bytes())
        self.assertEqual(git(self.work, "show", ":index.md"), "Staged")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
