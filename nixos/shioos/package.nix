{ lib, stdenvNoCC, python3, withYlpReadiness ? false }:
# The output is text and an internal symlink. The build-host stdenv
# never executes the target interpreter or embeds a build-host shell.
stdenvNoCC.mkDerivation {
  pname = "shioctl";
  version = "0.2.0";
  dontUnpack = true;
  dontFixup = true;
  strictDeps = true;
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/bin" "$out/libexec/shioos"
    {
      printf '%s\n' '#!${python3}/bin/python3 -IB'
      cat ${./shioctl.py}
    } > "$out/libexec/shioos/shioctl"
    chmod 0555 "$out/libexec/shioos/shioctl"
    ln -s ../libexec/shioos/shioctl "$out/bin/shioctl"
    ${lib.optionalString withYlpReadiness ''
      install -Dm444 ${./ylp_readiness.py} "$out/libexec/shioos/ylp_readiness.py"
    ''}
    runHook postInstall
  '';
  meta.mainProgram = "shioctl";
}
