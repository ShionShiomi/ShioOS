# SPDX-License-Identifier: GPL-3.0-or-later
# Archive repackaging on x86_64; resulting runtime and all linked target
# libraries remain aarch64-linux. No AArch64 executables run during build.
{ nixpkgs ? <nixpkgs> }:
let
  host = import nixpkgs { system = "x86_64-linux"; config.allowUnsupportedSystem = true; };
  target = import nixpkgs { system = "aarch64-linux"; };
  # auto-patchelf selects the ELF architecture from these binutils metadata
  # files; explicitly specify the *real* target loader rather than the build
  # host's x86_64 loader. The host patchelf program does the rewriting.
  arm64Linker = host.runCommandNoCC "droidloom-arm64-linker-metadata" {} ''
    mkdir -p $out/nix-support
    printf '%s\n' "${target.glibc}/lib/ld-linux-aarch64.so.1" > $out/nix-support/dynamic-linker
    printf '%s\n' "${target.glibc}" > $out/nix-support/orig-libc
  '';
  pkg = host.callPackage ./package.nix {
    stdenv = host.stdenvNoCC;
    coreutils = target.coreutils;
    libdrm = target.libdrm;
    libgbm = target.libgbm;
    libgcc = target.libgcc;
    libxkbcommon = target.libxkbcommon;
    pipewire = target.pipewire;
    systemd = target.systemd;
    vulkan-loader = target.vulkan-loader;
    wayland = target.wayland;
  };
in pkg.overrideAttrs (old: {
  postFixup = ''
    export NIX_BINTOOLS="${arm64Linker}"
    ${old.postFixup}
  '';
})
