'use strict';
const fs = require('node:fs');
const path = require('node:path');
const cp = require('node:child_process');
const root = __dirname;
const resultsDir = path.join(root, 'results');
fs.mkdirSync(resultsDir, { recursive: true });
function write(result) { fs.writeFileSync(path.join(resultsDir, 'comparison.json'), JSON.stringify(result, null, 2) + '\n'); }
if (!fs.existsSync(path.join(root, 'generated/baseline/comparison.html')) || !fs.existsSync(path.join(root, 'generated/assets/knockout-3.5.3.js'))) {
  const result = { status: 'SKIPPED', reason: 'local prepared assets absent', next: 'npm run prepare:assets (see README), then npm run browser', checksRun: [] }; write(result); console.log(JSON.stringify(result)); process.exit(0);
}
let chromium;
try { chromium = require('@playwright/test').chromium; } catch (e) { const result = { status: 'SKIPPED', reason: 'pinned @playwright/test 1.57.0 absent', next: 'prepare pinned browser dependency or set NODE_PATH to it', checksRun: [] }; write(result); console.log(JSON.stringify(result)); process.exit(0); }
const viewports = [[360,640],[390,844],[430,932],[768,1024],[1024,768],[1440,900]];
const entries = [{ name: 'baseline', file: 'generated/baseline/comparison.html' }, { name: 'knockout-pure', file: 'candidate.html' }];
function fileUrl(file) { return 'file://' + path.join(root, file); }
function collisions(rects) { const out = []; for (let i=0;i<rects.length;i++) for (let j=i+1;j<rects.length;j++) { const a=rects[i],b=rects[j]; if (a.parent === b.parent && Math.min(a.right,b.right)-Math.max(a.left,b.left) > 1 && Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top) > 1) out.push([a.label,b.label]); } return out; }
(async () => {
  const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH;
  const browser = await chromium.launch(executablePath ? { executablePath } : {});
  const report = { status: 'MEASURED', playwright: '1.57.0', network: 'blocked', results: [] };
  try {
    for (const entry of entries) for (const viewport of viewports) {
      const context = await browser.newContext({ viewport: { width: viewport[0], height: viewport[1] }, serviceWorkers: 'block' });
      await context.route(/^https?:/, route => route.abort('blockedbyclient'));
      const page = await context.newPage(); const started = Date.now(); await page.goto(fileUrl(entry.file)); await page.waitForFunction(() => window.exoReady === true);
      const initialMs = Date.now() - started;
      const before = await page.$$eval('.exo-card', els => Object.fromEntries(els.map(e => { const r=e.getBoundingClientRect(); return [e.id,{x:r.x,y:r.y,width:r.width,height:r.height}]; })));
      const identity = await page.$eval('input[type=range]', e => { window.__sliderIdentity=e; return true; });
      const updateStarted = Date.now(); const frameBoxes = await page.evaluate(() => new Promise(resolve => { const frames=[]; window.exoFixture.syntheticUpdate(7); function snap(){frames.push(Object.fromEntries(Array.from(document.querySelectorAll('.exo-card')).map(e=>{const r=e.getBoundingClientRect();return [e.id,{x:r.x,y:r.y,width:r.width,height:r.height}]}))); if(frames.length===3)resolve(frames);else requestAnimationFrame(snap);} requestAnimationFrame(snap); })); const updateMs=Date.now()-updateStarted;
      const measured = await page.evaluate(() => ({ overflow: document.documentElement.scrollWidth-document.documentElement.clientWidth, boxes: Object.fromEntries(Array.from(document.querySelectorAll('.exo-card')).map(e=>{const r=e.getBoundingClientRect();return [e.id,{x:r.x,y:r.y,width:r.width,height:r.height}]})), rects: Array.from(document.querySelectorAll('.cell,.exo-hourly-cell,.exo-metric,.light-row>*')).filter(e=>{const s=getComputedStyle(e),r=e.getBoundingClientRect();return s.visibility!=='hidden'&&s.display!=='none'&&r.width&&r.height;}).map(e=>{const r=e.getBoundingClientRect();return {label:e.tagName+'.'+e.className,left:r.left,right:r.right,top:r.top,bottom:r.bottom,parent:e.parentElement.className};}) }));
      const shifts = Object.keys(before).filter(id => measured.boxes[id]).map(id => ({ id, delta: Math.max(...['x','y','width','height'].map(k=>Math.abs(before[id][k]-measured.boxes[id][k]))) })).filter(x=>x.delta>1);
      const frameShiftsOver1px = []; let prior=before; frameBoxes.forEach((boxes,frame)=>{Object.keys(prior).filter(id=>boxes[id]).forEach(id=>{const delta=Math.max(...['x','y','width','height'].map(k=>Math.abs(prior[id][k]-boxes[id][k])));if(delta>1)frameShiftsOver1px.push({frame:frame+1,id,delta});});prior=boxes;});
      await page.$eval('input[type=range]', e => { e.value='30'; e.dispatchEvent(new Event('input',{bubbles:true})); e.dispatchEvent(new Event('change',{bubbles:true})); e.value='80'; e.dispatchEvent(new Event('input',{bubbles:true})); e.dispatchEvent(new Event('change',{bubbles:true})); });
      const rapid = entry.name === 'baseline' ? await page.evaluate(() => { const f=window.exoFixture; const first=f.sends.map(x=>x.value); f.resolveAt(0,{ok:true,appliedValue:30,sequence:1}); return { before:first, after:f.sends.map(x=>x.value), frame:f.frames[f.frames.length-1], identity:window.__sliderIdentity===f.slider, visible:f.slider.value }; }) : await page.evaluate(() => { const f=window.exoFixture,l=f.lights[0]; const first=f.sends.map(x=>x.value); f.readback(l.id,{ok:true,appliedValue:30}); return {before:first,after:f.sends.map(x=>x.value),frame:f.frames[f.frames.length-1],identity:window.__sliderIdentity===document.querySelector('input[type=range]'),visible:document.querySelector('input[type=range]').value}; });
      const offline = entry.name === 'baseline' ? await page.evaluate(() => { const f=window.exoFixture; f.resolveAt(1,{ok:false,error:'device offline'}); const failed=f.frames.at(-1); const s=f.slider;s.value='70';s.dispatchEvent(new Event('input',{bubbles:true}));s.dispatchEvent(new Event('change',{bubbles:true}));f.resolveAt(2,{ok:true,appliedValue:70,sequence:2});return {failed,recovered:f.frames.at(-1)}; }) : await page.evaluate(() => { const f=window.exoFixture,l=f.lights[0];f.readback(l.id,{ok:false,error:'device offline'});const failed={offline:f.offline(),error:f.error()};l.value(70);f.release(l);f.readback(l.id,{ok:true,appliedValue:70});return {failed,recovered:{offline:f.offline(),error:f.error(),value:l.value()}}; });
      const concurrent = await page.evaluate(() => { const values=[11,22,33,44],f=window.exoFixture; Array.from(document.querySelectorAll('input[type=range]')).forEach((e,i)=>{e.value=values[i];e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}); return { sendsBeforeReadback:f.sends.map(x=>({device:x.device == null ? x.light : x.device,value:x.value})) }; });
      await page.waitForTimeout(25); concurrent.readbackDelayMs = 25;
      concurrent.after = await page.evaluate(() => { const f=window.exoFixture; f.resolveAllReverse(); const sends=f.sends.map(x=>({device:x.device == null ? x.light : x.device,value:x.value})); const seen={},duplicates=[];sends.forEach(x=>{const key=x.device+':'+x.value;if(seen[key])duplicates.push(x);seen[key]=true;});return { sends, duplicateSends:duplicates, values:Array.from(document.querySelectorAll('input[type=range]')).map(e=>Number(e.value)) }; });
      report.results.push({ implementation:entry.name, viewport:viewport.join('x'), initialMs, updateMs, shiftsOver1px:shifts, frameShiftsOver1px, collisions:collisions(measured.rects), horizontalOverflowPx:measured.overflow, controlIdentity:identity&&rapid.identity, rapidRelease:rapid, concurrentDelayedReadback:concurrent, offlineRecovery:offline });
      await context.close();
    }
  } finally { await browser.close(); }
  write(report); console.log(JSON.stringify(report));
})().catch(error => { write({status:'FAILED',error:error.stack}); console.error(error.stack); process.exit(1); });
