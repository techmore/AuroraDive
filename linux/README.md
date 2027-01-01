# AuroraDive for KDE Wayland

Dictate into a native Qt window, mark text on your display and ask which apps are open. Speech and OCR run locally on the CPU. The [interactive demo](index.html) simulates these interactions without microphone or screen access.

## First launch

Run these commands from the repository root on ARM64 Aurora NixOS with KDE Plasma, PipeWire, Git, curl and Nix flakes. Screen guidance uses Spectacle and KScreen. Region previews use Gwenview.

```sh
./linux/setup
./linux/install-mic --mic-key
./linux/mic --show
```

Setup downloads and verifies Whisper `base.en` and Cua Driver 0.91.1 under `$XDG_CACHE_HOME/opensky` (normally `~/.cache/opensky`). Nix may fetch dependencies on first launch. The installer creates a user launcher and KDE shortcuts pointing to this checkout. Run it again after moving the folder.

Use `--mic-key` to reassign the standard Plasma microphone mute key to dictation and retain **Meta + Volume Mute** for mute. The installer skips conflicting bindings. Omit the flag on a fresh install to request only the alternate shortcuts.

## Dictate

A rising tone signals recording, a falling tone signals stop, and a short high tone confirms copying. Set `AURORADIVE_QUIET=1` before launching the tray process for silent operation.

1. Press the **mic key** on the configured Mac keyboard, click the tray mic, or choose **Start dictation** in AuroraDive Dictation. Press again to stop. Recording ends automatically after 60 seconds.
2. Whisper transcribes in English and replaces your clipboard with the transcript. Edit the text and select **Copy edited text** if needed. Clipboard managers may retain it.
3. Focus the destination and press **Ctrl + V** or **Ctrl + Shift + V** in Konsole. Manual paste is the default.

**Optional live dictation.** Select **Enable live dictation** in the window and approve the KDE portal prompt for this session. The portal grants keyboard access. Close the dictation window, focus a text field and press the shortcut. Words appear there as you speak, and the rest follows when you stop.

- Text goes only to the window that was focused when recording started. AuroraDive asks KWin before each insertion. If you switch windows or lock the screen, insertion ends for that recording.
- The guard identifies windows, not fields. Keep the cursor in place and avoid typing until dictation finishes. Selected text is replaced, as with any paste.
- AuroraDive never presses Enter, deletes or corrects inserted text. Early words keep their draft spelling and capitalization. If the final pass disagrees with them, the ending is not inserted.
- Each insertion borrows the clipboard. Afterwards your text, file list or PNG image returns in one format. Rich formatting is lost. Copied passwords are never read or restored.
- If insertion stops early, the full transcript replaces the clipboard so you can finish by hand. It is also under **Show transcript**.
- Known terminals, including Konsole, receive Ctrl + Shift + V with line breaks flattened. Apps that ignore the paste shortcut receive nothing, and AuroraDive cannot detect that.

**Shift + mic** and **Meta + Shift + D** are alternate toggles. **Meta + Volume Mute** still toggles microphone mute. Check KDE System Settings → Keyboard → Shortcuts for conflicts. Closing the window during capture cancels dictation. Choose **Quit AuroraDive** from the tray menu to exit.

To run a command, type or dictate it, review the text, then select **Run text as a spoken command**. Ordinary dictation only copies text.

## Commands

| From the repository root | Effect |
|---|---|
| `./linux/mic --show` | Open the transcript window without starting a recording. |
| `./linux/mic` | Start or stop dictation. |
| `./linux/voice` | Press Enter for a four-second spoken command. Use `q` between turns to quit. |
| `./linux/voice --text "What apps are open?"` | Read up to eight app names through Cua. Some Wayland windows may be missing. |
| `./linux/voice --text "Write Check the build"` | Display a temporary message. Nothing is typed into an app. |
| `./linux/voice --text "Circle Projects"` | Capture the current monitor once and mark one matching label. |
| `./linux/overlay --demo "Look here"` | Show a temporary click-through ring and message. |
| `./linux/point "Save As"` | Mark a label without speaking. |
| `./linux/guide "Circle Star"` | Select a region and view a marked copy in Gwenview. |
| `./linux/voice --wav command.wav --reply reply.wav` | Transcribe one recording and save the reply to a new WAV file. |

Use a unique English label on one line. Missing, uncertain or duplicate matches produce no mark. If two monitors match the capture dimensions, use the region guide. For an existing PNG, run `./linux/guide "Circle Save As" --image input.png --output marked.png`. Temporary captures are removed after use. Desktop apps can retain history.

## Check a Mac app

`./linux/mac-inspect "/path/to/Some App.app"` reads a macOS app or Mach-O file without running it. It reports architectures, minimum macOS, linked frameworks and whether Scion or Darling might run it on this host. See [Mac app checks](MAC-APPS.md).

## Optional Qwen voice

eSpeak NG is the default. For local Qwen3-TTS CustomVoice 0.6B, run the following in one terminal. Setup downloads about 896 MB of additional model data and builds the CPU server.

```sh
./linux/setup --qwen
./linux/qwen
```

While the server listens on `127.0.0.1:18765`, run `./linux/voice --tts qwen` in another terminal. Playback streams 24 kHz mono PCM to PipeWire. Adding `--reply reply.wav` requests a complete WAV instead. Stop the server with Ctrl + C.

## Verification

```sh
./linux/test-mic
./linux/test-focus
nix shell --impure --expr 'with (builtins.getFlake "nixpkgs").legacyPackages.${builtins.currentSystem}; python3.withPackages (p: [p.pyqt6])' --command sh -c 'cd linux && python3 -B -m unittest test_live test_inline test_paste'
nix shell nixpkgs#python3 nixpkgs#tesseract nixpkgs#imagemagick --command bash linux/test.sh
(cd linux && nix shell nixpkgs#python3 nixpkgs#tesseract nixpkgs#imagemagick --command python3 -B -m unittest point_test test_voice)
```

The mic test routes synthesized speech through a PipeWire loopback and uses a test clipboard. The focus test runs the window guard and clipboard handling in a private virtual KWin. The live insertion tests simulate the portal and send no keys. The coordinate tests use generated images. To measure streamed audio arrival with Qwen running, use `nix shell nixpkgs#python3 --command python3 linux/bench-tts.py`. Two M1 Pro runs delivered the first 4,096 bytes in **328 ms and 330 ms**. Audible speaker latency remains unmeasured.

See the [feature checklist](PARITY.md) and [speech research](RESEARCH.md) for test limits and next steps.

## Hardware and feedback

The mic key toggles a small click-through indicator. The audio cues follow the current output, except on this Mac when HDMI is selected and the built-in speaker route is available. In that case only cues use the MacBook speakers. Set `AURORADIVE_CUE_TARGET` to a PipeWire node name to override the route.

Run `./linux/ane-status` for a read-only hardware inventory. Whisper is the default. The experimental `AURORADIVE_STT=ane` worker needs a separately provisioned Parakeet runtime. Read [the ANE verification plan](ANE.md) before enabling it. M1 Pro inference has not been verified.

## Live transcription

The mic indicator previews the most recent eight seconds of speech. With live dictation enabled, it shows no transcript and the words go to the focused window instead. Drafts begin after about 0.8 seconds of audio and refresh roughly every 0.6 seconds when the recognizer is available. Live dictation inserts words once two consecutive drafts agree, holding back the last one. Otherwise only the final pass over the whole recording updates the clipboard. That pass adjusts sentence case, punctuation spacing and clearly separated spoken line breaks. It does not rewrite grammar.

The local interface in `speech.py` separates the Qt UI from recognition. `Recognizer.prepare(path, pcm, final=...)` accepts mono signed 16-bit PCM at 16 kHz and returns an executable and arguments. `result(raw, final=...)` returns a replaceable draft or a formatted final transcript. Use `./linux/bench-dictation` for a synthetic timing check without accessing the microphone.
