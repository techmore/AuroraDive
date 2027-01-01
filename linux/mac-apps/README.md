# Mac application experiments on Aurora

This test builds a small ARM64 macOS application without an Apple SDK. It links against the libraries from [Scion 0.6.3](https://github.com/inigo99/scion/releases/tag/v0.6.3) and runs it on aarch64 Linux. The Nix package pins the upstream ARM64 archive by SHA-256 and uses the host nixpkgs registry for dependencies, including a libjpeg build with the version 8 ABI.

Run `./linux/mac-apps/test-appkit` on NixOS with flakes and unprivileged user namespaces enabled. The test starts Xvfb inside Bubblewrap with its own display, temporary home and network namespace. It launches the bundle, clicks the button and checks that the Objective-C callback changes the window title to `AppKit click received`. No input goes to the user's desktop.

To try a trusted app manually, build the runtime from the repository root.

```sh
nix build --impure -f linux/mac-apps/default.nix -o scion-runtime
./scion-runtime/bin/scion "/path/to/Example.app"
```

Manual launches have access to your account. Scion is a compatibility layer, not a sandbox. Success with this small example does not establish support for any third-party application, accelerated graphics, authentication, or macOS services.

[SiliconForest's roadmap](https://github.com/chriskearney/siliconforest/issues/23) and [Terminal.app work](https://github.com/chriskearney/siliconforest/issues/52) illustrate how to evaluate a real app by its imported symbols and observed behavior. This test uses Scion on Linux and does not boot SiliconForest.
