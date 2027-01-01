# AuroraDive UI redesign notes

## First priority — permission and dictation

- The KDE “Remote Control Requested” dialog was hard to find on the external monitor. Explain why keyboard access is needed before asking, name the exact system dialog, and show which display it opened on.
- Keep the operating system consent dialog intact. Investigate launching it with the AuroraDive window as its Wayland parent. Offer a visible retry when it expires and preserve clipboard-only dictation.
- Make the normal flow one mic press, speak, second press, text appears in the focused field. Never submit the text. Use short sounds and a small floating mic with real input levels. Avoid notification popups.
- Distinguish copied, paste requested, no audio and permission denied. Keep room for readable labels at 125% and 200% scale.

## Desktop styling trial

Compare MacTahoe KDE and WhiteSur KDE with the stock Plasma theme. Start with window decorations, typography, icons and spacing. Test the top panel and centered dock separately. Preserve the mic shortcuts, app focus, existing panels and a reversible path back to Breeze. Verify the KDE portal separately because a global theme may not control its layout or wording.
