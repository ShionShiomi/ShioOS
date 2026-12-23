{ config, lib, pkgs, ... }:
let cfg = config.programs.shioDesktop;
in {
  options.programs.shioDesktop = {
    enable = lib.mkEnableOption "the Denial-only ShioOS desktop";
    package = lib.mkOption {
      type = lib.types.package;
      default = import ./package.nix {
        nixpkgs = pkgs.path;
        system = pkgs.stdenv.hostPlatform.system;
        buildSystem = pkgs.stdenv.buildPlatform.system;
      };
      description = "Pinned Denial release compatibility package.";
    };
  };
  config = lib.mkIf cfg.enable {
    programs.shioObserver.enable = true;
    environment.systemPackages = [ cfg.package ];
    services.displayManager.sessionPackages = [ cfg.package ];
    services.graphical-desktop.enable = true;
    hardware.graphics.enable = true;
    programs.xwayland.enable = true;
    systemd.packages = [ cfg.package ];
    services.dbus.packages = [ cfg.package ];
    security.polkit.enable = true;
    security.pam.services.denial = { };
    environment.etc."shio/desktop".text = "denial\n";
  };
}
