"""Tests for the sync script, run against throwaway git repos built in a temp dir.

    python3 -m unittest server/test_sync_lerm_mobile.py
"""

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import sync_lerm_mobile as sync  # noqa: E402

LIVE = ["knack17_lerm", "lerm_structwel", "lerm_nbml", "lerm_geonyms", "lerm_genstru", "lerm_infra"]

MODULE_V1 = {
    "__init__.py": "from . import controllers\n",
    "__manifest__.py": "{'name': 'LERM Mobile', 'version': '1'}\n",
    "controllers/__init__.py": "from . import lerm_mobile\n",
    "controllers/lerm_mobile.py": "# shared v1\n",
}


def git(cwd, *args, env=None):
    return subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True,
                          text=True, env=env or sync.clean_env()).stdout.strip()


def write_files(root, files):
    for rel, text in files.items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)


def init_repo(path):
    os.makedirs(path)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@example.org")
    git(path, "config", "user.name", "Tester")
    git(path, "config", "commit.gpgsign", "false")


def commit_all(path, msg):
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", msg)
    return git(path, "rev-parse", "HEAD")


class Fixture(unittest.TestCase):
    """An app repo holding server/lerm_mobile, and a lab repo whose branches each hold a lab edition."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sync_test_")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.app = os.path.join(self.tmp, "app")
        init_repo(self.app)
        self.module = os.path.join(self.app, "server", "lerm_mobile")
        write_files(self.module, MODULE_V1)
        write_files(self.app, {"README.md": "app\n"})
        commit_all(self.app, "app v1")

        self.lab = os.path.join(self.tmp, "lab")
        init_repo(self.lab)
        write_files(self.lab, {"lerm_civil/__init__.py": "# core\n", "README.md": "lab\n"})
        commit_all(self.lab, "base")

    # -- helpers --------------------------------------------------------------
    def make_branch(self, name, module_files=None, start="main"):
        """Create branch `name` from `start`, with lerm_mobile replaced by module_files (None = no module)."""
        git(self.lab, "checkout", "-q", "-b", name, start)
        shutil.rmtree(os.path.join(self.lab, "lerm_mobile"), ignore_errors=True)
        if module_files is not None:
            write_files(os.path.join(self.lab, "lerm_mobile"), module_files)
        write_files(self.lab, {f"lerm_civil/{name}.py": f"# {name} own code\n"})
        commit_all(self.lab, f"{name} edition")
        git(self.lab, "checkout", "-q", "main")

    def run_sync(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = sync.main(["--lab-repo", self.lab, "--module", self.module, *args])
        return code, out.getvalue()

    def tip(self, branch):
        return git(self.lab, "rev-parse", f"refs/heads/{branch}")

    def module_tree(self, ref):
        return git(self.lab, "ls-tree", "-r", f"{ref}", "--", "lerm_mobile")

    def shared_listing(self):
        return git(self.app, "ls-tree", "-r", "HEAD", "--", "server/lerm_mobile").replace("server/lerm_mobile", "lerm_mobile")

    def changed_paths(self, old, new):
        return git(self.lab, "diff", "--name-only", old, new).splitlines()


class AddingTheModule(Fixture):
    def test_branch_without_module_gets_identical_copy_in_one_commit(self):
        self.make_branch("lerm_nbml", None)
        before = self.tip("lerm_nbml")

        code, out = self.run_sync("--branch", "lerm_nbml")

        self.assertEqual(code, 0, out)
        after = self.tip("lerm_nbml")
        self.assertEqual(git(self.lab, "rev-parse", f"{after}^"), before)
        self.assertEqual(self.module_tree(after), self.shared_listing())
        self.assertTrue(all(p.startswith("lerm_mobile/") for p in self.changed_paths(before, after)))

    def test_second_run_without_changes_makes_no_commit(self):
        self.make_branch("lerm_nbml", None)
        self.run_sync("--branch", "lerm_nbml")
        first = self.tip("lerm_nbml")

        code, out = self.run_sync("--branch", "lerm_nbml")

        self.assertEqual(code, 0, out)
        self.assertEqual(self.tip("lerm_nbml"), first)
        self.assertIn("up to date", out)


class FirstSync(Fixture):
    def test_branch_with_its_own_edition_needs_overwrite(self):
        self.make_branch("lerm_geonyms", {**MODULE_V1, "controllers/lerm_mobile.py": "# geonyms edition\n"})
        before = self.tip("lerm_geonyms")

        code, out = self.run_sync("--branch", "lerm_geonyms")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.tip("lerm_geonyms"), before)
        self.assertIn("-# geonyms edition", out)
        self.assertIn("--overwrite lerm_geonyms", out)

        code, out = self.run_sync("--branch", "lerm_geonyms", "--overwrite", "lerm_geonyms")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.module_tree("lerm_geonyms"), self.shared_listing())

    def test_branch_already_holding_a_committed_shared_version_syncs_without_approval(self):
        # same files as the shared module, but executable bits set (as on knack17)
        self.make_branch("knack17_lerm", MODULE_V1)
        git(self.lab, "checkout", "-q", "knack17_lerm")
        for f in MODULE_V1:
            os.chmod(os.path.join(self.lab, "lerm_mobile", f), 0o755)
        commit_all(self.lab, "exec bits")
        self.assertIn("100755", self.module_tree("knack17_lerm"))
        git(self.lab, "checkout", "-q", "main")

        code, out = self.run_sync("--branch", "knack17_lerm")

        self.assertEqual(code, 0, out)
        self.assertEqual(self.module_tree("knack17_lerm"), self.shared_listing())

    def test_stale_pycache_only_counts_as_no_module_and_is_replaced(self):
        self.make_branch("lerm_genstru", {"__pycache__/__init__.cpython-310.pyc": "junk",
                                          "controllers/__pycache__/lerm_mobile.cpython-310.pyc": "junk"})

        code, out = self.run_sync("--branch", "lerm_genstru")

        self.assertEqual(code, 0, out)
        self.assertEqual(self.module_tree("lerm_genstru"), self.shared_listing())


class RemoteOnlyBranches(Fixture):
    def setUp(self):
        super().setUp()
        self.make_branch("lerm_infra", None)
        self.origin = os.path.join(self.tmp, "origin.git")
        git(self.tmp, "clone", "-q", "--bare", self.lab, self.origin)
        git(self.lab, "branch", "-q", "-D", "lerm_infra")
        git(self.lab, "remote", "add", "origin", self.origin)
        git(self.lab, "fetch", "-q", "origin")

    def test_gets_a_local_tracking_branch_and_nothing_is_pushed(self):
        origin_refs = git(self.origin, "for-each-ref")

        code, out = self.run_sync("--branch", "lerm_infra")

        self.assertEqual(code, 0, out)
        self.assertEqual(git(self.lab, "rev-parse", "--abbrev-ref", "lerm_infra@{upstream}"), "origin/lerm_infra")
        self.assertEqual(self.module_tree("lerm_infra"), self.shared_listing())
        self.assertEqual(git(self.origin, "for-each-ref"), origin_refs)
        self.assertNotEqual(self.tip("lerm_infra"), git(self.lab, "rev-parse", "origin/lerm_infra"))


class OnlyLiveLabsAreTouched(Fixture):
    def test_dead_labs_and_main_are_never_touched(self):
        for b in LIVE + ["lerm_ssl", "experimental"]:
            self.make_branch(b, None)
        refs_before = dict(line.split()[::-1] for line in git(self.lab, "for-each-ref", "--format=%(objectname) %(refname)").splitlines())

        code, out = self.run_sync()

        self.assertEqual(code, 0, out)
        refs_after = dict(line.split()[::-1] for line in git(self.lab, "for-each-ref", "--format=%(objectname) %(refname)").splitlines())
        changed = {r for r in refs_after if refs_after[r] != refs_before.get(r)}
        self.assertEqual(changed, {f"refs/heads/{b}" for b in LIVE})

    def test_naming_a_dead_lab_is_refused(self):
        with self.assertRaises(SystemExit):
            self.run_sync("--branch", "main")

    def test_missing_branch_is_reported_and_others_still_sync(self):
        self.make_branch("lerm_nbml", None)

        code, out = self.run_sync("--branch", "lerm_geonyms", "--branch", "lerm_nbml")

        self.assertEqual(code, 1, out)
        self.assertIn("lerm_geonyms", out)
        self.assertEqual(self.module_tree("lerm_nbml"), self.shared_listing())


class CheckedOutBranches(Fixture):
    def setUp(self):
        super().setUp()
        self.make_branch("knack17_lerm", None)
        self.make_branch("lerm_structwel", None)
        git(self.lab, "checkout", "-q", "knack17_lerm")  # main tree, as in the real lab repo
        self.wt = os.path.join(self.tmp, "structwel")
        git(self.lab, "worktree", "add", "-q", self.wt, "lerm_structwel")

    def status(self, tree):
        return sorted(git(tree, "status", "--porcelain", "--untracked-files=all").splitlines())

    def test_checked_out_tree_is_updated_and_unrelated_work_left_alone(self):
        write_files(self.wt, {"lerm_civil/lerm_structwel.py": "# local work in progress\n",
                              "notes.txt": "untracked\n",
                              "lerm_mobile/__pycache__/x.cpython-310.pyc": "junk"})
        write_files(self.wt, {"lerm_civil/staged.py": "# staged\n"})
        git(self.wt, "add", "lerm_civil/staged.py")
        status_before = self.status(self.wt)

        code, out = self.run_sync("--branch", "lerm_structwel", "--branch", "knack17_lerm")

        self.assertEqual(code, 0, out)
        for tree, branch in ((self.wt, "lerm_structwel"), (self.lab, "knack17_lerm")):
            self.assertEqual(git(tree, "rev-parse", "HEAD"), self.tip(branch))
            for rel, text in MODULE_V1.items():
                with open(os.path.join(tree, "lerm_mobile", rel)) as f:
                    self.assertEqual(f.read(), text)
        self.assertEqual(self.status(self.wt), status_before)
        self.assertEqual(self.status(self.lab), [])
        with open(os.path.join(self.wt, "lerm_civil/lerm_structwel.py")) as f:
            self.assertEqual(f.read(), "# local work in progress\n")

    def test_checked_out_tree_with_local_changes_under_the_module_is_refused(self):
        write_files(self.wt, {"lerm_mobile/controllers/scratch.py": "# trying something\n"})
        before = self.tip("lerm_structwel")

        code, out = self.run_sync("--branch", "lerm_structwel", "--branch", "knack17_lerm")

        self.assertEqual(code, 1, out)
        self.assertEqual(self.tip("lerm_structwel"), before)
        self.assertIn(self.wt, out)
        self.assertIn("lerm_mobile/controllers/scratch.py", out)
        self.assertTrue(os.path.exists(os.path.join(self.wt, "lerm_mobile/controllers/scratch.py")))
        self.assertEqual(self.module_tree("knack17_lerm"), self.shared_listing())


class SharedModuleSource(Fixture):
    def test_uncommitted_changes_to_the_shared_module_are_refused(self):
        self.make_branch("lerm_nbml", None)
        before = self.tip("lerm_nbml")
        write_files(self.module, {"controllers/lerm_mobile.py": "# not committed yet\n"})

        with self.assertRaises(SystemExit):
            self.run_sync("--branch", "lerm_nbml")
        self.assertEqual(self.tip("lerm_nbml"), before)

    def test_dry_run_reports_without_committing(self):
        self.make_branch("lerm_nbml", None)
        before = self.tip("lerm_nbml")

        code, out = self.run_sync("--branch", "lerm_nbml", "--dry-run")

        self.assertEqual(code, 0, out)
        self.assertIn("would sync", out)
        self.assertEqual(self.tip("lerm_nbml"), before)


class EditsMadeOnALabBranch(Fixture):
    def setUp(self):
        super().setUp()
        self.make_branch("lerm_nbml", None)
        self.make_branch("lerm_infra", None)
        self.run_sync("--branch", "lerm_nbml", "--branch", "lerm_infra")
        # someone edits the copy on nbml, then the shared module moves on
        git(self.lab, "checkout", "-q", "lerm_nbml")
        write_files(self.lab, {"lerm_mobile/controllers/lerm_mobile.py": "# shared v1\n# nbml hotfix\n"})
        commit_all(self.lab, "hotfix on the lab branch")
        git(self.lab, "checkout", "-q", "main")
        write_files(self.module, {"controllers/lerm_mobile.py": "# shared v2\n"})
        commit_all(self.app, "app v2")

    def test_edited_branch_is_skipped_with_the_difference_shown_and_others_still_sync(self):
        nbml_before = self.tip("lerm_nbml")

        code, out = self.run_sync("--branch", "lerm_nbml", "--branch", "lerm_infra")

        self.assertEqual(code, 1, out)
        self.assertEqual(self.tip("lerm_nbml"), nbml_before)
        self.assertIn("+# nbml hotfix", out)
        self.assertEqual(self.module_tree("lerm_infra"), self.shared_listing())

    def test_overwrite_flag_replaces_the_edited_copy(self):
        code, out = self.run_sync("--branch", "lerm_nbml", "--overwrite", "lerm_nbml")

        self.assertEqual(code, 0, out)
        self.assertEqual(self.module_tree("lerm_nbml"), self.shared_listing())


if __name__ == "__main__":
    unittest.main()
