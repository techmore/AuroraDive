"""Short local microphone feedback. Set AURORADIVE_QUIET=1 to mute it."""
import io
import math
import os
import struct
import subprocess
import threading
import wave

# Duration in milliseconds, start and end frequencies in Hz, peak gain.
_CUES = {
    "start": (95, 510, 985, .14),
    "stop": (100, 860, 430, .13),
    "copied": (68, 1030, 1330, .10),
    "error": (175, 355, 175, .16),
}


def _wav(event):
    duration, low, high, gain = _CUES[event]
    rate = 24000
    count = duration * rate // 1000
    data = bytearray()
    for i in range(count):
        u = i / (count - 1)
        phase = 2 * math.pi * i / rate * (low + (high - low) * u / 2)
        envelope = math.sin(math.pi * u) ** 2
        sample = int(32767 * gain * envelope * math.sin(phase))
        data.extend(struct.pack("<h", sample))
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(data)
    return output.getvalue()


def _play(event):
    try:
        target = os.getenv("AURORADIVE_CUE_TARGET")
        if target is None:
            info = subprocess.run(["wpctl", "inspect", "@DEFAULT_AUDIO_SINK@"],
                                  capture_output=True, text=True, timeout=1).stdout
            if any("node.name" in line and "hdmi" in line.lower() for line in info.splitlines()):
                speaker = "alsa_output.platform-sound.HiFi__Speaker__sink"
                if speaker in subprocess.run(["pw-link", "-i"], capture_output=True,
                                             text=True, timeout=1).stdout:
                    target = speaker
        route = ["--target", target] if target else []
        subprocess.run(["pw-play", *route, "--raw", "--format=s16", "--rate=24000",
                        "--channels=1", "--latency=15ms", "-"],
                       input=_wav(event)[44:], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=2)
    except (OSError, subprocess.SubprocessError):
        pass  # Audio feedback must never block dictation.


def cue(event):
    if (event not in _CUES or os.environ.get("QT_QPA_PLATFORM") in ("offscreen", "minimal")
            or os.environ.get("AURORADIVE_QUIET", "").lower() in ("1", "true", "yes", "on")):
        return
    threading.Thread(target=_play, args=(event,), daemon=True).start()
