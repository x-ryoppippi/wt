{
  description = "A Git worktree manager for people and coding agents";

  inputs = {
    lyren.url = "tarball+https://github.com/ubugeeei-prod/lyren/archive/253c93bf5e5c297be982173f412870134d665a3b4a5ea77c7c8265fc58bde07e.tar.gz";
    nixpkgs.follows = "lyren/nixpkgs";
    flake-parts.url = "github:hercules-ci/flake-parts";
    treefmt-nix = {
      url = "github:numtide/treefmt-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    repo-hooks.url = "github:x-ryoppippi/repo-hooks.nix";
  };

  outputs =
    inputs:
    inputs.flake-parts.lib.mkFlake { inherit inputs; } {
      systems = [
        "aarch64-darwin"
        "x86_64-linux"
      ];
      imports = [
        inputs.treefmt-nix.flakeModule
        inputs.repo-hooks.flakeModules.default
        ./nix/packages.nix
        ./nix/treefmt.nix
        ./nix/development.nix
      ];
    };
}
