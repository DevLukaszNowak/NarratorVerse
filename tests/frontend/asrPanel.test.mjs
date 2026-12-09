import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import ts from 'typescript';

test('ASR metrics never disguise missing values or estimated endpoints',async()=>{
 const source=await readFile(new URL('../../src/asrPanel.ts',import.meta.url),'utf8');
 const compiled=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext}}).outputText;
 const {duration,asrStates}=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'));
 assert.equal(duration(null),'—');assert.equal(duration(undefined),'—');
 assert.equal(duration(1250),'1.25 s');assert.equal(duration(0),'0 ms');
 assert.equal(asrStates.loading,'Ładowanie modelu');
});

test('ASR keeps its controls and transcripts without showing developer diagnostics',async()=>{
 const code=await readFile(new URL('../../src/AsrPanel.svelte',import.meta.url),'utf8');
 const {compile}=await import('svelte/compiler');
 assert.deepEqual(compile(code,{filename:'AsrPanel.svelte',generate:'client'}).warnings,[]);
 for(const label of ['Aplikacja','Strumień audio','Szybsza reakcja','Dłuższy kontekst',
   'Czytaj tłumaczenie','Rozpoznany tekst','Tłumaczenie polskie','Model rozpoznawania','Whisper Small','Parakeet v3'])assert.ok(code.includes(label),label);
 assert.match(code,/change\('asr_engine'/);
 for(const method of ['asr_sources','asr_start','asr_stop','asr_tts','asr_settings'])assert.ok(code.includes(method));
 assert.match(code,/busy\?state.tts_enabled/);
 assert.match(code,/missing.length>0/);
 assert.ok(code.includes('value="early"'));
 assert.doesNotMatch(code,/Diagnostyka rozpoznawania|Czasy etapów/);
});

test('ASR panel tells a missing part from one that needs repair',async()=>{
 const code=await readFile(new URL('../../src/AsrPanel.svelte',import.meta.url),'utf8');
 assert.match(code,/item\.state==='not_installed'/);
 assert.ok(code.includes('Brakuje: ${item.name}.'));
 assert.ok(code.includes("item.message||'wymaga naprawy.'"));
});

test('Models show the shared ASR runtime, the role of each model and the install stage',async()=>{
 const code=await readFile(new URL('../../src/ComponentLibrary.svelte',import.meta.url),'utf8');
 const labels=await readFile(new URL('../../src/i18n.ts',import.meta.url),'utf8');
 assert.match(code,/\{#if c\.summary\}/);
 assert.match(code,/c\.state==='needs_runtime'/);
 assert.match(code,/Pokaż: \{nameOf\(id\)\}/);
 assert.match(code,/\{#if download\?\.status\}/);
 assert.match(labels,/needs_runtime:'Czeka na środowisko'/);
 const app=await readFile(new URL('../../src/App.svelte',import.meta.url),'utf8');
 assert.ok(app.includes("asrOptions.asr_engine==='parakeet'?'Parakeet v3':'Whisper Small'"));
});
