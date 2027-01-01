(() => {
  const rows = [
    ["Verified", "Dictation pipeline", "Synthetic speech passed through PipeWire, Whisper and a test clipboard. Three KDE shortcuts are active. Live captions update above the mic. Only final text is pasted."],
    ["Verified", "Desktop overlay", "Click-through text and rings work on KDE. Mixed-scale OCR passed synthetic tests."],
    ["Verified", "Spoken commands", "Whisper, Cua and Qwen produced a spoken reply. The first 4,096 streamed PCM bytes arrived in 328 ms."],
    ["In progress", "Live interaction", "Test the physical mic key, live label placement and time to audible speech."],
    ["Queued", "Control and approval", "Add global Stop, fresh target checks and approval before clicks or typing."],
    ["Queued", "Speech acceleration", "Compare warm Whisper, Zipformer and Parakeet on CPU before testing Neural Engine support."]
  ];
  window.auroraStatus(rows.map(([state, name, detail], i) =>
    [String(i + 1).padStart(2, "0") + " · " + state, name, detail]));
  const tasks = document.getElementById("tasks");
  rows.forEach(([state], i) => { tasks.children[i].dataset.stage = state; });
  let style = document.getElementById("aurora-timeline");
  if (!style) {
    style = document.createElement("style");
    style.id = "aurora-timeline";
    document.head.append(style);
  }
  style.textContent = `
    #tasks{display:block;margin:34px 0 28px}
    #tasks>div{--dot:#87978e;--fill:var(--paper);--label:var(--muted);position:relative;display:grid;grid-template-columns:180px 1fr;gap:8px;padding:0 0 26px 36px;border:0}
    #tasks>div[data-stage="Verified"]{--dot:#168157;--fill:var(--dot);--label:var(--green)}
    #tasks>div[data-stage="In progress"]{--dot:#ce850d;--fill:#f2ad30;--label:#865208}
    #tasks>div:not(:last-child)::before{content:"";position:absolute;left:8px;top:13px;height:100%;width:2px;background:#c7d4cb}
    #tasks>div::after{content:"";position:absolute;left:2px;top:6px;width:14px;height:14px;box-sizing:border-box;border:2px solid var(--dot);background:var(--fill);border-radius:50%;box-shadow:0 0 0 4px var(--paper)}
    #tasks dt{color:var(--label);margin:6px 0 0}
    #tasks dd{max-width:74ch}
    #tasks h3{color:var(--ink);line-height:1.3}
    #tasks>div:last-child{padding-bottom:0}
    @media(max-width:700px){#tasks>div{grid-template-columns:1fr;gap:6px;padding-left:30px}}
  `;
})();
