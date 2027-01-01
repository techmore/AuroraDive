# AuroraDive

Local English dictation and on-screen guidance for KDE Plasma on Wayland. Built and tested on Aurora NixOS on an Apple M1 Pro.

Press the mic key, speak, then press again. Draft captions appear above a small floating microphone. Whisper transcribes the full recording on stop. Copy the final text or grant KDE keyboard access to paste into the focused field.

## Quick start

On ARM64 NixOS with Plasma 6 and PipeWire, run these from the checkout.

```sh
./linux/setup
./linux/install-mic
./linux/mic --show
```

Use **Meta + Shift + D** to toggle dictation. To use the Mac mic key, run `./linux/install-mic --mic-key`. This reassigns the standard mute shortcut and keeps Meta + Volume Mute for mute.

The installer downloads models and tools. Dictation runs locally. Clipboard history can retain transcripts. Optional automatic paste requests keyboard access for the session. Keep the intended field focused until the paste finishes.

## Explore

- [Installation, controls and tests](linux/README.md)
- [Feature checklist](linux/PARITY.md)
- [Speech benchmarks](linux/RESEARCH.md)
- [Apple Neural Engine experiments](linux/ANE.md)
- [Linux model runtime research](linux/WARREN.md)
- [Mac app compatibility checks](linux/MAC-APPS.md)

Open `linux/index.html` locally for a simulated walkthrough. Optional desktop guidance uses local OCR, KDE Spectacle and a temporary overlay. The Cua integration lists visible apps. The experimental Parakeet path has not been validated on M1 Pro.

Inspired by [OpenSkydive](https://github.com/nafisfaysal/OpenSkydive). See [LICENSE](LICENSE). Third-party models and tools retain their own licenses.
