# Developing worktree

Use Nix with flakes enabled. The flake pins the Lyren compiler, the test tools and the formatters. It supports Apple silicon on macOS and x86-64 Linux.

```sh
nix develop
just --list
just fmt
just lint
just test
just check
```

Entering the development shell installs repository-local Git hooks through [repo-hooks.nix](https://github.com/x-ryoppippi/repo-hooks.nix). The pre-commit hook formats staged files and checks them for secrets. The pre-push hook checks formatting and scans the Git history. You can also use direnv with the supplied `.envrc` after reviewing it.

## Using the package definition

The flake builds the CLI from [package.nix](package.nix). To use the same derivation in another Nix project, pass the Lyren compiler from the pinned input.

```nix
pkgs.callPackage ./package.nix {
  lyren = inputs.lyren.packages.${pkgs.stdenv.buildPlatform.system}.lyren;
}
```

## Checks

- `nix fmt` runs treefmt. It formats and lints Lyren, formats the macOS adapter with clang-format, runs Ruff on the test suite, checks Nix with deadnix, statix and nixfmt, checks spelling with typos, formats documentation and workflows with Oxfmt, and checks the workflows with actionlint and zizmor.
- `just lint` runs the treefmt check in a Nix build so your files stay untouched.
- `just test` builds the package and runs the integration tests in temporary Git repositories. The suite isolates Git configuration from your own repositories and uses a local GitHub CLI fixture for pull request checks.
- `nix flake check` runs the formatting and lint checks, Gitleaks and the packaged integration tests. CI uses the same command on GitHub-hosted macOS and Linux runners.

## Trying a change

```sh
nix build
./result/bin/worktree --help
```

Use a disposable repository for experiments that change worktrees or branches. Add regression tests for both the allowed operation and the case where the command must leave the checkout and its branch intact. Keep test repositories, build results and local configuration out of commits.
