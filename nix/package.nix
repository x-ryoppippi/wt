{ inputs, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    let
      compiler = inputs.lyren.packages.${system}.lyren;
      isDarwin = pkgs.stdenv.hostPlatform.isDarwin;
      apfs = pkgs.runCommandCC "worktree-apfs" { } ''
        "$CC" -std=c11 -D_DARWIN_C_SOURCE -Wall -Wextra -Werror -O2 \
          ${../native/apfs.c} -o "$out"
      '';
      tools = [
        pkgs.gitMinimal
        pkgs.coreutils
        pkgs.findutils
      ]
      ++ lib.optional pkgs.stdenv.hostPlatform.isLinux pkgs.lsof;
      worktree = pkgs.stdenvNoCC.mkDerivation {
        pname = "worktree";
        version = "0.1.0";
        src = ../src;
        nativeBuildInputs = [
          compiler
          pkgs.makeBinaryWrapper
        ];
        dontConfigure = true;
        buildPhase = ''
          runHook preBuild
          lyr build --dialect full main.lyr --out worktree
          lyr build --dialect full maintenance.lyr --out lyren-worktree-cleanup
          for helper in poi lookup inspect; do
            lyr build --dialect full "$helper.lyr" --out "lyren-worktree-$helper"
          done
          runHook postBuild
        '';
        installPhase = ''
          runHook preInstall
          install -Dm755 worktree "$out/bin/worktree"
          for helper in cleanup poi lookup inspect; do
            install -Dm755 "lyren-worktree-$helper" "$out/libexec/lyren-worktree-$helper"
          done
          ${lib.optionalString isDarwin ''
            install -Dm755 ${apfs} "$out/libexec/lyren-worktree-apfs"
          ''}
          wrapProgram "$out/bin/worktree" \
            --prefix PATH : "$out/libexec:${lib.makeBinPath tools}${lib.optionalString isDarwin ":/usr/sbin"}" \
            --suffix PATH : "${pkgs.gh}/bin"
          runHook postInstall
        '';
        meta = {
          description = "Manage Git worktrees with explicit ownership and guarded removal";
          homepage = "https://github.com/x-ryoppippi/worktree";
          license = lib.licenses.mit;
          mainProgram = "worktree";
        };
      };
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
