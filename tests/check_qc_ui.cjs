const fs = require('fs');
const vm = require('vm');
const assert = require('node:assert/strict');
class Element {
  constructor() { this.children=[]; this.textContent=''; this.style={}; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children=[...nodes]; }
  setAttribute(key,value) { this[key]=value; }
  set innerHTML(value) { throw new Error('Unsafe HTML insertion in QC rendering'); }
}
const elements = new Map();
const document = { getElementById(id) { if(!elements.has(id)) elements.set(id,new Element()); return elements.get(id); }, createElement() { return new Element(); } };
const html = fs.readFileSync('frontend/qc.html','utf8');
const inline = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(match=>match[1]).join('\n').replace(/init\(\);\s*$/, '');
// Native script parsing and a DOM contract check; no browser visual claims.
const context = vm.createContext({document, window:{location:{port:'3100',hostname:'localhost'}}});
vm.runInContext(inline, context);
const keys = ['resolution_sharpness','frame_stability','audio_loudness','silence_residue','subtitle_sync','font_readability'];
function render(mode,status,metrics) {
  const data={project_id:'<img src=x onerror=alert(1)>',measurement_mode:mode,overall_status:status,score:null,metrics};
  vm.runInContext(`renderQC(${JSON.stringify(data)})`,context);
}
render('measured','NEEDS_REVIEW',Object.fromEntries(keys.map(key=>[key,null])));
assert.match(elements.get('statusBadge').textContent,/NEEDS_REVIEW/);
assert.equal(elements.get('metricsGrid').children.length,6);
assert.ok(elements.get('metricsGrid').children.every(card=>card.children[1].textContent==='확인 필요'));
render('simulation','SIMULATED',Object.fromEntries(keys.map(key=>[key,100])));
assert.ok(elements.get('metricsGrid').children.every(card=>card.children[0].textContent.includes('시뮬레이션')));
assert.equal(elements.get('statusBadge').className,'badge fail');
render('legacy_unverified','PASS',Object.fromEntries(keys.map(key=>[key,100])));
assert.match(elements.get('statusBadge').textContent,/NEEDS_REVIEW/);
vm.runInContext(`populatePolicyEditor(${JSON.stringify({target_lufs:-14,max_true_peak_dbtp:-1,silence_db:-35,silence_min_seconds:0.4,max_silence_ratio:0.1,max_bad_frame_ratio:0.05,sync_tolerance_seconds:0.3,min_laplacian_variance:80,min_text_contrast:4.5})})`,context);
assert.equal(elements.get('policyFieldsGrid').children.length,9);
async function checkMainRender(workerAvailable=true) {
  const source = fs.readFileSync('frontend/index.html','utf8');
  const body = source.slice(source.indexOf('async function renderVideo() {'),source.indexOf('\nasync function triggerUpscale()'));
  let requested='';
  const window={location:{href:''}};
  const context=vm.createContext({API_BASE:'',currentProjectId:'proj_test',document:{getElementById(){return {value:'720p'};}},window,
    alert(){},async fetch(url){if(url==='/health') return {ok:true,async json(){return {media_worker_available:workerAvailable};}}; requested=url;return {ok:true,async json(){return {job_id:'proj_test',status:'queued'};}};}});
  await vm.runInContext(body+'\nrenderVideo();',context);
  assert.ok(requested.includes('async_mode='+workerAvailable));
  assert.equal(window.location.href,'qc.html?project=proj_test');
}
checkMainRender(true).then(()=>checkMainRender(false)).then(()=>{
  // Check 8: back-to-top.js auto-visibility when page is long & scrolled
  const bttCode = fs.readFileSync('frontend/back-to-top.js','utf8');
  let bttBtn = null;
  const bttListeners = {};
  const bttWindow = {
    innerHeight: 800,
    scrollY: 0,
    addEventListener(ev, fn) { bttListeners[ev] = fn; },
    scrollTo() {}
  };
  const bttDoc = {
    readyState: 'complete',
    documentElement: { scrollHeight: 2400 },
    body: { appendChild(el) { bttBtn = el; } },
    getElementById() { return null; },
    createElement() {
      return { style: {}, setAttribute(k,v){this[k]=v;}, addEventListener(){} };
    }
  };
  vm.runInContext(bttCode, vm.createContext({ window: bttWindow, document: bttDoc }));
  assert.ok(bttBtn && bttBtn.textContent.includes('위로 가기'));
  assert.equal(bttBtn.style.display, 'none');
  bttWindow.scrollY = 350;
  bttListeners.scroll();
  assert.equal(bttBtn.style.display, 'inline-flex');
  bttWindow.scrollY = 0;
  bttListeners.scroll();
  assert.equal(bttBtn.style.display, 'none');

  // Check 9: guide.html renders without innerHTML
  const guideHtml = fs.readFileSync('frontend/guide.html','utf8');
  assert.ok(!guideHtml.includes('.innerHTML'), 'guide.html must not use innerHTML');
  assert.ok(guideHtml.includes('back-to-top.js'), 'guide.html must include back-to-top.js');

  const result={checks:9,status:'passed',coverage:['unknown scores','simulation provenance','legacy record','text-only insertion','custom policy editor 9 fields','async render and QC navigation','standalone synchronous fallback','auto back-to-top visibility','guide.html safe DOM'],visual_browser_test:false};
  if(process.argv[2]) fs.writeFileSync(process.argv[2],JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify(result));
}).catch(error=>{console.error(error);process.exitCode=1;});
