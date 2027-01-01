# Pinned to the nixpkgs revision the synthetic benchmark used (sherpa-onnx 2.0.4).
{ system ? builtins.currentSystem }:
let
  nixpkgs = builtins.fetchTree {
    type = "github";
    owner = "NixOS";
    repo = "nixpkgs";
    rev = "23bf3288d87fd6d46b0f2ef6e7050b770839f5d6";
    narHash = "sha256-NxW4dvb9hbBje56jymYsBWiG0ychvcbDJknuLDnO7zE=";
  };
  pkgs = import nixpkgs { inherit system; config = { }; overlays = [ ]; };
in
pkgs.stdenv.mkDerivation {
  pname = "auroradive-parakeet";
  version = "1";
  src = pkgs.lib.fileset.toSource {
    root = ./.;
    fileset = pkgs.lib.fileset.unions [ ./client.cpp ./daemon.cpp ./ipc.hpp ];
  };
  buildInputs = [ pkgs.sherpa-onnx ];
  buildPhase = ''
    runHook preBuild
    flags="-std=c++20 -O2 -Wall -Wextra -Werror"
    $CXX $flags client.cpp -o parakeet-transcribe
    $CXX $flags daemon.cpp -o parakeetd -lsherpa-onnx-cxx-api -lsherpa-onnx-c-api
    runHook postBuild
  '';
  # Pinned tools for ./setup and ./test.
  passthru.tools = pkgs.buildEnv {
    name = "auroradive-parakeet-tools";
    paths = with pkgs; [ lbzip2 espeak-ng ffmpeg-headless python3 ];
  };
  installPhase = ''
    runHook preInstall
    install -Dm755 -t $out/bin parakeet-transcribe parakeetd
    runHook postInstall
  '';
}
