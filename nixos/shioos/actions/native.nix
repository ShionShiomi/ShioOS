# Small ordinary-user native package. No OS image/guest/boot target.
{ nixpkgs ? builtins.fetchTarball {
    name = "source";
    url = "https://github.com/NixOS/nixpkgs/archive/c555305170f8bdcc9d420912c04cdf3d6d61d08c.tar.gz";
    sha256 = "sha256-P2MPChVGraSc3Lt8RCUpTwu07reSinLxqmVV/rzq2io=";
  }
, system ? builtins.currentSystem
, ownerUid
, withYlpReadiness ? false
}:
let
  pkgs = import nixpkgs { inherit system; };
  observer = pkgs.callPackage ../package.nix { inherit withYlpReadiness; };
in pkgs.callPackage ./package.nix { inherit observer ownerUid; }
