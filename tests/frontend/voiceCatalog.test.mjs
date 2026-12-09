import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import ts from 'typescript';

const source=await readFile(new URL('../../src/voiceCatalog.ts',import.meta.url),'utf8');
const {voiceCatalog,filterVoices}=await import('data:text/javascript;base64,'+Buffer.from(
 ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
).toString('base64'));

const engines=[
 {id:'',voices:[{voice_id:'a',name:'Łucja PL',language:'pl_PL',gender:'Female'},
  {voice_id:'b',name:'Łucja EN',language:'en-US',gender:'female'},
  {voice_id:'c',name:'Łucja bez opisu'}]},
 {id:'supertonic3-cpu',voices:[{voice_id:'a',name:'Łucja obca',language:'pl',gender:'F'},
  {voice_id:'d',name:'Adam',language:'pl',gender:'male'}]},
];

test('voice search combines case-insensitive name, engine (including Piper), language and gender',()=>{
 const rows=voiceCatalog(engines);
 const result=filterVoices(rows,'  LUCJA  ','','pl','female');
 assert.deepEqual(result.map(row=>row.voice.name),['Łucja PL']);
 assert.deepEqual(filterVoices(rows,'Adam',null,'en','').map(row=>row.voice.name),[]);
});

test('clearing filters restores all voices including those without metadata',()=>{
 const rows=voiceCatalog(engines);
 assert.equal(filterVoices(rows,'',null,'','female').length,3);
 assert.deepEqual(filterVoices(rows,'',null,'','').map(row=>row.voice.name),
  ['Łucja PL','Łucja EN','Łucja bez opisu','Łucja obca','Adam']);
});
