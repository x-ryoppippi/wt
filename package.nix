{
  lib,
  stdenvNoCC,
  runCommandCC,
  makeBinaryWrapper,
  lyren,
  gitMinimal,
  coreutils,
  findutils,
  lsof,
  gh,
}:

let
  isDarwin = stdenvNoCC.hostPlatform.isDarwin;
  apfs = runCommandCC "worktree-apfs" { } ''
    "$CC" -std=c11 -D_DARWIN_C_SOURCE -Wall -Wextra -Werror -O2 \
      ${./native/apfs.c} -o "$out"
  '';
  tools = [
    gitMinimal
    coreutils
    findutils
  ]
  ++ lib.optional stdenvNoCC.hostPlatform.isLinux lsof;
  executable = "worktree";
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
    lyr build --dialect full maintenance.lyr --out lyren-worktree-cleanup
    for helper in poi lookup inspect; do
      lyr build --dialect full "$helper.lyr" --out "lyren-worktree-$helper"
    done
    runHook postBuild
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 ${executable} "$out/bin/${executable}"
    for helper in cleanup poi lookup inspect; do
      install -Dm755 "lyren-worktree-$helper" "$out/libexec/lyren-worktree-$helper"
    done
    ${lib.optionalString isDarwin ''
      install -Dm755 ${apfs} "$out/libexec/lyren-worktree-apfs"
    ''}
    wrapProgram "$out/bin/${executable}" \
      --prefix PATH : "$out/libexec:${lib.makeBinPath tools}${lib.optionalString isDarwin ":/usr/sbin"}" \
      --suffix PATH : "${gh}/bin"
    runHook postInstall
  '';
  meta = {
    description = "Manage Git worktrees with explicit ownership and guarded removal";
    homepage = "https://github.com/x-ryoppippi/worktree";
    license = lib.licenses.mit;
    mainProgram = executable;
  };
}
