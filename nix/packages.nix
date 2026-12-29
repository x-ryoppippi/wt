{ lib, ... }:
{
  perSystem =
    { pkgs, ... }:
    let
      wt = pkgs.callPackage ../package.nix { };
    in
    {
      packages = {
        inherit wt;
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
            nativeBuildInputs = [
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
