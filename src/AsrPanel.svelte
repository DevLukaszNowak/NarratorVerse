<script lang="ts">
 import {rpc,type Component,type Settings,type SpeechEngine,type Voice} from './ipc';
 import {asrStates} from './asrPanel';
 import VoiceControls from './VoiceControls.svelte';
 import Icon from './Icon.svelte';
 import {defaultVoice,translationHint,voiceSelection} from './voiceSettings';
 import {voiceCatalog} from './voiceCatalog';

 export let state:any={state:'idle',rows:[]};
 export let options:Settings={};
 export let engines:SpeechEngine[]=[];
 export let components:Component[]=[];
 export let requiredComponents:string[]=[];
 export let blocked=false;
 export let previewing=false;
 export let balanceMessage='';
 export let openComponent:(id:string)=>void;
 export let importVoice:(id:string)=>void;
 export let removeVoice:(engine:string,voice:Voice)=>void;
 export let preview:(values:Settings)=>void;
 export let stopPreview:()=>void;
 export let openVoices:((engine:string)=>void)|undefined=undefined;
 export let openPerformance:(()=>void)|undefined=undefined;
 export let unsavedBalance=false;

 let applications:any[]=[],appId='',streamId='';
 let loading=false,pending=false,error='';
 let form:Settings={...defaultVoice};
 type VoiceSlot='female'|'male';
 type DualVoice={enabled:boolean; female:string; male:string; default:VoiceSlot};
 const dualDefaults:DualVoice={enabled:false,female:'',male:'',default:'male'};
 const voiceModelId='asr.dual-voice';
 const voiceSlots=[{id:'female',label:'Głos kobiecy'},{id:'male',label:'Głos męski'}] as const;
 $: form={...defaultVoice,...options};
 $: application=applications.find(app=>app.group_id===appId);
 $: stream=application?.streams.find((item:any)=>item.stream_id===streamId);
 $: busy=!['idle','stopped','error'].includes(state.state);
 $: tts=busy?state.tts_enabled:form.tts_enabled??true;
 $: missing=requiredComponents.filter(id=>!components.some(item=>item.component_id===id&&item.installed));
 function missingText(id:string){
  const item=components.find(entry=>entry.component_id===id);
  if(!item)return 'Brakuje komponentu rozpoznawania mowy.';
  if(item.state==='not_installed')return `Brakuje: ${item.name}.`+(item.summary?' '+item.summary:'');
  return `${item.name}: ${item.message||'wymaga naprawy.'}`;
 }
 $: missingSpanishTranslation=form.source_language==='es'&&components.length>0&&
   ['translation.opus-es-en','translation.opus-en-pl'].some(id=>!components.some(item=>item.component_id===id&&item.installed));
 $: dual={...dualDefaults,...form.dual_voice} as DualVoice;
 $: selectedVoice=voiceSelection(engines,form);
 $: engine=selectedVoice.engine;
 $: availableVoices=engine?voiceCatalog([engine]).filter(row=>row.voice.installed):[];
 $: voiceForm=dual.enabled&&engine?{...form,[engine.voice_key]:dual[dual.default]}:form;
 $: voice=voiceSelection(engines,voiceForm);
 $: slotVoices={
  female:availableVoices.filter(row=>!row.gender||row.gender==='female'),
  male:availableVoices.filter(row=>!row.gender||row.gender==='male')
 };
 $: dualReady=!!engine?.ready&&dual.female!==dual.male&&voiceSlots.every(slot=>
  slotVoices[slot.id].some(row=>row.voice.voice_id===dual[slot.id]));
 $: voiceModelReady=components.some(item=>item.component_id===voiceModelId&&item.installed);
 $: rows=[...(state.rows||[])].reverse();

 async function refresh(){
  loading=true;error='';
  try{applications=await rpc('asr_sources');appId='';streamId='';}
  catch(e){error=String(e);}
  finally{loading=false;}
 }
 async function command(method:string,params:Record<string,unknown>={}){
  pending=true;error='';
  try{state=await rpc(method,params);}
  catch(e){error=String(e);}
  finally{pending=false;}
 }
 async function save(){
  pending=true;error='';
  try{form=await rpc('asr_settings',{values:form});}
  catch(e){form={...defaultVoice,...options};error=String(e);}
  finally{pending=false;}
 }
 function change(key:string,value:unknown,commit:boolean){
  if(key==='tts_provider_id'&&value!==engine?.id)
   form={...form,dual_voice:{...dual,female:'',male:''}};
  form={...form,[key]:value};
  if(commit)void save();
 }
 function toggle(enabled:boolean){
  if(busy)void command('asr_tts',{enabled});
  else change('tts_enabled',enabled,true);
 }
 function showOptions(){document.getElementById('asr-options')?.scrollIntoView({block:'start'});}
</script>

<section class="panel" aria-labelledby="asr-source-heading">
 <div class="session">
  <div class="session-state">
   <h2 id="asr-source-heading">Źródło dźwięku</h2>
   <p class="status" class:live={state.state==='listening'} class:warn={state.state==='error'} role="status">{asrStates[state.state]||state.state}</p>
  </div>
  <div class="actions">
   <button class="primary" disabled={busy||blocked||unsavedBalance||pending||!stream||missing.length>0||(tts&&(dual.enabled?!dualReady:!voice.ready))} on:click={()=>void command('asr_start',{selection:stream,preset:form.preset||'quick',tts_enabled:tts})}><Icon name="play"/>Rozpocznij</button>
   <button disabled={!busy||state.state==='stopping'} on:click={()=>void command('asr_stop')}><Icon name="stop"/>Zatrzymaj</button>
  </div>
 </div>
 <div class="source-form fields three">
  <label>Aplikacja<select bind:value={appId} disabled={busy||pending} on:change={()=>streamId=''}><option value="">Wybierz grę</option>{#each applications as app}<option value={app.group_id}>{app.label}</option>{/each}</select></label>
  <label>Strumień audio<select bind:value={streamId} disabled={busy||pending||!application}><option value="">Wybierz dźwięk gry</option>{#each application?.streams||[] as item}<option value={item.stream_id}>{item.label} ({item.stream_index})</option>{/each}</select></label>
  <div class="actions field-action"><button disabled={loading||busy} on:click={refresh}><Icon name="refresh"/>{loading?'Odczytywanie…':'Odśwież listę gier'}</button></div>
 </div>
 <div class="between source-form">
  <label class="check"><input type="checkbox" checked={tts} disabled={pending||state.state==='stopping'} on:change={e=>toggle(e.currentTarget.checked)}/>Czytaj tłumaczenie</label>
  <div class="actions">
   <button type="button" class="link narrow-only" on:click={()=>document.getElementById('asr-balance')?.scrollIntoView({block:'start'})}>Przyciszanie gry</button>
   <button type="button" class="link narrow-only" on:click={showOptions}>Ustawienia ASR</button>
   {#if requiredComponents.length}<button type="button" class="link" on:click={()=>openComponent(requiredComponents[0])}>Komponenty ASR</button>{/if}
  </div>
 </div>
 {#if unsavedBalance&&!busy}<p class="notice warn">Zapisz lub odrzuć zmiany przyciszania, zanim rozpoczniesz.</p>{/if}
 {#if blocked&&!previewing}<p class="notice warn">Przed rozpoczęciem zakończ inne czytanie lub instalację komponentu.</p>{/if}
 {#if error||state.error}<p class="notice error" role="alert">{error||state.error}</p>{/if}
 {#each missing as id}
  <div class="between notice warn"><p>{missingText(id)}</p><button on:click={()=>openComponent(id)}><Icon name="components"/>Otwórz komponent</button></div>
 {/each}
 {#if balanceMessage}<p class="hint" role="status">{balanceMessage}</p>{/if}
</section>
<div class="grid split asr-layout">
 <section class="panel transcripts" aria-labelledby="asr-transcripts-heading">
  <div class="panel-head"><h2 id="asr-transcripts-heading">Transkrypcja i tłumaczenie</h2>{#if rows.length}<span class="hint tabular">{rows.length} {rows.length===1?'fragment':rows.length<5?'fragmenty':'fragmentów'}</span>{/if}</div>
  <div class="transcript-list">
  {#each rows as row (row.id)}
   <article class="record">
    <div class="record-meta"><strong>Fragment {row.id}</strong><span class="status" class:live={row.state==='playing'} class:warn={row.state==='error'}>{asrStates[row.state]||row.state}</span></div>
    <div class="record-text">
     <div><span>Rozpoznany tekst</span><p class="transcript">{row.text||'Brak tekstu'}</p></div>
     <div><span>Tłumaczenie polskie</span><p class="transcript">{row.translation||'Oczekiwanie na tłumaczenie'}</p></div>
    </div>
   </article>
  {:else}
   <p class="hint">Po rozpoczęciu pojawią się tu rozpoznane fragmenty i ich polskie tłumaczenie.</p>
  {/each}
  </div>
 </section>
 <div class="side">
 <slot name="side"/>
 <section class="panel side" id="asr-options" aria-labelledby="asr-options-heading">
  <div class="between"><h2 id="asr-options-heading">Rozpoznawanie i głos</h2></div>
  <div class="fields">
   <label>Model rozpoznawania<select value={form.asr_engine||'whisper'} disabled={busy||pending} on:change={e=>change('asr_engine',e.currentTarget.value,true)}>
    <option value="whisper">Whisper Small</option><option value="parakeet">Parakeet v3</option>
   </select></label>
   <label>Język mowy<select value={form.source_language||'en'} disabled={busy||pending} on:change={e=>change('source_language',e.currentTarget.value,true)}>
    <option value="en">Angielski → polski</option><option value="es">Hiszpański → polski</option>
   </select></label>
   <label>Podział mowy<select value={form.preset||'quick'} disabled={busy||pending} on:change={e=>change('preset',e.currentTarget.value,true)}>
    <option value="early">Wcześniejszy podział</option><option value="quick">Szybsza reakcja</option><option value="context">Dłuższy kontekst</option>
   </select></label>
   <label>Tłumaczenie<select value={form.translation_profile_id||'balanced'} disabled={busy||pending} on:change={e=>change('translation_profile_id',e.currentTarget.value,true)}><option value="balanced">Zrównoważony</option><option value="fast">Szybki</option></select></label>
  </div>
  <p class="hint">{translationHint}</p>
  {#if form.asr_engine==='parakeet'}<p class="hint">Parakeet sam rozpoznaje język. Ustaw język mowy gry, aby wybrać właściwe tłumaczenie.</p>{/if}
  {#if missingSpanishTranslation}<p class="hint">W Modelach zainstaluj Argos ES→EN i EN→PL.</p>{/if}
  <hr class="rule"/>
  <label class="check"><input type="checkbox" checked={dual.enabled} disabled={busy||blocked||pending}
   on:change={e=>change('dual_voice',{...dual,enabled:e.currentTarget.checked},true)}/>Lektor dwugłosowy (eksperymentalny)</label>
  {#if dual.enabled}
   <div class="fields">
    {#each voiceSlots as slot (slot.id)}
     <label>{slot.label}<select value={dual[slot.id]} disabled={busy||blocked||pending}
      on:change={e=>change('dual_voice',{...dual,[slot.id]:e.currentTarget.value},true)}>
      <option value="">Wybierz głos</option>
      {#if dual[slot.id]&&!slotVoices[slot.id].some(row=>row.voice.voice_id===dual[slot.id])}
       <option value={dual[slot.id]} disabled>Zapisany głos niedostępny</option>
      {/if}
      {#each slotVoices[slot.id] as {voice:item} (item.voice_id)}
       <option value={item.voice_id}>{item.name}</option>
      {/each}
     </select></label>
    {/each}
    <label>Głos domyślny<select value={dual.default} disabled={busy||blocked||pending}
     on:change={e=>change('dual_voice',{...dual,default:e.currentTarget.value},true)}>
     {#each voiceSlots as slot (slot.id)}<option value={slot.id}>{slot.label}</option>{/each}
    </select></label>
   </div>
   {#if !voiceModelReady}
    <div class="between notice warn">
     <p>Bez komponentu doboru ASR używa głosu domyślnego.</p>
     <button type="button" on:click={()=>openComponent(voiceModelId)}>Otwórz komponent</button>
    </div>
   {:else if busy&&state.voice_selection_ready===false&&dualReady}
    <p class="notice warn">Nie udało się uruchomić doboru głosu. ASR używa głosu domyślnego.</p>
   {/if}
   {#if !dualReady}<p class="hint">Wybierz dwa różne, dostępne głosy bieżącego silnika.</p>{/if}
  {/if}
  <VoiceControls {engines} values={voiceForm} showVoice={!dual.enabled} showAdaptive effectiveRate={busy&&tts?state.effective_speech_rate:undefined} locked={busy||blocked||pending} {previewing} change={change}
    preview={()=>preview(voiceForm)} {stopPreview} {importVoice} {removeVoice} {openComponent} {openVoices} {openPerformance}/>
 </section>
 </div>
</div>
<style>
 .transcript{white-space:pre-wrap;overflow-wrap:anywhere}
</style>
