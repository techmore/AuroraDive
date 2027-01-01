# Apple Neural Engine dictation on Aurora

**31 December 2026 · M1 Pro (T6000/H13) · NixOS aarch64**

Try [Joshua Warren’s Parakeet runtime v0.7.58](https://github.com/joshuaswarren/omarchy-mlx/releases/tag/v0.7.58) as a separate local recognizer. Keep Whisper CPU as the default until a local recording passes the checks below. Local hardware verification passed on kernel 7.3.0-87d21ba70286. No driver settings were changed.

## What is compatible

- Aurora already bound the `ane` driver to `/dev/accel/accel0`. The initial job count was zero. The installed [Aurora module](https://github.com/aurora-silicon/nixos-aurora/blob/2351c40a269850ae2ba4a838223f78d297d26704/modules/ane.nix) optionally provides `omarchy-ane-tools` and `mil-hwx-compiler`. It leaves the inference runtime separate. The Parakeet command was absent from PATH.
- Warren’s [T6000 driver receipt](https://github.com/joshuaswarren/omarchy-ane/commit/0477f725208fed1d3d4ff8949951f0fc96d6385e) records a passing fp16 smoke test. The [MLX support table](https://github.com/joshuaswarren/omarchy-mlx/blob/v0.7.58/README.md) still lists M1 Pro ANE as untested. M1 Max is T6001, and its encoder benchmarks do not establish M1 Pro performance.
- The release offers a CPython 3.14 Linux aarch64 wheel, vendor wheels and SHA256SUMS. The [runtime packaging](https://github.com/joshuaswarren/omarchy-mlx/blob/v0.7.58/overlay/tools/mlx-omarchy-parakeet/CMakeLists.txt) includes the ARM64 encoder programs, strict libane and a pin manifest. The release also ships the worker. A matching wheel architecture alone does not prove NixOS library or kernel ABI compatibility.
- The [tagged CLI](https://github.com/joshuaswarren/omarchy-mlx/blob/v0.7.58/overlay/tools/mlx-omarchy-parakeet/mlx_omarchy_parakeet.py) accepts general audio despite older fixture-only wording in the [reference notes](https://github.com/joshuaswarren/omarchy-mlx/blob/v0.7.58/docs/parakeet.md). It uses a Vulkan mel frontend, ANE encoder, and TDT decoder with host control. Only the encoder is offloaded to ANE. There is no automatic CPU encoder fallback. This path uses Parakeet TDT 0.6B v3 and cannot consume the Whisper GGML weights.

## Integration order

1. Package the pinned ARM64 release and its dependencies in an isolated Nix environment. Verify release checksums, shared-library resolution, MLX Vulkan device selection, the `mlx-omarchy-ane-worker` executable and packaged runtime pins. Preserve the strict worker and library checks. The [model lock](https://github.com/joshuaswarren/omarchy-mlx/blob/v0.7.58/overlay/tools/coreml/parakeet-reference.lock) identifies the separate reference assets. Keep model attribution under CC BY 4.0 and keep downloads out of Git.
2. In a dedicated test session, use the commands below. The verify step can submit hardware jobs. Require the golden checks to pass before testing custom speech. Check that `ane_stats` jobs increase and that `wedged` stays zero under `/sys/class/accel/accel0/device/`. Stop on refusal or a device error.

   ```sh
   mlx-omarchy-parakeet download --json
   mlx-omarchy-parakeet verify
   mlx-omarchy-parakeet transcribe sample.wav --repeat 2 --out "$workdir/result"
   ```

   Use a private temporary work directory and a known 16 kHz mono test WAV. The runtime chunks audio longer than 30 seconds. Check the exit status and read `result/transcript.txt` only on success. Remove the working directory after the comparison.
3. Compare identical test clips against the existing Whisper path. Record word errors, cold start, warm latency, cancellation and resume behavior. Check whether repeated invocations incur model startup again. A warm repeat within one process does not measure per-key latency.
4. Connect the optional worker behind the dictation button. On setup failure or timeout, explicitly return to Whisper for the same audio. On user cancellation, discard the audio and emit nothing. Never paste twice. Keep the current PipeWire capture and clipboard handling independent of the recognizer.

## M1 Pro results from 31 December 2026

On the 14-inch T6000, the pinned v0.7.58 verification passed all seven checks. The report assigned 13,701 encoder operations to the ANE and zero to the GPU. The driver recorded one job and 207.9 ms busy. The entire cold reference pipeline took 89.64 seconds including Vulkan shader compilation. Include shaderc on PATH for glslc. Without a shader compiler the mel frontend stopped before submitting a job.

Two passes over the same 3.69-second synthetic English recording returned the expected ten words. The pipeline took 3.77 seconds on pass one and 1.16 seconds on pass two in the same process. The device counter reached three jobs and wedged stayed zero. These are functional checks under heavy concurrent compilation, not idle benchmarks. Only the encoder ran on the ANE. Audio preparation, decoding and text insertion still take time.

The CLI processes complete clips. Starting it separately for each draft would lose the session reuse measured here. Compare a resident worker against an incremental streaming recognizer before switching the live mic.

## Live dictation with the resident worker

The live path uses the wheel's `python -m coreml.parakeet_dictation --worker` command. Set `AURORADIVE_STT=parakeet` and `AURORADIVE_ANE_WORKER` to the absolute path of an executable that launches that command in the verified environment. Set `MLX_OMARCHY_PARAKEET_TOOL` to the installed Python CLI, `MLX_OMARCHY_WHOLE_ENCODER_BUNDLE` to its pinned whole encoder directory and `ANE_ISLAND_MODE=resident-batch`. The worker needs the wheel's MLX and coreml imports, libane, Vulkan, glslc and the verified cache. The per-machine Nix wrapper is local to this Mac. Set up the CPU Parakeet backend for fallback.

Run `./linux/test-mic` with those variables before starting a fresh tray. The test uses synthetic speech, a PipeWire loopback and a temporary fake clipboard. Check device counters before and after. The worker receives silent warm-up audio once, then 16 kHz float samples over private pipes. Busy drafts are skipped. A final waits for the current request and includes 300 ms of silence. A timeout or failed worker disables ANE for that session. Remove the worker variable to use CPU Parakeet alone.
