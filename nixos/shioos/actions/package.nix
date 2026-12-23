{ lib, stdenvNoCC, python3, coreutils, systemd, observer, ownerUid }:
# Output files are text plus one internal symlink. The build-host stdenv
# does not execute the target Python interpreter.
assert builtins.isInt ownerUid && ownerUid > 0 && ownerUid < 4294967295;
stdenvNoCC.mkDerivation {
  pname = "shioctl-actions";
  version = "0.2.0";
  dontUnpack = true;
  dontFixup = true;
  strictDeps = true;
  actionConfig = builtins.toJSON {
    owner_uid = ownerUid;
    observer = "${observer}/libexec/shioos/shioctl";
    wc = "${coreutils}/bin/wc";
    sort = "${coreutils}/bin/sort";
    systemctl = "${systemd}/bin/systemctl";
  };
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/bin" "$out/libexec/shio-actions"
    {
      printf '%s\n' '#!${python3}/bin/python3 -IB'
      cat ${./entry.py}
    } > "$out/libexec/shio-actions/shioctl-actions"
    chmod 0555 "$out/libexec/shio-actions/shioctl-actions"
    ln -s ../libexec/shio-actions/shioctl-actions "$out/bin/shioctl-actions"
    printf '%s\n' "$actionConfig" > "$out/libexec/shio-actions/config.json"
    chmod 0444 "$out/libexec/shio-actions/config.json"
    ${lib.concatMapStringsSep "\n" (name: ''
      install -m444 ${./. + "/${name}"} "$out/libexec/shio-actions/${name}"
    '') [ "runtime.py" "paths.py" "index_worker.py" "store.py" "processes.py" "user_service.py" "workspace.py" "workspace_mcp.py" "workspace_worker.py" ]}
    runHook postInstall
  '';
  meta = {
    description = "Fixed-owner local ShioOS user actions for the packaged MCP";
    mainProgram = "shioctl-actions";
    platforms = lib.platforms.linux;
  };
}
