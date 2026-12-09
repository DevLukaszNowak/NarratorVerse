<script lang="ts">
 import {onMount,tick} from 'svelte';
 import {listen} from '@tauri-apps/api/event';
 import {rpc,type Profiles,type Component,type Rect,type Settings,type SpeechEngine,type Voice,type VoiceCloneJob,type VoiceMatchBase} from './ipc';
 import VoiceControls from './VoiceControls.svelte';
 import {chatterboxGuiMode,chatterboxId,chatterboxPerformances,defaultVoice,engineLabel,supertonicId,translationHint,voiceSelection,type ChatterboxGuiMode} from './voiceSettings';
 import {labels as t} from './i18n';
 import {ui as u} from './ui';
 import {audioBalanceLabels as b,audioSelectionMessage,type AudioTarget} from './audioBalance';
 import {createDraft,receiveProfile,editDraft,editOcr,isDirty,savePayload,savedMatches,type Draft} from './profileDraft';
 import logo from '../data/icons/64x64.png';
 import {version} from '../package.json';
 import RegionEditor from './RegionEditor.svelte';
 import Icon from './Icon.svelte';
 import AsrPanel from './AsrPanel.svelte';
 import AudioBalancePanel from './AudioBalancePanel.svelte';
 import {getCurrentWebview} from '@tauri-apps/api/webview';
 import VoiceLibrary from './VoiceLibrary.svelte';
 import ComponentLibrary from './ComponentLibrary.svelte';
 import {asrStates} from './asrPanel';

 type Tab='start'|'ocr'|'asr'|'quick'|'voices'|'models'|'settings';
 type SettingsSection='profiles'|'translation'|'performance'|'interface';
 const tabs:{id:Tab;label:string;icon:string}[]=[
  {id:'start',label:'Start',icon:'home'},{id:'ocr',label:'OCR',icon:'scan'},{id:'asr',label:'ASR',icon:'audio'},
  {id:'quick',label:'Szybki odczyt',icon:'text'},{id:'voices',label:'Głosy',icon:'voice'},
  {id:'models',label:'Modele',icon:'components'},{id:'settings',label:'Ustawienia',icon:'sliders'}
 ];
 const settingsSections:{id:SettingsSection;label:string}[]=[
  {id:'profiles',label:'Profile'},{id:'translation',label:'Tłumaczenie'},{id:'performance',label:'Wydajność'},{id:'interface',label:'Interfejs'}
 ];
 const uiScales=[{value:'auto',label:'Automatycznie'},...[.9,1,1.1,1.25,1.5,1.75,2].map(item=>({value:String(item),label:Math.round(item*100)+'%'}))];
 const screenHeight=window.screen?.height||0;
 let uiScale=storedScale(),appliedScale=1;
 $: effectiveScale=uiScale==='auto'?autoScale():Number(uiScale)||1;
 $: void applyScale(effectiveScale);
 const ocrEngines:Record<string,string>={'':'Tesseract · automatycznie','tesseract-fast-eng':'Tesseract','rapidocr-local':'RapidOCR'};
 const subtitleLanguages:Record<string,string>={english_to_polish:t.english,spanish_to_polish:t.spanish,polish:t.polish};
 const asrPresets:Record<string,string>={early:'Wcześniejszy podział',quick:'Szybsza reakcja',context:'Dłuższy kontekst'};
 let tab:Tab='start',settingsSection:SettingsSection='profiles',asrMounted=false,voiceEngine:string|null=null;
 $: if(tab==='asr')asrMounted=true;
 let asr:any={state:'idle',rows:[]};
 let profiles:Profiles|null=null,session:any=null,components:Component[]=[];
 let error='',notice='',pending=0,ready=false;
 let editorImage='',editor=false,download:any=null;
 let profileDialog:''|'create'|'rename'='',profileName='';
 let voiceImportDialog=false,voiceImporting=false,voiceName='',voiceRights=false,voiceImportEngine=chatterboxId;
 let voiceMatchBase:VoiceMatchBase='auto';
 let voiceMatchDialog:HTMLDialogElement;
 let voiceMatchName='',voiceMatchRights=false,voiceMatchTranscript='',voiceMatchId='';
 let voiceMatchStarting=false,voiceMatchCancelling=false,voiceMatchPreviewing=false,voiceMatchExporting=false;
 let voiceMatchError='',voiceMatchNotice='';
 let confirmAction:(()=>void)|null=null,confirmText='';
 let form:Draft|null=null;
 let quick:any={state:'idle',options:{...defaultVoice}};
 let quickText=localStorage.getItem('quick-text')??u.example;
 let quickOptions:Settings={...defaultVoice};
 let quickDirty=false;
 let audioTargets:AudioTarget[]=[],audioLoading=false,audioLoaded=false,audioError='';
 $: profile=profiles?.profiles.find(p=>p.id===profiles?.selected);
 $: if(profile)form=receiveProfile(form,profile);
 $: draft=form?.values||{};
 $: subtitleLanguage=subtitleLanguages[draft.subtitle_language_mode||'english_to_polish'];
 $: missingSpanishOcr=draft.subtitle_language_mode==='spanish_to_polish'&&components.length>0&&
   (draft.ocr_provider_id!=='rapidocr-local'&&!components.some(c=>c.component_id==='ocr.spanish-local'&&c.installed));
 $: missingSpanishTranslation=draft.subtitle_language_mode==='spanish_to_polish'&&components.length>0&&
   ['translation.opus-es-en','translation.opus-en-pl'].some(id=>!components.some(c=>c.component_id===id&&c.installed));
 $: dirty=!!form&&isDirty(form);
 $: active=!!session?.active;
 $: snap=session?.snapshot||{};
 $: if(draft.audio_balance_enabled&&!audioLoaded&&!audioLoading&&!audioError)void refreshAudio();
 $: balanceLive=!!session?.reading||asrBusy;
 $: liveState=balanceLive?snap.audio_balance?.state||'':'';
 $: balanceDirty=!!form&&form.edited.some(key=>key.startsWith('audio_balance'));
 $: balanceMessage=draft.audio_balance_enabled
   ? (balanceLive&&snap.audio_balance?.state&&snap.audio_balance.state!=='off'
       ? snap.audio_balance.message||''
       : audioSelectionMessage(true,draft.audio_balance_target||'',audioTargets,audioLoaded))
   : '';
 $: busy=pending>0;
 $: quickBusy=['synthesizing','playing','stopping'].includes(quick.state);
 $: sessionState=session?.ui_state||'empty';
 $: engines=profiles?.engines||[];
 $: ocrVoice=voiceSelection(engines,draft);
 $: quickVoice=voiceSelection(engines,quickOptions);
 $: piperSelected=!ocrVoice.engine?.id;
 $: asrBusy=!['idle','stopped','error'].includes(asr.state);
 $: chatterbox=engines.find(item=>item.id===chatterboxId);
 $: chatterboxPerformance=chatterboxGuiMode(chatterbox?.performance_mode);
 $: asrOptions=profiles?.asr_options||{};
 $: returnTarget=active&&tab!=='ocr'?{tab:'ocr' as Tab,label:'Wróć do sesji OCR'}
   :asrBusy&&tab!=='asr'?{tab:'asr' as Tab,label:'Wróć do sesji ASR'}
   :quickBusy&&tab!=='quick'?{tab:'quick' as Tab,label:'Wróć do Szybkiego odczytu'}:null;
 $: locked=active||busy||!!session?.voice_job;
 $: voiceOptionsBlocked=active||quickBusy||!!session?.component_job||!!session?.components_refreshing
   ||!['idle','stopped','error'].includes(asr.state);
 $: voiceMatchJob=voiceMatchId&&session?.voice_clone?.id===voiceMatchId
   ? session.voice_clone as VoiceCloneJob : null;
 $: voiceMatchRunning=voiceMatchStarting||!!voiceMatchId&&(!voiceMatchJob||['running','cancelling'].includes(voiceMatchJob.state));
 $: voiceMatchPreviewActive=voiceMatchPreviewing||!!session?.voice_preview_job;
 const voiceMatchStages:Record<VoiceCloneJob['stage'],string>={
   choosing:'Wybieranie nagrania',preparing:'Przygotowywanie nagrania',selecting:'Wybieranie stylu bazowego',
   calibrating:'Kalibracja',fitting:'Dopasowywanie barwy',tempo:'Dopasowywanie tempa',saving:'Zapisywanie głosu'
 };
 const numberFields=[['capture_sampling_hz','sampling',1,10,.5],['visual_change_threshold','threshold',.001,1,.001],['stabilization_ms','stabilization',50,3000,10],['ocr_min_confidence','confidence',0,1,.01],['duplicate_cooldown_ms','cooldown',250,60000,50]] as const;

 async function action(method:string,params:Record<string,unknown>={},blocking=true) {
   error='';notice='';if(blocking)pending++;
   try {
     const result=await rpc(method,params);
     if(method==='voice_import')notice=result==null?'':'Głos został zaimportowany.';
     if(method==='component'&&params.action==='verify')notice=result[0]?u.verifyOK:u.verifyFailed+': '+result[1];
     return result;
   } catch(e){error=String(e);return undefined;}
   finally{if(blocking)pending--;}
 }
 function applyStatus(data:any){profiles=data.profiles;components=data.components;session=data.session;receiveQuick(data.quick_read);if(data.asr)asr=data.asr;ready=true;}
 async function load(){const data=await action('status',{},false);if(data)applyStatus(data);}
 async function go(next:Tab,target=''){
   tab=next;await tick();
   const element=target?document.getElementById(target):null;
   if(element)element.scrollIntoView({block:'start'});else window.scrollTo(0,0);
 }
 function openComponent(component:string){void go('models','component-'+component);}
 function openSettings(section:SettingsSection){settingsSection=section;void go('settings');}
 function storedScale(){try{return localStorage.getItem('ui-scale')||'auto';}catch{return 'auto';}}
 function autoScale(){return screenHeight>=2000?1.5:screenHeight>=1400?1.1:1;}
 async function applyScale(scale:number){
  if(scale===appliedScale)return;
  appliedScale=scale;
  try{await getCurrentWebview().setZoom(scale);}catch{}
 }
 function changeScale(value:string){uiScale=value;try{localStorage.setItem('ui-scale',value);}catch{}}
 function openVoices(engine:string){voiceEngine=engine;void go('voices');}
 function openPerformance(){openSettings('performance');}
 function previewLibraryVoice(engine:SpeechEngine,voice:Voice){
   void action('voice_preview',{mode:'quick',options:{...defaultVoice,tts_provider_id:engine.id,[engine.voice_key]:voice.voice_id}});
 }
 function runComponent(c:Component,kind:'install'|'repair'|'verify'|'remove'){
   if(kind==='remove')confirm(c.component_id==='tts.pocket'?'Wyłączyć Pocket TTS? Zaimportowane głosy zostaną zachowane.':t.deleteConfirm,()=>void action('component',{component:c.component_id,action:'remove'}));
   else void action('component',{component:c.component_id,action:kind});
 }
 function formatRate(value:unknown){
   return Number(value??1).toLocaleString('pl-PL',{minimumFractionDigits:2,maximumFractionDigits:2})+'×';
 }
 function importVoice(engine:string){
   if(engine!==chatterboxId&&engine!=='pocket'){void action('voice_import',{engine});return;}
   voiceImportEngine=engine;
   voiceName='';voiceRights=false;voiceImportDialog=true;
 }
 async function submitVoiceImport(){
   const name=voiceName.trim();
   if(!name||!voiceRights||busy)return;
   voiceImportDialog=false;voiceImporting=true;
   try{await action('voice_import',{engine:voiceImportEngine,name,rights_confirmed:voiceRights});}
   finally{voiceImporting=false;}
 }
 function changeChatterboxPerformance(mode:ChatterboxGuiMode){
   if(!locked&&!voiceOptionsBlocked)void action('chatterbox_performance',{mode});
 }
 function openVoiceMatch(){
   voiceMatchName='';voiceMatchRights=false;voiceMatchTranscript='';voiceMatchBase='auto';
   resetVoiceMatch();
   voiceMatchDialog.showModal();
 }
 function resetVoiceMatch(){voiceMatchId='';voiceMatchError='';voiceMatchNotice='';}
 async function voiceMatchAction<T>(method:string,params:Record<string,unknown>={}){
   voiceMatchError='';voiceMatchNotice='';
   try{return await rpc<T>(method,params);}
   catch(e){voiceMatchError=String(e);return undefined;}
 }
 async function startVoiceMatch(){
   const name=voiceMatchName.trim();
   if(!name||!voiceMatchRights||voiceMatchRunning||voiceOptionsBlocked||locked)return;
   voiceMatchStarting=true;
   try{
     voiceMatchId=await voiceMatchAction<string>('voice_clone_start',{
       name,rights_confirmed:voiceMatchRights,transcript:voiceMatchTranscript.trim(),base:voiceMatchBase
     })||'';
   }finally{voiceMatchStarting=false;}
 }
 async function cancelVoiceMatch(){
   if(voiceMatchJob?.state!=='running'||voiceMatchJob.stage==='saving'||voiceMatchCancelling)return;
   voiceMatchCancelling=true;
   try{await voiceMatchAction('voice_clone_cancel',{id:voiceMatchJob.id});}
   finally{voiceMatchCancelling=false;}
 }
 async function previewVoiceMatch(){
   const voiceId=voiceMatchJob?.voice_id;
   if(voiceMatchJob?.state!=='done'||!voiceId||voiceMatchPreviewActive||voiceMatchExporting||locked)return;
   voiceMatchPreviewing=true;
   try{
     await voiceMatchAction('voice_preview',{mode:'quick',options:{
       ...defaultVoice,tts_provider_id:supertonicId,supertonic_voice_id:voiceId
     }});
   }finally{voiceMatchPreviewing=false;}
 }
 async function exportVoiceMatch(){
   if(voiceMatchJob?.state!=='done'||voiceMatchPreviewActive||voiceMatchExporting||locked)return;
   voiceMatchExporting=true;
   try{
     if(await voiceMatchAction<boolean>('voice_clone_export',{id:voiceMatchJob.id})){
       voiceMatchNotice='Styl głosu został wyeksportowany.';
     }
   }finally{voiceMatchExporting=false;}
 }
 function closeVoiceMatch(){
   if(voiceMatchRunning||voiceMatchExporting)return;
   if(voiceMatchPreviewActive)stopVoicePreview();
   voiceMatchDialog.close();
 }
 function removeVoice(engine:string,voice:Voice){
   confirm('Usunąć własny głos „'+voice.name+'”?',()=>void action('voice_remove',{engine,id:voice.voice_id}));
 }
 function previewVoice(mode:string,options?:Settings){void action('voice_preview',{mode,options});}
 function stopVoicePreview(){void action('voice_preview_stop',{},false);}
 function confirm(message:string,fn:()=>void){confirmText=message;confirmAction=fn;}
 function edit(key:string,value:unknown){if(form){form=editDraft(form,key,value);notice='';}}
 function discard(){if(profile)form=createDraft(profile);notice='';}
 async function saveDraft(){
   if(!form||!isDirty(form)||active||pending>0)return;
   const submitted=form;
   error='';notice='';pending++;
   try{
     await rpc('settings',savePayload(submitted));
     const data=await rpc('status');
     const saved=data.profiles.profiles.find((item:any)=>item.id===submitted.profileId);
     if(!saved||data.profiles.selected!==submitted.profileId||!savedMatches(submitted,saved))throw new Error(u.saveFailed);
     applyStatus(data);form=createDraft(saved);notice=t.saved;
   }catch(e){error=String(e);}
   finally{pending--;}
 }
 async function profileAction(method:string,params:Record<string,unknown>={}):Promise<boolean>{
   if(form&&isDirty(form)){confirm(u.unsaved+'. '+u.discard+'?',()=>{discard();void profileAction(method,params);});return false;}
   const result=await action(method,params);
   if(result===undefined)return false;
   const data=await action('status',{},false);
   if(!data)return false;
   applyStatus(data);return true;
 }
 async function submitProfile(){
   const method=profileDialog==='create'?'profile_create':'profile_rename';
   // Close first: an unsaved-change confirmation must not leave two dialogs stacked.
   profileDialog='';await profileAction(method,{name:profileName});
 }
 async function resetSection(section:string){
   if(form&&isDirty(form)){confirm(u.unsaved+'. '+u.discard+'?',()=>{discard();void resetSection(section);});return;}
   confirm(section==='profile'?t.profileReset:t.sectionReset,()=>void resetNow(section));
 }
 async function resetNow(section:string){
   if(await action('reset',{section})){
     const data=await action('status',{},false);
     if(data){applyStatus(data);notice=t.saved;}
   }
 }
 async function refreshAudio(){
   if(audioLoading)return;audioLoading=true;audioError='';
   try{audioTargets=await rpc<typeof audioTargets>('audio_targets');audioLoaded=true;}
   catch(e){audioTargets=[];audioLoaded=false;audioError=String(e);}
   finally{audioLoading=false;}
 }
 function receiveQuick(data:any){if(!data)return;quick=data;if(!quickDirty)quickOptions={...data.options};}
 async function saveQuick(){quickDirty=true;const result=await action('quick_settings',{values:quickOptions});quickDirty=false;if(result)receiveQuick(result);}
 function changeQuick(key:string,value:unknown,commit:boolean){quickOptions={...quickOptions,[key]:value};if(commit)void saveQuick();}
 async function readQuick(){quickDirty=true;const result=await action('quick_read',{text:quickText,options:quickOptions});if(result){quickDirty=false;receiveQuick(result);}else quickDirty=false;}
 async function applyQuickToProfile(){
   if(!form)return;
   for(const key of ['tts_provider_id','voice_id','chatterbox_voice_id','supertonic_voice_id','pocket_voice_id','speech_rate','volume'] as const)form=editDraft(form,key,quickOptions[key]);
   await saveDraft();
 }
 async function primary(){
   if(sessionState==='reading')await action('pause');
   else if(dirty){error='Zapisz lub odrzuć zmiany profilu przed rozpoczęciem sesji.';}
   else if(!active||sessionState==='failed')await action('start');
   else if(session?.has_frame&&!session.region_confirmed)await action('preview');
   else if(session?.has_frame)await action('read');
 }
 async function saveRegion(rect:Rect){if(await action('region',{rect})){editor=false;notice='Obszar napisów zapisany.';}}
 onMount(()=>{
   let unlisten:(()=>void)|undefined,disposed=false;
   void listen<any>('backend',({payload})=>{
     const d=payload.data;
     if(payload.event==='ready'){ready=true;void load();}
     else if(payload.event==='session'){session=d;if(!d.active){editor=false;editorImage='';}}
     else if(payload.event==='profiles')profiles=d;
     else if(payload.event==='components')components=d;
     else if(payload.event==='quick_read')receiveQuick(d);
      else if(payload.event==='asr')asr=d;
     else if(payload.event==='preview'){editorImage=d.imageUrl;editor=true;}
     else if(payload.event==='download')download=d;
     else if(payload.event==='error'||payload.event==='crashed'){
       error=d.message;
       if(voiceMatchDialog?.open)voiceMatchError=d.message;
       if(payload.event==='crashed'){ready=false;voiceMatchId='';}
     }
   }).then(fn=>{if(disposed)fn();else{unlisten=fn;void load();}}).catch(e=>{error=String(e);});
   return ()=>{disposed=true;unlisten?.();};
 });
</script>

<header class="top">
 <div class="top-inner">
  <div class="title-row">
   <div class="brand"><img class="brand-logo" src={logo} alt="" width="28" height="28"/><strong>NarratorVerse</strong><span class="version">{version}</span></div>
   <div class="title-actions">
    {#if returnTarget}{@const target=returnTarget}<button type="button" class="link" on:click={()=>void go(target.tab)}><Icon name="arrow" size={16}/>{target.label}</button>{/if}
    {#if profiles&&profile}
     <label class="profile-label">{t.profile}<select value={profiles.selected} disabled={busy||quickBusy||asrBusy} on:change={e=>{const select=e.currentTarget;const id=select.value;select.value=profiles?.selected||'';void profileAction('profile_select',{id});}}>{#each profiles.profiles as p (p.id)}<option value={p.id}>{p.name}</option>{/each}</select></label>
    {/if}
   </div>
  </div>
  <nav aria-label="Nawigacja główna">
   {#each tabs as item (item.id)}
    <button type="button" aria-current={tab===item.id?'page':undefined} on:click={()=>void go(item.id)}><Icon name={item.icon} size={17}/>{item.label}</button>
   {/each}
  </nav>
 </div>
</header>
<main class="workspace">
 {#if error}<div class="alert error" role="alert"><strong>{t.error}</strong><span>{error}</span><button class="icon-button" aria-label={t.close} on:click={()=>error=''}><Icon name="close"/></button></div>{/if}
 {#if notice}<div class="alert" role="status"><Icon name="check"/><span>{notice}</span><button class="icon-button" aria-label={t.close} on:click={()=>notice=''}><Icon name="close"/></button></div>{/if}
 {#if voiceImporting}<p class="notice" role="status">Trwa przygotowywanie głosu {voiceImportEngine==='pocket'?'Pocket TTS':'Chatterbox'} z nagrania WAV. Przy pierwszym użyciu ładowanie modelu może potrwać kilka minut.</p>{/if}
 {#if dirty&&profile}<div class="panel save-bar" role="region" aria-label="Zapis ustawień profilu"><strong>{u.unsaved} · {profile.name}</strong><button disabled={busy} on:click={discard}><Icon name="close"/>{u.discard}</button><button class="primary" disabled={active||busy||asrBusy} on:click={saveDraft}><Icon name="save"/>{u.saveChanges}</button></div>{/if}
 {#if !ready}
  <section class="panel stack"><p>{u.backendDown}</p><div class="actions"><button on:click={load}><Icon name="refresh"/>{t.refresh}</button></div></section>
 {:else}
  {#if asrMounted}
   <section class="screen" hidden={tab!=='asr'} aria-labelledby="asr-heading">
    <header class="page-head"><div><h1 id="asr-heading">Lektor z dźwięku</h1><p class="hint">Tłumaczy mowę z wybranej gry lub filmu i czyta ją po polsku.</p></div></header>
    <AsrPanel bind:state={asr} options={profiles?.asr_options||defaultVoice} {engines} {components}
     requiredComponents={profiles?.asr_components||[]} {openComponent} {importVoice} {removeVoice} {openVoices} {openPerformance}
     preview={opts=>previewVoice('asr',opts)} stopPreview={stopVoicePreview} previewing={session?.voice_preview_job}
     blocked={active||quickBusy||!!session?.component_job||!!session?.voice_job} balanceMessage={snap.audio_balance?.message||''} unsavedBalance={balanceDirty}>
     <svelte:fragment slot="side">{#if form}<AudioBalancePanel id="asr-balance" values={draft} locked={locked||asrBusy} lockedHint={asrBusy?'Zatrzymaj ASR, aby zmienić przyciszanie. Zmiany obowiązują od następnego uruchomienia.':''} targets={audioTargets} loading={audioLoading} loaded={audioLoaded} loadError={audioError} refreshBlocked={busy} message={balanceMessage} {liveState} {edit} refresh={()=>void refreshAudio()} reset={()=>void resetSection('audio')}/>{/if}</svelte:fragment>
    </AsrPanel>
   </section>
  {/if}
  {#if tab==='start'}
   <section class="screen start-screen" aria-labelledby="start-heading">
    <header class="page-head"><h1 id="start-heading">Wybierz tryb pracy</h1></header>
    <div class="mode-cards">
     <article class="panel mode">
      <Icon name="scan" size={23}/>
      <h2>Lektor napisów</h2><p class="hint">Czyta i tłumaczy napisy z okna lub ekranu.</p>
      {#if active}<p class="status live">{u[sessionState]||sessionState}</p>{/if}
      <button class="primary" on:click={()=>void go('ocr')}>Otwórz OCR<Icon name="arrow"/></button>
     </article>
     <article class="panel mode">
      <Icon name="audio" size={23}/>
      <h2>Lektor z dźwięku</h2><p class="hint">Rozpoznaje mowę z filmu, gry lub transmisji.</p>
      {#if asrBusy}<p class="status live">{asrStates[asr.state]||asr.state}</p>{/if}
      <button class="primary" on:click={()=>void go('asr')}>Otwórz ASR<Icon name="arrow"/></button>
     </article>
     <article class="panel mode">
      <Icon name="text" size={23}/>
      <h2>Szybki odczyt</h2><p class="hint">Czyta polski tekst wpisany lub wklejony.</p>
      {#if quickBusy}<p class="status live">{u[quick.state]||quick.state}</p>{/if}
      <button class="primary" on:click={()=>void go('quick')}>Otwórz edytor<Icon name="arrow"/></button>
     </article>
    </div>
    {#if profile}
     <section class="panel" aria-labelledby="start-profile-heading">
      <div class="panel-head"><h2 id="start-profile-heading">Konfiguracja profilu {profile.name}</h2><button class="link" on:click={()=>openSettings('profiles')}>Zarządzaj profilami</button></div>
      <dl class="profile-lines">
       <div><dt>OCR</dt><dd>{ocrEngines[draft.ocr_provider_id||'']||draft.ocr_provider_id} · {subtitleLanguage} · {engineLabel(engines,draft.tts_provider_id)}</dd><dd><button class="link" on:click={()=>void go('ocr','recognition')}>Ustawienia OCR</button></dd></div>
       <div><dt>ASR</dt><dd>{asrOptions.asr_engine==='parakeet'?'Parakeet v3':'Whisper Small'} · {asrOptions.source_language==='es'?t.spanish:t.english} · {asrPresets[asrOptions.preset||'quick']||asrOptions.preset} · {asrOptions.tts_enabled===false?'Lektor wyłączony':engineLabel(engines,asrOptions.tts_provider_id)}</dd><dd><button class="link" on:click={()=>void go('asr','asr-options')}>Ustawienia ASR</button></dd></div>
       <div><dt>Szybki odczyt</dt><dd>{engineLabel(engines,quickOptions.tts_provider_id)} · {formatRate(quickOptions.speech_rate)} · Ustawienia niezależne od profilu</dd><dd><button class="link" on:click={()=>void go('quick','quick-voice')}>Głos odczytu</button></dd></div>
      </dl>
     </section>
    {/if}
   </section>
  {:else if tab==='ocr'&&profile&&form}
   <section class="screen" aria-labelledby="ocr-heading">
    <header class="page-head"><div><h1 id="ocr-heading">Lektor napisów</h1><p class="hint">Napisy z gry czytane po polsku.</p></div><button class="ghost" on:click={()=>void go('ocr','ocr-balance')}>Balans dźwięku</button></header>
    <section class="panel" aria-labelledby="ocr-session-heading">
     <div class="session">
      <div class="session-state"><h2 id="ocr-session-heading">Sesja OCR</h2><p class="status" class:live={sessionState==='reading'} class:warn={sessionState==='failed'} role="status">{u[sessionState]||sessionState}</p></div>
      <div class="actions"><button class="primary" disabled={busy||quickBusy||!!session?.voice_job||(!active&&!ocrVoice.ready)||(dirty&&sessionState!=='reading')||(active&&!session?.has_frame&&sessionState!=='failed')} on:click={primary}><Icon name={sessionState==='reading'?'pause':!active||sessionState==='failed'?'monitor':!session?.has_frame?'refresh':!session.region_confirmed?'region':'play'}/>{sessionState==='reading'?t.pause:!active||sessionState==='failed'?u.chooseSource:!session?.has_frame?u.starting:!session.region_confirmed?u.confirmRegion:sessionState==='paused'?u.resume:t.read}</button>{#if active}<button disabled={busy} on:click={()=>void action('stop')}><Icon name="stop"/>{t.stop}</button>{/if}</div>
     </div>
     {#if snap.accepted_to_first_pcm_ms!=null}
      <details><summary>Pomiary odczytu ostatniej kwestii</summary>
       <dl class="voice-facts">
        <div><dt>Od przyjęcia do pierwszego PCM</dt><dd>{Math.round(snap.accepted_to_first_pcm_ms)} ms</dd></div>
        {#if snap.synthesis_total_ms!=null}<div><dt>Całkowity czas syntezy</dt><dd>{Math.round(snap.synthesis_total_ms)} ms</dd></div>{/if}
        {#if snap.stream_gap_count!=null}<div><dt>Przerwy w odtwarzaniu</dt><dd>{snap.stream_gap_count} · {Math.round(snap.stream_gap_ms||0)} ms</dd></div>{/if}
       </dl>
      </details>
     {/if}
     {#if quickBusy}<div class="between notice"><p>{u.quickConflict}</p><button on:click={()=>void action('quick_stop')}><Icon name="stop"/>{u.stopQuick}</button></div>{/if}
     {#if dirty}<p class="hint">Zapisz lub odrzuć zmiany profilu, zanim rozpoczniesz sesję.</p>{/if}
     {#if snap.message&&sessionState==='failed'}<p class="hint">{snap.message}</p>{/if}
     {#if session?.reading&&balanceMessage}<p class="hint" role="status">{balanceMessage} <button class="link" on:click={()=>void go('ocr','ocr-balance')}>Ustawienia przyciszania</button></p>{/if}
    </section>
    <div class="ocr-layout">
     <div class="side">
      <section class="panel stack" aria-labelledby="ocr-source-heading">
       <div class="between"><h2 id="ocr-source-heading">{t.source}</h2><span class="status" class:live={session?.has_frame}>{session?.has_frame?(session.source==='monitor'?t.monitor:t.window):'Brak źródła'}</span></div>
       <div class="fields">
        <label>Rodzaj źródła<select value={draft.capture_source} disabled={locked||quickBusy} on:change={e=>edit('capture_source',e.currentTarget.value)}><option value="window">{t.window}</option><option value="monitor">{t.monitor}</option></select></label>
        {#if active}<div class="actions field-action"><button disabled={busy||quickBusy||dirty} on:click={()=>void action('change_source')}><Icon name="refresh"/>{t.change}</button></div>{/if}
       </div>
       <p class="hint">{t.sourceHint}</p>
       {#if editorImage&&session?.has_frame}
        <div class="region-thumbnail"><img src={editorImage} alt={t.region}/><div class="thumbnail-selection" style:left={`${profile.settings.subtitle_region.x*100}%`} style:top={`${profile.settings.subtitle_region.y*100}%`} style:width={`${profile.settings.subtitle_region.width*100}%`} style:height={`${profile.settings.subtitle_region.height*100}%`}></div></div>
       {:else}
        <div class="preview-empty"><Icon name="region" size={28}/><p class="hint">{u.regionEmpty}</p></div>
       {/if}
       <div class="between"><p class="hint">{session?.has_frame?(session.region_confirmed?u.regionReady:u.selectSaved):'Obszar napisów pozostaje częścią profilu.'}</p><button disabled={!session?.has_frame||busy||dirty} on:click={()=>void action('preview')}><Icon name="region"/>{u.selectRegion}</button></div>
      </section>
      {#if form}<AudioBalancePanel id="ocr-balance" values={draft} {locked} lockedHint={active?u.stopToEdit:''} targets={audioTargets} loading={audioLoading} loaded={audioLoaded} loadError={audioError} refreshBlocked={busy} message={balanceMessage} {liveState} showNormalize={piperSelected} {edit} refresh={()=>void refreshAudio()} reset={()=>void resetSection('audio')}/>{/if}
     </div>
     <div class="side">
      <section class="panel stack" id="recognition" aria-label={t.recognition}>
       <h2>{t.recognition}</h2>
       <p class="hint">{u.recognitionHint}</p>
       <div class="fields">
        <label>{t.engine}<select value={draft.ocr_provider_id} disabled={locked} on:change={e=>edit('ocr_provider_id',e.currentTarget.value)}><option value="">Tesseract · automatycznie</option><option value="tesseract-fast-eng">Tesseract</option><option value="rapidocr-local">RapidOCR</option></select></label>
        <label>{t.language}<select value={draft.subtitle_language_mode} disabled={locked} on:change={e=>edit('subtitle_language_mode',e.currentTarget.value)}><option value="english_to_polish">{t.english}</option><option value="spanish_to_polish">{t.spanish}</option><option value="polish">{t.polish}</option></select></label>
        {#if draft.subtitle_language_mode!=='polish'}<label>{t.translationProfile}<select value={draft.translation_profile_id||'balanced'} disabled={locked} on:change={e=>edit('translation_profile_id',e.currentTarget.value)}><option value="balanced">{t.balanced}</option><option value="fast">{t.fast}</option></select></label>{/if}
       </div>
       {#if draft.subtitle_language_mode!=='polish'}<p class="hint">{translationHint}</p>{/if}
       {#if missingSpanishOcr}<p class="hint">Zainstaluj w Modelach hiszpański Tesseract albo wybierz RapidOCR.</p>{/if}
       {#if missingSpanishTranslation}<p class="hint">W Modelach zainstaluj Argos ES→EN i EN→PL.</p>{/if}
       <label class="check">
        <input type="checkbox" checked={draft.repeat_guard_enabled===true}
         disabled={locked} aria-describedby="repeat-guard-hint"
         on:change={e=>edit('repeat_guard_enabled',e.currentTarget.checked)}/>
        <span>Blokuj ponowny odczyt</span>
       </label>
       <p class="hint" id="repeat-guard-hint">Pomija tę samą kwestię, jeśli wróci w wybranym czasie od rozpoczęcia odczytu. Może też pominąć celowe powtórzenie dialogu.</p>
       {#if draft.repeat_guard_enabled===true}
        <label class="compact-field">Czas blokady: {(Number(draft.repeat_guard_ms??4500)/1000).toLocaleString('pl-PL')} s
         <input type="range" min="1" max="10" step="0.5" value={Number(draft.repeat_guard_ms??4500)/1000}
          disabled={locked} on:input={e=>edit('repeat_guard_ms',Math.round(e.currentTarget.valueAsNumber*1000))}/>
        </label>
       {/if}
       <details><summary>{u.advanced}</summary>
        <div class="stack">
         {#if draft.ocr_provider_id!=='rapidocr-local'}<label class="compact-field">{t.mode}<select value={form.ocrMode} disabled={locked} on:change={e=>{if(form)form=editOcr(form,e.currentTarget.value);}}><option value="automatic">{t.automatic}</option><option value="classic">{t.classic}</option></select></label>{:else}<p class="hint">{t.rapidHint}</p>{/if}
         <div class="fields">{#each numberFields as [key,label,min,max,step]}<label>{t[label]}<input type="number" {min} {max} {step} value={draft[key]} disabled={locked} on:input={e=>edit(key,Number(e.currentTarget.value))}/></label>{/each}</div>
         <div class="panel-foot"><button disabled={locked} on:click={()=>void resetSection('recognition')}><Icon name="reset"/>Przywróć ustawienia rozpoznawania</button></div>
        </div>
       </details>
      </section>
     </div>
     <section class="panel side ocr-voice" id="ocr-voice" aria-labelledby="ocr-voice-heading">
      <h2 id="ocr-voice-heading">Głos i czytanie</h2>
      <VoiceControls {engines} values={draft} showAdaptive effectiveRate={session?.reading?snap.effective_speech_rate:undefined} locked={locked||quickBusy||!!session?.component_job}
       previewBlocked={dirty||active} previewing={session?.voice_preview_job} change={(key,value)=>edit(key,value)}
       preview={()=>previewVoice('ocr')} stopPreview={stopVoicePreview} {importVoice} {removeVoice} {openComponent} {openVoiceMatch} {openVoices} {openPerformance} {voiceOptionsBlocked}/>
      <label class="check"><input type="checkbox" checked={draft.read_speaker_names} disabled={locked} on:change={e=>edit('read_speaker_names',e.currentTarget.checked)}/><span>{t.speaker}</span></label><p class="hint">{u.speakerHint}</p>
      {#if piperSelected}<details><summary>Ustawienia Pipera</summary><div class="fields">{#each [['noise_scale','noise'],['noise_w_scale','noiseW']] as [key,label]}<label>{t[label]}<input type="number" min="0" max="2" step=".05" placeholder="Domyślne modelu" value={draft[key]??''} disabled={locked} on:input={e=>edit(key,e.currentTarget.value===''?null:Number(e.currentTarget.value))}/></label>{/each}</div>
       {#each (profiles?.voices||[]).filter(v=>v.voice_id.startsWith('custom-')) as v}<div class="between list-row"><span>{v.name}</span><button class="danger" disabled={locked||quickBusy||!!session?.component_job} on:click={()=>confirm('Usunąć własny głos „'+v.name+'”?',()=>void action('voice_remove',{id:v.voice_id}))}><Icon name="trash"/>{t.remove}</button></div>{/each}
      </details>{/if}
      <div class="panel-foot"><button disabled={locked} on:click={()=>void resetSection('voice')}><Icon name="reset"/>Przywróć ustawienia głosu</button></div>
     </section>
    </div>
    {#if active}<p class="hint">{u.stopToEdit}</p>{/if}
   </section>
  {:else if tab==='quick'}
   <section class="screen" aria-labelledby="quick-heading">
    <header class="page-head"><div><h1 id="quick-heading">{u.quick}</h1><p class="hint">{u.quickHint}</p></div></header>
    <div class="grid split">
     <section class="panel stack quick-panel">
      <label>{u.input}<textarea class="quick-editor" rows="8" maxlength="10000" value={quickText} on:input={e=>{quickText=e.currentTarget.value;localStorage.setItem('quick-text',quickText);}}></textarea></label>
      <div class="between"><p class="status" class:live={quick.state==='playing'} class:warn={quick.state==='error'} role="status">{u[quick.state]||quick.state}{quickBusy&&quick.parts>1?' · '+quick.part+' / '+quick.parts:''}</p><p class="hint tabular">{quickText.length.toLocaleString('pl-PL')} / 10 000</p></div>
      <div class="actions"><button class="primary" disabled={quickBusy||busy||!!session?.voice_job||!quickVoice.ready||!quickText.trim()||session?.reading||!!session?.component_job} on:click={readQuick}><Icon name="play"/>{u.read}</button><button disabled={!quickBusy||quick.state==='stopping'} on:click={()=>void action('quick_stop')}><Icon name="stop"/>{u.stop}</button><button disabled={quickBusy} on:click={()=>{quickText='';localStorage.setItem('quick-text','');}}><Icon name="clear"/>{u.clear}</button></div>
      {#if snap.audio_balance?.message}<p class="hint" role="status">{snap.audio_balance.message}</p>{/if}
      {#if session?.reading}<div class="between notice"><p>{u.conflict}</p><button on:click={()=>void action('pause')}><Icon name="pause"/>{u.pauseLive}</button></div>{/if}
      {#if quick.error}<div class="between notice error" role="alert"><p>{quick.error}</p>{#if quick.required_component}<button on:click={()=>openComponent(quick.required_component)}><Icon name="components"/>{t.components}</button>{/if}</div>{/if}
     </section>
     <section class="panel side" id="quick-voice" aria-labelledby="quick-voice-heading">
      <h2 id="quick-voice-heading">Głos odczytu</h2>
      <VoiceControls {engines} values={quickOptions} locked={quickBusy||busy||!!session?.voice_job||!!session?.component_job}
       previewBlocked={active} previewing={session?.voice_preview_job} change={changeQuick}
       preview={()=>previewVoice('quick',quickOptions)} stopPreview={stopVoicePreview} {importVoice} {removeVoice} {openComponent} {openVoiceMatch} {openVoices} {openPerformance} {voiceOptionsBlocked}/>
      <p class="hint">{u.quickIndependent}</p>
      <details><summary>{u.advanced}</summary><div class="actions"><button disabled={active||busy||quickBusy||dirty} on:click={()=>confirm(u.applyProfile+'?',()=>void applyQuickToProfile())}><Icon name="arrow"/>{u.applyProfile}</button><button disabled={busy||quickBusy} on:click={()=>{quickOptions={...defaultVoice};void saveQuick();}}><Icon name="reset"/>{u.resetQuick}</button></div></details>
     </section>
    </div>
   </section>
  {:else if tab==='voices'}
   <section class="screen voices-screen" aria-labelledby="voices-heading">
    <header class="page-head"><div><h1 id="voices-heading">Głosy</h1><p class="hint">Odsłuch, import i przygotowanie własnych głosów.</p></div></header>
    <VoiceLibrary {engines} locked={busy||voiceOptionsBlocked||!!session?.voice_job} previewing={!!session?.voice_preview_job} selectedEngine={voiceEngine}
     {openComponent} {importVoice} {removeVoice} preview={previewLibraryVoice} stopPreview={stopVoicePreview} {openVoiceMatch} {openPerformance}/>
   </section>
  {:else if tab==='models'}
   <section class="screen" aria-labelledby="models-heading">
    <header class="page-head"><div><h1 id="models-heading">Modele i komponenty</h1><p class="hint">Pliki rozpoznawania, tłumaczenia i mowy.</p></div></header>
    <ComponentLibrary {components} blocked={active||quickBusy} {busy} refreshing={!!session?.components_refreshing} componentJob={session?.component_job||null} {download}
     refresh={()=>void action('components_refresh',{},false)} run={runComponent} cancel={()=>void action('component_cancel',{},false)}/>
   </section>
  {:else if tab==='settings'}
   <section class="screen settings-screen" aria-labelledby="settings-heading">
    <header class="page-head"><h1 id="settings-heading">Ustawienia</h1></header>
    <nav class="subnav" aria-label="Sekcje ustawień">
     {#each settingsSections as item (item.id)}<button type="button" aria-current={settingsSection===item.id?'page':undefined} on:click={()=>settingsSection=item.id}>{item.label}</button>{/each}
    </nav>
    {#if settingsSection==='profiles'}
     <section class="panel stack" aria-labelledby="profiles-heading">
      <div class="between"><h2 id="profiles-heading">Profile</h2><button class="primary" disabled={busy||quickBusy||asrBusy} on:click={()=>{profileName='';profileDialog='create';}}><Icon name="plus"/>{t.new}</button></div>
      <p class="hint">{u.profileHint} Szybki odczyt ma własne ustawienia.</p>
      <ul class="compact-list">
       {#each profiles?.profiles||[] as p (p.id)}
        <li class="between list-row">
         <div><strong>{p.name}</strong>{#if p.id===profiles?.selected}<p class="status live">Aktywny profil</p>{/if}</div>
         <div class="actions">
          {#if p.id===profiles?.selected}
           <button disabled={busy||asrBusy} on:click={()=>{profileName=p.name;profileDialog='rename';}}><Icon name="edit"/>{t.rename}</button>
           <button class="danger" disabled={busy||quickBusy||asrBusy||(profiles?.profiles.length||0)<=1} on:click={()=>confirm('Usunąć profil „'+p.name+'”?',()=>void profileAction('profile_delete'))}><Icon name="trash"/>{t.remove}</button>
          {:else}
           <button disabled={busy||quickBusy||asrBusy} on:click={()=>void profileAction('profile_select',{id:p.id})}><Icon name="check"/>Wybierz profil</button>
          {/if}
         </div>
        </li>
       {/each}
      </ul>
      <div class="panel-foot"><button disabled={locked} on:click={()=>void resetSection('profile')}><Icon name="reset"/>Przywróć ustawienia profilu</button></div>
     </section>
    {:else if settingsSection==='translation'}
     <section class="panel stack" aria-labelledby="translation-heading">
      <h2 id="translation-heading">{t.translation}</h2>
      <p class="hint">Lektor czyta po polsku. Silnik tłumaczenia zależy od konfiguracji uruchomienia.</p>
      <dl class="profile-lines">
       <div><dt>Napisy OCR</dt><dd>{subtitleLanguage}{draft.subtitle_language_mode==='polish'?'':' · '+((draft.translation_profile_id||'balanced')==='fast'?t.fast:t.balanced)}</dd><dd><button class="link" on:click={()=>void go('ocr','recognition')}>Ustaw OCR</button></dd></div>
       <div><dt>Mowa ASR</dt><dd>{t.english} · {(asrOptions.translation_profile_id||'balanced')==='fast'?t.fast:t.balanced}</dd><dd><button class="link" on:click={()=>void go('asr','asr-options')}>Ustaw ASR</button></dd></div>
       <div><dt>Komponenty</dt><dd>Stan dostępnych plików tłumaczenia.</dd><dd><button class="link" on:click={()=>void go('models','component-group-translation')}>Otwórz modele</button></dd></div>
      </dl>
      <p class="hint">{translationHint}</p>
     </section>
    {:else if settingsSection==='performance'}
     <section class="panel stack" aria-labelledby="performance-heading">
      <h2 id="performance-heading">Wydajność Chatterboxa</h2>
      {#if chatterbox}
       <p class="hint">Chatterbox korzysta z GPU we wszystkich trybach odczytu.</p>
       <div class="fields">
        <label>Tryb pracy<select value={chatterboxPerformance} disabled={locked||voiceOptionsBlocked} on:change={e=>{const next=e.currentTarget.value as ChatterboxGuiMode;e.currentTarget.value=chatterboxPerformance;if(next!==chatterboxPerformance)changeChatterboxPerformance(next);}}>
         {#each chatterboxPerformances as item (item.value)}<option value={item.value}>{item.label}</option>{/each}
        </select>{#if chatterboxPerformances.find(item=>item.value===chatterboxPerformance)?.hint}<span class="hint">{chatterboxPerformances.find(item=>item.value===chatterboxPerformance)?.hint}</span>{/if}</label>
       </div>
       {#if locked||voiceOptionsBlocked}<p class="hint">Zmiana będzie możliwa po zakończeniu bieżącego czytania lub operacji.</p>{/if}
       {#if !chatterbox.ready}<p class="notice warn">{chatterbox.message||'Brakuje składników Chatterboxa.'}</p>{/if}
       {#if chatterbox.component}<div class="panel-foot"><button class="link" on:click={()=>openComponent(chatterbox?.component||'')}>Komponenty Chatterboxa</button></div>{/if}
      {:else}
       <p class="hint">Chatterbox nie jest dostępny w tej instalacji.</p>
      {/if}
     </section>
    {:else if settingsSection==='interface'}
     <section class="panel stack" aria-labelledby="interface-heading">
      <h2 id="interface-heading">Wygląd interfejsu</h2>
      <div class="fields">
       <label>Skala interfejsu<select value={uiScale} on:change={e=>changeScale(e.currentTarget.value)}>{#each uiScales as item (item.value)}<option value={item.value}>{item.value==='auto'?item.label+' · '+Math.round(autoScale()*100)+'%':item.label}</option>{/each}</select></label>
      </div>
      <p class="hint">Automatyczna skala uwzględnia skalowanie systemu i powiększa interfejs na ekranach o wysokiej rozdzielczości. Ustawienie dotyczy tylko tego komputera i nie zmienia profilu.</p>
     </section>
    {/if}
   </section>
  {/if}
 {/if}
</main>
{#if editor&&profile}<RegionEditor image={editorImage} initial={profile.settings.subtitle_region} saving={busy} save={saveRegion} close={()=>editor=false}/>{/if}
{#if profileDialog}<div class="modal-backdrop"><div class="modal small-modal" role="dialog" aria-modal="true" aria-label={profileDialog==='create'?t.new:t.rename} tabindex="-1"><form on:submit|preventDefault={submitProfile}><h2>{profileDialog==='create'?t.new:t.rename}</h2><p class="hint">{u.profileHint}</p><label>{t.name}<input bind:value={profileName} maxlength="100" required/></label><footer><button type="button" on:click={()=>profileDialog=''}>{t.cancel}</button><button class="primary" disabled={busy}><Icon name="save"/>{t.save}</button></footer></form></div></div>{/if}
{#if voiceImportDialog}
 <div class="modal-backdrop"><div class="modal small-modal" role="dialog" aria-modal="true" aria-labelledby="voice-import-heading" tabindex="-1">
  <form on:submit|preventDefault={submitVoiceImport}>
   <h2 id="voice-import-heading">Importuj głos {voiceImportEngine==='pocket'?'Pocket TTS':'Chatterbox'}</h2>
   <p class="hint">{voiceImportEngine==='pocket'?'Wybierz WAV PCM od 3 do 30 sekund. Pocket pobiera do 10 sekund od początku nagrania.':'Wybierz WAV PCM dłuższy niż 5 s i nie dłuższy niż 60 s. Najlepiej użyć próbki o długości 10–15 sekund.'} Użyj mowy jednej osoby, bez muzyki i szumu.</p>
   <label>Nazwa głosu<input bind:value={voiceName} maxlength="100" required/></label>
   <label class="check"><input type="checkbox" bind:checked={voiceRights} required/>Mam prawo wykorzystać to nagranie do utworzenia własnego głosu.</label>
   <footer><button type="button" on:click={()=>voiceImportDialog=false}>{t.cancel}</button>
    <button class="primary" disabled={busy||!voiceName.trim()||!voiceRights}><Icon name="upload"/>Wybierz WAV</button></footer>
  </form>
 </div></div>
{/if}
<dialog class="modal small-modal voice-match" bind:this={voiceMatchDialog} aria-labelledby="voice-match-heading" on:cancel|preventDefault={closeVoiceMatch}>
 <h2 id="voice-match-heading">Dopasowanie barwy głosu</h2>
 {#if voiceMatchError}<p class="inline-error" role="alert">{voiceMatchError}</p>{/if}
 {#if voiceMatchRunning}
  {@const stage=voiceMatchJob?.state==='cancelling'?'Anulowanie…':voiceMatchStages[voiceMatchJob?.stage||'choosing']}
  <p class="hint" role="status" id="voice-match-stage">{stage}</p>
  <progress aria-labelledby="voice-match-stage" max={voiceMatchJob?.total||1} value={voiceMatchJob?.total?voiceMatchJob.done:undefined}></progress>
  <footer><button disabled={voiceMatchCancelling||voiceMatchJob?.state!=='running'||voiceMatchJob.stage==='saving'} on:click={cancelVoiceMatch}>{t.cancel}</button></footer>
 {:else if voiceMatchJob?.state==='done'&&voiceMatchJob.voice_id}
  <p role="status">Zapisano głos „{voiceMatchName.trim()}”. Znajdziesz go na liście głosów Supertonic 3.</p>
  {#if voiceMatchNotice}<p class="hint" role="status">{voiceMatchNotice}</p>{/if}
  {#if voiceMatchExporting}<p class="hint" role="status">Wybieranie miejsca zapisu stylu…</p>{/if}
  <div class="button-row">
   {#if voiceMatchPreviewActive}
    <button on:click={stopVoicePreview}><Icon name="stop"/>Zatrzymaj odsłuch</button>
   {:else}
    <button disabled={voiceMatchExporting||locked} on:click={previewVoiceMatch}><Icon name="play"/>Posłuchaj głosu</button>
   {/if}
   <button disabled={voiceMatchPreviewActive||voiceMatchExporting||locked} on:click={exportVoiceMatch}><Icon name="download"/>Eksportuj styl JSON</button>
  </div>
  <footer><button disabled={voiceMatchExporting} on:click={closeVoiceMatch}>{t.close}</button></footer>
 {:else if voiceMatchJob?.state==='error'||voiceMatchJob?.state==='cancelled'}
  {#if voiceMatchJob.state==='error'}
   <p class="inline-error" role="alert">{voiceMatchJob.error||'Nie udało się dopasować barwy głosu.'}</p>
  {:else}
   <p class="hint" role="status">Anulowano dopasowanie barwy głosu.</p>
  {/if}
  <footer><button on:click={closeVoiceMatch}>{t.close}</button><button class="primary" on:click={resetVoiceMatch}>Spróbuj ponownie</button></footer>
 {:else}
  <form on:submit|preventDefault={startVoiceMatch}>
   <p class="hint">Supertonic 3 tworzy głos inspirowany nagraniem. Funkcja jest eksperymentalna, a głos może brzmieć inaczej niż próbka.</p>
   <p class="hint">Wybierz nagranie WAV PCM o długości od 3 do 20 s. Najlepiej użyć 15–20 s mowy jednej osoby, bez muzyki i szumu.</p>
   <label>Nazwa głosu<input bind:value={voiceMatchName} maxlength="100" required/></label>
   <label>Głos bazowy
    <select bind:value={voiceMatchBase} aria-describedby="voice-match-base-hint">
     <option value="auto">Automatycznie</option>
     <option value="male">Męski</option>
     <option value="female">Żeński</option>
    </select>
    <span class="hint" id="voice-match-base-hint">Automatyczny wybór porównuje wysokość i barwę nagrania z głosami Supertonic 3.</span>
   </label>
   <label class="voice-transcript">Tekst nagrania (opcjonalnie)
    <textarea rows="3" maxlength="1000" bind:value={voiceMatchTranscript} aria-describedby="voice-match-transcript-hint"></textarea>
    <span class="hint" id="voice-match-transcript-hint">Wpisz dokładnie słowa z nagrania, aby lepiej dopasować tempo.</span>
   </label>
   <label class="check"><input type="checkbox" bind:checked={voiceMatchRights} required/>Mam prawo wykorzystać to nagranie do utworzenia własnego głosu.</label>
   <footer><button type="button" on:click={closeVoiceMatch}>{t.cancel}</button>
    <button class="primary" disabled={!ready||voiceOptionsBlocked||locked||!voiceMatchName.trim()||!voiceMatchRights}><Icon name="upload"/>Wybierz WAV</button></footer>
  </form>
 {/if}
</dialog>
{#if confirmAction}<div class="modal-backdrop"><div class="modal small-modal" role="dialog" aria-modal="true" aria-label={t.confirm} tabindex="-1"><h2>{t.confirm}</h2><p>{confirmText}</p><footer><button on:click={()=>confirmAction=null}>{t.cancel}</button><button class="primary" on:click={()=>{const fn=confirmAction;confirmAction=null;fn?.();}}><Icon name="check"/>{t.confirm}</button></footer></div></div>{/if}

<style>
 .voice-match progress{width:100%}
 .voice-transcript textarea{min-height:75px}
</style>
