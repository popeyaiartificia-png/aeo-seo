#!/bin/sh
# Static copy of the frontend for the Claude artifact: no Python server behind it, so the app runs in
# browser-only mode (demo project, local saves). Usage: sh build_artifact.sh <out_dir>
set -e
cd "$(dirname "$0")"
out="${1:?usage: build_artifact.sh <out_dir>}"
rm -rf "$out" && mkdir -p "$out"
cp index.html *.css icons.js topbar.js aeo_toolkit.js sve_features.js growth_backend.js rank_ui.js blog_ui.js \
   vantage_ui.js before_audit.js brand_memory.js onboard_ai.js portal.js persist.js start.js blog_studio.js \
   site_repo.js adoptify_modules.js adoptify_bg.js adoptify_recovery.js adoptify_skills.js merge.js "$out"
cd "$out"
# no same-origin server: every "backend = this page's origin" fallback becomes "no backend"
sed -i 's|/^https?:$/.test(location.protocol)|false|g' *.js index.html
# the artifact may only load scripts from approved CDNs, and has no manifest
sed -i -e 's|src="./xlsx.full.min.js"|src="https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"|' \
       -e 's|<link rel="manifest" href="/manifest.webmanifest"[^>]*>||' \
       -e 's|\.css?v=[a-z0-9]*"|.css"|g' \
       -e '2s|</title>|</title><meta name="claude:search" content="An SEO and AI-search growth workspace for agencies: projects, site audit, AI visibility, keywords and rankings, blog studio, tasks and approvals, and a 90-day plan. Runs in browser-only demo mode with a sample project. Clean light dashboard with a left sidebar, score cards and trend charts.">|' index.html
! grep -q 'test(location.protocol)' *.js index.html || { echo "origin fallback left behind" >&2; exit 1; }
# the blog preview (<iframe srcdoc>) only fills from the server, and sharing review rejects pages held in srcdoc
sed -i 's|<iframe title="Post preview"[^`]*srcdoc="${esc(B.preview)}"></iframe>||' blog_ui.js
! grep -q srcdoc *.js index.html || { echo "srcdoc left behind" >&2; exit 1; }
# sharing review rejects the 1.9 MB page (inline code builds whole <html><head> documents as strings):
# move each inline script out to its own app-N.js (one file per block: splitting a block breaks load order)
node - <<'EOF'
const fs = require('fs');
let n = 0;
const html = fs.readFileSync('index.html', 'utf8').replace(/<script>([\s\S]*?)<\/script>/g, (_, code) => {
  const f = `app-${++n}.js`; fs.writeFileSync(f, code); return `<script src="./${f}"></script>`;
});
fs.writeFileSync('index.html', html);
EOF
