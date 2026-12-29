{ lib, ... }:
{
  perSystem =
    { config, pkgs, ... }:
    let
      treefmt = lib.getExe config.treefmt.build.wrapper;
      gitleaks = lib.getExe pkgs.gitleaks;
    in
    {
      checks.gitleaks = pkgs.runCommand "wt-gitleaks" { } ''
        ${gitleaks} dir --redact --no-banner ${./..}
        touch "$out"
      '';

      repo-hooks = {
        check.enable = false;
        removePreCommitHooks = false;
        settings.hooks = {
          pre-commit = {
            fix = true;
            stash = "git";
            steps = {
              treefmt = {
                glob = "**/*";
                check = "${treefmt} --fail-on-change --no-cache {{files}}";
                fix = "${treefmt} {{files}}";
              };
              gitleaks = {
                depends = [ "treefmt" ];
                check = "${gitleaks} git --staged --redact --no-banner";
              };
            };
          };
          pre-push.steps = {
            treefmt.check = "${treefmt} --fail-on-change --no-cache";
            gitleaks.check = "${gitleaks} git --redact --no-banner";
          };
        };
      };

      devShells.default = pkgs.mkShellNoCC {
        packages = [
          config.packages.compiler
          config.treefmt.build.wrapper
          config.repo-hooks.runner
          pkgs.git
          pkgs.fish
          pkgs.gh
          pkgs.jq
          pkgs.just
          pkgs.python3
          pkgs.ruff
          pkgs.nixfmt
          pkgs.deadnix
          pkgs.statix
          pkgs.typos
          pkgs.oxfmt
          pkgs.actionlint
          pkgs.zizmor
          pkgs.gitleaks
        ]
        ++ lib.optional pkgs.stdenv.hostPlatform.isLinux pkgs.lsof;
        inherit (config.repo-hooks) shellHook;
      };
    };
}
