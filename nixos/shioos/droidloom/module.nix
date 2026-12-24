# SPDX-License-Identifier: GPL-3.0-or-later
# Adapted from upstream Droidloom NixOS module at d2ceea0; opt-in ARM64 only.
{ config, lib, pkgs, ... }:
let
  cfg = config.programs.shioDroidloom;
in {
  options.programs.shioDroidloom = {
    enable = lib.mkEnableOption "Experimental ARM64 Droidloom Android compatibility";
    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.callPackage ./package.nix {};
      description = "Pinned ARM64 Droidloom package, without Google apps.";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = pkgs.stdenv.hostPlatform.system == "aarch64-linux";
      message = "ShioDroidloom is currently an ARM64-only experimental integration.";
    }];
    environment.systemPackages = [
      cfg.package pkgs.android-tools pkgs.e2fsprogs pkgs.iproute2 pkgs.iptables pkgs.nftables
    ];
    systemd.packages = [ cfg.package ];
    services.udev.packages = [ cfg.package ];
    security.polkit.enable = true;
    services.pipewire.enable = lib.mkDefault true;

    systemd.mounts = [{
      what = "${cfg.package}/lib/droidloom";
      where = "/usr/lib/droidloom";
      type = "none";
      options = "bind,ro";
      wantedBy = [ "local-fs.target" ];
      mountConfig.LazyUnmount = true;
    }];
    systemd.tmpfiles.rules =
      [ "L+ /usr/share/droidloom - - - - ${cfg.package}/share/droidloom" ]
      ++ map (name: "L+ /usr/bin/${name} - - - - ${cfg.package}/bin/${name}") [
        "droidloom-applications" "droidloom-supervisor" "droidloom-wayland" "droidloomctl"
      ];
    # No automatic Android boot in greeter/system startup. First user start uses
    # the upstream authenticated setup; do not grant blanket root access.
    systemd.user.services.droidloom = {
      enableDefaultPath = false;
      restartIfChanged = false;
    };
    systemd.services.droidloomd = {
      path = [ "/run/current-system/sw" ];
      restartIfChanged = false;
    };
  };
}
