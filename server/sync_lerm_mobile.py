#!/usr/bin/env python3
"""Copy the shared lerm_mobile module into every live lab branch of the lab repo.

Fetches first and builds on what others pushed; one commit per branch that changes; checks every
branch against origin; pushes only with --push. See server/README.md.
"""

import argparse
import os
import subprocess
import sys

LIVE_BRANCHES = ["knack17_lerm", "lerm_structwel", "lerm_nbml", "lerm_geonyms", "lerm_genstru", "lerm_infra"]
MODULE = "lerm_mobile"
TRAILER = "Lerm-Mobile-Tree"


class GitError(Exception):
    pass


# Variables git sets for hooks (and some tools) that point every git command at one repo;
# drop them so each command acts on the repo it names with -C.
_REPO_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
             "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_PREFIX")


def clean_env(extra=None):
    env = {k: v for k, v in os.environ.items() if k not in _REPO_ENV}
    env.update(extra or {})
    return env


def git(repo, *args, input=None, env=None):
    proc = subprocess.run(["git", "-C", repo, *args], input=input, capture_output=True, text=True,
                          env=clean_env(env))
    if proc.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {proc.stderr.strip()}")
    return proc.stdout


def ls_tree(repo, tree):
    """[(mode, type, sha, name)] of one tree level."""
    entries = []
    for line in git(repo, "ls-tree", "-z", tree).split("\0"):
        if line:
            meta, name = line.split("\t", 1)
            mode, typ, sha = meta.split()
            entries.append((mode, typ, sha, name))
    return entries


def copy_tree(src_repo, tree, dst_repo):
    """Copy a tree object (and its blobs) from one repo into another; returns the tree hash in dst."""
    lines = []
    for mode, typ, sha, name in ls_tree(src_repo, tree):
        if typ == "tree":
            sha = copy_tree(src_repo, sha, dst_repo)
        else:
            data = subprocess.run(["git", "-C", src_repo, "cat-file", "blob", sha], capture_output=True,
                                  check=True, env=clean_env()).stdout
            got = subprocess.run(["git", "-C", dst_repo, "hash-object", "-w", "--stdin"], input=data,
                                 capture_output=True, check=True, env=clean_env()).stdout.decode().strip()
            assert got == sha, (got, sha)
        lines.append(f"{mode} {typ} {sha}\t{name}")
    return git(dst_repo, "mktree", "-z", input="\0".join(lines) + "\0").strip()


def is_junk(path):
    parts = path.split("/")
    return "__pycache__" in parts or path.endswith(".pyc") or parts[-1] == ".DS_Store"


def content(repo, tree):
    """What a module tree holds, ignoring file modes and junk (__pycache__, .pyc, .DS_Store)."""
    if tree is None:
        return frozenset()
    out = set()
    for line in git(repo, "ls-tree", "-r", "-z", tree).split("\0"):
        if line:
            meta, name = line.split("\t", 1)
            if not is_junk(name):
                out.add((name, meta.split()[2]))
    return frozenset(out)


class Shared:
    """The shared module as committed in the app repo."""

    def __init__(self, module_dir):
        module_dir = os.path.abspath(module_dir)
        self.repo = git(module_dir, "rev-parse", "--show-toplevel").strip()
        self.path = os.path.relpath(module_dir, self.repo).replace(os.sep, "/")
        self.commit = git(self.repo, "rev-parse", "HEAD").strip()
        self.tree = git(self.repo, "rev-parse", f"HEAD:{self.path}").strip()
        dirty = [e[3:] for e in git(self.repo, "status", "--porcelain", "-z", "--untracked-files=all", "--",
                                    self.path).split("\0") if len(e) > 3 and not is_junk(e[3:])]
        if dirty:
            sys.exit(f"refusing: the shared module has uncommitted changes ({', '.join(dirty)}); "
                     f"commit them in the app repo first so every lab copy matches a commit")

    def history(self):
        """Content of every committed version of the shared module (each is a copy the sync may have made)."""
        seen = set()
        for commit in git(self.repo, "log", "--format=%H", "HEAD", "--", self.path).split():
            listing = git(self.repo, "ls-tree", "-r", "-z", commit, "--", self.path)
            prefix = self.path + "/"
            seen.add(frozenset((line.split("\t", 1)[1][len(prefix):], line.split()[2])
                               for line in listing.split("\0")
                               if line and not is_junk(line.split("\t", 1)[1])))
        return seen


def module_tree_of(lab, commit):
    for mode, typ, sha, name in ls_tree(lab, commit):
        if name == MODULE and typ == "tree":
            return sha
    return None


def replace_module(lab, commit, module_tree):
    root = [e for e in ls_tree(lab, commit) if e[3] != MODULE]
    root.append(("040000", "tree", module_tree, MODULE))
    lines = [f"{m} {t} {s}\t{n}" for m, t, s, n in root]
    return git(lab, "mktree", "-z", input="\0".join(lines) + "\0").strip()


def last_synced_tree(lab, ref):
    out = git(lab, "log", "-1", f"--grep=^{TRAILER}: ", f"--format=%(trailers:key={TRAILER},valueonly)", ref)
    return out.strip() or None


def ref_exists(lab, ref):
    return subprocess.run(["git", "-C", lab, "show-ref", "--verify", "--quiet", ref], env=clean_env()).returncode == 0


def module_diff(lab, a, b):
    """Summary plus full diff between two lerm_mobile trees, with paths shown as lerm_mobile/..."""
    prefix = [f"--src-prefix=a/{MODULE}/", f"--dst-prefix=b/{MODULE}/"]
    return git(lab, "diff", "--stat", *prefix, a, b) + "\n" + git(lab, "diff", *prefix, a, b)


def checked_out_in(lab, branch):
    """Working trees (the main one or linked worktrees) that have <branch> checked out."""
    paths, path = [], None
    for line in git(lab, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line == f"branch refs/heads/{branch}":
            paths.append(path)
    return paths


def local_module_changes(tree):
    """Uncommitted changes (staged, unstaged or untracked, junk ignored) under lerm_mobile/ in a working tree."""
    out = git(tree, "status", "--porcelain", "-z", "--untracked-files=all", "--", MODULE)
    return [e[3:] for e in out.split("\0") if len(e) > 3 and not is_junk(e[3:])]


def has_remote(lab, remote):
    return remote in git(lab, "remote").split()


def is_ancestor(lab, a, b):
    return subprocess.run(["git", "-C", lab, "merge-base", "--is-ancestor", a, b],
                          env=clean_env()).returncode == 0


def is_sync_commit(lab, commit):
    return bool(git(lab, "log", "-1", f"--format=%(trailers:key={TRAILER},valueonly)", commit).strip())


def move_branch(lab, branch, old, new, reason):
    """Point <branch> at <new>, carrying any working tree that has it checked out along, like a
    branch switch would (git refuses if that would overwrite someone's uncommitted changes)."""
    trees = checked_out_in(lab, branch)
    for tree in trees:
        git(tree, "read-tree", "-m", "-u", old, new)
    git(lab, "update-ref", "-m", reason, f"refs/heads/{branch}", new, old)
    return trees


def catch_up(lab, branch, old, remote, dry_run):
    """Bring <branch> level with <remote>/<branch> before syncing, so the sync builds on what others
    pushed. Earlier sync commits not yet on the remote are dropped (the sync redoes them); any other
    unpublished commit means a person must rebase. Returns the commit to build on, or None if refused."""
    remote_ref = f"refs/remotes/{remote}/{branch}"
    if not ref_exists(lab, remote_ref):
        return old
    theirs = git(lab, "rev-parse", "--verify", remote_ref).strip()
    if is_ancestor(lab, theirs, old):
        return old
    mine = git(lab, "rev-list", f"{theirs}..{old}").split()
    own_work = [c for c in mine if not is_sync_commit(lab, c)]
    if own_work:
        print(f"{branch}: REFUSED - {len(own_work)} commit(s) of your own are not on {remote} yet, and {remote} "
              f"has moved on. Rebase them first (git rebase {remote}/{branch} where {branch} is checked "
              f"out), then re-run\n")
        return None
    what = f"dropped {len(mine)} earlier sync commit(s), then " if mine else ""
    if dry_run:
        print(f"{branch}: would catch up with {remote}/{branch} ({what}fast-forward to {theirs[:10]})")
        return theirs
    move_branch(lab, branch, old, theirs, f"sync_lerm_mobile: catch up with {remote}")
    print(f"{branch}: caught up with {remote}/{branch} ({what}now at {theirs[:10]})")
    return theirs


def verify(lab, branch, remote, shared_tree):
    """(ok, report line): the branch keeps every commit of <remote>/<branch> and holds exactly the
    shared module; names whatever else it would change on the remote, deletions first."""
    remote_ref, ref = f"refs/remotes/{remote}/{branch}", f"refs/heads/{branch}"
    if not ref_exists(lab, ref):
        return True, f"{branch}: no local branch"
    mine = git(lab, "rev-parse", ref).strip()
    module_ok = module_tree_of(lab, mine) == shared_tree
    if not ref_exists(lab, remote_ref):
        return module_ok, f"{branch}: not on {remote} yet; lerm_mobile {'identical' if module_ok else 'DIFFERS'}"
    theirs = git(lab, "rev-parse", remote_ref).strip()
    kept = is_ancestor(lab, theirs, mine)
    ahead = len(git(lab, "rev-list", f"{theirs}..{mine}").split())
    line = (f"{branch}: {ahead} commit(s) ahead of {remote}, "
            f"{remote + chr(39) + 's commits kept' if kept else 'MISSING commits that are on ' + remote}, "
            f"lerm_mobile {'identical' if module_ok else 'DIFFERS from the shared module'}")
    changes = [l.split("\t") for l in git(lab, "diff", "--name-status", "--no-renames", theirs, mine, "--",
                                            ".", f":!{MODULE}").splitlines() if l]
    deleted = [c[1] for c in changes if c[0] == "D"]
    other = [c[1] for c in changes if c[0] != "D"]
    if deleted:
        line += "; deletes " + ", ".join(deleted)
    if other:
        line += "; also changes " + ", ".join(other)
    return kept and module_ok, line


def push(lab, branches, remote):
    """Plain push (never forced) of the branches that are ahead of <remote>."""
    ahead = [b for b in branches if ref_exists(lab, f"refs/heads/{b}") and (
        not ref_exists(lab, f"refs/remotes/{remote}/{b}") or
        git(lab, "rev-parse", f"refs/heads/{b}") != git(lab, "rev-parse", f"refs/remotes/{remote}/{b}"))]
    if not ahead:
        print("push: nothing to push")
        return True
    proc = subprocess.run(["git", "-C", lab, "push", "--porcelain", remote, *ahead], capture_output=True,
                          text=True, env=clean_env())
    for line in proc.stdout.splitlines():
        if line.startswith(("*", " ", "!", "+", "-", "=")):
            print(f"push: {line.strip()}")
    if proc.returncode != 0:
        print(f"push: FAILED - {proc.stderr.strip()}\n"
              f"push: if someone pushed meanwhile, re-run: the sync catches up and redoes its commit")
        return False
    return True


def sync_branch(lab, branch, shared, shared_tree, known, overwrite, remote="origin", dry_run=False):
    ref = f"refs/heads/{branch}"
    remote_ref = f"refs/remotes/{remote}/{branch}"
    if ref_exists(lab, ref):
        old = git(lab, "rev-parse", "--verify", ref).strip()
    elif ref_exists(lab, remote_ref):
        # Only on the remote: give it a local branch tracking the remote one, then commit there.
        if not dry_run:
            git(lab, "branch", "--quiet", "--track", branch, f"{remote}/{branch}")
        print(f"{branch}: {'would create' if dry_run else 'created'} local branch tracking {remote}/{branch}")
        old = git(lab, "rev-parse", "--verify", remote_ref).strip()
    else:
        print(f"{branch}: SKIPPED - no local branch and no {remote}/{branch}")
        return False
    old = catch_up(lab, branch, old, remote, dry_run)
    if old is None:
        return False
    current = module_tree_of(lab, old)
    if current == shared_tree:
        print(f"{branch}: up to date")
        return True
    have = content(lab, current)
    last = last_synced_tree(lab, old)
    if have and have not in known and content(lab, last) != have and not overwrite:
        if last:
            print(f"{branch}: REFUSED - lerm_mobile was edited on this branch since the last sync "
                  f"(commit with {TRAILER}: {last[:10]}). Changes made on the branch:")
            print(module_diff(lab, last, current))
        else:
            print(f"{branch}: REFUSED - first sync, and the branch has its own edition of lerm_mobile. "
                  f"The sync would make these changes:")
            print(module_diff(lab, current, shared_tree))
        print(f"{branch}: move any changes worth keeping into the app repo, then re-run with "
              f"--overwrite {branch}\n")
        return False
    trees = checked_out_in(lab, branch)
    for tree in trees:
        changes = local_module_changes(tree)
        if changes:
            print(f"{branch}: REFUSED - checked out in {tree} with uncommitted changes under {MODULE}/:")
            for c in changes:
                print(f"    {c}")
            print(f"{branch}: commit, move or discard them there, then re-run\n")
            return False
    if dry_run:
        print(f"{branch}: would sync" + (f" (and update checked-out {', '.join(trees)})" if trees else ""))
        return True
    new_root = replace_module(lab, old, shared_tree)
    msg = (f"Sync lerm_mobile from the LERM Mobile app ({shared.commit[:10]})\n\n"
           f"Copied unchanged by server/sync_lerm_mobile.py; edit it in the app repo, not here.\n\n"
           f"{TRAILER}: {shared_tree}\nLerm-Mobile-Source: {shared.commit}\n")
    new = git(lab, "commit-tree", new_root, "-p", old, input=msg).strip()
    # Only lerm_mobile/ differs between old and new, so nothing else in a checked-out tree is touched.
    for tree in move_branch(lab, branch, old, new, "sync_lerm_mobile"):
        print(f"{branch}: updated checked-out working tree {tree}")
    print(f"{branch}: synced ({old[:10]} -> {new[:10]})")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lab-repo", required=True, help="git root of the lab repo (lerm_civil_products)")
    ap.add_argument("--module", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), MODULE),
                    help="shared module folder (default: server/lerm_mobile next to this script)")
    ap.add_argument("--branch", action="append", choices=LIVE_BRANCHES,
                    help="sync only this live lab branch (repeatable; default: all live labs)")
    ap.add_argument("--overwrite", action="append", default=[], choices=LIVE_BRANCHES, metavar="BRANCH",
                    help="replace this branch's lerm_mobile even though it differs from anything synced "
                         "before (after reviewing the diff the script showed; repeatable)")
    ap.add_argument("--remote", default="origin",
                    help="remote whose branch to track when a live lab branch exists only there (default: origin)")
    ap.add_argument("--dry-run", action="store_true", help="report what would happen; change nothing")
    ap.add_argument("--push", action="store_true",
                    help="push the synced branches (plain push, never forced) once every one checks out")
    args = ap.parse_args(argv)

    lab = git(args.lab_repo, "rev-parse", "--show-toplevel").strip()
    remote = has_remote(lab, args.remote)
    if remote:
        git(lab, "fetch", "--quiet", args.remote)
    shared = Shared(args.module)
    shared_tree = copy_tree(shared.repo, shared.tree, lab)
    known = shared.history()
    ok = True
    branches = args.branch or LIVE_BRANCHES
    for branch in branches:
        try:
            ok = sync_branch(lab, branch, shared, shared_tree, known, branch in args.overwrite, args.remote,
                                    args.dry_run) and ok
        except GitError as e:
            print(f"{branch}: FAILED - {e}")
            ok = False
    if remote and not args.dry_run:
        print(f"\nAgainst {args.remote}:")
        for branch in branches:
            good, line = verify(lab, branch, args.remote, shared_tree)
            print(("  " if good else "  PROBLEM ") + line)
            ok = good and ok
    if args.push:
        if args.dry_run:
            print("push: dry run, nothing pushed")
        elif not remote:
            print(f"push: no remote {args.remote}; nothing pushed")
            ok = False
        elif not ok:
            print("push: a branch above failed or has a problem; nothing pushed")
        else:
            ok = push(lab, branches, args.remote)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
