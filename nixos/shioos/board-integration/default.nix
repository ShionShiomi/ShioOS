# SPDX-License-Identifier: MIT
# Opt-in developer output only. Never imported by the default stage-2 build.
{ boardDir
, nixpkgs ? (import ../../../shell.nix).nixpkgsSource
, buildSystem ? builtins.currentSystem
, shioDenialAssets ? null
, includeBoardModules ? false
}:
let
  pkgs = import nixpkgs { system = buildSystem; };
  stage = import ../.. {
    inherit nixpkgs buildSystem shioDenialAssets;
    shioMcp = true;
    shioDenial = true;
    shioPublicBoard = if includeBoardModules then boardDir else null;
  };
  board = builtins.path { path = boardDir; name = "ylp-7.4-public-components"; };
  tools = builtins.path {
    path = ./.; name = "ylp-board-pair-tools";
    filter = path: type: type == "directory"
      || builtins.elem (builtins.baseNameOf path) [ "board_pair.py" "build-lock.json" ];
  };
in pkgs.runCommandLocal "shioos-public-board-stage2-pair" {
  nativeBuildInputs = with pkgs; [ python3 kmod e2fsprogs.bin ];
} ''
  mkdir "$out"
  python3 -IB ${tools}/board_pair.py pair --board ${board} --rootfs ${stage.rootfs} \
    --generation ${stage.toplevel} --report "$out/pair.json" ${pkgs.lib.optionalString includeBoardModules "--expect-module-tree"}
  ln -s ${board} "$out/public-board"
  ln -s ${stage.rootfs} "$out/stage2.ext4"
  printf '%s\n' 'Offline integration only. Not an installer or boot image.' > "$out/NOT-FLASHABLE.txt"
''
