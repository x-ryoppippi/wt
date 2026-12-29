{ inputs, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    let
      compiler = inputs.lyren.packages.${system}.lyren;
      worktree = pkgs.callPackage ../package.nix { lyren = compiler; };
    in
    {
      packages = {
        inherit compiler worktree;
        default = worktree;
      };
      apps.default = {
        type = "app";
        program = lib.getExe worktree;
        meta.description = worktree.meta.description;
      };
      checks.integration =
        pkgs.runCommand "worktree-integration"
          {
            nativeBuildInputs = [
              pkgs.gitMinimal
              pkgs.jq
              pkgs.python3
            ];
          }
          ''
            python3 -I ${../tests/integration.py} ${lib.getExe worktree}
            touch "$out"
          '';
    };
}
