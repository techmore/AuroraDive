# CPU Parakeet backend

Optional local recognition with NVIDIA Parakeet TDT 0.6B v3 (int8) through sherpa-onnx. `transcribe` takes a WAV path and prints the transcript. The first call starts a daemon that keeps the model in memory. Nothing in AuroraDive uses this backend until a caller opts in.

## Install

Requires Nix, curl, about 2 GB of free disk during setup and 642 MB afterward for the model. Run from the repository root:

```sh
./linux/parakeet/setup
./linux/parakeet/transcribe recording.wav
```

`default.nix` pins nixpkgs by revision and content hash. `setup` checks the model archive (488 MB) against a fixed SHA-256 before unpacking. Both are installed under `$XDG_DATA_HOME/auroradive/parakeet`, normally `~/.local/share/auroradive/parakeet`. To reuse a downloaded archive, pass `--archive MODEL.tar.bz2`. Run `setup` again after changing the source. It stops the old daemon.

To uninstall, run `./linux/parakeet/transcribe --stop` and delete that directory.

## Interface

| Command | Effect |
|---|---|
| `transcribe FILE.wav` | Print the transcript. Starts the daemon if needed. |
| `transcribe --warm` | Return once the model is loaded. |
| `transcribe --stop` | Finish the current request, then stop the daemon. |

Input must be 16 kHz mono 16-bit PCM, the format `save_audio` in `speech.py` writes, and at most 120 seconds long.

| Exit code | Meaning |
|---|---|
| 0 | Success. Empty output means no speech was recognized. |
| 1 | Failure, with the reason on stderr and nothing on stdout. |
| 2 | Wrong usage. |

The daemon reads these variables when it starts:

| Variable | Default | Meaning |
|---|---|---|
| `AURORADIVE_PARAKEET_IDLE` | 900 | Exit after this many idle seconds. 0 disables the limit. |
| `AURORADIVE_PARAKEET_THREADS` | 4 | Inference threads. |
| `AURORADIVE_PARAKEET_MODEL` | installed model | Absolute path to another model directory. |

## Connect it to dictation

Start a fresh tray session with `AURORADIVE_STT=parakeet ./linux/mic --tray`. An existing tray keeps its startup settings. The mic starts warming the model at recording time and uses Parakeet for drafts and the final pass. If the client fails, the same audio goes to local Whisper. Install the Whisper model with `./linux/setup` for that fallback. Empty successful results count as silence.

## Privacy

The client reads the WAV and sends samples over a Unix socket in `$XDG_RUNTIME_DIR/auroradive-parakeet`. The directory must belong to you with mode 0700, and both ends check the other's user ID. There is no network listener. Audio and transcripts are not written to disk or logged, and core dumps are disabled. Memory can still be swapped. Other programs running as your user can connect.

## Performance

Measured on an M1 Pro with four threads and eSpeak speech. Times cover the whole `transcribe` call.

| Case | Time |
|---|---|
| Cold start and first short clip | 1.7 s |
| 1.6 s clip, warm | 58 ms |
| 3.7 s clip, warm | 99 ms |
| 8 s clip, warm | 182 ms |
| 60 s clip, warm | 1.9 s |
| Client and socket overhead | 2 ms |

Each short-clip figure is a median of 10 calls. The cold start had model files in the page cache, so the first run after boot will be slower. Resident memory was about 1.0 GB after loading, 1.2 GB after 8-second clips and 1.8 GB after a 60-second clip. It is released when the daemon exits.

## Limits

- Only clean synthetic English was tested. Accuracy on real voices, accents and noise is unmeasured.
- Parakeet v3 detects the language itself. There is no way to force English, so short or unclear clips may come back in another language.
- Requests run one at a time. Killing a client drops its queued request, but a decode already running finishes first.
- Recognition is offline. Each draft decodes its whole window again.
- The build has been tested only on aarch64 NixOS.

## Test

```sh
./linux/parakeet/test
./linux/parakeet/test Smoke.test_transcripts_and_timing
```

Tests generate speech with eSpeak and use a private runtime directory, so they do not touch the microphone, desktop or a running daemon. Run the timing test by itself for reliable numbers.

The model is licensed CC-BY-4.0 by NVIDIA, with the ONNX export by the sherpa-onnx project.
