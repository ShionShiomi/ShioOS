# SPDX-License-Identifier: MIT
{ nixpkgs ? builtins.fetchTarball {
    url = "https://github.com/NixOS/nixpkgs/archive/c555305170f8bdcc9d420912c04cdf3d6d61d08c.tar.gz";
    sha256 = "sha256-P2MPChVGraSc3Lt8RCUpTwu07reSinLxqmVV/rzq2io=";
  } }:
import ./profile.nix {
  inherit nixpkgs;
  kernelComponents = builtins.storePath "/nix/store/5pgg4ldr5qylq0pv7m2wzwcsnm7mrmlw-kernel-components";
  droidloomPackage = builtins.storePath "/nix/store/p8hxbnm9as2ka0gq6hycxmg69jk928qd-droidloom-0.1.0-71";
  denialPackage = builtins.storePath "/nix/store/ah5jfhjdc44f2d990x4mv398mqwkj5wn-shio-denial-0.7.6-aarch64-linux";
  observerPackage = builtins.storePath "/nix/store/0qbj0jv0hzqx52afyj81fx0rdffd7py9-shioctl-0.2.0";
  actionsPackage = builtins.storePath "/nix/store/68g78bby5y2m9agwc2rvi3j5phmqkma1-shioctl-actions-0.2.0";
}
