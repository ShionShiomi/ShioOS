{ config, lib, pkgs, ... }:
let
  cfg = config.programs.shioDesktop;
  seatGroup = "shio-denial-seat";
in
{
  options.programs.shioDesktop = {
    enable = lib.mkEnableOption "the Denial Wayland session for the ShioOS stage-2 profile";
    package = lib.mkOption {
      type = lib.types.package;
      default = import ./denial-package.nix {
        nixpkgs = pkgs.path;
        system = pkgs.stdenv.hostPlatform.system;
        buildSystem = pkgs.stdenv.buildPlatform.system;
      };
      description = "The pinned Denial compatibility package and registered session.";
    };
  };
  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];
    environment.etc."shio/desktop".text = "denial\n";
    services.displayManager.sessionPackages = [ cfg.package ];
    # Installs only the upstream package's user units, not a display manager.
    systemd.packages = [ cfg.package ];
    services.dbus.packages = [ cfg.package ];
    hardware.graphics.enable = true;
    fonts.fontconfig.enable = true;
    fonts.packages = [ pkgs.dejavu_fonts ];

    # Access to the seat broker is explicit; this module adds no group member.
    # No getty, user, greeter, login policy or privileged model service is added.
    services.seatd = {
      enable = true;
      group = seatGroup;
    };
    users.groups."shio-denial-seat" = { };
  };
}
