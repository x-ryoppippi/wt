{ lib, ... }:
{
  perSystem =
    { config, pkgs, ... }:
    let
      lyr = "${config.packages.compiler}/bin/lyr";
      workflows = [
        ".github/workflows/*.yaml"
        ".github/workflows/*.yml"
      ];
    in
    {
      treefmt = {
        projectRootFile = "flake.nix";
        programs = {
          clang-format.enable = true;
          deadnix.enable = true;
          nixfmt.enable = true;
          statix.enable = true;
          typos.enable = true;
          ruff-check = {
            enable = true;
            extendSelect = [
              "I"
              "PLW1510"
            ];
          };
          ruff-format.enable = true;
        };
        settings.formatter = {
          typos.priority = 0;
          deadnix.priority = 1;
          statix.priority = 2;
          nixfmt.priority = 3;
          ruff-check.priority = 1;
          ruff-format.priority = 2;
          lyren = {
            command = lyr;
            includes = [ "*.lyr" ];
            options = [
              "fmt"
              "--dialect"
              "full"
              "--write"
            ];
            priority = 1;
          };
          lyren-lint = {
            command = lyr;
            includes = [ "*.lyr" ];
            options = [ "lint" ];
            priority = 2;
          };
          oxfmt = {
            command = lib.getExe pkgs.oxfmt;
            includes = [
              "*.md"
              "*.json"
              "*.yaml"
              "*.yml"
            ];
            priority = 1;
          };
          actionlint = {
            command = lib.getExe pkgs.actionlint;
            includes = workflows;
            priority = 2;
          };
          zizmor = {
            command = lib.getExe pkgs.zizmor;
            options = [
              "--offline"
              "--min-severity"
              "high"
              "--min-confidence"
              "high"
            ];
            includes = workflows;
            priority = 3;
          };
        };
      };
    };
}
