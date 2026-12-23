<script lang="ts">
 import {rpc,type Settings,type SpeechEngine,type VerseVoiceJob} from './ipc';
 import {defaultVoice,verseId} from './voiceSettings';
 import Icon from './Icon.svelte';

 export let engine:SpeechEngine;
 export let job:VerseVoiceJob|null=null;
 export let locked=false;
 export let blocked=false;
 export let previewing=false;
 export let openComponent:(component:string)=>void;
 export let stopPreview:()=>void;
 export let choose:(voice:string)=>void;

 const stages:Record<string,string>={
  odczyt:'Odczytywanie nagrania',muzyka:'Sprawdzanie muzyki w tle',szum:'Usuwanie szumu',poglos:'Sprawdzanie pogłosu',
  slowa:'Rozpoznawanie słów',fragmenty:'Wybieranie najlepszych fragmentów',nauczyciel:'Czytanie zdań do nauki',
  sprawdzanie:'Sprawdzanie wymowy zdań',prozodia:'Nauka sposobu mówienia',barwa:'Nauka barwy',kontrola:'Sprawdzanie gotowego głosu'
 };
 const learning=['nauczyciel','sprawdzanie','prozodia','barwa','kontrola'];
 const grades:Record<string,string>={dobrze:'Próbka jest dobra',uwaga:'Próbka nadaje się, ale ma słabsze strony',zle:'Próbka jest słaba'};
 const states:Record<string,string>={dobrze:'dobrze',uwaga:'uwaga',zle:'źle'};
 let name='',rights=false,error='',pending=false;

 $: state=job?.state||'idle';
 $: running=['choosing','sample','learning','saving'].includes(state);
 $: report=state==='review'||state==='learning'?job?.report:null;
 $: step=learning.indexOf(job?.stage||'')+1;
 $: stage=state==='choosing'?'Wybieranie nagrania':state==='saving'?'Zapisywanie głosu':stages[job?.stage||'']||'Przygotowywanie';
 $: status=[job?.held?'Wstrzymano na czas czytania':stage,state==='learning'&&step?`etap ${step} z ${learning.length}`:'',percent===null?'':percent+'%'].filter(Boolean).join(' · ');
 $: percent=job?.total?Math.floor(100*job.done/job.total):null;

 async function send(method:string,params:Record<string,unknown>={}){
  error='';pending=true;
  try{await rpc(method,params);}catch(e){error=String(e);}
  finally{pending=false;}
 }
 function hear(voice:string){
  const options:Settings={...defaultVoice,tts_provider_id:verseId,verse_voice_id:voice};
  void send('voice_preview',{mode:'quick',options});
 }
 function again(){name='';rights=false;void send('verse_voice_discard');}
</script>

<h2 id="voice-import-heading">Własny głos VerseTTS</h2>
{#if error||job?.error}<p class="inline-error" role="alert">{error||job?.error}</p>{/if}
{#if !engine.clone_available}
 <p class="hint">Tworzenie głosów nie jest dostępne w tej instalacji.</p>
{:else if engine.clone_component&&!running}
 <p class="hint">Tworzenie głosów pobiera się osobno: dodatek „Tworzenie głosów” (około 1,4 GB), środowisko ASR i model Whisper Small. Czytanie gotowymi głosami tego nie wymaga.</p>
 <div class="button-row"><button type="button" on:click={()=>openComponent(engine.clone_component||'')}><Icon name="components"/>Otwórz komponent</button></div>
{:else if state==='idle'||state==='error'}
 <form class="stack" on:submit|preventDefault={()=>void send('verse_voice_start',{name:name.trim(),rights_confirmed:rights})}>
  <p class="hint">Najlepiej 30–60 s spokojnej polskiej mowy jednej osoby, bez muzyki. Aplikacja użyje pierwszych 4 minut pliku, usunie wykryte wady, wybierze najlepsze fragmenty i pokaże ocenę przed nauką.</p>
  <label>Nazwa głosu<input bind:value={name} maxlength="100" required/></label>
  <label class="check"><input type="checkbox" bind:checked={rights} required/>Mam prawo wykorzystać to nagranie do utworzenia głosu.</label>
  <div class="button-row"><button class="primary" disabled={locked||blocked||pending||!name.trim()||!rights}><Icon name="upload"/>Wybierz nagranie</button></div>
  <p class="hint">Wszystko dzieje się na tym komputerze, bez karty graficznej. Nauka trwa kilkanaście minut lub dłużej, zależnie od procesora. Głosy utworzone z nagrania są do użytku niekomercyjnego.</p>
 </form>
{:else if state==='done'}
 <p role="status">Głos „{job?.name}” jest gotowy.</p>
 {#if job?.result}<p class="hint">W krótkim teście podobieństwo barwy do nagrania wyniosło {Math.round(100*job.result.podobienstwo)} na 100, a błędy wymowy {Math.round(100*job.result.bledy)}%. O naturalności najlepiej przekona odsłuch.</p>{/if}
 <div class="button-row">
  {#if previewing}<button type="button" on:click={stopPreview}><Icon name="stop"/>Zatrzymaj odsłuch</button>
  {:else}<button type="button" disabled={locked} on:click={()=>hear(job?.voice_id||'')}><Icon name="play"/>Posłuchaj</button>{/if}
  <button type="button" class="primary" disabled={locked} on:click={()=>choose(job?.voice_id||'')}><Icon name="check"/>Używaj w profilu OCR</button>
  <button type="button" disabled={pending} on:click={again}>Nowy głos</button>
 </div>
{:else}
 <p><strong>{job?.name}</strong></p>
 {#if running}
  <p class="hint" role="status" id="verse-voice-stage">{status}</p>
  <progress aria-labelledby="verse-voice-stage" max={job?.total||1} value={job?.total?job.done:undefined}></progress>
  {#if state==='learning'}<p class="hint">Możesz normalnie używać aplikacji. Podczas czytania nauka się wstrzymuje, a potem wraca do pracy.</p>{/if}
  <div class="button-row"><button type="button" disabled={pending||state==='saving'} on:click={()=>void send('verse_voice_cancel')}>Przerwij</button></div>
 {/if}
 {#if report}
  <p class="status" class:live={report.ocena==='dobrze'} class:warn={report.ocena!=='dobrze'} role="status">{grades[report.ocena]}</p>
  {#if report.powod}<p class="inline-error">{report.powod}</p>{/if}
  <ul class="compact-list points">
   {#each report.punkty as point (point.nazwa)}
    <li><div class="between"><span>{point.nazwa}</span><span class="value" class:weak={point.stan!=='dobrze'}>{point.wartosc} · {states[point.stan]}</span></div>
     {#if point.rada}<span class="hint">{point.rada}</span>{/if}</li>
   {/each}
  </ul>
  <p class="hint">Ocena opiera się na pomiarach i jest orientacyjna. Lekkiego pogłosu może nie wykryć.</p>
  {#if report.mozna}
   <div class="button-row">
    {#if previewing}<button type="button" on:click={stopPreview}><Icon name="stop"/>Zatrzymaj odsłuch</button>
    {:else}
     <button type="button" disabled={locked} on:click={()=>void send('verse_voice_listen',{which:'oryginal'})}><Icon name="play"/>Oryginał</button>
     <button type="button" disabled={locked} on:click={()=>void send('verse_voice_listen',{which:'probka'})}><Icon name="play"/>Po przygotowaniu</button>
    {/if}
   </div>
   <details><summary>Rozpoznany tekst próbki</summary><p class="hint">{report.tekst}</p></details>
  {/if}
  {#if state==='review'}
   <div class="button-row">
    {#if report.mozna}<button type="button" class="primary" disabled={pending} on:click={()=>void send('verse_voice_learn')}><Icon name="voice"/>{job?.started?'Dokończ tworzenie głosu':'Utwórz głos'}</button>{/if}
    <button type="button" disabled={pending} on:click={again}>Wybierz inne nagranie</button>
   </div>
  {/if}
 {/if}
{/if}

<style>
 .points{list-style:none;margin:0;padding:0;display:grid;gap:8px}
 .points .between{gap:8px}
 .value{color:var(--muted,#a1a1a6);text-align:right}
 .weak{color:var(--warning)}
</style>
