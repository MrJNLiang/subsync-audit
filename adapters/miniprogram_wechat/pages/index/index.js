function pad(n, w) {
  return String(Math.max(0, Math.floor(n))).padStart(w, "0");
}

function parseTsMs(ts, isAss) {
  const raw = String(ts || "").trim();
  if (isAss) {
    const m = raw.match(/^(\d{1,2}):(\d{2}):(\d{2})[.,](\d{1,3})$/);
    if (!m) return null;
    const ms = m[4].length === 1 ? Number(m[4]) * 100 : m[4].length === 2 ? Number(m[4]) * 10 : Number(m[4].slice(0, 3));
    return ((Number(m[1]) * 3600) + (Number(m[2]) * 60) + Number(m[3])) * 1000 + ms;
  }
  const m = raw.match(/^(?:(\d{1,3}):)?(\d{2}):(\d{2})[,.](\d{1,3})$/);
  if (!m) return null;
  const ms = Number(m[4].padEnd(3, "0").slice(0, 3));
  return ((Number(m[1] || 0) * 3600) + (Number(m[2]) * 60) + Number(m[3])) * 1000 + ms;
}

function fmtSrt(ms) {
  const c = Math.max(0, Math.round(ms));
  const h = Math.floor(c / 3600000);
  const m = Math.floor((c % 3600000) / 60000);
  const s = Math.floor((c % 60000) / 1000);
  const ml = c % 1000;
  return `${pad(h, 2)}:${pad(m, 2)}:${pad(s, 2)},${pad(ml, 3)}`;
}

function fmtVtt(ms) {
  return fmtSrt(ms).replace(",", ".");
}

function fmtClock(ms) {
  const sec = Math.floor(Math.max(0, ms) / 1000);
  return `${pad(Math.floor(sec / 3600), 2)}:${pad(Math.floor((sec % 3600) / 60), 2)}:${pad(sec % 60, 2)}`;
}

function stripTags(t) {
  return String(t || "")
    .replace(/\\N|\\n/g, "\n")
    .replace(/\{[^}]*\}/g, "")
    .replace(/<\/?[a-zA-Z][^>]*>/g, "")
    .trim();
}

function parseSubs(raw) {
  const text = String(raw || "").replace(/^\ufeff/, "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const trimmed = text.trimStart();
  const isVtt = /^WEBVTT/i.test(trimmed);
  const isAss = /^Dialogue\s*:/im.test(trimmed) || /^\[Events\]/im.test(trimmed);
  const fmt = isAss ? "ASS" : isVtt ? "VTT" : "SRT";
  const cues = [];
  const arrowRe = /^\s*((?:\d{1,3}:)?\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*((?:\d{1,3}:)?\d{2}:\d{2}[,.]\d{1,3})/;

  if (isAss) {
    text.split("\n").forEach((line) => {
      if (!/^dialogue:/i.test(line.trim())) return;
      const parts = line.trim().slice(9).trimStart().split(",");
      if (parts.length < 10) return;
      const s = parseTsMs(parts[1], true);
      const e = parseTsMs(parts[2], true);
      if (s !== null && e !== null) {
        cues.push({ index: cues.length + 1, start_ms: s, end_ms: e, text: parts.slice(9).join(",").replace(/\\N/g, "\n") });
      }
    });
  } else {
    const blocks = text.split(/\n{2,}/);
    blocks.forEach((b) => {
      const ls = b.split("\n").map((l) => l.trimEnd()).filter((l, i, arr) => l.trim() || i > 0);
      if (!ls.length) return;
      const head = ls[0].trim().toUpperCase();
      if (head.startsWith("WEBVTT") || head.startsWith("NOTE")) return;
      let ti = -1, m = null;
      for (let i = 0; i < Math.min(2, ls.length); i++) {
        const mm = ls[i].match(arrowRe);
        if (mm) { ti = i; m = mm; break; }
      }
      if (!m) return;
      cues.push({
        index: cues.length + 1,
        start_ms: parseTsMs(m[1], false),
        end_ms: parseTsMs(m[2], false),
        text: ls.slice(ti + 1).join("\n").trim()
      });
    });
  }
  return { fmt, cues };
}

function auditSubs(cues) {
  const issues = [];
  for (let i = 0; i < cues.length; i++) {
    const c = cues[i];
    const dur = c.end_ms - c.start_ms;
    const clean = stripTags(c.text);
    if (!clean) issues.push({ rule: "empty_text", message: `#${c.index} 空字幕` });
    if (dur <= 0) issues.push({ rule: "negative_duration", message: `#${c.index} 负时长 (${dur}ms)` });
    else if (dur < 400) issues.push({ rule: "too_short", message: `#${c.index} 过短 (${dur}ms)` });
    else if (dur > 7000) issues.push({ rule: "too_long", message: `#${c.index} 过长 (${dur}ms)` });
    if (i > 0 && cues[i - 1].end_ms > c.start_ms) {
      issues.push({ rule: "overlap", message: `#${c.index} 与 #${cues[i - 1].index} 重叠 ${cues[i - 1].end_ms - c.start_ms}ms` });
    }
  }
  const score = cues.length ? Math.max(0, Math.round((100 - issues.length * 8) * 10) / 10) : 0;
  return { score, issues };
}

function fixSubs(cues, shiftMs) {
  const shift = Number(shiftMs) || 0;
  const list = cues.map((c) => ({
    index: c.index,
    start_ms: Math.max(0, c.start_ms + shift),
    end_ms: Math.max(0, c.end_ms + shift),
    text: stripTags(c.text)
  }));
  list.sort((a, b) => a.start_ms - b.start_ms);
  for (let i = 0; i < list.length; i++) {
    if (list[i].end_ms <= list[i].start_ms) list[i].end_ms = list[i].start_ms + 1000;
    if (i + 1 < list.length && list[i].end_ms > list[i + 1].start_ms) {
      list[i].end_ms = Math.max(list[i].start_ms + 200, list[i + 1].start_ms - 10);
    }
  }
  return list.map((c, idx) => ({ index: idx + 1, start_ms: c.start_ms, end_ms: c.end_ms, text: c.text }));
}

Page({
  data: {
    inputText: "",
    outputText: "",
    shiftMs: 0,
    formats: ["SRT", "VTT", "Markdown"],
    formatIndex: 0,
    sourceFormat: "-",
    cueCount: 0,
    scoreBefore: "-",
    scoreAfter: "-",
    issueCount: 0,
    issues: []
  },
  onInput(e) {
    this.setData({ inputText: e.detail.value });
  },
  onShiftInput(e) {
    this.setData({ shiftMs: Number(e.detail.value) || 0 });
  },
  onNudge(e) {
    const delta = Number(e.currentTarget.dataset.delta) || 0;
    this.setData({ shiftMs: (Number(this.data.shiftMs) || 0) + delta });
    if (this.data.inputText.trim()) this.onAuditAndFix();
  },
  onFormatChange(e) {
    this.setData({ formatIndex: Number(e.detail.value) || 0 });
    if (this.data.inputText.trim()) this.onAuditAndFix();
  },
  onDemo() {
    this.setData({
      inputText: "1\n00:00:01,000 --> 00:00:03,500\n<i>欢迎使用 SubSync 字幕质检！</i>\n\n2\n00:00:03,000 --> 00:00:05,000\n这一条与上一条重叠了 500 毫秒。\n\n3\n00:00:06,500 --> 00:00:06,000\n这一条存在负时长错误。"
    });
    this.onAuditAndFix();
  },
  onAuditAndFix() {
    const raw = (this.data.inputText || "").trim();
    if (!raw) return wx.showToast({ title: "请先粘贴字幕内容", icon: "none" });
    const parsed = parseSubs(raw);
    const before = auditSubs(parsed.cues);
    const fixed = fixSubs(parsed.cues, this.data.shiftMs);
    const after = auditSubs(fixed);
    const fmt = this.data.formats[this.data.formatIndex];
    let outputText = "";
    if (fmt === "VTT") {
      outputText = "WEBVTT\n\n" + fixed.map((c) => `${c.index}\n${fmtVtt(c.start_ms)} --> ${fmtVtt(c.end_ms)}\n${c.text}`).join("\n\n");
    } else if (fmt === "Markdown") {
      outputText = "# Subtitle Transcript\n\n" + fixed.map((c) => `- **[${fmtClock(c.start_ms)}]** ${c.text.replace(/\n/g, " ")}`).join("\n");
    } else {
      outputText = fixed.map((c) => `${c.index}\n${fmtSrt(c.start_ms)} --> ${fmtSrt(c.end_ms)}\n${c.text}`).join("\n\n");
    }
    this.setData({
      sourceFormat: parsed.fmt,
      cueCount: parsed.cues.length,
      scoreBefore: before.score,
      scoreAfter: after.score,
      issueCount: before.issues.length,
      issues: before.issues.slice(0, 20),
      outputText
    });
  },
  onCopy() {
    if (!this.data.outputText) return;
    wx.setClipboardData({ data: this.data.outputText });
  }
});
