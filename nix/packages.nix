{ inputs, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    let
      compiler = inputs.lyren.packages.${system}.lyren;
      wt = pkgs.callPackage ../package.nix { lyren = compiler; };
    in
    {
      packages = {
        inherit compiler wt;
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
