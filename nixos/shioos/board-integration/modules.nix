# SPDX-License-Identifier: MIT
{ host, boardDir }:
let
  board = builtins.path { path = boardDir; name = "ylp-7.4-public-components"; };
  scripts = builtins.path {
    path = ./.; name = "ylp-board-pair-tools";
    filter = path: type: type == "directory"
      || builtins.elem (builtins.baseNameOf path) [ "board_pair.py" "build-lock.json" ];
  };
in host.runCommandLocal "ylp-7.4.0-inactive-module-data" {
  nativeBuildInputs = with host; [ python3 kmod ];
} ''
  python3 -IB ${scripts}/board_pair.py verify-board --board ${board}
  mkdir "$out"
  cp -r ${board}/modules/lib "$out/lib"
''
