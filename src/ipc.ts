import { invoke } from '@tauri-apps/api/core';
export type Settings = Record<string, any>;
export type Rect = {x:number; y:number; width:number; height:number};
export type Profile = {id:string; name:string; settings:Settings; ocr:{mode:string}};
export type Voice = {voice_id:string; name:string; installed:boolean; custom?:boolean; language?:string; gender?:string};
export type ChatterboxDevice = 'gpu'|'gpu-paced'|'hybrid'|'cpu';
export type ChatterboxPerformance = 'quality'|'economy'|'economy-fast';
export type SpeechEngine = {id:string; name:string; description:string; voices:Voice[]; voice_key:string; default_voice:string; ready:boolean; component?:string; message?:string; clone_available?:boolean; clone_component?:string; device_mode?:ChatterboxDevice; performance_mode?:ChatterboxPerformance};
export type VoiceMatchBase='auto'|'male'|'female';
export type VoiceCloneJob = {
    id:string;
    state:'running'|'cancelling'|'done'|'error'|'cancelled';
    stage:'choosing'|'preparing'|'selecting'|'calibrating'|'fitting'|'tempo'|'saving';
    done:number;
    total:number;
    error:string;
    voice_id?:string|null;
};
export type Profiles = {selected:string; profiles:Profile[]; voices:Voice[]; engines?:SpeechEngine[]; asr_options?:Settings; asr_components?:string[]; paths:Record<string,string>};
export type Component = {component_id:string; name:string; state:string; download_size_bytes:number|null; installed_size_bytes:number|null; attribution:string; license_id:string; message:string; managed:boolean; installable:boolean; origin:string; version:string; verified:boolean; installed:boolean; summary?:string; requires?:string[]};
export function rpc<T=any>(method:string, params:Record<string,unknown>={}):Promise<T> {
    return invoke<T>('rpc', {method,params});
}
