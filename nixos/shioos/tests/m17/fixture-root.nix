# Generic QEMU test artifact, not the default product or an Honor boot image.
# Keep the actual ShioOS package closure and non-active board module data.
{ nixpkgs, shioDenialAssets, shioM16ModuleData, buildSystem ? builtins.currentSystem }:
let
  base = import ../../.. {
    inherit nixpkgs buildSystem shioDenialAssets shioM16ModuleData;
    shioMcp = true;
    shioDenial = true;
  };
  host = import nixpkgs { system = buildSystem; };
in {
  fixtureToplevel = base.toplevel;
  fixtureRoot = host.callPackage (nixpkgs + "/nixos/lib/make-ext4-fs.nix") {
    storePaths = [ base.toplevel ];
    volumeLabel = "YLP-ROOTFS";
    populateImageCommands = ''
      cd files
      mkdir -p dev etc nix/var/nix/profiles proc run sbin sys tmp var
      chmod 1777 tmp
      touch etc/NIXOS
      # The genuine generated identity, available before NixOS activation.
      install -m0444 ${base.toplevel}/etc/os-release etc/os-release
      ln -s ${base.toplevel}/init init
      ln -s ${base.toplevel}/init sbin/init
      ln -s ${base.toplevel} nix/var/nix/profiles/system
    '';
  };
}
