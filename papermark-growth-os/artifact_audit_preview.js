// Artifact copy only (build_artifact.sh adds it): the free-audit and landing pages have no Papermark server behind
// them here, so their /api/ calls are answered in the browser. Running an audit opens a sample report: the real audit
// engine's output for the test suite's mocked site (site.example.com). Everything else says it needs the server.
{
  const realFetch = window.fetch.bind(window);
  const NEEDS_SERVER = 'This preview has no Papermark server. Live audits, AI autofill and sign-in run on the server in the real app.';
  const json = (body, status = 200) => new Response(JSON.stringify(body), {status, headers: {'content-type': 'application/json'}});
  window.fetch = async (input, init) => {
    const url = typeof input === 'string' ? input : input.url;
    const path = new URL(url, location.href).pathname;
    if (!path.includes('/api/')) return realFetch(input, init);
    const method = (init?.method || 'GET').toUpperCase();
    if (path.endsWith('/api/free-audit/session')) return json({signed_in: false, google_available: false, demo: true});
    if (path.endsWith('/api/free-audit') && method === 'POST') return json({id: 'SAMPLE'});
    if (path.endsWith('/api/free-audit/SAMPLE')) return json(await (await realFetch('./artifact_sample_audit.json')).json());
    return json({detail: NEEDS_SERVER}, 503);
  };
  addEventListener('DOMContentLoaded', () => {
    const bar = document.createElement('div');
    bar.setAttribute('role', 'note');
    bar.textContent = 'Preview copy: running an audit here opens a sample report for a test site (site.example.com). Live audits run on the Papermark server.';
    bar.style.cssText = 'position:sticky;top:0;z-index:50;padding:8px 16px;background:#FFF3DD;color:#7A4B00;font:500 13px/1.4 system-ui,sans-serif;text-align:center;border-bottom:1px solid #F2C66B';
    document.body.prepend(bar);
  });
}
