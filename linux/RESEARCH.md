# AuroraDive speech and desktop research

31 December 2026 · Aurora NixOS · M1 Pro · aarch64 · KDE Plasma 6.8 on Wayland

**Ship the mic button with Whisper and explicit paste.** Try streaming Qwen for replies before changing models. Benchmark a lighter streaming recognizer for live captions. Treat simultaneous listening and speaking as a separate experiment.

## Measurements on this Mac

| Path | Observed result | Limits |
|---|---|---|
| whisper.cpp 1.9.5, CPU, base.en, four threads | Four fresh CLI processes took 713, 673, 692 and 736 ms. All returned “What apps are open?” | Same 1.61 s synthetic clip each time, eSpeak NG en-us at 150 wpm, mono 16 kHz WAV. Includes model loading. Excludes microphone, clipboard and launch of Nix. |
| [qwentts.cpp](https://github.com/ServeurpersoCom/qwentts.cpp/tree/f7e9ad57e01b2fb6a3f55785d683e09a19cc0153), Qwen3-TTS CustomVoice 0.6B Q4_K_M, Q8 codec, CPU | One 7.04 s reply took 7.51 s to synthesize. Codec decoding took 5.21 s. | First frame **codes** at 97 ms do not measure audible latency. The one-shot WAV needed the full synthesis time. |
| KDE input | Cua returned apps. KWin rejected the virtual keyboard protocol used by wtype. | App discovery does not establish typing or click support. Keep the clipboard path. |

The local Nix registry reports aarch64-linux support for Handy 0.10.3, sherpa-onnx 2.0.4, Piper TTS 1.8.0 and ONNX Runtime 1.27.1. This is package metadata. Only the Whisper and Qwen paths above were timed.

## Dictation and live captions

| Candidate | Evidence and next use |
|---|---|
| [Handy](https://github.com/cjpais/Handy#linux-notes) | [Linux ARM64 releases](https://github.com/cjpais/Handy/releases/tag/v0.10.3) make this the easiest independent comparison. Test its toggle and clipboard restoration in Kate, Konsole and Firefox. Shift+Insert still needs a working key sender. No M1 Linux latency found. |
| [Nido](https://github.com/MidnightMA/Nido) | Borrow the pre-roll buffer, partial transcript and endpoint detection design for KDE. Its README describes both Zipformer and Whisper, and attributes sub-500 ms commands to an Intel i5-7300U. ARM64 performance is unknown. Keep KDE shortcuts instead of requiring raw input device access. |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp/blob/master/examples/stream/README.md) | Keep a loaded recognizer behind the mic control. The example reprocesses sliding windows every 500 ms or detects speech boundaries. That interval is a configuration choice, not measured latency. |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Supports Linux ARM64. Test the [20M English Zipformer](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-transducer/zipformer-transducer-models.html) for partial transcripts. Use final text only for commands. |
| [Parakeet TDT v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) | Test 25-language final dictation with [sherpa INT8](https://k2-fsa.github.io/sherpa/onnx/nemo/tdt-models.html). Its reported 0.039 real-time factor is warm throughput on an M4 Pro CPU with two threads. It excludes startup and does not predict first partial text here. |

## Voice replies and interruption

1. Request [streamed PCM](https://github.com/ServeurpersoCom/qwentts.cpp#readme) on loopback. Feed 24 kHz mono signed 16-bit little-endian chunks to PipeWire immediately. Keep WAV for export. Measure first playable chunk, first playback and underruns separately. Stop should cancel HTTP and flush audio.
2. Compare [Piper](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_PYTHON.md) on the same phrases. Its Python API yields audio chunks and [Linux ARM64 wheels](https://pypi.org/project/piper-tts/) exist. Check the selected voice license before distribution. Keep eSpeak NG available.
3. Test interruption with headphones first, then speaker echo cancellation. [Moshi](https://github.com/kyutai-labs/moshi) models both speakers concurrently. Its team reports about 200 ms on an NVIDIA L4. No equivalent Linux M1 Pro result was verified. An interruptible Whisper → command → Qwen pipeline remains turn-based.

## Desktop integration

[Cua's KWin support](https://github.com/trycua/cua/blob/main/docs/content/docs/cua-driver/concepts/platform-support.mdx) is experimental. Prefer accessibility targets and keep the current adapter read-only until Stop, focus checks and approval work. [ThinkFlowLab](https://github.com/ThinkFlowLab/openSkydive/blob/main/docs/linux.md) requires X11 for capture and control. The [unofficial Skydive Linux client](https://github.com/nakasyou/skydive-niri-and-not-niri) provides a Nix flake and Wayland reference but uses an external account. Keep local speech independent.

**Next benchmark** — Replay the same 20 short commands, five longer notes and silence through each recognizer. Repeat with the actual microphone by opt-in. Record cold and warm p50/p95 time to partial text, release to clipboard, incorrect commands, first audible reply and stop delay. Keep recordings out of Git. Compare CPU first. Joshua Warren’s [Linux ANE experiments](https://github.com/joshuaswarren/ane-linux-experiments) demonstrate compute primitives. A working speech backend still needs measured accuracy and accelerator activity.

## Dictation interfaces

[Hex](https://github.com/kitlangton/Hex) is a macOS reference for separate start, stop and paste cues. [Handy](https://github.com/cjpais/Handy#linux-notes) describes focus loss from Linux recording overlays. AuroraDive uses original cues, leaves the editor hidden during hotkey dictation, and requests a session-only keyboard grant for optional auto-paste. [VoiceInk](https://github.com/Beingpax/VoiceInk) is another native macOS reference for local whisper.cpp dictation.

A follow-up with streamed PCM returned the first 4,096 bytes at 328 and 330 ms. Total synthesis times were 7.63 and 8.01 seconds for 7.04 seconds of speech. This measures HTTP delivery. Actual speaker latency and dropouts still need measurement.
