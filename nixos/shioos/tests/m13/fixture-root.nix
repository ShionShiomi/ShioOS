# A generic VM test fixture, not an Honor image or a product default.
# Keep the actual ShioOS package closure unchanged. Its own generated os-release
# is present before activation, as required by systemd's normal SwitchRoot.
{ nixpkgs, shioDenialAssets, buildSystem ? builtins.currentSystem }:
let
  base = import ../../.. {
    inherit nixpkgs buildSystem shioDenialAssets;
    shioMcp = true;
    shioDenial = true;
  };
  host = import nixpkgs { system = buildSystem; };
in {
  inherit (base) toplevel;
  fixtureRoot = host.callPackage (nixpkgs + "/nixos/lib/make-ext4-fs.nix") {
    storePaths = [ base.toplevel ];
    volumeLabel = "YLP-ROOTFS";
    populateImageCommands = ''
      cd files
      mkdir -p dev etc nix/var/nix/profiles proc run sbin sys tmp var
      chmod 1777 tmp
      touch etc/NIXOS
      install -m0444 ${base.toplevel}/etc/os-release etc/os-release
      ln -s ${base.toplevel}/init init
      ln -s ${base.toplevel}/init sbin/init
      ln -s ${base.toplevel} nix/var/nix/profiles/system
    '';
  };
}
