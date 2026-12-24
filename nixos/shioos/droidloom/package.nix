# SPDX-License-Identifier: GPL-3.0-or-later
# Derived from denialwm/droidloom d2ceea0fa630261c8dfeb95ca2d2813c90ba8593
# packaging/nixos/package.nix. Preserve upstream license; ARM64, no GApps.
# The released pacman packages, with their programs linked to Nix's libraries.
{
  lib,
  stdenv,
  fetchurl,
  autoPatchelfHook,
  coreutils,
  libarchive,
  libdrm,
  libgbm,
  libgcc,
  libxkbcommon,
  pipewire,
  systemd,
  vulkan-loader,
  wayland,
  release ? lib.importJSON ./release.json,
}:
let
  fetch = name: fetchurl { inherit (release.${name}) url hash; };
  # Changes far less often than the rest, so each version is stored once.
  base = stdenv.mkDerivation {
    pname = "droidloom-base";
    inherit (release.base) version;
    src = fetch "base";
    nativeBuildInputs = [ libarchive ];
    dontUnpack = true;
    dontFixup = true;
    installPhase = ''
      mkdir $out
      bsdtar -xf $src -C $out --strip-components=1 usr
    '';
  };
in
stdenv.mkDerivation {
  pname = "droidloom";
  inherit (release.runtime) version;
  srcs = map fetch [ "runtime" "image" ];
  nativeBuildInputs = [
    libarchive
    autoPatchelfHook
  ];
  buildInputs = [
    libdrm
    libgbm
    libgcc
    libxkbcommon
    pipewire
    # ARM64 wayland, devices and GPU server link this directly; it must
    # be searched by autoPatchelf, not only appended to runtime RPATH.
    wayland
    vulkan-loader
  ];
  # Opened while running.
  runtimeDependencies = [
    vulkan-loader
    wayland
  ];
  dontUnpack = true;
  # Android's programs are finished and are not for this system.
  dontStrip = true;
  dontPatchELF = true;
  dontPatchShebangs = true;
  dontAutoPatchelf = true;
  installPhase = ''
    runHook preInstall
    mkdir $out
    for archive in $srcs; do
      bsdtar -xf $archive -C $out --strip-components=1 usr
    done
    rm -r $out/share/libalpm
    ln -s ${base}/lib/droidloom/images/images/*.img $out/lib/droidloom/images/images/
    sed -i "s|/usr/bin/systemctl|${systemd}/bin/systemctl|g; s|/usr/bin/env|${coreutils}/bin/env|g; s|/usr/bin/|$out/bin/|g" \
      $out/lib/systemd/*/*.service \
      $out/share/denial/widget-providers/droidloom/provider.json
    runHook postInstall
  '';
  postFixup = ''
    autoPatchelf $out/bin $out/lib/droidloom/droidloom-package-helper
  '';
  meta = {
    description = "Android applications in native Wayland windows";
    homepage = "https://github.com/denialwm/droidloom";
    license = lib.licenses.gpl3Plus;
    platforms = [ "aarch64-linux" ];
    mainProgram = "droidloomctl";
  };
}
