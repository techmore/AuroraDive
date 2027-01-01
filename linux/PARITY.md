# AuroraDive feature checklist

31 December 2026 · M1 Pro · Aurora NixOS · KDE Plasma 6.8 on Wayland

Start with [native dictation](README.md). The current assistant accepts a small set of commands, displays temporary guidance and speaks replies. It has no general desktop action planner. Checked items describe the specific tests performed. Open items list the next acceptance tests.

## What Skydive does

| Capability | Source |
|---|---|
| Voice and typed requests, switchable mid-session. Can start before you finish speaking | [Launch][launch], [Help][help] |
| Live desktop video instead of a screenshot loop | [Launch][launch] |
| On-screen text, drawings and annotations, which you can clear | [Launch][launch], [Help][help] |
| Clicks, types, scrolls and moves between apps | [Docs][docs] |
| Stop button, double Esc, steering mid-task and yielding to user input | [Docs][docs], [Help][help] |
| Pauses for review before some actions, such as sending or permanent deletion | [Launch][launch] |
| Global shortcut, custom instructions and adjustable action speed | [Help][help] |

It runs on macOS 26+ and Windows 10 2004+ ([Docs][docs]). Those pages list no Linux support.

## Working and tested

- [x] **Local dictation pipeline.** Synthetic speech passed through PipeWire, Qt, Whisper and a test clipboard. The native panel supports editing, copying and explicitly running a spoken command.
- [x] **KDE overlay.** Temporary click-through text and rings displayed on the desktop using [LayerShellQt][layershell]. Synthetic OCR and coordinate tests covered 125% and 200% scaling and ambiguous display sizes.
- [x] **App discovery.** Cua Driver returned a live app list. The adapter requests only the read-only apps tool.
- [x] **Spoken replies.** Whisper, Cua and Qwen produced a WAV reply. Separate streaming tests delivered 4,096 PCM bytes in 328 ms and 330 ms. Neither trial measured time to the speaker.

The configured Mac uses `./linux/install-mic --mic-key` to assign the plain mic key to dictation. The two backup shortcuts remain available.

## Next steps in priority order

### 1. Finish native dictation

- [ ] Verify **mic**, **Shift + mic** and **Meta + Shift + D** with the physical keyboard and built-in microphone. Confirm **Meta + Volume Mute** still toggles mute and cancellation leaves the clipboard alone.
- [ ] Keep clipboard copy as the default. Verify **Enable live dictation** through the [RemoteDesktop portal][remote]. Simulated tests and a virtual KWin focus check pass, but no keys have been sent to a real app. Test permission denial, changed focus and cancellation in Kate, Firefox and Konsole. Never press Enter.
- [ ] Live Whisper drafts are implemented. Compare them with a warm Whisper process and streaming Zipformer. Test hold-to-talk with [portal shortcut events][shortcuts].

### 2. Make guidance dependable

- [ ] Check “Circle Projects” against live labels on both monitors. Test moving a window during capture, duplicate matches and a changed display layout. Clear stale marks immediately.
- [ ] Add one visible Stop control and a global shortcut to cancel recording, playback, annotations and pending actions. Confirm users can interrupt a reply.
- [ ] Measure end of speech to final text, first audible reply and visible ring. Check for playback gaps. Compare Piper and Qwen using identical prompts.

### 3. Add screen understanding and approved actions

- [ ] Replace one-shot captures with opt-in [ScreenCast portal][screencast] frames, a visible sharing indicator and immediate session teardown on Stop.
- [ ] Combine AT-SPI names and roles with OCR to locate icons and disambiguate labels. Add freehand annotations and multi-step guidance.
- [ ] Test a local planner that proposes one step at a time. Before clicks, typing or scrolling, require review, a fresh target check and a way to yield to the user.
- [ ] Test continuous dialogue, mid-task steering, speaker echo cancellation and multilingual recognition. Keep desktop control separate from conversation.

## Neural Engine for speech

**Verdict: promising, unproven on this machine. Ship dictation on Whisper CPU first and keep the speech engine swappable.**

This M1 Pro has `/dev/accel/accel0` bound to the `ane` driver, and the user can open it. `ane_stats` reads `jobs 0`, so there is no sign of any job having run. Binding is not proof of working inference.

Joshua Warren's published evidence:

- His [driver PR][pr155] for the Aurora kernel merged on 2026-10-08. It reports a bit-exact Parakeet encoder on M1, M1 Max and M2 Max. It lists T6000, the M1 Pro, as untested at that point.
- The [omarchy-ane][ane] chip table now lists an M1 Pro pass, but for a small fp16 smoke program, not speech. [omarchy-mlx][mlx] still marks M1 Pro ANE as untested.
- On M1 Max, he reports the Parakeet TDT 0.6B v3 encoder at 199 ms in a test build at the top clock, and 440 ms in a later packaged build. This is encoder time only, not dictation latency.
- The [omarchy-mlx][mlx] speech path runs the encoder on the ANE. It also needs a decoder, so the ANE alone is not a full speech engine.
- These are the author's own measurements. We have not reproduced them, and his packages target Arch-based Omarchy, not our NixOS setup.

Try it in this order, stopping at the first failure:

- [ ] Package pinned `libane` and tools for NixOS. Check they match the running kernel's driver interface.
- [ ] Run the small fp16 smoke test. Require correct output, `jobs` above 0 and `wedged` still 0.
- [ ] Run the Parakeet encoder and compare its output with the published reference.
- [ ] Transcribe the same recordings with Whisper CPU and Parakeet. Compare word errors, end-to-end latency and power.
- [ ] Adopt it only if it wins, survives suspend and resume, and falls back to CPU cleanly.

[launch]: https://openai.com/index/meet-skydive/
[help]: https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows
[docs]: https://developers.openai.com/codex/features/skydive
[shortcuts]: https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.GlobalShortcuts.html
[screencast]: https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.ScreenCast.html
[remote]: https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html
[layershell]: https://github.com/KDE/layer-shell-qt
[pr155]: https://github.com/aurora-silicon/linux/pull/155
[ane]: https://github.com/joshuaswarren/omarchy-ane
[mlx]: https://github.com/joshuaswarren/omarchy-mlx
