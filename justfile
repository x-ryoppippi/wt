default:
    @just --list

# Format source, documentation and workflows
fmt:
    nix fmt

# Check formatting and lint without editing the working tree
lint:
    nix build --no-link ".#checks.$(nix eval --impure --raw --expr builtins.currentSystem).treefmt"

# Exercise the packaged command in isolated Git repositories
test:
    WT_GIT_BIN="$(nix build --no-link --print-out-paths .#withGit)/bin" python3 -I tests/integration.py "$(nix build --no-link --print-out-paths)/bin/wt"

# Run all flake checks, including the integration suite
check:
    nix flake check
