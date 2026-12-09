import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {compile} from 'svelte/compiler';

const src = new URL('../../src/', import.meta.url);

test('OCR, Szybki odczyt i test z dźwięku korzystają ze wspólnego wyboru głosu', async () => {
    const [app, asr, controls] = await Promise.all(['App.svelte','AsrPanel.svelte','VoiceControls.svelte'].map(file => readFile(new URL(file, src),'utf8')));
    assert.equal(app.match(/<VoiceControls\b/g).length, 2);
    assert.match(asr, /<VoiceControls\b/);
    assert.match(controls, /change\('speech_rate'/);
    assert.match(controls, /Posłuchaj głosu/);
    assert.deepEqual(compile(controls, {filename:'VoiceControls.svelte',generate:'client'}).warnings, []);
});

test('Lektor keeps the profile reset outside developer diagnostics', async () => {
    const app = await readFile(new URL('App.svelte',src),'utf8');
    assert.doesNotMatch(app, /class="panel diagnostics"|JSON\.stringify\(session/);
    assert.match(app, /resetSection\('profile'\)/);
});

test('Dopasowanie barwy wysyła wybrany głos bazowy', async () => {
    const [app, ipc] = await Promise.all(['App.svelte','ipc.ts'].map(file => readFile(new URL(file, src),'utf8')));
    assert.match(ipc, /export type VoiceMatchBase='auto'\|'male'\|'female'/);
    assert.match(app, /bind:value=\{voiceMatchBase\}/);
    for (const value of ['auto','male','female']) assert.match(app, new RegExp(`<option value="${value}">`));
    assert.match(app, /base:voiceMatchBase/);
    assert.match(app, /voiceMatchBase='auto'/);
});
