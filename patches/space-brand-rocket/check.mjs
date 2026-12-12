import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {spawn} from 'node:child_process';
import {chromium} from '/var/www/it-hub/frontend/node_modules/playwright/index.mjs';
import {fixtureResponse} from '/tmp/minar-brand-rocket-source/tests/fixtures/enterprise.mjs';

const out='/var/www/it-hub/patches/space-brand-rocket/qa';
await mkdir(out,{recursive:true});
const server=spawn(process.execPath,['docker/server.mjs'],{cwd:'/tmp/minar-brand-rocket-source',env:{...process.env,PORT:'4186',HOST:'127.0.0.1'},stdio:'ignore'});
process.on('exit',()=>server.kill());
let ready=false;
for(let i=0;i<40;i++) {
  try { ready=(await fetch('http://127.0.0.1:4186/')).ok; } catch {}
  if(ready)break;
  await new Promise(r=>setTimeout(r,250));
}
assert(ready,'Local preview must start');
const browser=await chromium.launch({headless:true,executablePath:'/tmp/minar-brand-rocket-browser/chromium-1140/chrome-linux/chrome',args:['--no-sandbox']});
try {
  const context=await browser.newContext({viewport:{width:1440,height:960},serviceWorkers:'block'});
  const errors=[];
  await context.route('**/api/space/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname.replace('/api/space','');
    const data=fixtureResponse(path,req.method(),req.postData()?req.postDataJSON():{});
    if(data?.profile)data.balance=5000;
    if(data?.state?.profile)data.state.balance=5000;
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(data)});
  });
  await context.route('https://fonts.googleapis.com/**',r=>r.abort());
  const page=await context.newPage();
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:4186/',{waitUntil:'networkidle'});
  await page.locator('.voyager-flight-ship img').waitFor();
  await page.waitForFunction(()=>[...document.querySelectorAll('.academy-brand img,.voyager-flight-ship img')].every(i=>i.complete&&i.naturalWidth));
  await page.waitForTimeout(1200);
  const overflow=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Horizontal overflow');
  await overflow();
  assert.equal(await page.getByRole('link',{name:'Minar Academy',exact:true}).count(),1);
  assert.equal(await page.locator('.ec-wordmark').count(),0);
  assert(await page.locator('.academy-brand-full .academy-logo-night').isVisible());
  const ship=page.locator('.voyager-flight-ship');
  const before=await ship.evaluate(e=>getComputedStyle(e).transform);
  await page.waitForTimeout(800);
  assert.notEqual(await ship.evaluate(e=>getComputedStyle(e).transform),before,'Rocket should move');
  await page.screenshot({path:out+'/desktop-night.png'});
  await page.locator('.theme-toggle').click();
  assert(await page.locator('.academy-brand-full .academy-logo-day').isVisible());
  await page.screenshot({path:out+'/desktop-day.png'});
  await page.locator('[data-sidebar=trigger]').click();
  assert(await page.locator('.academy-brand-symbol .academy-logo-day').isVisible());
  assert(!(await page.locator('.academy-brand-full').isVisible()));
  await page.locator('[data-sidebar=trigger]').click();
  await page.setViewportSize({width:390,height:844});
  await overflow();
  await page.screenshot({path:out+'/mobile.png',fullPage:true});
  await page.locator('.ad-mobile-dock button').last().click();
  assert(await page.locator('[data-mobile=true] .academy-brand-full .academy-logo-day').isVisible());
  await page.waitForTimeout(500);
  await page.screenshot({path:out+'/mobile-menu.png'});
  await page.keyboard.press('Escape');
  await page.emulateMedia({reducedMotion:'reduce'});
  assert.equal(await ship.evaluate(e=>getComputedStyle(e).animationName),'none');
  await page.setViewportSize({width:1440,height:960});
  await page.emulateMedia({reducedMotion:'no-preference'});
  await page.evaluate(()=>document.documentElement.dataset.motion='calm');
  assert.equal(await ship.evaluate(e=>getComputedStyle(e).animationName),'none');
  await page.evaluate(()=>document.documentElement.dataset.motion='cinematic');
  await page.evaluate(()=>scrollTo(0,document.body.scrollHeight));
  await page.waitForFunction(()=>document.querySelector('.voyager-flight').dataset.paused==='true');
  await page.evaluate(()=>scrollTo(0,0));
  await page.waitForFunction(()=>document.querySelector('.voyager-flight').dataset.paused==='false');
  await page.getByRole('button',{name:'O‘rganishni davom ettirish',exact:true}).click();
  await page.waitForFunction(()=>location.hash==='#courses');
  assert.deepEqual(errors,[]);
  await writeFile(out+'/passed',new Date().toISOString()+'\n');
  console.log('PASS: official logo in day/night/compact/mobile; rocket motion, reduced motion and offscreen pause; responsive layout; course action.');
} finally { await browser.close(); server.kill(); }
