{ pkgs ? (builtins.getFlake "nixpkgs").legacyPackages.aarch64-linux }:
with pkgs;
let
  libs = [ sdl2-compat fontconfig freetype libpng curl (libjpeg_turbo.override { enableJpeg8 = true; }) libx11 stdenv.cc.cc.lib libGL vulkan-loader ];
in stdenvNoCC.mkDerivation {
  pname = "scion";
  version = "0.6.3";
  src = fetchurl {
    url = "https://github.com/inigo99/scion/releases/download/v0.6.3/scion-0.6.3-linux-aarch64.tar.xz";
    sha256 = "17a737175228a4577a8e670d5d9a664225ac71b30c4418abd132baf329d62a5c";
  };
  nativeBuildInputs = [ patchelf ];
  dontStrip = true;
  dontPatchELF = true;
  installPhase = ''
    mkdir -p $out/libexec/scion $out/bin
    cp -r . $out/libexec/scion/
    cd $out/libexec/scion
    patchelf --set-interpreter "$(cat ${stdenv.cc}/nix-support/dynamic-linker)" --set-rpath '${lib.makeLibraryPath libs}:$ORIGIN' scion
    ln -s $out/libexec/scion/scion $out/bin/scion
  '';
}
