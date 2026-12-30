# wt

`wt` is a Git worktree manager for people and coding agents. See every checkout, reuse dependencies on APFS and tidy merged branches and worktrees.

Written in [Lyren](https://github.com/ubugeeei-prod/lyren) and distributed through Nix. A small macOS adapter calls the native APFS APIs.

## Quick start

Run the command from a Git repository with at least one commit. The flake supports Apple silicon on macOS and x86-64 Linux.

```sh
nix run github:x-ryoppippi/wt -- list
```

To keep the command on your path, add the flake to your Nix profile.

```sh
nix profile add github:x-ryoppippi/wt
```

For [installation without flakes](CONTRIBUTING.md#using-the-package-definition), use `pkgs.callPackage ./package.nix { }` from this checkout.

Run `wt` directly. The default package leaves `git worktree` and any existing `git wt` installation untouched.

To switch directories automatically in Fish, add `wt --init fish | source` to your Fish configuration. To also install `git-wt` and `git-wtpr` shims with Fish `git wt` and `git wtpr` integration, use the `withGit` package (`github:x-ryoppippi/wt#withGit`) or pass `{ withGitSubcommands = true; }` to `package.nix`.

## Everyday use

```sh
wt ls
wt new fix-auth main
cd "$(wt path fix-auth)"
wt current
cd "$(wt path main)"
wt tidy
```

`wt fix-auth` prints the path of an existing checkout or creates it if missing. Use `wt path fix-auth` when you only want to look it up. A name can be a branch, a directory name or a path. An ambiguous name needs a more specific path.

| Command                      | Effect                                                                   |
| ---------------------------- | ------------------------------------------------------------------------ |
| `wt list --json`             | List Git’s registered worktrees, including those created by other tools. |
| `wt add topic main`          | Create a managed checkout for a new branch from `main`.                  |
| `wt add review -b feature`   | Put the `feature` branch in a directory named `review`.                  |
| `wt pr 123`                  | Fetch and open a GitHub pull request in a managed checkout.              |
| `wt path --relative topic`   | Print the corresponding subdirectory if it exists.                       |
| `wt manage topic`            | Opt an existing linked worktree into management.                         |
| `wt unmanage topic`          | Keep the checkout and relinquish management.                             |
| `wt protect topic`           | Prevent cleanup until `wt unprotect topic`.                              |
| `wt plan --into main --json` | Show eligibility, reasons, estimated disk use and age.                   |
| `wt poi --worktrees`         | Preview local branches and managed checkouts with merged pull requests.  |

`ls`, `new` and `tidy` are aliases for `list`, `add` and `plan`. Paths are printed to standard output so your shell can change directory. The CLI never changes its parent shell’s directory directly; use `wt --init fish | source` if you want Fish to change directory for you.

## Opening a pull request

```sh
wt pr 123
wt pr 123 -d
wt pr 123 -d --apply
wt pr https://github.com/owner/repo/pull/456 -b review
wt pr 456 -d -b review
```

`wt pr` reads pull request metadata from GitHub.com with `gh`, fetches `refs/pull/<number>/head` without modifying `FETCH_HEAD` or remote tracking branches, and verifies the fetched commit against the API response before creating a managed checkout.

A bare number uses `origin` (or the sole configured remote). A pull request URL selects the matching GitHub remote. Fork pull requests and branches matching the default branch (`main`, `master` or the repository’s default branch) use `pr-<number>` unless you pass `-b`. Existing local branches and checkouts are never reset when they point at a different commit.

`wt pr NUMBER|URL -d` asks the GitHub API for the current head and previews removal without fetching Git objects. If you opened the checkout with `-b`, supply the same branch name again. Add `--apply` to remove the checkout and keep its local branch. The registration must still identify the same pull request after the final status check. External or unrelated checkouts stay protected.

## Removing a worktree

```sh
wt plan fix-auth --into main
wt remove fix-auth
wt remove fix-auth --apply
```

Only the last command removes a checkout. `remove` keeps the local branch. The default merge target is the local `main` branch. Use `--into` to choose another local branch. The ordinary removal path requires the branch tip to be an ancestor of the target.

The safety checks cover ownership, the current checkout, the primary worktree, protected or locked entries, registered descendants, local changes, untracked and ignored files, in-progress Git operations and visible open files. If you have an ignored `.env` or build output, inspect it yourself before removing the checkout. A process scan cannot detect every unsaved editor buffer. Stop active work before applying a plan.

A plan is a snapshot. The command checks the target again before asking Git to remove it without force. Age is based on the HEAD reflog or Git metadata, so it is only a hint.

## Reusing dependencies on APFS

Git shares its object database across worktrees. For large ignored directories, you can also share file data on macOS. Run these commands from the checkout that already has the dependencies.

```sh
wt add experiment
wt clone-ignored experiment node_modules
wt plan experiment --json
```

The copy starts by sharing APFS blocks. Changing a file leaves the original intact. The command accepts a single visible top-level directory, ignored in both checkouts, with no tracked files inside. The destination must be absent in a different, managed and unprotected checkout on the same APFS volume. If the filesystem cannot clone it, the command fails without falling back to a full copy.

Choose a directory you trust. Check that both branches use compatible dependencies and stop builds before cloning. The entire directory is cloned, including hidden files and symbolic links. Links can still point at the original checkout. A nested Git repository blocks cloning and removal. A cloned directory counts as ignored content and blocks automatic removal until you move or remove it yourself.

In a plan, `sizeBytes` is allocated disk usage, which can include shared blocks. On APFS, `privateBytes` estimates the data in regular files exclusive to this checkout, excluding hard links and filesystem metadata. It is `null` when unavailable. Snapshots, nested worktrees and concurrent writes can affect actual space recovered. Neither figure is a promise of reclaimed space.

## Tidy local branches with GitHub pull requests

`wt poi` borrows the idea and lock settings from [gh-poi](https://github.com/seachicken/gh-poi). It uses the GitHub CLI directly. Sign in to GitHub.com with `gh auth login` before scanning a repository. You can use the lock commands offline.

```sh
wt poi
wt poi --scan deep --dry-run --json
wt poi lock feature/notes release
wt poi unlock feature/notes
wt poi --apply
wt poi --worktrees
wt poi --worktrees --apply
```

The default is a preview of **all local branches**. Review the candidates before using `--apply`. A scan sends branch names to GitHub.com and reads pull request and repository metadata. It never pushes, fetches, deletes remote branches or changes pull requests.

| Option           | Behaviour                                                                                                          |
| ---------------- | ------------------------------------------------------------------------------------------------------------------ |
| `--dry-run`      | Preview the candidates and reasons for keeping other branches. This is the default.                                |
| `--apply`        | Recheck and delete eligible local branches. Keep each branch’s Git configuration.                                  |
| `--scan quick`   | Check configured `origin` and `upstream` remotes. This is the default.                                             |
| `--scan deep`    | Check all configured remotes, including those with custom names. Both modes require an exact match.                |
| `--state merged` | Require a merged pull request. This is the default.                                                                |
| `--state closed` | Include closed, **unmerged** pull requests as well as merged ones. This can delete work that was never integrated. |
| `--worktrees`    | Include eligible managed checkouts of merged pull requests. Preview first, then add `--apply` to remove them.      |
| `--debug`        | Print the scan mode, branch name and local commit to standard error.                                               |
| `--json`         | Print an array with the branch, head, pull request, worktree, reasons, eligibility and deletion status.            |

Use `wt poi lock BRANCH...` to set the repository-local Git setting `branch.<name>.gh-poi-locked=true`. Use `wt poi unlock BRANCH...` to remove that key. The legacy `gh-poi-protected=true` and Git’s `deleteMerged=false` branch settings also block deletion. Unlocking leaves those settings intact. Branch locks and `wt protect` are independent.

### What qualifies

A branch needs one matching pull request across the scanned repositories. Its branch name, source and base repositories, and full head commit must match. A squash merge or rebase can therefore qualify even when the local tip is outside the history of `main`. An open pull request, a reused name with multiple results, extra commits, a different live source tip or an unknown source keeps the branch. Default branches, `main`, `master`, symbolic refs and branches involved in an uncertain Git operation are protected.

Use standard GitHub.com HTTPS or SSH remote URLs with a single fetch and push repository. The source comes from the same-named tracking branch, or from `origin` when there is no tracking configuration. Ambiguous mappings and unsupported URLs cannot authorise deletion. The scan only sees the remotes in the selected mode and the data available to the authenticated user. It does not infer a match from a commit message or a similar branch name.

Checked-out branches are kept by default. With `--worktrees`, the same ownership, activity, file and registration checks as `wt remove` apply. An exact merged pull request supplies the merge evidence. External checkouts, including those created by other tools, stay protected unless explicitly managed. A closed but unmerged pull request never qualifies for checkout removal.

The initial scan finishes before deletion starts. Each candidate is checked again before removal. For an eligible checkout, the worktree is removed first. The pull request and local branch are then checked again before deleting the branch at its expected commit. A failed check stops the run. Earlier removals are not rolled back, so a branch can remain after its checkout was removed. GitHub and other Git processes do not share one transaction. Avoid changing the repository while applying a plan.

## Working with other tools

Worktrees created by [git-wt](https://github.com/k1LoW/git-wt), T3 Code or Git itself can be listed and visited. They stay outside the cleanup scope unless you explicitly run `wt manage`. Ownership records live in the linked worktree’s Git administration directory. Reusing a path for a new checkout does not transfer ownership.

New checkouts default to `.wt/` in the primary worktree. Use `--basedir` for an individual checkout or set `wt.basedir` in Git configuration. The `{gitroot}` placeholder expands to the primary directory’s name. The command honours `wt.relative` and accepts `--nocd`. It does not run another tool’s setup hooks.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for the Nix shell, formatting and integration tests.

## Licence

[MIT](LICENSE)
