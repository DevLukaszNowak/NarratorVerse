import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import ts from 'typescript';

const source=await readFile(new URL('../../src/audioBalance.ts',import.meta.url),'utf8');
const compiled=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext}}).outputText;
const {audioSelectionMessage}=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'));
const game={target:'match',label:'Gra',state:'ready',ambiguous:false};

test('the checkbox alone prompts for the game before a session starts',()=>{
 assert.equal(audioSelectionMessage(false,'',[],false),'');
 assert.match(audioSelectionMessage(true,'',[],false),/Wybierz grającą grę i zapisz profil/);
});

test('an absent, paused or ambiguous saved target has a distinct message',()=>{
 assert.match(audioSelectionMessage(true,'saved',[game],true),/nie ma wśród strumieni/);
 assert.equal(audioSelectionMessage(true,game.target,[game],true),'');
 assert.match(audioSelectionMessage(true,game.target,[{...game,state:'idle_stream'}],true),/wstrzymany/);
 assert.match(audioSelectionMessage(true,game.target,[{...game,state:'ambiguous',ambiguous:true}],true),/kilka aktywnych/);
 assert.match(audioSelectionMessage(true,game.target,[{...game,state:'unidentified',ambiguous:true}],true),/tożsamości/);
});
