# Small ordinary-user native package. No OS image/guest/boot target.
{ nixpkgs ? builtins.fetchTarball {
    name = "source";
    url = "https://github.com/NixOS/nixpkgs/archive/c555305170f8bdcc9d420912c04cdf3d6d61d08c.tar.gz";
    sha256 = "sha256-P2MPChVGraSc3Lt8RCUpTwu07reSinLxqmVV/rzq2io=";
  }
, system ? builtins.currentSystem
, buildSystem ? builtins.currentSystem
, ownerUid
, withYlpReadiness ? false
}:
let
  pkgs = import nixpkgs { inherit system; };
  builder = import nixpkgs { system = buildSystem; };
  # Text-only result: don't run a target binary while packaging, but record
  # the target Python, coreutils and systemd as the actual runtime closure.
  observer = builder.callPackage ../package.nix {
    inherit (pkgs) python3;
    inherit withYlpReadiness;
  };
in builder.callPackage ./package.nix {
  inherit (pkgs) python3 coreutils systemd;
  inherit observer ownerUid;
}
