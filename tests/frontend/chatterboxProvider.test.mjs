import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const source=await readFile(new URL('../../src/App.svelte',import.meta.url),'utf8');
const controls=await readFile(new URL('../../src/VoiceControls.svelte',import.meta.url),'utf8');
const backend=await readFile(new URL('../../backend/narratorverse/main.py',import.meta.url),'utf8');

test('Piper is the default and Chatterbox and Supertonic are selectable engines',()=>{
 assert.match(backend,/{'id': '', 'name': 'Piper \(CPU\)'/);
 assert.match(backend,/{'id': CHATTERBOX_ID, 'name': 'Chatterbox'/);
 assert.match(backend,/{'id': SUPERTONIC_ID, 'name': 'Supertonic 3 \(CPU\)'/);
 assert.match(backend,/default_voice': 'builtin'/);
 assert.match(controls,/each engines as item/);
 assert.match(controls,/engine\.description/);
 assert.match(controls,/engine\?\.id===chatterboxId\?'Importuj głos z WAV'/);
 assert.match(controls,/Usuń własny głos/);
 assert.match(source,/rights_confirmed:voiceRights/);
 assert.match(source,/disabled=\{busy\|\|!voiceName\.trim\(\)\|\|!voiceRights\}/);
 assert.match(source,/{#if piperSelected}/);
 assert.doesNotMatch(source,/F5-TTS|f5-polish|f5State/);
});
