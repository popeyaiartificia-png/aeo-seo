// Papermark icon layer: replaces pictographic emoji in the rendered UI with one consistent line-icon set
// (24px grid, 1.75 stroke, Lucide-style geometry). Typographic symbols (arrows, ✓ ✕ ★) are kept.
// Also sets " — " as a spaced en dash " – " (Australian house style).
(function(){
  const P = {
    wand:['m21.64 3.64-1.28-1.28a1.21 1.21 0 0 0-1.72 0L2.36 18.64a1.21 1.21 0 0 0 0 1.72l1.28 1.28a1.2 1.2 0 0 0 1.72 0L21.64 5.36a1.2 1.2 0 0 0 0-1.72','m14 7 3 3','M5 6v4','M19 14v4','M10 2v2','M7 8H3','M21 16h-4','M11 3H9'],
    check:['<circle cx="12" cy="12" r="10"/>','m8.5 12 2.5 2.5 4.5-5'],
    loader:['M21 12a9 9 0 1 1-6.22-8.56'],
    alert:['m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3','M12 9v4','M12 17h.01'],
    download:['M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4','m7 10 5 5 5-5','M12 15V3'],
    upload:['M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4','m17 8-5-5-5 5','M12 3v12'],
    message:['M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z'],
    bot:['<rect x="4" y="8" width="16" height="12" rx="2"/>','M12 8V4H8','M2 14h2','M20 14h2','M15 13v2','M9 13v2'],
    search:['<circle cx="11" cy="11" r="8"/>','m21 21-4.3-4.3'],
    wrench:['M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z'],
    layers:['M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z','m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65','m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65'],
    pen:['M12 20h9','M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z'],
    clip:['m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48'],
    image:['<rect x="3" y="3" width="18" height="18" rx="2"/>','<circle cx="9" cy="9" r="2"/>','m21 15-3.09-3.09a2 2 0 0 0-2.82 0L6 21'],
    send:['m22 2-7 20-4-9-9-4Z','M22 2 11 13'],
    compass:['<circle cx="12" cy="12" r="10"/>','m16.24 7.76-2.12 6.36-6.36 2.12 2.12-6.36 6.36-2.12z'],
    link:['M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71','M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71'],
    target:['<circle cx="12" cy="12" r="10"/>','<circle cx="12" cy="12" r="6"/>','<circle cx="12" cy="12" r="2"/>'],
    chart:['M3 3v18h18','M18 17V9','M13 17V5','M8 17v-3'],
    up:['m22 7-8.5 8.5-5-5L2 17','M16 7h6v6'],
    down:['m22 17-8.5-8.5-5 5L2 7','M16 17h6v-6'],
    save:['M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z','M17 21v-8H7v8','M7 3v5h8'],
    zap:['M13 2 3 14h9l-1 8 10-12h-9l1-8z'],
    flag:['M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z','M4 22v-7'],
    square:['<rect x="4" y="4" width="16" height="16" rx="3"/>'],
    plug:['M12 22v-5','M9 8V2','M15 8V2','M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z'],
    folder:['M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z'],
    file:['M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z','M14 2v4a2 2 0 0 0 2 2h4','M16 13H8','M16 17H8','M10 9H8'],
    globe:['<circle cx="12" cy="12" r="10"/>','M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20','M2 12h20'],
    plus:['M12 5v14','M5 12h14'],
    gear:['<circle cx="12" cy="12" r="3"/>','M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z'],
    flask:['M10 2v7.31','M14 9.3V1.99','M8.5 2h7','M14 9.3a6.5 6.5 0 1 1-4 0','M5.52 16h12.96'],
    tup:['M7 10v12','M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z'],
    tdown:['M17 14V2','M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z'],
    bulb:['M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5','M9 18h6','M10 22h4'],
    pin:['M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z','<circle cx="12" cy="10" r="3"/>'],
    megaphone:['m3 11 18-5v12L3 14v-3z','M11.6 16.8a3 3 0 1 1-5.8-1.6'],
    film:['<rect x="2" y="2" width="20" height="20" rx="2.18"/>','M7 2v20','M17 2v20','M2 12h20','M2 7h5','M2 17h5','M17 17h5','M17 7h5'],
    mic:['M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z','M19 10v2a7 7 0 0 1-14 0v-2','M12 19v3'],
    pulse:['M22 12h-4l-3 9L9 3l-3 9H2'],
    user:['M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2','<circle cx="12" cy="7" r="4"/>'],
    box:['M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z','m3.3 7 8.7 5 8.7-5','M12 22V12'],
    inbox:['M22 12h-6l-2 3h-4l-2-3H2','M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z'],
    grid:['<rect x="3" y="3" width="7" height="7" rx="1"/>','<rect x="14" y="3" width="7" height="7" rx="1"/>','<rect x="14" y="14" width="7" height="7" rx="1"/>','<rect x="3" y="14" width="7" height="7" rx="1"/>'],
    xc:['<circle cx="12" cy="12" r="10"/>','m15 9-6 6','m9 9 6 6'],
    cal:['<rect x="3" y="4" width="18" height="18" rx="2"/>','M16 2v4','M8 2v4','M3 10h18'],
    book:['M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20'],
    rec:['<circle cx="12" cy="12" r="8"/>','<circle cx="12" cy="12" r="3" fill="currentColor"/>'],
    stop:['<rect x="6" y="6" width="12" height="12" rx="2"/>'],
    pause:['<rect x="6" y="5" width="4" height="14" rx="1"/>','<rect x="14" y="5" width="4" height="14" rx="1"/>'],
    back:['M19 20 9 12l10-8v16z','M5 19V5'],
    trash:['M3 6h18','M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6','M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2'],
    bell:['M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9','M10.3 21a1.94 1.94 0 0 0 3.4 0'],
    building:['<rect x="4" y="2" width="16" height="20" rx="2"/>','M9 22v-4h6v4','M8 6h.01','M16 6h.01','M12 6h.01','M12 10h.01','M12 14h.01','M16 10h.01','M16 14h.01','M8 10h.01','M8 14h.01'],
    palette:['M12 22a10 10 0 1 1 10-10c0 2.5-2 3-3.5 3H16a2 2 0 0 0-1.5 3.3A1.7 1.7 0 0 1 12 22Z','<circle cx="7.5" cy="10.5" r="1"/>','<circle cx="10.5" cy="6.5" r="1"/>','<circle cx="15.5" cy="7.5" r="1"/>'],
    key:['<circle cx="7.5" cy="15.5" r="5.5"/>','m21 2-9.6 9.6','m15.5 7.5 3 3L22 7l-3-3'],
    octagon:['M7.86 2h8.28L22 7.86v8.28L16.14 22H7.86L2 16.14V7.86z','M12 8v4','M12 16h.01'],
    scale:['M12 3v18','M3 7h18','m6 7-3 7a3 3 0 0 0 6 0Z','m18 7-3 7a3 3 0 0 0 6 0Z'],
    shuffle:['M2 18h1.4c1.3 0 2.5-.6 3.3-1.7l6.1-8.6c.7-1.1 2-1.7 3.3-1.7H22','m18 2 4 4-4 4','M2 6h1.9c1.5 0 2.9.9 3.6 2.2','M22 18h-5.9c-1.3 0-2.6-.7-3.3-1.8l-.5-.8','m18 14 4 4-4 4'],
    clipboard:['<rect x="8" y="2" width="8" height="4" rx="1"/>','M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2'],
    dollar:['M12 2v20','M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6'],
    eye:['M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z','<circle cx="12" cy="12" r="3"/>'],
    tag:['M12 2H2v10l9.29 9.29a1 1 0 0 0 1.41 0l8.59-8.59a1 1 0 0 0 0-1.41z','M7 7h.01'],
    eraser:['m7 21-4.3-4.3c-1-1-1-2.5 0-3.4l9.6-9.6c1-1 2.5-1 3.4 0l5.6 5.6c1 1 1 2.5 0 3.4L13 21','M22 21H7','m5 11 9 9'],
    gem:['M6 3h12l4 6-10 13L2 9Z','M11 3 8 9l4 13 4-13-3-6','M2 9h20'],
    phone:['<rect x="5" y="2" width="14" height="20" rx="2"/>','M12 18h.01'],
    scissors:['<circle cx="6" cy="6" r="3"/>','<circle cx="6" cy="18" r="3"/>','M20 4 8.12 15.88','M14.47 14.48 20 20','M8.12 8.12 12 12'],
    repeat:['m17 2 4 4-4 4','M3 11v-1a4 4 0 0 1 4-4h14','m7 22-4-4 4-4','M21 13v1a4 4 0 0 1-4 4H3'],
    music:['M9 18V5l12-2v13','<circle cx="6" cy="18" r="3"/>','<circle cx="18" cy="16" r="3"/>'],
    camera:['M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z','<circle cx="12" cy="13" r="3"/>'],
    ban:['<circle cx="12" cy="12" r="10"/>','m4.9 4.9 14.2 14.2'],
    clock:['<circle cx="12" cy="12" r="10"/>','M12 6v6l4 2'],
    sliders:['M20 7h-9','M14 17H4','<circle cx="17" cy="17" r="3"/>','<circle cx="7" cy="7" r="3"/>'],
    chev:['m7 10 5 5 5-5'],
    sidebar:['<rect x="3" y="4" width="18" height="16" rx="2"/>','M9 4v16'],
    wind:['M17.7 7.7a2.5 2.5 0 1 1 1.8 4.3H2','M9.6 4.6A2 2 0 1 1 11 8H2','M12.6 19.4A2 2 0 1 0 14 16H2'],
  };
  // emoji (variation selectors stripped) -> [icon, tone]; "dot:<tone>" renders a status dot; "" removes the emoji
  const M = {
    '✨':'wand','🪄':'wand','✅':'check ok','🎉':'check ok','⏳':'loader spin','⚠':'alert warn','☣':'alert bad','🚨':'bell bad','❌':'xc bad','✖':'xc bad',
    '⬇':'download','⬆':'upload','📤':'upload','📥':'inbox','💬':'message','🤖':'bot','🔎':'search','👀':'eye','🛠':'wrench','🧰':'box','📦':'box',
    '🧠':'layers','✍':'pen','✏':'pen','📝':'pen','📎':'clip','🖼':'image','🚀':'send','🧭':'compass','🔗':'link','🎯':'target','📊':'chart',
    '📈':'up','📉':'down','🔻':'down','💾':'save','⚡':'zap','🏁':'flag','⬜':'square','🔌':'plug','📁':'folder','🗂':'folder','📄':'file','📜':'file',
    '📰':'file','📘':'book','🌐':'globe','➕':'plus','⚙':'gear','🔬':'flask','👍':'tup','👎':'tdown','💡':'bulb','📍':'pin','📣':'megaphone','📢':'megaphone',
    '🎬':'film','🎞':'film','🎥':'film','🎙':'mic','🩺':'pulse','👤':'user','🧑':'user','🧑‍💼':'user','🧑‍✈️':'user','🧩':'grid','📅':'cal','⏺':'rec','⏹':'stop',
    '⏸':'pause','⏮':'back','🗑':'trash','🔔':'bell','🏢':'building','🎨':'palette','🔑':'key','✋':'octagon','⚖':'scale','🎲':'shuffle','📋':'clipboard',
    '💰':'dollar','🆕':'tag','🧹':'eraser','💎':'gem','📱':'phone','✂':'scissors','🔁':'repeat','🎵':'music','📷':'camera','🚫':'ban bad','🕘':'clock','🌬':'wind',
    '🟢':'dot:ok','🟡':'dot:warn','🟨':'dot:warn','🔵':'dot:acc','🔹':'dot:acc','⚪':'dot:','🔴':'dot:bad','🟠':'dot:warn',
  };
  const KEEP = new Set(['✓','✕','✗','★','✦','☰','➤','☆','✔']);
  const RE = /[☀-➿⬀-⯿⏩-⏿\u{1F000}-\u{1FAFF}][️‍\u{1F3FB}-\u{1F3FF}☀-➿\u{1F000}-\u{1FAFF}]*/gu;
  const TEST = /[☀-➿⬀-⯿⏩-⏿\u{1F000}-\u{1FAFF}]| — /u;
  const SKIP = new Set(['SCRIPT','STYLE','TEXTAREA','INPUT','CODE','PRE','svg','SVG']);
  const PLAIN = new Set(['OPTION','TITLE','SELECT']);
  const cache = {};

  function svg(name){
    const [n, ...cls] = name.split(' ');
    if(!P[n]) return null;
    const key = name;
    if(!cache[key]){
      const t = document.createElement('template');
      t.innerHTML = `<svg class="gi ${cls.join(' ')}" viewBox="0 0 24 24" aria-hidden="true">${P[n].map(d => d[0] === '<' ? d : `<path d="${d}"/>`).join('')}</svg>`;
      cache[key] = t.content.firstChild;
    }
    return cache[key].cloneNode(true);
  }
  window.gqIcon = n => { const s = svg(n); return s ? s.outerHTML : ''; };
  const base = e => e.replace(/[️\u{1F3FB}-\u{1F3FF}]/gu, '');
  function nodeFor(e){
    const k = base(e);
    if(KEEP.has(k)) return document.createTextNode(e);
    const m = M[k] ?? M[k.split('‍')[0]];
    if(!m) return null;
    if(m.startsWith('dot:')){ const s = document.createElement('span'); s.className = 'gdot ' + m.slice(4); return s; }
    return svg(m);
  }
  const dash = s => s.replace(/ — /g, ' – ');
  function plain(s){ return dash(s.replace(RE, e => KEEP.has(base(e)) ? e : '')).replace(/^\s+(?=\S)/, m => m); }

  function fixText(tn){
    const p = tn.parentNode; if(!p) return;
    const v = tn.nodeValue;
    if(!TEST.test(v)) return;
    if(PLAIN.has(p.nodeName)){ const nv = plain(v).replace(/^\s+/, ''); if(nv !== v) tn.nodeValue = nv; return; }
    RE.lastIndex = 0;
    if(!RE.test(dash(v))){ const nv = dash(v); if(nv !== v) tn.nodeValue = nv; return; }
    RE.lastIndex = 0;
    const s = dash(v), frag = document.createDocumentFragment(); let last = 0, m, changed = false;
    while((m = RE.exec(s))){
      const n = nodeFor(m[0]);
      if(n && n.nodeType === 3){ continue; }
      frag.appendChild(document.createTextNode(s.slice(last, m.index)));
      if(n) frag.appendChild(n);
      last = m.index + m[0].length; changed = true;
      if(!n && s[last] === ' ' && (m.index === 0 || s[m.index - 1] === ' ')) last++;   // removed emoji: drop its spacer
    }
    if(!changed){ if(s !== v) tn.nodeValue = s; return; }
    frag.appendChild(document.createTextNode(s.slice(last)));
    p.replaceChild(frag, tn);
  }
  function fixAttrs(el){
    for(const a of ['placeholder','title','aria-label']){ const v = el.getAttribute && el.getAttribute(a); if(v && TEST.test(v)){ const nv = plain(v).trim(); if(nv !== v) el.setAttribute(a, nv); } }
  }
  function scan(root){
    if(!root) return;
    if(root.nodeType === 3){ fixText(root); return; }
    if(root.nodeType !== 1 || SKIP.has(root.nodeName)) return;
    fixAttrs(root);
    root.querySelectorAll('[placeholder],[title],[aria-label]').forEach(fixAttrs);
    if(!TEST.test(root.textContent)) return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {acceptNode: n => {
      for(let p = n.parentNode; p && p !== root.parentNode; p = p.parentNode) if(SKIP.has(p.nodeName)) return NodeFilter.FILTER_REJECT;
      return TEST.test(n.nodeValue) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP; }});
    const list = []; while(w.nextNode()) list.push(w.currentNode);
    list.forEach(fixText);
  }
  new MutationObserver(ms => { for(const m of ms){ if(m.type === 'characterData') fixText(m.target); else m.addedNodes.forEach(scan); } })
    .observe(document.body, {childList:true, subtree:true, characterData:true});
  scan(document.body);
})();
