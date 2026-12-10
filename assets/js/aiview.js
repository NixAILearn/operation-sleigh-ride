// How AI decisions are shown: the tool an agent called, and who really decided.

const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

const BADGES = {
  override: 'safety rule stepped in',
  fallback: 'AI answer failed a check, rule used',
  human: 'decided by a human',
};

export function toolCall(tool) {
  const args = Object.entries(tool.args || {})
    .map(([k, v]) => `${k}=${typeof v === 'number' ? v : `"${v}"`}`).join(', ');
  return `${tool.name}(${args})`;
}

// One small line under a message: the tool call, plus a badge if code or a human overruled the AI
export function toolLine(e, detailed = false) {
  if (!e.tool) return '';
  const label = e.src === 'human' && e.note ? 'a human overruled the AI' : BADGES[e.src];
  const badge = label ? `<span class="tool-badge tool-${e.src}">${label}</span>` : '';
  const note = detailed && e.note ? `<span class="tool-note">${esc(e.note)}</span>` : '';
  return `<div class="msg-tool"><code>${esc(toolCall(e.tool))}</code>${badge}${note}</div>`;
}

// "google/gemma-4-12b-qat" -> "Gemma 4 12B"
export function prettyModel(id = '') {
  const base = id.split('/').pop().replace(/-(qat|gguf|mlx|instruct|it)\b/gi, '').replace(/-\d+bit/gi, '');
  return base.split(/[-_]/).map(w => /^\d+(\.\d+)?b$/i.test(w) ? w.toUpperCase() : w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
}

// null for the rule-based night; details when a language model made the calls
export function brainInfo(mission) {
  const b = mission.meta.brain;
  if (!b || b.kind === 'rules') return null;
  return {
    model: prettyModel(b.model), modelId: b.model, calls: b.calls, overrides: b.overrides, fallbacks: b.fallbacks,
    minutes: Math.max(1, Math.round((b.seconds || 0) / 60)), tokens: b.tokens,
    santaLive: mission.meta.santa === 'live', santaDecisions: mission.meta.santa_decisions || 0,
    santaOverrules: mission.meta.santa_overrules || 0,
  };
}
