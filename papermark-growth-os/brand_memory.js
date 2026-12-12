// ===================== BRAND MEMORY =====================
// Facts and rules about the brand that every AI call should know. Each project keeps its own list in S.memory
// (synced with the workspace). The fetch wrapper in index.html sends the switched-on items as X-Brand-Memory, and
// llm_gateway.guard_input adds them to the system prompt of every task except AI-visibility measurements.
(function(){
  const LIMIT = 6000; // UTF-8 bytes: the gateway reads at most this much from the header (llm_gateway.MEMORY_MAX)
  const M = () => (S.memory = S.memory || []);
  const enc = s => new TextEncoder().encode(s);
  const SUGGEST = ['Brand story', 'Products & services', 'Pricing', 'Target audience', 'Why customers choose us', 'Proof points & awards', 'Tone of voice', 'Words to use', 'Words to avoid', 'Competitors', 'Locations served', 'Compliance rules'];

  window.brandMemoryText = () => M().filter(m => m.on !== false && (m.value || '').trim())
    .map(m => `- ${(m.label || '').trim() ? m.label.trim() + ': ' : ''}${m.value.trim()}`).join('\n');
  window.brandMemoryHeader = () => {
    const b = enc(brandMemoryText()).slice(0, LIMIT); // the server drops a character cut in half
    return b.length ? btoa(String.fromCharCode(...b)) : '';
  };

  function vMemory(){
    const list = M(), used = enc(brandMemoryText()).length;
    const row = m => `<div class="card flat col" style="gap:6px">
      <div class="row" style="flex-wrap:nowrap">
        <input type="text" aria-label="Field name" placeholder="Field name, e.g. Pricing" value="${esc(m.label || '')}" data-in="mem" data-id="${m.id}" data-f="label" style="flex:1;font-weight:600">
        <label class="row" style="gap:4px;white-space:nowrap"><input type="checkbox" data-in="mem" data-id="${m.id}" data-f="on" ${m.on !== false ? 'checked' : ''}> Use in AI</label>
        <button class="btn sm" data-a="memDel" data-id="${m.id}" title="Delete this field">${ico('trash')}</button>
      </div>
      <textarea rows="3" aria-label="${esc(m.label || 'Value')}" placeholder="What the AI should know or follow" data-in="mem" data-id="${m.id}" data-f="value">${esc(m.value || '')}</textarea>
    </div>`;
    return `${pageHead('Brand Memory', 'Important things about your brand. Every AI chat, blog draft, plan and audit reads these. Add your own fields, or switch one off to leave it out.', `<button class="btn pri" data-a="memAdd">${ico('plus')} Add a field</button>`)}
    <div class="grid" style="grid-template-columns:minmax(0,1fr) minmax(260px,380px);align-items:start">
      <div class="col" style="gap:10px">
        ${list.length ? list.map(row).join('') : '<div class="note">Nothing saved yet. Add a field, or start from one of the suggestions.</div>'}
        <div class="card col"><h3>Suggested fields</h3><div class="row" style="gap:6px">${SUGGEST.filter(s => !list.some(m => m.label === s)).map(s => `<button class="btn sm" data-a="memAdd" data-x="${esc(s)}">＋ ${esc(s)}</button>`).join('') || '<span class="faint">All added.</span>'}</div></div>
      </div>
      <div class="card col" style="position:sticky;top:70px"><h3>What the AI sees</h3>
        <pre class="code" style="white-space:pre-wrap;max-height:420px;overflow:auto">${esc(brandMemoryText() || '(nothing yet)')}</pre>
        <span class="faint" style="font-size:12px">${used.toLocaleString()} of ${LIMIT.toLocaleString()} bytes used${used > LIMIT ? '. <b>The end is cut off</b>: shorten or switch off a field.' : '.'} AI-visibility checks never include it, so those results stay neutral.</span>
      </div>
    </div>`;
  }

  Object.assign(ACT, {
    memAdd: d => { M().push({id: 'mem-' + Date.now().toString(36), label: d.x || '', value: '', on: true}); },
    memDel: d => { S.memory = M().filter(m => m.id !== d.id); toast('Field deleted'); },
  });
  CH.mem = (e, d) => { const m = M().find(x => x.id === d.id); if(m) m[d.f] = e.target.type === 'checkbox' ? e.target.checked : e.target.value; };

  VIEWS.memory = vMemory;
  const g = NAV.find(x => x[1].some(e => e[0] === 'training')) || NAV[NAV.length - 1];
  if(!NAV.some(x => x[1].some(e => e[0] === 'memory'))){ const i = g[1].findIndex(e => e[0] === 'training'); g[1].splice(i + 1, 0, ['memory', 'Brand Memory', 'bulb']); }
  try{ if((location.hash || '').slice(1) === 'memory') S.view = 'memory'; }catch(_){}
  render();
})();
