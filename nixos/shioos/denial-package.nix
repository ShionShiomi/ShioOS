# Verified Denial vendor release, not the upstream source flake.
{ nixpkgs
, system ? "aarch64-linux"
, buildSystem ? builtins.currentSystem
, localAssets ? null
}:
let
  builder = import nixpkgs { system = buildSystem; };
  target = import nixpkgs { inherit system; };
  rev = "15b033b19335647808d19df7a75ace4fd48e8fa0";
  sources = {
    aarch64-linux = {
      arch = "arm64"; elf = "AArch64"; loader = "ld-linux-aarch64.so.1";
      coreHash = "b11b6658c7e30b26aaea85b071ed36a2e5db2ae524aeb6f9222d7e7b2ef4d470";
      engineHash = "6a7e0fe9a67a65243fa4bf0bfdbbfac91e2071d5041a8cb6b48e223cddd755d2";
    };
    x86_64-linux = {
      arch = "amd64"; elf = "Advanced Micro Devices X86-64"; loader = "ld-linux-x86-64.so.2";
      coreHash = "ffc810124d31ce258674d3f6f8ac002e4e881ecefd242ae993fb7863b8c09a94";
      engineHash = "28f26ae13c9fc06dfe7e1b40dc7ddce9b45d46d8ffe04cf2f8ac0c5ae54c912b";
    };
  };
  pin = sources.${system} or (throw "ShioOS desktop release is not packaged for " + system);
  core = "denial_0.7.6-1_${pin.arch}.deb";
  engine = "denial-flutter-engine_0.7.6-1_${pin.arch}.deb";
  archive = name: hash:
    if localAssets == null then builder.fetchurl {
      url = "https://github.com/denialwm/denial/releases/download/v0.7.6/${name}";
      sha256 = hash;
    } else if builtins.isPath localAssets then localAssets + "/${name}"
      else throw "shioDenialAssets must be a Nix directory path, not a string";
  libPath = target.lib.makeLibraryPath (with target; [
    glibc libgcc stdenv.cc.cc.lib libgbm libglvnd mesa libinput libxkbcommon
    seatd systemd polkit glib fontconfig libpulseaudio pam ddcutil vulkan-loader
    libdrm wayland dbus freetype libx11 libxcb
  ]);
  paths = target.lib.makeBinPath (with target; [
    bash coreutils findutils gnused gawk gnugrep util-linux dbus systemd xwayland
  ]);
in
builder.stdenvNoCC.mkDerivation {
  pname = "shio-denial";
  version = "0.7.6-${system}";
  nativeBuildInputs = with builder; [ dpkg patchelf binutils makeWrapper ];
  dontUnpack = true;
  dontStrip = true;
  dontPatchELF = true;
  # No AArch64 executable is run by the x86_64 builder.
  installPhase = ''
    runHook preInstall
    printf '%s  %s\n' '${pin.coreHash}' '${archive core pin.coreHash}' | sha256sum -c
    printf '%s  %s\n' '${pin.engineHash}' '${archive engine pin.engineHash}' | sha256sum -c
    dpkg-deb -x '${archive core pin.coreHash}' unpacked
    dpkg-deb -x '${archive engine pin.engineHash}' unpacked
    mkdir -p "$out/bin" "$out/lib/denial" "$out/lib/systemd" "$out/share" "$out/etc/denial"
    cp -a unpacked/usr/lib/denial/flutter "$out/lib/denial/flutter"
    cp -a unpacked/usr/lib/denial-apps "$out/lib/denial-apps"
    install -m755 unpacked/usr/bin/{denialctl,deniald,denial-session,denial-portal} "$out/bin/"
    ln -s ../lib/denial-apps/settings "$out/bin/denial-settings"
    ln -s ../lib/denial-apps/polkit "$out/bin/denial-polkit-agent"
    cp -a unpacked/usr/lib/systemd/user "$out/lib/systemd/user"
    for d in applications deny denial dbus-1 icons doc licenses wayland-sessions xdg-desktop-portal; do
      if [ -d unpacked/usr/share/"$d" ]; then cp -a unpacked/usr/share/"$d" "$out/share/"; fi
    done
    for f in session.conf outputs.conf; do
      if [ -r unpacked/etc/denial/"$f" ]; then install -m644 unpacked/etc/denial/"$f" "$out/etc/denial/"; fi
    done
    test -f "$out/lib/denial/flutter/lib/libflutter_engine.so"
    test -f "$out/lib/denial/flutter/lib/libapp.so"
    test -f "$out/lib/denial/flutter/data/icudtl.dat"
    chmod -R u+w "$out"
    patch_one() {
      f=$1
      readelf -h "$f" | grep 'Machine:' | grep -F '${pin.elf}' >/dev/null
      if readelf -W -l "$f" | grep -q 'Requesting program interpreter'; then
        patchelf --set-interpreter '${target.glibc}/lib/${pin.loader}' "$f"
      fi
      if readelf -W -d "$f" | grep -q 'Dynamic section'; then
        patchelf --set-rpath "$out/lib/denial/flutter/lib:${libPath}" "$f"
      fi
    }
    for name in deniald denialctl denial-portal; do patch_one "$out/bin/$name"; done
    for name in settings polkit; do patch_one "$out/lib/denial-apps/$name"; done
    while IFS= read -r -d "" f; do
      if readelf -h "$f" >/dev/null 2>&1; then patch_one "$f"; fi
    done < <(find "$out/lib/denial/flutter/lib" -type f -print0)
    sed -i '1c#!${target.bash}/bin/bash' "$out/bin/denial-session"
    for d in "$out/share/wayland-sessions" "$out/share/applications" "$out/lib/systemd/user" \
             "$out/share/dbus-1/services"; do
      if [ -d "$d" ]; then
        find "$d" -type f -exec sed -i \
          -e "s|/usr/bin/denial-|$out/bin/denial-|g" \
          -e "s|/usr/lib/denial-apps/|$out/lib/denial-apps/|g" {} +
      fi
    done
    # The launcher resolves its runtime bundle relative to its own path.
    # Wrapping in-place preserves that directory.
    wrapProgram "$out/bin/denial-session" \
      --prefix PATH : '${paths}' \
      --set-default LIBGL_DRIVERS_PATH '${target.mesa}/lib/dri' \
      --set-default __EGL_VENDOR_LIBRARY_DIRS '${target.mesa}/share/glvnd/egl_vendor.d' \
      --set-default XKB_CONFIG_ROOT '${target.xkeyboard_config}/share/X11/xkb' \
      --set-default LIBSEAT_BACKEND seatd \
      --set-default SEATD_SOCK /run/seatd.sock
    sed -i '1c#!${target.bash}/bin/bash' "$out/bin/denial-session"
    test ! -e "$out/lib/systemd/system/denial-protect@.service"
    test ! -d "$out/share/polkit-1/rules.d"
    runHook postInstall
  '';
  passthru = {
    providedSessions = [ "denial" ];
    upstreamRevision = rev;
    targetSystem = system;
    packageKind = "relinked-upstream-release";
  };
  meta = {
    description = "Denial's verified Debian release repackaged for an isolated ShioOS guest";
    homepage = "https://github.com/denialwm/denial";
    mainProgram = "denial-session";
    license = with builder.lib.licenses; [ gpl3Plus cc-by-sa-40 ];
  };
}
