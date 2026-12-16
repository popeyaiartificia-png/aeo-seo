// Build one project's SEO workbook (one sheet per Papermark module) from data/projects/<slug>/{context,workbook}.json.
//   node workbook.js data/projects/<slug>     -> data/projects/<slug>/<slug>-seo-workbook.xlsx
//   node workbook.js --check                  -> builds a sample and imports it with Papermark's own onboarding importer
const fs = require('fs'), path = require('path'), os = require('os');
const APP = path.resolve(__dirname, '../../..');
const XLSX = require(path.join(APP, 'xlsx.full.min.js'));

const SHEETS = {
  'Context': ['Field', 'Value', 'Source'],
  'Products': ['Name', 'Type', 'Category', 'Product URL', 'Status', 'Focus keyword', 'Key specs', 'Price shown on site', 'Proof', 'Source', 'Notes'],
  'Keywords': ['Parent keyword', 'Child keyword', 'Target URL', 'Volume', 'Intent', 'Difficulty', 'Current rank', 'Product / service', 'Cannibalisation', 'Priority', 'Source'],
  'Competitors': ['Competitor domain', 'Why', 'Notes'],
  'Technical': ['Issue', 'Area', 'URLs affected', 'Evidence', 'Root cause', 'Blast radius', 'Fix owner', 'Priority', 'Fix', 'Verification', 'Status'],
  'Page fixes': ['URL', 'Section', 'Location', 'Current', 'Verdict', 'Reason', 'Final content', 'Source'],
  'Content plan': ['Title', 'Primary keyword', 'Format', 'Funnel', 'Product / service', 'Target URL', 'Brief', 'Gap it closes', 'Owner', 'Due', 'Status'],
  'Internal links': ['From URL', 'To URL', 'Anchor', 'Placement', 'Reason', 'Status'],
  'Backlinks': ['Domain', 'URL', 'Type', 'Relevance', 'Target URL', 'Decision', 'Approach', 'Status'],
  'Local & GBP': ['Location', 'Item', 'Current', 'Fix', 'Priority', 'Status'],
  'AI search': ['Prompt', 'Platform', 'Date tested', 'Brand mentioned', 'Brand cited URL', 'Competitors cited', 'Measured or inferred', 'Fix'],
  'Tasks': ['Finding', 'Evidence', 'Business impact', 'Priority', 'Papermark module', 'Owner', 'Steps', 'Verification', 'Status'],
  'QA': ['Deliverable', 'Check', 'Result', 'Evidence'],
  'Missing info': ['Field', 'Why needed', 'Question for client', 'Asked on', 'Answer'],
  'Decisions': ['Date', 'Decision', 'Reason', 'Regression watch (never again)'],
};

const read = f => fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : {};
const cell = v => v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : v;

function build(dir) {
  const ctx = read(path.join(dir, 'context.json')), data = read(path.join(dir, 'workbook.json'));
  const { products = [], services = [], ...facts } = ctx;
  if (!data['Context']) data['Context'] = Object.entries(facts).map(([k, v]) => ({ Field: k, Value: v }));
  if (!data['Products']) data['Products'] = [...products.map(p => ({ Type: 'product', ...p })), ...services.map(s => ({ Type: 'service', ...s }))];
  const wb = XLSX.utils.book_new();
  for (const [name, cols] of Object.entries(SHEETS)) {
    const rows = data[name] || [];
    const extra = [...new Set(rows.flatMap(Object.keys))].filter(c => !cols.includes(c)); // keep unknown columns, at the end
    const head = [...cols, ...extra];
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet([head, ...rows.map(r => head.map(c => cell(r[c])))]), name);
  }
  const out = path.join(dir, `${path.basename(path.resolve(dir))}-seo-workbook.xlsx`);
  fs.writeFileSync(out, XLSX.write(wb, { type: 'buffer', bookType: 'xlsx' })); // browser build: no XLSX.writeFile under node
  return out;
}

function check() {
  const assert = require('assert');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'seo-wb-')), proj = path.join(dir, 'sample-tiles');
  fs.mkdirSync(proj);
  fs.writeFileSync(path.join(proj, 'context.json'), JSON.stringify({ name: 'Sample Tiles', country: 'India',
    products: [{ Name: 'Vitrified floor tile 600x600', Category: 'Floor tiles', 'Product URL': '/products/vt-600', Source: '/products/vt-600' }] }));
  fs.writeFileSync(path.join(proj, 'workbook.json'), JSON.stringify({
    'Keywords': [{ 'Parent keyword': 'vitrified tiles', 'Child keyword': 'vitrified tiles price', 'Target URL': '/products/vt-600', Volume: 900, Intent: 'Commercial' }],
    'Competitors': [{ 'Competitor domain': 'rival.example.com' }],
    // decoys: keyword- and competitor-looking columns on other tabs must not be imported as keywords/competitors
    'Content plan': [{ Title: 'Vitrified vs ceramic', 'Primary keyword': 'vitrified vs ceramic tiles' }],
    'Backlinks': [{ Domain: 'decor-blog.example.com', Type: 'competitor link gap' }],
  }));
  const wb = XLSX.read(fs.readFileSync(build(proj)), { type: 'buffer' });
  assert.deepStrictEqual(wb.SheetNames, Object.keys(SHEETS));
  assert.strictEqual(XLSX.utils.sheet_to_json(wb.Sheets['Products'])[0].Type, 'product');
  assert.strictEqual(XLSX.utils.sheet_to_json(wb.Sheets['Context']).find(r => r.Field === 'country').Value, 'India');

  // Run Papermark's real onboarding importer (index.html) on the file.
  const html = fs.readFileSync(path.join(APP, 'index.html'), 'utf8');
  const src = html.slice(html.indexOf('function readSheet('), html.indexOf('function kwTemplateXlsx('));
  const S = { onboard: { d: {} } };
  const { readSheet, importKeywordSheet } = new Function('XLSX', 'S', 'csvObjects', src + '; return {readSheet, importKeywordSheet};')(XLSX, S, null);
  const r = importKeywordSheet(readSheet(new Uint8Array(fs.readFileSync(path.join(proj, 'sample-tiles-seo-workbook.xlsx'))), 'x.xlsx'));
  assert.deepStrictEqual([r.parents, r.comps, r.mapped], [1, 1, 1], JSON.stringify(r));
  assert.strictEqual(S.onboard.d.seeds, 'vitrified tiles');
  assert.strictEqual(S.onboard.d.competitors, 'rival.example.com');

  // Product catalog import (Onboarding → Products, markets & positioning → Import Excel / CSV).
  const csrc = html.slice(html.indexOf('const CAT_COLS='), html.indexOf('function catBlock('));
  const { catFromRows, catMerge } = new Function(csrc + '; return {catFromRows, catMerge};')();
  const rows = readSheet(new Uint8Array(fs.readFileSync(path.join(proj, 'sample-tiles-seo-workbook.xlsx'))), 'x.xlsx');
  const d = { services: 'old text' };
  assert.strictEqual(catMerge(d, catFromRows(rows, 'Imported: x.xlsx')), 1);  // Products tab only, not Keywords/Backlinks
  assert.deepStrictEqual([d.catalog[0].name, d.catalog[0].url, d.catalog[0].type, d.catalog[0].source],
    ['Vitrified floor tile 600x600', '/products/vt-600', 'product', '/products/vt-600']);
  // a client price list on "Sheet1" with its own column names; same name updates, discontinued drops out of services
  catMerge(d, catFromRows([{ __sheet: 'Sheet1', Product: 'Vitrified floor tile 600x600', MRP: '₹52/sq ft', Size: '600x600 mm' },
    { __sheet: 'Sheet1', Product: 'Wall tile 300x450', Status: 'Discontinued' }, { __sheet: 'Sheet1', Product: '', MRP: '9' }], 'Imported: list.csv'));
  assert.deepStrictEqual([d.catalog.length, d.catalog[0].price, d.catalog[0].specs, d.catalog[1].status, d.catalog[1].source],
    [2, '₹52/sq ft', '600x600 mm', 'discontinued', 'Imported: list.csv']);
  assert.strictEqual(d.services, 'Vitrified floor tile 600x600');
  fs.rmSync(dir, { recursive: true, force: true });
  console.log('ok: 15 sheets built; Papermark import took 1 keyword cluster + 1 competitor, ignored the other tabs; catalog import mapped Products tab + a client price list');
}

const arg = process.argv[2];
if (arg === '--check') check();
else if (arg) console.log(build(arg));
else console.log('usage: node workbook.js <data/projects/slug> | --check');
