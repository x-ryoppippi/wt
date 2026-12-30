"""Exercise the installed CLI against disposable, isolated Git repositories."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(sys.argv.pop(1)).resolve(strict=True)
GIT_BIN = os.environ.get("WT_GIT_BIN")


class GitCase(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="wt tests ")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.repo = self.root / "example"
        self.repo.mkdir()
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.root),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
        }
        self.git("init", "-q", "-b", "main", "--template=")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        (self.repo / ".gitignore").write_text("cache/\n*.local\n.wt/\n")
        (self.repo / "tracked").write_text("a line\n")
        self.git("add", ".gitignore", "tracked")
        self.git("commit", "-qm", "Initial snapshot")

    def invoke(self, *args, cwd=None, ok=True, env=None):
        result = subprocess.run(
            args,
            cwd=cwd or self.repo,
            env={**self.env, **(env or {})},
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(
            result.returncode == 0,
            ok,
            f"{args} exited {result.returncode}\n{result.stdout}\n{result.stderr}",
        )
        return result

    def git(self, *args, **options):
        return self.invoke("git", *args, **options).stdout.removesuffix("\n")

    def cli(self, *args, **options):
        return self.invoke(CLI, *args, **options).stdout.removesuffix("\n")

    def external(self, branch, path=None):
        target = path or self.root / branch
        self.git("worktree", "add", "-qb", branch, target)
        return target


class Worktrees(GitCase):
    def test_standalone_command(self):
        self.assertEqual(CLI.name, "wt")
        self.assertFalse((CLI.parent / "git-wt").exists())
        self.assertFalse((CLI.parent / "git-worktree").exists())
        self.assertRegex(self.cli("--version"), r"^wt \d+\.\d+\.\d+$")
        self.assertIn("wt path TARGET", self.cli("--help"))
        self.assertIn("wt poi lock BRANCH", self.cli("poi", "--help"))

    def test_diagnostics_use_the_installed_command(self):
        for args, prefix in [
            (("--invalid",), "wt:"),
            (("remove", "missing"), "wt:"),
            (("poi", "--invalid"), "wt poi:"),
        ]:
            with self.subTest(args=args):
                result = self.invoke(CLI, *args, ok=False)
                self.assertIn(prefix, result.stderr)
                if args[0] == "poi":
                    self.assertIn("wt poi --help", result.stderr)

    def test_discovery(self):
        other = self.external("topic", self.root / 'two "words" あ')
        rows = json.loads(self.cli("--json", cwd=other))
        self.assertEqual([row["path"] for row in rows], [str(self.repo), str(other)])
        self.assertEqual([row["branch"] for row in rows], ["main", "topic"])
        self.assertEqual([row["current"] for row in rows], [False, True])
        self.assertEqual([row["primary"] for row in rows], [True, False])
        self.assertFalse(any(row["managed"] for row in rows))
        self.assertFalse(any(row["unknown"] for row in rows))
        self.assertEqual(self.cli("current", cwd=other), str(other))
        self.assertEqual(self.cli("path", "topic"), str(other))
        self.assertEqual(self.cli("--nocd", "topic"), str(other))
        self.assertIn("topic", self.cli())

    def test_short_commands_are_never_branch_names(self):
        self.assertEqual(self.cli("ls"), self.cli("list"))
        other = Path(self.cli("new", "fix-auth"))
        self.assertTrue(self.row("fix-auth")["managed"])
        self.assertIn("fix-auth", self.cli("tidy"))
        preview = json.loads(self.cli("tidy", "fix-auth", "--json"))[0]
        self.assertTrue(preview["eligible"], preview)
        self.assertEqual(preview["path"], str(other))
        self.cli("tidy", "fix-auth", "--apply", ok=False)
        self.cli("tidy", "-d", "fix-auth", ok=False)
        self.cli("tidy", "--delete", "fix-auth", ok=False)
        self.assertTrue((other / ".git").is_file())
        self.assertEqual(
            self.git("branch", "--format=%(refname:short)").splitlines(),
            ["fix-auth", "main"],
        )

    def test_external_is_not_a_cleanup_target(self):
        other = self.external("ordinary", self.repo / ".wt" / "ordinary")
        self.assertEqual(self.cli("ordinary"), str(other))
        self.cli("remove", "ordinary", "--apply", ok=False)
        self.assertTrue((other / ".git").is_file())
        self.assertEqual(
            self.git("rev-parse", "ordinary"), self.git("rev-parse", "main")
        )
        row = json.loads(self.cli("plan", "ordinary", "--json"))[0]
        self.assertFalse(row["eligible"])
        self.assertIn("unmanaged", row["reasons"])

    def row(self, branch):
        rows = json.loads(self.cli("list", "--json"))
        return next(row for row in rows if row["branch"] == branch)

    def test_explicit_ownership_and_protection(self):
        other = self.external("topic")
        self.cli("manage", "topic")
        self.assertTrue(self.row("topic")["managed"])
        self.cli("protect", other)
        row = self.row("topic")
        self.assertTrue(row["managed"])
        self.assertTrue(row["protected"])
        self.cli("unmanage", "topic")
        row = self.row("topic")
        self.assertFalse(row["managed"])
        self.assertTrue(row["protected"])
        self.cli("unprotect", "topic")
        self.assertFalse(self.row("topic")["protected"])
        self.cli("manage", "main", ok=False)
        self.git("worktree", "remove", other)
        self.git("worktree", "add", "-q", other, "topic")
        self.assertFalse(self.row("topic")["managed"])

    def test_recreated_directory_has_no_ownership(self):
        other = self.external("old")
        self.cli("manage", other)
        self.git("worktree", "remove", other)
        self.git("worktree", "add", "-q", other, "old")
        self.assertFalse(self.row("old")["managed"])

    def test_invalid_output_is_rejected_before_creating_anything(self):
        self.git("config", "wt.relative", "sometimes")
        self.cli("new", "invalid", ok=False)
        self.git("config", "--unset", "wt.relative")
        for ending, name in [("\n", "newline"), ("\r", "return")]:
            base = self.root / ("unsafe" + ending + "folder")
            self.cli("new", name, "--basedir", base, ok=False)
            self.assertFalse(base.exists())
        self.assertEqual(self.git("branch", "--format=%(refname:short)"), "main")
        self.assertEqual(len(json.loads(self.cli("--json"))), 1)
        self.assertFalse((self.repo / ".wt").exists())

    def test_relative_suffix_with_a_line_break_never_leaves_a_checkout(self):
        here = self.repo / "two\nlines"
        here.mkdir()
        (here / "file").write_text("file\n")
        self.git("add", here)
        self.git("commit", "-qm", "Track a directory with a line break")
        self.cli("--relative", "new", "topic", cwd=here, ok=False)
        self.git("show-ref", "--verify", "--quiet", "refs/heads/topic", ok=False)
        self.assertFalse((self.repo / ".wt").exists())

    def test_inherited_command_line_settings_do_not_redirect_git(self):
        self.git("config", "wt.basedir", "../chosen")
        count = {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "wt.basedir",
            "GIT_CONFIG_VALUE_0": "../inherited",
        }
        parameters = {"GIT_CONFIG_PARAMETERS": "'wt.basedir'='../inherited'"}
        alternate = self.root / "other.config"
        self.git("config", "--file", alternate, "wt.basedir", "../inherited")
        for branch, override in [
            ("one", count),
            ("two", parameters),
            ("three", {"GIT_CONFIG": str(alternate)}),
        ]:
            with self.subTest(branch=branch):
                actual = self.cli("new", branch, env=override)
                self.assertEqual(Path(actual), self.root / "chosen" / branch)
        self.assertFalse((self.root / "inherited").exists())

    def test_management_refreshes_the_inventory_after_locking(self):
        self.external("outside")
        trace = self.root / "trace"
        self.cli("manage", "outside", env={"GIT_TRACE2_EVENT": str(trace)})
        commands = [
            item["argv"]
            for line in trace.read_text().splitlines()
            if (item := json.loads(line))["event"] == "start"
        ]
        listings = [
            cmd
            for cmd in commands
            if cmd[-4:] == ["worktree", "list", "--porcelain", "-z"]
        ]
        self.assertGreaterEqual(len(listings), 2)

    def test_creates_once_and_respects_base_directory(self):
        self.git("config", "wt.basedir", "../{gitroot} spaces")
        other = self.root / "example spaces" / "feat" / "step"
        self.assertEqual(self.cli("--nocd", "feat/step", "main"), str(other))
        self.assertTrue(self.row("feat/step")["managed"])
        self.assertEqual(self.cli("feat/step"), str(other))
        self.assertEqual(self.cli("main", cwd=other), str(self.repo))
        self.cli("add", "feat/step", ok=False)
        self.cli("feat/step", "main", ok=False)
        self.git("branch", "existing")
        path = self.cli("--basedir", "../override", "existing", cwd=other)
        self.assertEqual(path, str(self.root / "override" / "existing"))
        self.assertTrue(self.row("existing")["managed"])

    def test_separate_branch_and_folder(self):
        folder = self.repo / ".wt" / "review"
        self.assertEqual(self.cli("-b", "feature", "review"), str(folder))
        self.assertEqual(self.cli("path", "feature"), str(folder))
        self.assertEqual(self.cli("path", "review"), str(folder))
        self.assertEqual(self.cli("path", ".wt/review"), str(folder))
        self.assertTrue(self.row("feature")["managed"])

    def test_does_not_guess_or_overwrite(self):
        self.external("first", self.root / "a" / "same")
        self.external("second", self.root / "b" / "same")
        self.cli("path", "same", ok=False)
        self.cli("manage", "same", ok=False)
        self.cli("path", "missing", ok=False)
        self.cli("add", "../escape", ok=False)
        self.cli("add", "unsafe", "--upload-pack", ok=False)
        self.cli("-D", "first", ok=False)
        self.cli("first", "--apply", ok=False)
        self.cli("manage", "first", "second", ok=False)
        self.cli("remove", "--apply", ok=False)
        self.cli("plan", "--apply", ok=False)
        self.assertEqual(len(json.loads(self.cli("--json"))), 3)
        self.assertFalse(self.row("first")["managed"])
        existing = self.repo / ".wt" / "occupied"
        existing.mkdir(parents=True)
        self.cli("add", "occupied", ok=False)
        self.assertFalse((existing / ".git").exists())

    def plan(self, name, *options, **kwargs):
        rows = json.loads(self.cli("plan", name, "--json", *options, **kwargs))
        self.assertEqual(len(rows), 1)
        return rows[0]

    def managed(self, branch="topic"):
        other = self.external(branch)
        self.cli("manage", branch)
        return other

    def assert_blocked(self, name, reason, **options):
        row = self.plan(name, **options)
        self.assertFalse(row["eligible"], row)
        self.assertIn(reason, row["reasons"], row)
        path = Path(row["path"])
        before = self.git("worktree", "list", "--porcelain")
        self.cli("remove", name, "--apply", ok=False, **options)
        self.assertEqual(self.git("worktree", "list", "--porcelain"), before)
        self.assertTrue(path.exists())

    def test_removes_only_an_explicit_merged_target_and_preserves_branch(self):
        other = Path(self.cli("add", "topic"))
        before = self.git("rev-parse", "topic")
        row = self.plan("topic")
        self.assertTrue(row["eligible"], row)
        self.assertIn("merged", row["reasons"])
        self.assertGreater(row["sizeBytes"], 0)
        self.assertGreaterEqual(row["ageSeconds"], 0)
        self.assertEqual(row["into"], "main")
        self.assertIn("merged", self.cli("remove", "topic"))
        self.cli("-d", "topic")
        self.assertTrue(other.exists())
        self.cli("remove", "topic", "--apply")
        self.assertFalse(other.exists())
        self.assertEqual(self.git("rev-parse", "topic"), before)
        self.assertEqual(len(json.loads(self.cli("--json"))), 1)

    def test_implicit_protections(self):
        other = self.managed()
        self.assert_blocked("main", "primary")
        self.assert_blocked("topic", "current", cwd=other)
        self.cli("protect", "topic")
        self.assert_blocked("topic", "protected")
        self.cli("unprotect", "topic")
        self.git("worktree", "lock", "--reason", "held\nfor testing", other)
        self.assert_blocked("topic", "locked")
        self.git("worktree", "unlock", other)
        self.git("switch", "-qc", "trunk")
        main = self.managed_main()
        self.assert_blocked("main", "default-branch")
        self.assertTrue(main.exists())

    def managed_main(self):
        main = self.root / "linked main"
        self.git("worktree", "add", "-q", main, "main")
        self.cli("manage", "main")
        return main

    def test_personal_files_and_index_changes_are_preserved(self):
        other = self.managed()
        tracked = other / "tracked"
        tracked.write_text("modified\n")
        self.assert_blocked("topic", "dirty")
        self.git("add", "tracked", cwd=other)
        self.assert_blocked("topic", "dirty")
        self.git("restore", "--staged", "--worktree", "tracked", cwd=other)
        (other / "new\nfile").write_text("untracked")
        self.assert_blocked("topic", "untracked")
        (other / "new\nfile").unlink()
        (other / "cache").mkdir()
        data = other / "cache" / "only.local"
        data.write_text("ignored only")
        self.assert_blocked("topic", "ignored")
        self.assertEqual(data.read_text(), "ignored only")

    def test_hidden_index_changes(self):
        other = self.managed()
        for mode in ["skip-worktree", "assume-unchanged"]:
            with self.subTest(mode=mode):
                self.git("update-index", "--" + mode, "tracked", cwd=other)
                (other / "tracked").write_text("changed\n")
                self.assert_blocked("topic", "unsafe-index")
                self.git("update-index", "--no-" + mode, "tracked", cwd=other)
                self.git("restore", "tracked", cwd=other)

    def test_ancestry_and_missing_base(self):
        other = self.managed()
        self.git("commit", "--allow-empty", "-qm", "Only on topic", cwd=other)
        self.assert_blocked("topic", "unmerged")
        self.git("merge", "--ff-only", "topic")
        self.assertTrue(self.plan("topic")["eligible"])
        row = self.plan("topic", "--into", "absent")
        self.assertFalse(row["eligible"])
        self.assertIn("unknown-base", row["reasons"])
        self.cli("remove", "topic", "--into", "absent", "--apply", ok=False)
        self.assertTrue(other.exists())

    def test_relative_paths_and_external_paths_with_line_breaks(self):
        other = self.external("topic")
        here = self.repo / "src"
        here.mkdir()
        self.assertEqual(self.cli("--relative", "topic", cwd=here), str(other))
        there = other / "src"
        there.mkdir()
        self.assertEqual(self.cli("--relative", "topic", cwd=here), str(there))
        self.git("config", "wt.relative", "true")
        self.assertEqual(self.cli("path", "topic", cwd=here), str(there))
        odd = self.external("odd", self.root / "line\nbreak")
        self.assertEqual(self.row("odd")["path"], str(odd))
        self.assertEqual(
            json.loads(self.cli("path", "odd", "--json"))["path"], str(odd)
        )
        self.assertEqual(self.cli("path", "odd", ok=False), "")

    def test_detached_and_stale_entries_stay_visible(self):
        path = self.root / "detached"
        self.git("worktree", "add", "-q", "--detach", path, "HEAD")
        self.assertEqual(self.cli("path", path), str(path))
        self.assert_blocked(path, "detached")
        missing = self.external("missing")
        moved = self.root / "moved"
        missing.rename(moved)
        self.assertTrue(self.row("missing")["prunable"])
        row = self.plan("missing")
        self.assertFalse(row["eligible"])
        self.assertIn("prunable", row["reasons"])
        self.cli("remove", "missing", "--apply", ok=False)
        self.cli("path", "missing", ok=False)
        self.assertTrue((moved / "tracked").exists())

    def test_management_bound_to_admin_path_and_branch(self):
        other = self.managed()
        admin = Path(self.git("rev-parse", "--absolute-git-dir", cwd=other))
        marker = admin / "lyren-worktree.owner"
        self.git("switch", "-qc", "different", cwd=other)
        self.assert_blocked("different", "unknown")
        self.git("switch", "-q", "topic", cwd=other)
        self.assertTrue(self.row("topic")["managed"])
        marker.write_bytes(b"invalid")
        self.assert_blocked("topic", "unknown")
        self.cli("manage", "topic", ok=False)
        self.assertEqual(marker.read_bytes(), b"invalid")
        marker.unlink()
        outside = self.root / "outside"
        outside.write_bytes(b"leave this alone")
        marker.symlink_to(outside)
        self.assert_blocked("topic", "unknown")
        self.cli("manage", "topic", ok=False)
        self.assertEqual(outside.read_bytes(), b"leave this alone")

    def test_operations_unknown_metadata_and_drafts(self):
        other = self.managed()
        admin = Path(self.git("rev-parse", "--absolute-git-dir", cwd=other))
        for name in ["index.lock", "MERGE_HEAD", "unknown", "COMMIT_EDITMSG"]:
            with self.subTest(name=name):
                record = admin / name
                record.write_text("keep me")
                if name == "COMMIT_EDITMSG":
                    stamp = (admin / "logs" / "HEAD").stat().st_mtime + 10
                    os.utime(record, (stamp, stamp))
                self.assert_blocked("topic", "operation-or-unknown-metadata")
                self.assertEqual(record.read_text(), "keep me")
                record.unlink()

    def test_cloning_an_ignored_directory_is_explicit_and_never_overwrites(self):
        other = self.managed()
        source = self.repo / "cache"
        source.mkdir()
        (source / "asset").write_bytes(os.urandom(128 * 1024))
        (source / "asset-link").symlink_to("asset")
        destination = other / "cache"
        if sys.platform != "darwin":
            self.cli("clone-ignored", "topic", "cache", ok=False)
            self.assertFalse(destination.exists())
            return
        self.cli("clone-ignored", "topic", "cache")
        self.assertTrue((destination / "asset-link").is_symlink())
        self.assertEqual(
            (destination / "asset").read_bytes(), (source / "asset").read_bytes()
        )
        self.assertLess(self.plan("topic")["privateBytes"], 128 * 1024)
        (destination / "asset").write_text("new contents")
        self.cli("clone-ignored", "topic", "cache", ok=False)
        self.assertEqual((destination / "asset").read_text(), "new contents")
        self.assertEqual((source / "asset").stat().st_size, 128 * 1024)
        self.assertFalse(self.plan("topic")["eligible"])

    def test_clone_refuses_unmanaged_destinations_and_unsafe_sources(self):
        other = self.managed()
        external = self.external("outside")
        (self.repo / "cache").mkdir()
        (self.repo / "plain").mkdir()
        self.cli("clone-ignored", "outside", "cache", ok=False)
        self.assertFalse((external / "cache").exists())
        for name in ["plain", ".git", "../cache", "cache/..", "cache/nested", "/tmp"]:
            with self.subTest(directory=name):
                self.cli("clone-ignored", "topic", name, ok=False)
        self.cli("protect", "topic")
        self.cli("clone-ignored", "topic", "cache", ok=False)
        self.cli("unprotect", "topic")
        (self.repo / "cache").rmdir()
        (self.repo / "cache").symlink_to(self.repo / "plain")
        self.cli("clone-ignored", "topic", "cache", ok=False)
        self.assertFalse((other / "cache").exists())
        self.assertFalse((other / "plain").exists())
        self.assertFalse((self.repo / ".wt" / "clone-ignored").exists())

    def test_clone_leaves_a_nested_repository_alone(self):
        other = self.managed()
        nested = self.repo / "cache" / "repo"
        nested.mkdir(parents=True)
        self.git("init", "--template=", "-qb", "local", cwd=nested)
        self.cli("clone-ignored", "topic", "cache", ok=False)
        self.assertFalse((other / "cache").exists())

    def test_private_space_is_distinct_from_checkout_usage(self):
        other = self.managed()
        source = self.root / "asset"
        source.write_bytes(os.urandom(1024 * 1024))
        (other / "link").symlink_to(source)
        os.link(source, other / "shared")
        row = self.plan("topic")
        self.assertIn("privateBytes", row)
        if sys.platform != "darwin":
            self.assertIsNone(row["privateBytes"])
            return
        import ctypes

        clone = other / "clone"
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.clonefile(os.fsencode(source), os.fsencode(clone), 0) != 0:
            self.skipTest(f"Filesystem cannot clone files (errno {ctypes.get_errno()})")
        shared = self.plan("topic")
        self.assertGreater(shared["sizeBytes"], source.stat().st_size)
        self.assertLess(shared["privateBytes"], source.stat().st_size)
        clone.write_bytes(os.urandom(source.stat().st_size))
        changed = self.plan("topic")
        self.assertGreaterEqual(changed["privateBytes"], source.stat().st_size)
        self.assertIn("private", self.cli("plan", "topic"))
        self.assertFalse(changed["eligible"])

    def test_completed_nix_hooks_leave_a_removable_worktree(self):
        other = self.managed()
        admin = Path(self.git("rev-parse", "--absolute-git-dir", cwd=other))
        runner = "/nix/store/" + "a" * 32 + "-hk"
        (admin / "repo-hooks-runner").write_text(runner + "\n")
        link = admin / "repo-hooks-runner-root"
        link.symlink_to(runner)
        self.assertTrue(self.plan("topic")["eligible"])
        rerere = admin / "MERGE_RR"
        rerere.touch()
        logs = admin / "hk"
        (logs / "output").mkdir(parents=True)
        (logs / "output.lock").touch()
        (logs / "hk.log").touch()
        (logs / "output.log").write_text("passed")
        (logs / "output" / "gitleaks.log").write_text("passed")
        self.assertTrue(self.plan("topic")["eligible"])
        for file in [rerere, logs / "notes", logs / "output" / "notes"]:
            with self.subTest(file=file):
                file.write_text("preserve")
                self.assert_blocked("topic", "operation-or-unknown-metadata")
                file.unlink()
        link.unlink()
        self.assert_blocked("topic", "operation-or-unknown-metadata")
        link.symlink_to(runner.replace("a" * 32, "b" * 32))
        self.assert_blocked("topic", "operation-or-unknown-metadata")
        link.unlink()
        link.symlink_to(runner)
        self.cli("remove", "topic", "--apply")
        self.assertFalse(other.exists())

    def test_dry_run_leaves_the_index_and_registration_untouched(self):
        other = self.managed()
        admin = Path(self.git("rev-parse", "--absolute-git-dir", cwd=other))
        index = admin / "index"
        before = (index.read_bytes(), index.stat().st_mtime_ns)
        listing = self.git("worktree", "list", "--porcelain", "-z")
        self.cli("remove", "topic", "--dry-run")
        self.cli("remove", "topic", "--apply", "--dry-run", ok=False)
        self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)
        self.assertEqual(self.git("worktree", "list", "--porcelain", "-z"), listing)
        guard = self.repo / ".git" / "lyren-worktree.lock"
        guard.write_text("other operation")
        self.cli("remove", "topic", "--apply", ok=False)
        self.assertEqual(guard.read_text(), "other operation")
        self.assertTrue(other.exists())

    def test_checks_out_only_local_names_and_does_not_run_wt_hooks(self):
        self.git("config", "wt.hook", "touch ran-wt-hook")
        self.git("config", "wt.copyignored", "true")
        (self.repo / "ignored.local").write_text("private fixture")
        name = "feature/with;punctuation"
        other = Path(self.cli(name))
        self.assertFalse((other / "ran-wt-hook").exists())
        self.assertFalse((other / "ignored.local").exists())
        self.assertEqual(self.cli("path", name), str(other))
        self.cli("add", "no-start", "missing-ref", ok=False)
        self.assertFalse((self.repo / ".wt" / "no-start").exists())
        self.cli("--basedir", ".git", "metadata", ok=False)
        self.cli("--basedir", other, "nested", ok=False)
        target = self.root / "redirect"
        target.symlink_to(self.root, target_is_directory=True)
        self.cli("--basedir", target, "redirected", ok=False)
        self.assertFalse((self.root / "redirected").exists())

    def test_nested_repository_in_a_tracked_directory_is_preserved(self):
        folder = self.repo / "component"
        folder.mkdir()
        (folder / "content").write_text("same contents")
        self.git("add", "component/content")
        self.git("commit", "-qm", "Track a component")
        other = self.managed()
        nested = other / "component"
        self.git("init", "--template=", "-qb", "local", cwd=nested)
        self.git("add", "content", cwd=nested)
        self.git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "Private history",
            cwd=nested,
        )
        tip = self.git("rev-parse", "HEAD", cwd=nested)
        self.assertEqual(self.git("status", "--porcelain", cwd=other), "")
        self.assert_blocked("topic", "nested-repository")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=nested), tip)

    def test_registered_descendants_are_never_removed(self):
        parent = self.managed("parent")
        child = self.external("child", parent / "cache" / "child")
        self.assert_blocked("parent", "nested")
        self.assertEqual(self.cli("path", "child"), str(child))

    def test_use_of_an_explicit_merge_base(self):
        other = self.managed()
        self.git("commit", "--allow-empty", "-qm", "Only on topic", cwd=other)
        self.git("branch", "integration", "topic")
        self.assertTrue(self.plan("topic", "--into", "integration")["eligible"])
        self.assertIn(
            "default-branch", self.plan("topic", "--into", "topic")["reasons"]
        )
        removed = json.loads(
            self.cli("remove", "topic", "--into", "integration", "--apply", "--json")
        )
        self.assertEqual(
            removed, {"removed": True, "path": str(other), "branch": "topic"}
        )
        self.assertEqual(
            self.git("rev-parse", "topic"), self.git("rev-parse", "integration")
        )

    def test_protection_appearing_during_final_status_wins(self):
        other = self.managed()
        admin = Path(self.git("rev-parse", "--absolute-git-dir", cwd=other))
        info = self.repo / ".git" / "info"
        info.mkdir(exist_ok=True)
        (info / "attributes").write_text("tracked filter=checkpoint\n")
        self.env["CHECKPOINT"] = str(self.root / "first inspection")
        self.env["SHIELD"] = str(admin / "lyren-worktree.protect")
        # Git runs this clean filter when it re-reads the touched file. On the second
        # inspection a cooperating tool protects the checkout before status returns.
        self.git(
            "config",
            "filter.checkpoint.clean",
            'if test -f "$CHECKPOINT"; then echo protected > "$SHIELD"; '
            'else : > "$CHECKPOINT"; fi; cat',
        )
        os.utime(other / "tracked", (1600000000, 1600000000))
        self.cli("remove", "topic", "--apply", ok=False)
        self.assertTrue(other.exists())
        self.assertTrue(self.row("topic")["protected"])

    def test_worktree_in_use(self):
        other = self.managed()
        with (other / "tracked").open():
            self.assert_blocked("topic", "in-use")
        with subprocess.Popen(
            [sys.executable, "-I", "-c", "import sys; sys.stdin.read()"],
            stdin=subprocess.PIPE,
            cwd=other,
            env=self.env,
        ) as child:
            try:
                self.assert_blocked("topic", "in-use")
            finally:
                child.communicate(timeout=5)
        self.assertTrue(self.plan("topic")["eligible"])


class PullRequests(GitCase):
    def setUp(self):
        super().setUp()
        self.server = self.root / "server"
        self.git("clone", "--quiet", self.repo, self.server)
        self.git("config", "user.name", "Fixture", cwd=self.server)
        self.git("config", "user.email", "fixture@example.invalid", cwd=self.server)
        (self.server / "tracked").write_text("review this\n")
        self.git("commit", "-qam", "Review", cwd=self.server)
        self.tip = self.git("rev-parse", "HEAD", cwd=self.server)
        self.git("update-ref", "refs/pull/12/head", self.tip, cwd=self.server)
        self.git("remote", "add", "origin", "git@github.com:example/sample.git")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env.update(
            PATH=os.pathsep.join([str(self.bin), str(CLI.parent), self.env["PATH"]]),
            GIT_ALLOW_PROTOCOL="ssh",
            GIT_SSH_VARIANT="ssh",
            GIT_SSH=str(self.bin / "ssh"),
            SERVER=str(self.server),
            RESPONSE=str(self.root / "reply"),
            GH_PROMPT_DISABLED="1",
        )
        self.install(
            "ssh",
            """
assert sys.argv[-2:] == ["git@github.com", "git-upload-pack 'example/sample.git'"]
Path(os.environ["SERVER"], "connections").touch()
os.execvp("git", ["git", "upload-pack", os.environ["SERVER"]])
""",
        )
        self.install(
            "gh",
            """
args = sys.argv[1:]
assert args[0] == "api" and "repos/example/sample/pulls/12" in args
assert args[args.index("--hostname") + 1] == "github.com"
reply = Path(os.environ["RESPONSE"])
reply.with_suffix(".queried").touch()
os.execvp("jq", ["jq", "-r", args[args.index("--jq") + 1], str(reply)])
""",
        )
        self.reply()

    def install(self, name, body):
        binary = self.bin / name
        binary.write_text(
            f"#!{sys.executable}\nimport os, sys\nfrom pathlib import Path\n{body}"
        )
        binary.chmod(0o755)

    def reply(
        self, branch="feature/demo", source="example/sample", head=None, number=12
    ):
        payload = {
            "number": number,
            "head": {
                "ref": branch,
                "sha": head or self.tip,
                "repo": {"full_name": source},
            },
            "base": {
                "repo": {"full_name": "example/sample", "default_branch": "stable"}
            },
        }
        (self.root / "reply").write_text(json.dumps(payload))

    def test_open_by_number_then_url(self):
        fetch_head = self.repo / ".git" / "FETCH_HEAD"
        fetch_head.write_text("keep this\n")
        path = self.repo / ".wt" / "feature" / "demo"
        self.assertEqual(self.cli("pr", "--nocd", "12"), str(path))
        self.assertEqual((path / "tracked").read_text(), "review this\n")
        url = "https://github.com/example/sample/pull/12"
        row = json.loads(self.cli("pr", url, "--json"))
        self.assertTrue(row["managed"])
        self.assertEqual(row["path"], str(path))
        self.assertEqual(row["branch"], "feature/demo")
        self.assertEqual(row["head"], self.tip)
        self.assertEqual(fetch_head.read_text(), "keep this\n")
        self.assertEqual(self.git("for-each-ref", "refs/remotes", "refs/tags"), "")

    def test_remove_by_number_keeps_the_branch_and_never_fetches(self):
        path = Path(self.cli("pr", "12"))
        self.git("merge", "--ff-only", self.tip)
        connections = self.server / "connections"
        connections.unlink()
        self.assertTrue(json.loads(self.cli("pr", "12", "-d", "--json"))[0]["eligible"])
        self.assertTrue(path.is_dir())
        (path / "cache").mkdir()
        (path / "cache" / "local").write_text("private")
        self.cli("pr", "12", "-d", "--apply", ok=False)
        self.assertEqual((path / "cache" / "local").read_text(), "private")
        (path / "cache" / "local").unlink()
        (path / "cache").rmdir()
        self.cli("pr", "12", "-D", ok=False)
        self.cli("pr", "12", "-d", "--apply")
        self.assertFalse(connections.exists())
        self.assertFalse(path.exists())
        self.assertEqual(self.git("rev-parse", "feature/demo"), self.tip)

    def test_custom_pull_request_branch_is_selected_explicitly(self):
        path = Path(self.cli("pr", "12", "-b", "review"))
        self.git("merge", "--ff-only", self.tip)
        self.cli("pr", "12", "-d", "--apply", ok=False)
        self.assertTrue(path.is_dir())
        preview = json.loads(self.cli("pr", "12", "-d", "-b", "review", "--json"))
        self.assertEqual(preview[0]["path"], str(path))
        self.assertTrue(preview[0]["eligible"])
        self.cli("pr", "-b", "review", "12", "-d", "--apply")
        self.assertFalse(path.exists())
        self.assertEqual(self.git("rev-parse", "review"), self.tip)

    def test_invalid_pull_record_protects_an_ordinary_removal(self):
        path = Path(self.cli("pr", "12"))
        self.git("merge", "--ff-only", self.tip)
        admin = Path(self.git("rev-parse", "--absolute-git-dir", cwd=path))
        marker = admin / "lyren-worktree.pr"
        original = marker.read_bytes()
        for invalid in (
            b"unrelated data",
            original.replace(b"#12", b"#0"),
            original.replace(b"example/sample", b"invalid"),
        ):
            marker.write_bytes(invalid)
            self.assertFalse(
                json.loads(self.cli("plan", "feature/demo", "--json"))[0]["eligible"]
            )
            self.cli("remove", "feature/demo", "--apply", ok=False)
            self.assertTrue(path.is_dir())

    def test_pull_record_changed_during_status_prevents_removal(self):
        path = Path(self.cli("pr", "12"))
        self.git("merge", "--ff-only", self.tip)
        admin = Path(self.git("rev-parse", "--absolute-git-dir", cwd=path))
        marker = admin / "lyren-worktree.pr"
        other = self.root / "replacement"
        other.write_bytes(marker.read_bytes().replace(b"#12", b"#13"))
        info = self.repo / ".git" / "info"
        info.mkdir(exist_ok=True)
        (info / "attributes").write_text("tracked filter=checkpoint\n")
        self.env.update(MARKER=str(marker), REPLACEMENT=str(other))
        self.git(
            "config", "filter.checkpoint.clean", 'cat "$REPLACEMENT" > "$MARKER"; cat'
        )
        os.utime(path / "tracked", (1600000000, 1600000000))
        self.cli("pr", "12", "-d", "--apply", ok=False)
        self.assertEqual(marker.read_bytes(), other.read_bytes())
        self.assertTrue(path.is_dir())

    def test_no_ownership_by_branch_and_commit_alone(self):
        self.git("fetch", "origin", "refs/pull/12/head")
        self.git("merge", "--ff-only", self.tip)
        path = Path(self.cli("add", "feature/demo"))
        self.assertEqual(self.cli("pr", "12"), str(path))
        preview = json.loads(self.cli("pr", "12", "-d", "--json"))[0]
        self.assertFalse(preview["eligible"])
        self.assertIn("different-pull-request", preview["reasons"])
        self.cli("pr", "12", "-d", "--apply", ok=False)
        self.assertTrue(path.is_dir())

    def test_url_selects_the_matching_remote(self):
        self.git("remote", "rename", "origin", "team")
        self.git("remote", "add", "origin", "https://github.com/another/sample.git")
        link = "https://github.com/Example/Sample/pull/12/#issuecomment-1"
        self.assertEqual(
            self.cli("pr", link), str(self.repo / ".wt" / "feature" / "demo")
        )

    @unittest.skipUnless(GIT_BIN, "The optional Git commands are not installed")
    def test_git_and_fish_entry_points(self):
        commands = Path(GIT_BIN)
        for name in ("wt", "git-wt", "git-wtpr"):
            self.assertTrue((commands / name).is_file(), name)
        self.env["PATH"] = os.pathsep.join([GIT_BIN, self.env["PATH"]])
        branch = self.repo / ".wt" / "topic"
        review = self.repo / ".wt" / "feature" / "demo"
        self.assertEqual(self.git("wt", "--nocd", "topic"), str(branch))
        self.assertEqual(self.git("wtpr", "--nocd", "12"), str(review))
        self.assertEqual(self.git("wt", "pr", "12"), str(review))
        self.assertIn("wt pr", self.git("wtpr", "-h"))
        script = """
wt --init fish | source
wt --init fish | source
git wt topic; or exit 1
pwd -P
git wtpr 12; or exit 1
pwd -P
wt --nocd topic; or exit 1
pwd -P
wt path main; or exit 1
pwd -P
wt topic --json >/dev/null; or exit 1
pwd -P
wt main; or exit 1
pwd -P
git wt -D topic; and exit 1
git wt -d topic >/dev/null; or exit 1
test -d .wt/topic; or exit 1
git status --short >/dev/null; or exit 1
"""
        result = self.invoke("fish", "--no-config", "-c", script)
        self.assertEqual(
            result.stdout.splitlines(),
            list(
                map(
                    str,
                    [
                        branch,
                        review,
                        branch,
                        review,
                        self.repo,
                        review,
                        review,
                        self.repo,
                    ],
                )
            ),
        )

    def test_different_local_tip_is_never_reset(self):
        other = self.external("feature/demo")
        (other / "dirty").write_text("mine")
        self.cli("pr", "12", ok=False)
        self.assertEqual(
            self.git("rev-parse", "feature/demo"), self.git("rev-parse", "main")
        )
        self.assertEqual((other / "dirty").read_text(), "mine")
        review = self.root / "reviews here" / "separate"
        result = self.cli("pr", "12", "-b", "separate", "--basedir", "../reviews here")
        self.assertEqual(result, str(review))
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=review), self.tip)

    def test_existing_external_checkout_is_only_visited(self):
        self.git("fetch", "origin", "refs/pull/12/head")
        other = self.external("feature/demo")
        self.git("merge", "--ff-only", self.tip, cwd=other)
        row = json.loads(self.cli("pr", "12", "--json"))
        self.assertEqual(row["path"], str(other))
        self.assertFalse(row["managed"])
        self.cli("pr", "12", "-d", "--apply", ok=False)
        self.assertTrue(other.is_dir())

    def test_forks_and_default_branches_get_a_separate_name(self):
        original = self.git("rev-parse", "main")
        for name, source in [
            ("main", "example/sample"),
            ("master", "example/sample"),
            ("stable", "example/sample"),
            ("topic", "fork/sample"),
        ]:
            with self.subTest(branch=name, source=source):
                self.reply(name, source)
                row = json.loads(self.cli("pr", "12", "--json"))
                self.assertEqual(row["branch"], "pr-12")
                self.assertEqual(self.git("rev-parse", "main"), original)

    def test_reject_foreign_or_invalid_requests_before_contact(self):
        for target in [
            "0",
            "-4",
            "12x",
            "12/head",
            "https://github.com/other/sample/pull/12",
            "https://not-github.invalid/example/sample/pull/12",
        ]:
            with self.subTest(target=target):
                self.cli("pr", target, ok=False)
        self.assertFalse((self.root / "reply.queried").exists())
        self.assertFalse((self.server / "connections").exists())
        self.assertEqual(len(json.loads(self.cli("--json"))), 1)

    def test_stale_or_invalid_response_creates_nothing(self):
        for values in [
            {"head": self.git("rev-parse", "HEAD")},
            {"head": "HEAD"},
            {"branch": "../../elsewhere"},
            {"number": 13},
        ]:
            with self.subTest(values=values):
                self.reply(**values)
                self.cli("pr", "12", ok=False)
        self.assertEqual(self.git("branch", "--format=%(refname:short)"), "main")
        self.assertFalse((self.repo / ".wt").exists())


FAKE_GH = r"""
import json
import os
import subprocess
import sys
from pathlib import Path

args = sys.argv[1:]
assert args[:2] == ["api", "graphql"], args
assert args[args.index("--hostname") + 1] == "github.com"
fields = dict(args[i + 1].split("=", 1) for i, a in enumerate(args) if a == "-f")
query = fields["query"]
assert "mutation" not in query
assert "headRefName: $branch" in query and "headRefOid" in query
repo = fields["owner"] + "/" + fields["repo"]
branch = fields["branch"]
assert fields["ref"] == "refs/heads/" + branch
calls = Path(os.environ["CALLS"])
with calls.open("a") as log:
    log.write(repo + " " + branch + "\n")
index = len(calls.read_text().splitlines())
answers = json.loads(Path(os.environ["ANSWERS"]).read_text())
answer = answers[repo + " " + branch]
if isinstance(answer, list):
    answer = answer[min(index, len(answer)) - 1]
if answer == "offline":
    sys.exit(75)
if answer == "malformed":
    print("BROKEN")
    sys.exit(0)
if "action" in answer:
    subprocess.run(["git", *answer.pop("action")], check=True, stdout=sys.stderr)
if "create" in answer:
    Path(answer.pop("create")).write_text("keep this")
result = subprocess.run(
    ["jq", "-r", args[args.index("--jq") + 1]], input=json.dumps(answer), text=True
)
sys.exit(result.returncode)
"""


class Poi(GitCase):
    def setUp(self):
        super().setUp()
        self.git("remote", "add", "origin", "https://github.com/example/sample.git")
        self.git("branch", "feature/demo")
        self.env["GH_CONFIG_DIR"] = str(self.root)
        self.env["GH_PROMPT_DISABLED"] = "1"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        self.calls = self.root / "queries"
        self.env["CALLS"] = str(self.calls)
        fake = self.bin / "gh"
        self.answers = self.root / "answers"
        self.env["ANSWERS"] = str(self.answers)
        fake.write_text(f"#!{sys.executable}\n{FAKE_GH}")
        fake.chmod(0o755)

    def reply(
        self,
        branch="feature/demo",
        *,
        state="MERGED",
        repo="example/sample",
        head=None,
        source=None,
        tip=None,
        default="main",
        number=12,
        count=1,
    ):
        pull = {
            "number": number,
            "state": state,
            "headRefName": branch,
            "headRefOid": head or self.git("rev-parse", "refs/heads/" + branch),
            "headRepository": {"nameWithOwner": source or repo},
            "baseRepository": {"nameWithOwner": repo},
        }
        return {
            "data": {
                "repository": {
                    "nameWithOwner": repo,
                    "defaultBranchRef": {"name": default},
                    "ref": None if tip is None else {"target": {"oid": tip}},
                    "pullRequests": {
                        "totalCount": count,
                        "nodes": [pull] * min(count, 2),
                    },
                }
            }
        }

    def serve(self, answer, key="example/sample feature/demo"):
        self.answers.write_text(json.dumps({key: answer}))

    def scan(self, *args, **kwargs):
        rows = json.loads(self.cli("poi", "--json", *args, **kwargs))
        return {row["branch"]: row for row in rows}

    def present(self, name="feature/demo", exists=True):
        self.git("show-ref", "--verify", "--quiet", "refs/heads/" + name, ok=exists)

    def test_default_plan_then_apply(self):
        self.serve(self.reply())
        self.git("config", "branch.feature/demo.description", "Retain this")
        result = self.invoke(CLI, "poi", "--debug")
        self.assertIn("candidate", result.stdout)
        self.assertIn("feature/demo", result.stdout)
        self.assertIn("example/sample#12", result.stdout)
        self.assertIn("quick", result.stderr)
        self.present()
        plan = self.scan("--dry-run", "--scan", "quick", "--state", "merged")
        self.assertTrue(plan["feature/demo"]["eligible"])
        self.assertFalse(plan["main"]["eligible"])
        self.assertEqual(
            self.calls.read_text().splitlines(), ["example/sample feature/demo"] * 2
        )
        self.present()
        applied = self.scan("--apply")
        self.assertTrue(applied["feature/demo"]["deleted"])
        self.assertEqual(len(self.calls.read_text().splitlines()), 4)
        self.present(exists=False)
        self.present("main")
        self.assertEqual(
            self.git("config", "branch.feature/demo.description"), "Retain this"
        )

    def test_alternate_config_cannot_hide_a_local_lock(self):
        alternate = self.root / "other.config"
        alternate.write_bytes((self.repo / ".git" / "config").read_bytes())
        self.cli("poi", "lock", "feature/demo")
        self.serve(self.reply())
        result = self.scan("--apply", env={"GIT_CONFIG": str(alternate)})
        self.assertIn("locked", result["feature/demo"]["reasons"])
        self.present()
        self.assertFalse(self.calls.exists())

    def test_local_policy_never_uses_github(self):
        for name, key, value in [
            ("legacy", "gh-poi-protected", "true"),
            ("guarded", "deleteMerged", "false"),
            ("pinned", "gh-poi-locked", "yes"),
        ]:
            self.git("branch", name)
            self.git("config", f"branch.{name}.{key}", value)
        self.git("config", "--add", "branch.pinned.gh-poi-locked", "no")
        self.git("branch", "master")
        self.git("branch", "release")
        self.git("update-ref", "refs/remotes/origin/release", "HEAD")
        self.git(
            "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/release"
        )
        self.git("symbolic-ref", "refs/heads/pointer", "refs/heads/feature/demo")
        other = self.external("other")
        plan = self.scan("--apply")
        self.assertFalse(any(row["eligible"] for row in plan.values()))
        self.assertTrue((other / ".git").is_file())
        self.assertFalse(self.calls.exists())
        for name in [
            "legacy",
            "guarded",
            "pinned",
            "master",
            "release",
            "pointer",
            "other",
        ]:
            self.present(name)
        self.assertIn("checked-out", plan["other"]["reasons"])

    def test_ambiguous_or_inconsistent_pull_requests_are_kept(self):
        for kwargs, reason in [
            ({"state": "OPEN"}, "open"),
            ({"state": "CLOSED"}, "closed"),
            ({"state": "UNKNOWN"}, "unknown-state"),
            ({"source": "elsewhere/sample"}, "different-source"),
            ({"head": "0" * 40}, "different-head"),
            ({"tip": "1" * 40}, "remote-advanced"),
            ({"default": "feature/demo"}, "default-branch"),
            ({"count": 0}, "no-pull-request"),
            ({"count": 2}, "multiple-pull-requests"),
        ]:
            with self.subTest(kwargs=kwargs):
                self.serve(self.reply(**kwargs))
                row = self.scan("--apply")["feature/demo"]
                self.assertFalse(row["eligible"], row)
                self.assertIn(reason, row["reasons"])
                self.present()

    def test_closed_is_explicit_and_includes_merged(self):
        self.git("branch", "merged")
        self.git("branch", "open")
        self.answers.write_text(
            json.dumps(
                {
                    "example/sample feature/demo": self.reply(state="CLOSED"),
                    "example/sample merged": self.reply("merged"),
                    "example/sample open": self.reply("open", state="OPEN"),
                }
            )
        )
        rows = self.scan("--state", "closed", "--apply")
        self.assertTrue(rows["feature/demo"]["deleted"])
        self.assertTrue(rows["merged"]["deleted"])
        self.present("open")
        self.present(exists=False)
        self.present("merged", exists=False)

    def checkout(self, branch="feature/demo"):
        return Path(self.cli("new", branch))

    def test_checked_out_squash_merge_requires_worktrees(self):
        other = self.checkout()
        self.git("commit", "--allow-empty", "-qm", "Work reviewed elsewhere", cwd=other)
        self.git("merge-base", "--is-ancestor", "feature/demo", "main", ok=False)
        self.serve(self.reply())
        self.cli("remove", "feature/demo", "--apply", ok=False)
        self.assertFalse(self.scan("--apply")["feature/demo"]["eligible"])
        self.assertFalse(self.calls.exists())
        self.assertTrue((other / ".git").is_file())
        preview = self.scan("--worktrees")["feature/demo"]
        self.assertTrue(preview["eligible"], preview)
        self.assertEqual(preview["worktree"], str(other))
        self.assertTrue((other / ".git").is_file())
        self.present()
        result = self.scan("--apply", "--worktrees")["feature/demo"]
        self.assertTrue(result["deleted"])
        self.assertFalse(other.exists())
        self.present(exists=False)
        self.assertEqual(len(self.calls.read_text().splitlines()), 4)

    def test_poi_keeps_nested_history_in_a_tracked_directory(self):
        other = self.checkout()
        nested = other / "component"
        nested.mkdir()
        (nested / "tracked").write_text("tracked")
        self.git("add", "component/tracked", cwd=other)
        self.git("commit", "-qm", "Track the component", cwd=other)
        self.git("init", "--template=", "-qb", "local", cwd=nested)
        self.serve(self.reply())
        result = self.scan("--worktrees", "--apply")
        self.assertIn("nested-repository", result["feature/demo"]["reasons"])
        self.assertFalse(self.calls.exists())
        self.assertTrue((nested / ".git" / "HEAD").is_file())
        self.present()

    def test_worktrees_requires_managed_clean_unprotected_checkout(self):
        other = self.checkout()
        external = self.external("external")
        self.serve(self.reply())
        self.cli("protect", other)
        self.cli("poi", "lock", "feature/demo")
        self.cli("poi", "unlock", "feature/demo")
        rows = self.scan("--apply", "--worktrees")
        self.assertIn("protected", rows["feature/demo"]["reasons"])
        self.assertIn("unmanaged", rows["external"]["reasons"])
        self.assertFalse(self.calls.exists())
        self.cli("unprotect", other)
        self.git("worktree", "lock", other)
        self.assertIn(
            "locked", self.scan("--worktrees", "--apply")["feature/demo"]["reasons"]
        )
        self.git("worktree", "unlock", other)
        for name, reason in [
            ("private.local", "ignored"),
            ("notes", "untracked"),
            ("tracked", "dirty"),
        ]:
            file = other / name
            file.write_text("Unpublished\n")
            row = self.scan("--apply", "--worktrees")["feature/demo"]
            self.assertIn(reason, row["reasons"])
            self.assertEqual(file.read_text(), "Unpublished\n")
            file.unlink()
        self.assertTrue((other / ".git").is_file())
        self.assertTrue((external / ".git").is_file())
        self.present()
        self.present("external")

    def test_closed_checkout_is_kept_even_when_closed_is_explicit(self):
        other = self.checkout()
        self.serve(self.reply(state="CLOSED"))
        row = self.scan("--worktrees", "--apply", "--state", "closed")["feature/demo"]
        self.assertFalse(row["eligible"])
        self.assertTrue((other / ".git").is_file())
        self.present()

    def test_pr_change_after_worktree_removal_keeps_branch(self):
        other = self.checkout()
        self.serve([self.reply(), self.reply(), self.reply(state="OPEN")])
        result = self.invoke(CLI, "poi", "--apply", "--worktrees", ok=False)
        self.assertIn("Removed the worktree for feature/demo", result.stderr)
        self.assertFalse(other.exists())
        self.present()

    def test_new_ignored_file_during_recheck_protects_both(self):
        other = self.checkout()
        fresh = other / "private.local"
        self.serve([self.reply(), {**self.reply(), "create": str(fresh)}])
        self.cli("poi", "--apply", "--worktrees", ok=False)
        self.assertEqual(fresh.read_text(), "keep this")
        self.present()

    def test_lookup_errors_abort_before_any_branch_is_removed(self):
        self.git("branch", "later")
        partial = self.reply("later")
        partial["errors"] = [{"message": "Unknown repository"}]
        missing = self.reply("later")
        del missing["data"]["repository"]["ref"]
        invalid = self.reply("later", number="12")
        for bad in ["offline", "malformed", {}, partial, missing, invalid]:
            with self.subTest(answer=bad):
                self.answers.write_text(
                    json.dumps(
                        {
                            "example/sample feature/demo": self.reply(),
                            "example/sample later": bad,
                        }
                    )
                )
                self.cli("poi", "--apply", ok=False)
                self.present()
                self.present("later")
                self.assertFalse((self.repo / ".git" / "lyren-worktree.lock").exists())

    def test_revalidation_must_confirm_the_same_pull_request(self):
        for changed in [self.reply(number=13), self.reply(state="OPEN"), "offline"]:
            with self.subTest(changed=changed):
                self.calls.unlink(missing_ok=True)
                self.serve([self.reply(), changed])
                self.cli("poi", "--apply", ok=False)
                self.present()

    def test_branch_tip_changing_during_api_call_survives(self):
        self.git("commit", "--allow-empty", "-qm", "Later work")
        late = self.git("rev-parse", "HEAD")
        action = ["update-ref", "refs/heads/feature/demo", late]
        self.serve([self.reply(), {**self.reply(), "action": action}])
        self.cli("poi", "--apply", ok=False)
        self.assertEqual(self.git("rev-parse", "feature/demo"), late)

    def test_partial_apply_reports_completed_deletions(self):
        self.git("branch", "later")
        candidate = self.reply("later")
        self.answers.write_text(
            json.dumps(
                {
                    "example/sample feature/demo": self.reply(),
                    "example/sample later": [
                        candidate,
                        candidate,
                        candidate,
                        "offline",
                    ],
                }
            )
        )
        result = self.invoke(CLI, "poi", "--apply", ok=False)
        self.assertIn("Deleted local branch feature/demo", result.stderr)
        self.present(exists=False)
        self.present("later")

    def test_late_branch_lock_wins(self):
        action = ["config", "branch.feature/demo.gh-poi-locked", "true"]
        self.serve([self.reply(), {**self.reply(), "action": action}])
        self.cli("poi", "--apply", ok=False)
        self.present()

    def test_late_source_change_protects_branch(self):
        action = [
            "remote",
            "set-url",
            "origin",
            "https://github.com/elsewhere/sample.git",
        ]
        self.serve([self.reply(), {**self.reply(), "action": action}])
        self.cli("poi", "--apply", ok=False)
        self.present()

    def test_late_external_checkout_is_kept(self):
        other = self.root / "elsewhere"
        action = ["worktree", "add", "-q", str(other), "feature/demo"]
        self.serve([self.reply(), {**self.reply(), "action": action}])
        self.cli("poi", "--worktrees", "--apply", ok=False)
        self.present()
        self.assertEqual(
            self.git("branch", "--show-current", cwd=other), "feature/demo"
        )

    def test_late_current_checkout_is_kept(self):
        self.serve(
            [self.reply(), {**self.reply(), "action": ["switch", "feature/demo"]}]
        )
        self.cli("poi", "--apply", ok=False)
        self.present()
        self.assertEqual(self.git("branch", "--show-current"), "feature/demo")

    def test_detached_rebase_still_protects_the_branch(self):
        other = self.root / "elsewhere"
        self.git("worktree", "add", "-q", other, "feature/demo")
        (other / "tracked").write_text("topic\n")
        self.git("commit", "-qam", "Topic edit", cwd=other)
        (self.repo / "tracked").write_text("main\n")
        self.git("commit", "-qam", "Conflicting edit")
        self.git("rebase", "main", cwd=other, ok=False)
        self.git("symbolic-ref", "-q", "HEAD", cwd=other, ok=False)
        self.serve(self.reply())
        row = self.scan("--apply", "--worktrees")["feature/demo"]
        self.assertFalse(row["eligible"])
        self.assertFalse(self.calls.exists())
        self.present()

    def test_remote_preferences_without_urls_are_not_repositories(self):
        self.git("remote", "rename", "origin", "team.project")
        self.git("config", "remote.origin.pruneTags", "true")
        self.git("config", "branch.feature/demo.remote", "team.project")
        self.git("config", "branch.feature/demo.merge", "refs/heads/feature/demo")
        self.assertIn("origin", self.git("remote").splitlines())
        self.serve(self.reply())
        row = self.scan("--scan", "deep")["feature/demo"]
        self.assertTrue(row["eligible"])
        self.assertEqual(
            self.calls.read_text().splitlines(), ["example/sample feature/demo"]
        )
        self.present()

    def test_deep_scan_includes_named_remote_and_checks_fork_identity(self):
        self.git("remote", "set-url", "origin", "git@github.com:example/sample.git")
        self.git("remote", "add", "project", "ssh://git@github.com/team/project.git")
        self.git("config", "branch.feature/demo.remote", "origin")
        self.git("config", "branch.feature/demo.merge", "refs/heads/feature/demo")
        self.git("update-ref", "refs/remotes/origin/feature/demo", "HEAD")
        answer = self.reply(repo="team/project", source="example/sample")
        self.answers.write_text(
            json.dumps(
                {
                    "example/sample feature/demo": self.reply(count=0),
                    "team/project feature/demo": answer,
                }
            )
        )
        self.assertFalse(self.scan("--scan", "quick")["feature/demo"]["eligible"])
        self.assertEqual(
            self.calls.read_text().splitlines(), ["example/sample feature/demo"]
        )
        self.assertTrue(
            self.scan("--scan", "deep", "--apply")["feature/demo"]["deleted"]
        )
        self.present(exists=False)
        self.git("show-ref", "--verify", "--quiet", "refs/remotes/origin/feature/demo")

    def test_open_pull_request_elsewhere_blocks_a_merge(self):
        self.git("remote", "add", "upstream", "git@github.com:team/project.git")
        self.answers.write_text(
            json.dumps(
                {
                    "example/sample feature/demo": self.reply(),
                    "team/project feature/demo": self.reply(
                        repo="team/project", source="example/sample", state="OPEN"
                    ),
                }
            )
        )
        row = self.scan("--apply", "--state", "closed")["feature/demo"]
        self.assertIn("open", row["reasons"])
        self.present()

    def test_unrecognised_remotes_and_conflicting_tracking_do_not_guess(self):
        self.git("config", "branch.feature/demo.remote", "elsewhere")
        self.git("config", "branch.feature/demo.merge", "refs/heads/other")
        row = self.scan("--apply")["feature/demo"]
        self.assertIn("unknown-source", row["reasons"])
        self.git(
            "remote", "set-url", "origin", "https://example.invalid/team/project.git"
        )
        self.cli("poi", "--apply", ok=False)
        self.assertFalse(self.calls.exists())
        self.present()

    def test_branch_lock_interoperability(self):
        self.cli("poi", "lock", "main", "feature/demo")
        for branch in ["main", "feature/demo"]:
            self.assertEqual(
                self.git(
                    "config", "--local", "--get", f"branch.{branch}.gh-poi-locked"
                ),
                "true",
            )
        self.cli("poi", "unlock", "feature/demo", "main")
        for branch in ["main", "feature/demo"]:
            self.git(
                "config", "--local", "--get", f"branch.{branch}.gh-poi-locked", ok=False
            )
        self.cli("poi", "lock", "feature/demo", "missing", ok=False)
        self.git(
            "config", "--local", "--get", "branch.feature/demo.gh-poi-locked", ok=False
        )
        self.cli("poi", "lock", ok=False)
        self.cli("poi", "unlock", "--apply", ok=False)
        self.assertFalse(self.calls.exists())

    def test_invalid_invocations_are_read_only(self):
        for args in [
            ["--dry-run", "--apply"],
            ["--scan", "everywhere"],
            ["--state", "open"],
            ["--state"],
            ["--scan"],
            ["--delete"],
            ["--force"],
        ]:
            with self.subTest(args=args):
                self.cli("poi", *args, ok=False)
        self.git("show-ref", "--verify", "--quiet", "refs/heads/poi", ok=False)
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
