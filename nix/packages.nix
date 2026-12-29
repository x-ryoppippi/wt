{ lib, ... }:
{
  perSystem =
    { pkgs, ... }:
    let
      wt = pkgs.callPackage ../package.nix { };
      withGit = wt.override { withGitSubcommands = true; };
    in
    {
      packages = {
        inherit wt withGit;
        inherit (wt) compiler;
        default = wt;
      };
      apps.default = {
        type = "app";
        program = lib.getExe wt;
        meta.description = wt.meta.description;
      };
      checks.integration =
        pkgs.runCommand "wt-integration"
          {
            WT_GIT_BIN = "${withGit}/bin";
            nativeBuildInputs = [
              pkgs.fish
              pkgs.gitMinimal
              pkgs.jq
              pkgs.python3
            ];
          }
          ''
            python3 -I ${../tests/integration.py} ${lib.getExe wt}
            touch "$out"
          '';
    };
}
