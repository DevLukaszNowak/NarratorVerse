import type {ChatterboxPerformance,Settings,SpeechEngine} from './ipc';

export const chatterboxId='chatterbox-mtl-v3-vulkan';
export const pocketId='pocket';
export const supertonicId='supertonic3-cpu';
export const defaultVoice:Settings={tts_provider_id:'',voice_id:'voidek-pl-e991',chatterbox_voice_id:'builtin',supertonic_voice_id:'M5-02',pocket_voice_id:'',speech_rate:1,volume:.85};
export const translationHint='Zrównoważony rozważa do czterech wersji w każdym kroku. Szybki wybiera jedną.';

export function voiceSelection(engines:SpeechEngine[], values:Settings){
 const engine=engines.find(item=>item.id===values.tts_provider_id)||engines[0];
 const voice=engine&&(values[engine.voice_key]||engine.default_voice);
 return {engine,voice,ready:!!engine?.ready&&!!engine.voices.find(item=>item.voice_id===voice)?.installed};
}

export const chatterboxPerformances=[
 {value:'economy-fast',label:'Szybkość',hint:'Odczyt wymaga mniej obliczeń. Brzmienie może się różnić.'},
 {value:'quality',label:'Jakość',hint:'Synteza zachowuje pełną jakość Chatterboxa.'}
] as const;
export type ChatterboxGuiMode=typeof chatterboxPerformances[number]['value'];

export function chatterboxGuiMode(mode:ChatterboxPerformance|undefined):ChatterboxGuiMode{
 return mode==='economy'||mode==='economy-fast'?'economy-fast':'quality';
}

export function chatterboxModeLabel(mode:ChatterboxPerformance|undefined){
 return chatterboxPerformances.find(item=>item.value===chatterboxGuiMode(mode))?.label;
}
export function engineLabel(engines:SpeechEngine[],id:string|undefined){
 const engine=engines.find(item=>item.id===(id||''))||engines[0];
 return engine?engine.name.replace(/\s*\([^)]*\)\s*$/,''):'Piper';
}
