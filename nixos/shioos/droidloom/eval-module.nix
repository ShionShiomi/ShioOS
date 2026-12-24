let
  pkgs = import <nixpkgs> { system = "aarch64-linux"; };
  mk = enable: grow: import (<nixpkgs> + "/nixos/lib/eval-config.nix") {
    system = "aarch64-linux";
    modules = [
      ./module.nix
      { system.stateVersion = "27.05"; programs.shioDroidloom.enable = enable; programs.shioDroidloom.prepareYlpStorage = grow; }
    ];
  };
  off = (mk false false).config;
  on = (mk true false).config;
  grow = (mk true true).config;
  pkg = on.programs.shioDroidloom.package;
  testMount = lib: cfg: builtins.filter (x: x.where == "/usr/lib/droidloom") cfg.systemd.mounts;
in {
  defaultDisabled = !off.programs.shioDroidloom.enable;
  offMounts = builtins.length (testMount pkgs.lib off);
  enabled = on.programs.shioDroidloom.enable;
  name = pkg.name;
  platforms = pkg.meta.platforms;
  packageSystem = pkg.system;
  packageSourceCount = builtins.length pkg.srcs;
  mount = map (x: { inherit (x) where options; }) (testMount pkgs.lib on);
  daemonWantedBy = on.systemd.services.droidloomd.wantedBy;
  userServiceWantedBy=on.systemd.user.services.droidloom.wantedBy;
  noImplicitResize = !(on.systemd.services ? shio-ylp-grow-root);
  optInResize = { inherit (grow.systemd.services.shio-ylp-grow-root) wantedBy requiredBy before after; };
}
