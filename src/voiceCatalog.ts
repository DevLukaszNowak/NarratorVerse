import type {SpeechEngine,Voice} from './ipc';

export const genderLabels={female:'Żeński',male:'Męski',neutral:'Neutralny',nonbinary:'Niebinarny',other:'Inny'};
type Gender=keyof typeof genderLabels;
const genderAliases:Record<string,Gender>={f:'female',m:'male','non-binary':'nonbinary','non_binary':'nonbinary'};
const languages=new Intl.DisplayNames('pl',{type:'language'});

export type VoiceRow={engine:SpeechEngine;voice:Voice;language:string;gender:Gender|''};

export function languageLabel(code:string){
 return languages.of(code)||code;
}

export function voiceCatalog(engines:SpeechEngine[]):VoiceRow[]{
 return engines.flatMap(engine=>engine.voices.map(voice=>{
  const code=(voice.language||'').trim().toLowerCase().split(/[-_]/)[0];
  const rawGender=(voice.gender||'').trim().toLowerCase();
  const gender=Object.hasOwn(genderAliases,rawGender)?genderAliases[rawGender]:rawGender;
  return {engine,voice,language:/^[a-z]{2,3}$/.test(code)&&code!=='und'?code:'',gender:Object.hasOwn(genderLabels,gender)?gender as Gender:''};
 }));
}

function searchName(value:string){
 return value.toLocaleLowerCase('pl').normalize('NFD').replace(/\p{M}/gu,'').replace(/ł/g,'l');
}

export function filterVoices(rows:VoiceRow[],query:string,engineId:string|null,language:string,gender:string){
 const name=searchName(query.trim());
 return rows.filter(row=>(engineId===null||row.engine.id===engineId)
  &&(!language||row.language===language)&&(!gender||row.gender===gender)
  &&(!name||searchName(row.voice.name).includes(name)));
}
