import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {compile} from 'svelte/compiler';

const src=new URL('../../src/',import.meta.url);
const read=file=>readFile(new URL(file,src),'utf8');

test('the window has seven horizontal tabs in the approved order',async()=>{
 const app=await read('App.svelte');
 const order=[...app.matchAll(/\{id:'([a-z]+)',label:'([^']+)',icon:'[a-z]+'\}/g)].map(match=>match[2]);
 assert.deepEqual(order,['Start','OCR','ASR','Szybki odczyt','Głosy','Modele','Ustawienia']);
 assert.match(app,/<nav aria-label="Nawigacja główna">/);
 assert.match(app,/aria-current=\{tab===item\.id\?'page':undefined\}/);
 assert.doesNotMatch(app,/<aside|class="shell"/);
});

test('switching tabs keeps ASR mounted and offers a way back to a running session',async()=>{
 const app=await read('App.svelte');
 assert.match(app,/\$: if\(tab==='asr'\)asrMounted=true;/);
 assert.match(app,/\{#if asrMounted\}\s*<section class="screen" hidden=\{tab!=='asr'\}/);
 assert.equal(app.match(/<AsrPanel\b/g).length,1);
 for(const label of ['Wróć do sesji OCR','Wróć do sesji ASR','Wróć do Szybkiego odczytu'])assert.ok(app.includes(label),label);
});

test('navigation never starts work or refreshes components by itself',async()=>{
 const app=await read('App.svelte');
 const go=app.slice(app.indexOf('async function go('),app.indexOf('function openComponent('));
 assert.doesNotMatch(go,/action\(|rpc\(/);
 assert.doesNotMatch(app,/setInterval|requestAnimationFrame/);
 const css=await read('style.css');
 assert.doesNotMatch(css,/@keyframes|animation:|transition:/);
});

test('the unsaved profile draft is visible on every tab and still guards profile actions',async()=>{
 const app=await read('App.svelte');
 const markup=app.slice(app.indexOf('<main class="workspace">'));
 assert.ok(markup.indexOf('{#if dirty&&profile}')<markup.indexOf("{#if tab==='start'}"));
 assert.match(app,/if\(form&&isDirty\(form\)\)\{confirm\(u\.unsaved/);
 assert.match(app,/\$: if\(profile\)form=receiveProfile\(form,profile\);/);
});

test('settings keep profiles, translation shortcuts, Chatterbox performance and interface scale',async()=>{
 const [app,controls,voice]=await Promise.all(['App.svelte','VoiceControls.svelte','voiceSettings.ts'].map(read));
 const sections=app.slice(app.indexOf('const settingsSections:'),app.indexOf('const uiScales='));
 const labels=[...sections.matchAll(/\{id:'[a-z]+',label:'([^']+)'\}/g)].map(match=>match[1]);
 assert.deepEqual(labels,['Profile','Tłumaczenie','Wydajność','Interfejs']);
 assert.doesNotMatch(app,/chatterbox_device|chatterboxDevices/);
 assert.match(app,/changeChatterboxPerformance\(next\)/);
 const modes=[...voice.matchAll(/\{value:'([^']+)',label:'([^']+)'/g)].map(match=>match.slice(1));
 assert.deepEqual(modes,[['economy-fast','Szybkość'],['quality','Jakość']]);
 assert.match(controls,/Wydajność Chatterboxa/);
 assert.doesNotMatch(controls,/changeChatterboxDevice/);
});

test('ASR toggles narration live during a session and lists newest fragments first',async()=>{
 const asr=await read('AsrPanel.svelte');
 assert.match(asr,/if\(busy\)void command\('asr_tts',\{enabled\}\)/);
 assert.match(asr,/rows=\[\.\.\.\(state\.rows\|\|\[\]\)\]\.reverse\(\)/);
 assert.match(asr,/\{#each rows as row \(row\.id\)\}/);
});

test('voice and model libraries use the existing actions and compile without warnings',async()=>{
 const app=await read('App.svelte');
 assert.match(app,/<VoiceLibrary\b[^>]*preview=\{previewLibraryVoice\}/s);
 assert.match(app,/mode:'quick',options:\{\.\.\.defaultVoice,tts_provider_id:engine\.id,\[engine\.voice_key\]:voice\.voice_id\}/);
 assert.match(app,/<ComponentLibrary\b/);assert.match(app,/ run=\{runComponent\} /);
 assert.match(app,/if\(kind==='remove'\)confirm\(c\.component_id==='tts\.pocket'\?'Wyłączyć Pocket TTS\?[^']*':t\.deleteConfirm/);
 for(const name of ['App','AsrPanel','AudioBalancePanel','VoiceControls','VoiceLibrary','ComponentLibrary']){
  const result=compile(await read(`${name}.svelte`),{filename:`${name}.svelte`,generate:'client'});
  assert.deepEqual(result.warnings,[],`${name}: ${JSON.stringify(result.warnings)}`);
 }
});

test('the header uses the new application icon',async()=>{
 const app=await read('App.svelte');
 assert.match(app,/import logo from '\.\.\/data\/icons\/64x64\.png';/);
 assert.match(app,/<img class="brand-logo" src=\{logo\}/);
});

test('OCR and ASR edit one shared audio balance in the profile draft',async()=>{
 const [app,asr,panel]=await Promise.all(['App.svelte','AsrPanel.svelte','AudioBalancePanel.svelte'].map(read));
 const panels=[...app.matchAll(/<AudioBalancePanel id="([a-z-]+)" values=\{draft\}[^\n]*? \{edit\} [^\n]*?reset=\{\(\)=>void resetSection\('audio'\)\}\/>/g)].map(match=>match[1]);
 assert.deepEqual(panels.sort(),['asr-balance','ocr-balance']);
 assert.match(app,/<svelte:fragment slot="side">\{#if form\}<AudioBalancePanel id="asr-balance"[^>]*locked=\{locked\|\|asrBusy\}/);
 assert.match(app,/\$: balanceDirty=!!form&&form\.edited\.some\(key=>key\.startsWith\('audio_balance'\)\);/);
 assert.match(app,/unsavedBalance=\{balanceDirty\}/);
 assert.match(app,/disabled=\{active\|\|busy\|\|asrBusy\} on:click=\{saveDraft\}/);
 assert.match(asr,/disabled=\{busy\|\|blocked\|\|unsavedBalance\|\|/);
 assert.match(asr,/<slot name="side"\/>/);
 for(const key of ['audio_balance_enabled','audio_balance_target','audio_balance_db','normalize_narrator'])assert.ok(panel.includes(`edit('${key}'`),key);
 assert.doesNotMatch(panel,/rpc\(/);
 assert.doesNotMatch(app,/openSettings\('audio'\)/);
});

test('interface scale is a local setting applied through the webview zoom',async()=>{
 const app=await read('App.svelte');
 const capability=JSON.parse(await readFile(new URL('../../src-tauri/capabilities/default.json',import.meta.url),'utf8'));
 assert.ok(app.includes("{id:'interface',label:'Interfejs'}"));
 assert.match(app,/localStorage\.setItem\('ui-scale',value\)/);
 assert.match(app,/getCurrentWebview\(\)\.setZoom\(scale\)/);
 assert.match(app,/if\(scale===appliedScale\)return;/);
 assert.deepEqual(capability.permissions,['core:default','core:webview:allow-set-webview-zoom']);
 const css=await read('style.css');
 assert.match(css,/\.top-inner,\.workspace\{width:min\(100%,1880px\)/);
 assert.match(css,/\.settings-screen\{max-width:1180px\}/);
 assert.match(css,/\.transcript-list\{[^}]*overflow:auto/);
});
