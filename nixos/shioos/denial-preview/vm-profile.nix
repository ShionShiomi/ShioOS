# Import with the ShioOS observer module into a generic NixOS guest.
# No auto-login/test user on a machine using this configuration.
{ config, lib, pkgs, ... }:
{
  imports = [ ./module.nix ];
  programs.shioDesktop.enable = true;
  services.greetd.enable = true;
  services.greetd.settings = {
    terminal.vt = 1;
    default_session = {
      user = "greeter";
      command = "${pkgs.greetd}/bin/agreety --cmd ${config.programs.shioDesktop.package}/bin/denial-session";
    };
  };
  networking.hostName = lib.mkDefault "shioos";
  services.openssh.enable = lib.mkDefault false;
}
