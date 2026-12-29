{
  lib,
  stdenvNoCC,
  runCommandCC,
  makeBinaryWrapper,
  callPackage,
  lyrenSrc ? builtins.fetchTarball {
    url = "https://github.com/ubugeeei-prod/lyren/archive/253c93bf5e5c297be982173f412870134d665a3b4a5ea77c7c8265fc58bde07e.tar.gz";
    sha256 = "sha256-u5e6IrPCgky0bolejTSWrkxrFEmcrDgxLGiEn3BNS2Q=";
  },
  lyren ? callPackage (lyrenSrc + "/package.nix") { },
  gitMinimal,
  coreutils,
  findutils,
  lsof,
  gh,
  withGitSubcommands ? false,
}:

let
  isDarwin = stdenvNoCC.hostPlatform.isDarwin;
  apfs = runCommandCC "wt-apfs" { } ''
    "$CC" -std=c11 -D_DARWIN_C_SOURCE -Wall -Wextra -Werror -O2 \
      ${./native/apfs.c} -o "$out"
  '';
  tools = [
    gitMinimal
    coreutils
    findutils
  ]
  ++ lib.optional stdenvNoCC.hostPlatform.isLinux lsof;
  executable = "wt";
in
stdenvNoCC.mkDerivation {
  pname = executable;
  version = "0.1.0";
  src = ./src;
  nativeBuildInputs = [
    lyren
    makeBinaryWrapper
  ];
  dontConfigure = true;
  buildPhase = ''
    runHook preBuild
    lyr build --dialect full main.lyr --out ${executable}
    lyr build --dialect full maintenance.lyr --out lyren-wt-cleanup
    for helper in poi lookup inspect pull admin; do
      lyr build --dialect full "$helper.lyr" --out "lyren-wt-$helper"
    done
    runHook postBuild
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 ${executable} "$out/bin/${executable}"
    for helper in cleanup poi lookup inspect pull admin; do
      install -Dm755 "lyren-wt-$helper" "$out/libexec/lyren-wt-$helper"
    done
    ${lib.optionalString isDarwin ''
      install -Dm755 ${apfs} "$out/libexec/lyren-wt-apfs"
    ''}
    install -Dm644 ${./shell/wt.fish} "$out/share/wt/init.fish"
    ${lib.optionalString withGitSubcommands ''
      cat ${./shell/git.fish} >> "$out/share/wt/init.fish"
      ln -s wt "$out/bin/git-wt"
      makeWrapper "$out/bin/wt" "$out/bin/git-wtpr" --add-flags pr
    ''}
    wrapProgram "$out/bin/${executable}" \
      --set WT_FISH_INIT "$out/share/wt/init.fish" \
      --prefix PATH : "$out/libexec:${lib.makeBinPath tools}${lib.optionalString isDarwin ":/usr/sbin"}" \
      --suffix PATH : "${gh}/bin"
    runHook postInstall
  '';
  passthru.compiler = lyren;
  meta = {
    inherit (lyren.meta) platforms;
    description = "Manage Git worktrees with explicit ownership and guarded removal";
    homepage = "https://github.com/x-ryoppippi/wt";
    license = lib.licenses.mit;
    mainProgram = executable;
  };
}
