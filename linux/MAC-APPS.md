# Mac app checks

`mac-inspect` reads a local macOS app and estimates whether [Scion](https://github.com/inigo99/scion) or [Darling](https://darlinghq.org/) could run it on this Linux machine. It parses file headers only. It never starts the app or a runtime, and it installs nothing in the system. The launcher gets Python through `nix shell`, which may download it to the Nix store on first use.

## Use

```sh
./linux/mac-inspect "/path/to/Some App.app"
./linux/mac-inspect /path/to/mach-o-tool
./linux/mac-inspect --scion ~/scion/scion "/path/to/Some App.app"
./linux/mac-inspect --json "/path/to/Some App.app"
```

Extract `.dmg`, `.zip` and `.pkg` files first. Scion is searched for on `PATH` and among Flatpaks, and Darling on `PATH` and in `/opt/darling/bin`. Use `--scion` or `--darling` for a copy kept elsewhere.

The exit status is 0 when the file was inspected, whatever the verdict, and 2 when it could not be. Scripts should read `results[].status` from `--json`.

## Verdicts

| Output | JSON status | Meaning |
|---|---|---|
| WORTH TRYING | `candidate` | The architecture is supported and a runtime was found. The app may still fail. |
| UNCERTAIN | `uncertain` | A runtime was found, but something listed under `Unknown` could stop the app. |
| NEEDS A WORKING RUNTIME | `needs-runtime` | The architecture may work, but the runtime is absent, unidentified or unable to start here. |
| NOT SUPPORTED | `blocked` | The file is not a macOS program, is encrypted, or has no architecture this runtime handles here. |

A universal app is judged by its most promising architecture for each runtime.

## ARM64 NixOS with 16 KB pages

| Program | Scion | Darling |
|---|---|---|
| arm64 | Supported on ARM Linux | Supported by the arm64 build |
| x86_64 | Not supported on ARM Linux | Emulated, with an [open 16 KB page question](https://github.com/darlinghq/darling/issues/4583) |
| i386 | Not supported | [In flux](https://github.com/darlinghq/darling/issues/2438) |

- arm64 Mach-O segments are normally aligned to 16 KB, which matches this host. The report checks this for each file. No upstream statement was found that either runtime is tested on 16 KB Linux hosts.
- Prebuilt Linux binaries normally fail on NixOS because `/lib/ld-linux-aarch64.so.1` is a stub. The tool detects this. Scion's aarch64 Flatpak avoids it.
- `nixpkgs#scion` is an unrelated networking project. A `scion` command without Scion's macOS libraries beside it is reported as unidentified.
- Darling's launcher must be setuid root and its nightly builds must live in `/opt/darling`. On NixOS this needs extra packaging.

These facts come from the [Scion README](https://github.com/inigo99/scion#on-linux), [Scion build](https://github.com/inigo99/scion/blob/main/docs/building.md) and [compatibility](https://github.com/inigo99/scion/blob/main/docs/compatibility.md) pages, and the [Darling build instructions](https://docs.darlinghq.org/build-instructions.html), reviewed on 2026-12-31. Both projects change quickly. Update `SUPPORT`, `SCION_GAPS` and `FACTS_DATE` in `macinspect.py` after rechecking them.

## Limits

The report lists libraries linked by the main executable. It does not examine individual APIs, bundled frameworks and helpers, or code loaded at run time, so most of an Electron app's requirements are hidden and such apps are rated UNCERTAIN at best. It does not verify signatures or scan for malware. The minimum macOS version is reported but not compared with the version a runtime presents. Neither runtime should be treated as a sandbox for untrusted apps.

## Test

```sh
(cd linux && nix shell nixpkgs#python3 --command python3 -B -m unittest test_macinspect)
```

The tests build small Mach-O, ELF and bundle fixtures in a temporary folder. Separately, headers of real arm64 apps and a Nix-packaged Scion 0.6.3 were inspected on an ARM64 NixOS host with 16 KB pages. No verdict has been confirmed by running an app. Darling detection has only been tested with fixtures.

## Local results on an M1 Pro with 16 KB Linux pages

Scion 0.6.3 opened the [ARM64 AppKit test bundle](mac-apps/README.md) on an isolated X display. A click on its button reached the Objective-C handler and changed the window title.

The [T3 Code 0.1.18 Mac ARM64 release](https://github.com/pingdotgg/t3code/releases/tag/v0.1.18) exited with signal 11 before a window appeared in the isolated Scion test. Its main executable targets macOS 13 and has aligned segments. The inspector reports uncertainty because it loads Electron. The cause of the crash is undetermined. This result applies only to that Scion environment. It does not cover native Linux T3 Code or a SiliconForest guest.
