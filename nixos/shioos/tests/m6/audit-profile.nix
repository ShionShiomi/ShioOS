{ nixpkgs ? (import ../../../../shell.nix).nixpkgsSource, src ? ../../.., assets ? null, buildSystem ? builtins.currentSystem }:
let
  lib = import (nixpkgs + "/lib");
  make = enabled: (import (nixpkgs + "/nixos/lib/eval-config.nix") {
    system = "aarch64-linux";
    modules = [
      (src + "/configuration.nix")
      (src + "/shioos/module.nix")
      (src + "/shioos/desktop.nix")
      {
        programs.shioDesktop = {
          enable = enabled;
          package = lib.mkIf enabled (import (src + "/shioos/denial-package.nix") {
            inherit nixpkgs buildSystem;
            system = "aarch64-linux";
            localAssets = assets;
          });
        };
      }
    ];
  }).config;
  before = make false;
  after = make true;
  groups = lib.subtractLists (builtins.attrNames before.users.groups) (builtins.attrNames after.users.groups);
  usersBefore = builtins.attrNames before.users.users;
  usersAfter = builtins.attrNames after.users.users;
  displayBefore = before.services.displayManager.sessionPackages;
  displayAfter = after.services.displayManager.sessionPackages;
in
assert usersBefore == usersAfter;
assert before.users.users.root.hashedPassword == "!" && after.users.users.root.hashedPassword == "!";
assert before.users.allowNoPasswordLogin == after.users.allowNoPasswordLogin;
assert before.users.mutableUsers == after.users.mutableUsers && !after.users.mutableUsers;
assert groups == [ "shio-denial-seat" ];
assert after.users.groups."shio-denial-seat".members == [ ];
assert lib.all (u: !(builtins.elem "shio-denial-seat" u.extraGroups)
  && u.group != "shio-denial-seat") (builtins.attrValues after.users.users);
assert before.networking.useDHCP == after.networking.useDHCP;
assert !after.services.openssh.enable && !after.services.greetd.enable;
assert before.services.getty.autologinUser == after.services.getty.autologinUser
  && after.services.getty.autologinUser == null;
assert displayBefore == [ ];
assert map (p: p.outPath) displayAfter == [ after.programs.shioDesktop.package.outPath ];
assert after.services.seatd.enable && after.services.seatd.group == "shio-denial-seat";
assert after.hardware.graphics.enable && !before.hardware.graphics.enable;
assert !(after.services.desktopManager.gnome.enable or false);
assert !(after.services.desktopManager.plasma6.enable or false);
{
  accounts_unchanged = true;
  root_password_locked = true;
  seat_group_member_count = 0;
  seatd_group = after.services.seatd.group;
  workstation_autologin = false;
  greetd_enabled = false;
  sshd_enabled = false;
  only_registered_session = "denial";
  driver_profile_enabled = true;
  desktop_version = "0.7.6";
  target = after.nixpkgs.hostPlatform.system;
  upstream_dhcp_unchanged = true;
}
