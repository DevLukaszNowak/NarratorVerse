<script lang="ts">
 import Icon from './Icon.svelte';
 import type {SpeechEngine,Voice} from './ipc';
 import {chatterboxId,chatterboxModeLabel,pocketId,supertonicId} from './voiceSettings';
 import {filterVoices,genderLabels,languageLabel,voiceCatalog} from './voiceCatalog';

 export let engines:SpeechEngine[]=[];
 export let locked=false;
 export let previewing=false;
 export let selectedEngine:string|null=null;
 export let openComponent:(component:string)=>void;
 export let importVoice:(engine:string)=>void;
 export let removeVoice:(engine:string,voice:Voice)=>void;
 export let preview:(engine:SpeechEngine,voice:Voice)=>void;
 export let stopPreview:()=>void;
 export let openVoiceMatch:()=>void;
 export let openPerformance:()=>void;

 let category:string|null=null;
 let importEngineId='';
 let query='',language='',gender='';
 let previewKey='';
 let wasPreviewing=false;

 $: chooseCategory(selectedEngine);
 $: trackPreview(previewing);
 $: categoryEngine=engines.find(item=>item.id===category);
 $: engine=categoryEngine||engines.find(item=>item.id===importEngineId)||engines[0];
 $: rows=voiceCatalog(engines);
 $: languages=[...new Set(rows.flatMap(row=>row.language?[row.language]:[]))]
  .sort((a,b)=>languageLabel(a).localeCompare(languageLabel(b),'pl'));
 $: genders=[...new Set(rows.flatMap(row=>row.gender?[row.gender]:[]))]
  .sort((a,b)=>genderLabels[a].localeCompare(genderLabels[b],'pl'));
 $: visible=filterVoices(rows,query,category,language,gender);
 $: groups=[
  {title:'Własne głosy',voices:visible.filter(row=>row.voice.custom)},
  {title:'Głosy fabryczne',voices:visible.filter(row=>!row.voice.custom)}
 ];
 $: previewRow=previewing&&visible.some(row=>key(row.engine,row.voice)===previewKey);
 $: filtered=category!==null||!!query||!!language||!!gender;

 function chooseCategory(id:string|null){
  category=id;
  if(id!==null)importEngineId=id;
 }
 function clearFilters(){
  category=null;
  query=language=gender='';
 }
 function trackPreview(active:boolean){
  if(wasPreviewing&&!active)previewKey='';
  wasPreviewing=active;
 }
 function key(item:SpeechEngine,voice:Voice){return item.id+'\u0000'+voice.voice_id;}
 function shortName(item:SpeechEngine){return item.name.replace(/\s*\([^)]*\)\s*$/,'')||'Piper';}
 function listen(item:SpeechEngine,voice:Voice){
  previewKey=key(item,voice);
  preview(item,voice);
 }
</script>

{#if engines.length&&engine}
 <nav class="subnav voice-engines" aria-label="Silniki głosu">
  <button type="button" aria-current={category===null?'page':undefined} on:click={()=>chooseCategory(null)}>Wszystkie silniki</button>
  {#each engines as item (item.id)}
   <button type="button" aria-current={item.id===category?'page':undefined} on:click={()=>chooseCategory(item.id)}>{shortName(item)}{#if !item.ready}<span class="visually-hidden"> · niedostępny</span><Icon name="info" size={14}/>{/if}</button>
  {/each}
 </nav>
 <div class="voice-library">
  <section class="panel stack" aria-labelledby="voice-library-heading">
   <div class="section-heading">
    <h2 id="voice-library-heading">Biblioteka głosów</h2>
    {#if filtered}<button type="button" class="link" on:click={clearFilters}>Wyczyść filtry</button>{/if}
   </div>
   <label>Szukaj po nazwie<input type="search" bind:value={query}/></label>
   <div class="fields">
    <label>Język<select bind:value={language}>
     <option value="">Wszystkie języki</option>
     {#each languages as code (code)}<option value={code}>{languageLabel(code)}</option>{/each}
    </select></label>
    <label>Płeć głosu<select bind:value={gender}>
     <option value="">Dowolna</option>
     {#each genders as value (value)}<option {value}>{genderLabels[value]}</option>{/each}
    </select></label>
   </div>
   {#if categoryEngine&&!categoryEngine.ready}
    <div class="button-row engine-missing">
     <p class="hint" role="status"><Icon name="info" size={16}/> {categoryEngine.message||'Brakuje składników silnika. Głosy będą dostępne po instalacji.'}</p>
     {#if categoryEngine.component}<button type="button" on:click={()=>openComponent(categoryEngine?.component||'')}><Icon name="components"/>Otwórz komponent</button>{/if}
    </div>
   {/if}
   {#if previewing&&!previewRow}
    <div class="button-row"><span class="hint" role="status">Trwa odsłuch głosu.</span><button type="button" on:click={stopPreview}><Icon name="stop"/>Zatrzymaj odsłuch</button></div>
   {/if}
   {#if !visible.length}<p class="hint" role="status">{filtered?'Brak głosów pasujących do filtrów.':'Brak głosów w bibliotece.'}</p>{/if}
   {#each groups as group (group.title)}
    {#if group.voices.length}
     <h3 class="voice-group">{group.title}</h3>
      <ul class="compact-list voice-list">
       {#each group.voices as row (key(row.engine,row.voice))}
        {@const voice=row.voice}
        {@const playing=previewing&&previewKey===key(row.engine,voice)}
        {@const available=row.engine.ready&&voice.installed}
        <li class="voice-entry">
         <div class="voice-name">
          <strong>{voice.name}</strong>
          <span class="hint">{shortName(row.engine)}{#if row.language} · {languageLabel(row.language)}{/if}{#if row.gender} · {genderLabels[row.gender]}{/if} · {available?'dostępny':'niedostępny'}</span>
         </div>
         <div class="button-row">
          {#if playing}
           <button type="button" on:click={stopPreview}><Icon name="stop"/>Zatrzymaj odsłuch</button>
          {:else}
           <button type="button" disabled={!available||locked||previewing} on:click={()=>listen(row.engine,voice)} aria-label={'Posłuchaj głosu '+voice.name}><Icon name="play"/>Posłuchaj</button>
          {/if}
          {#if voice.custom}
           <button type="button" class="danger" disabled={locked||playing} on:click={()=>removeVoice(row.engine.id,voice)} aria-label={'Usuń głos '+voice.name}><Icon name="trash"/>Usuń</button>
          {/if}
         </div>
        </li>
       {/each}
      </ul>
    {/if}
   {/each}
  </section>

  <section class="panel stack voice-import" aria-labelledby="voice-import-heading">
   {#if category===null}
    <label>Silnik do importu<select bind:value={importEngineId}>
     {#each engines as item (item.id)}<option value={item.id}>{shortName(item)}</option>{/each}
    </select></label>
   {/if}
   {#if engine.id===supertonicId}
    <h2 id="voice-import-heading">Własny głos Supertonic 3</h2>
    <p class="hint">Wczytaj gotowy styl JSON albo dopasuj barwę do nagrania WAV. Dopasowanie jest eksperymentalne.</p>
    <div class="button-row">
     <button type="button" disabled={locked} on:click={()=>importVoice(engine.id)}><Icon name="upload"/>Importuj styl JSON</button>
     {#if engine.clone_available}
      <button type="button" class="primary" disabled={locked} on:click={openVoiceMatch}><Icon name="voice"/>Dopasuj barwę</button>
     {/if}
    </div>
    {#if !engine.clone_available&&engine.clone_component}
     <p class="hint">Dopasowanie barwy wymaga osobnego komponentu.</p>
     <div class="button-row"><button type="button" on:click={()=>openComponent(engine.clone_component||'')}><Icon name="components"/>Komponent dopasowania barwy</button></div>
    {/if}
   {:else if engine.id===chatterboxId}
    <h2 id="voice-import-heading">Własny głos Chatterbox</h2>
    <p class="hint">Utwórz głos z nagrania WAV PCM dłuższego niż 5 s i nie dłuższego niż 60 s. Najlepiej sprawdza się 10–15 s wyraźnej mowy jednej osoby.</p>
    <div class="button-row">
     <button type="button" class="primary" disabled={locked||!engine.ready} on:click={()=>importVoice(engine.id)}><Icon name="upload"/>Importuj głos z WAV</button>
    </div>
    <dl class="voice-facts">
     <div><dt>Urządzenie</dt><dd>GPU</dd></div>
     <div><dt>Tryb pracy</dt><dd>{chatterboxModeLabel(engine.performance_mode)}</dd></div>
    </dl>
    <div class="button-row"><button type="button" on:click={openPerformance}><Icon name="settings"/>Wydajność Chatterboxa</button></div>
   {:else if engine.id===pocketId}
    <h2 id="voice-import-heading">Własny głos Pocket TTS</h2>
    <p class="hint">Utwórz głos z próbki WAV PCM o długości od 3 do 30 sekund. Użyj wyraźnej mowy jednej osoby, bez muzyki i szumu. Aplikacja przygotuje głos i zapisze go do kolejnych odczytów.</p>
    <div class="button-row"><button type="button" disabled={locked||!engine.ready} on:click={()=>importVoice(engine.id)}><Icon name="upload"/>Importuj głos z WAV</button></div>
   {:else if engine.id===''}
    <h2 id="voice-import-heading">Import głosu Piper</h2>
    <p class="hint">Wybierz w oknie systemowym razem plik ONNX i pasujący plik ONNX.JSON.</p>
    <div class="button-row">
     <button type="button" class="primary" disabled={locked} on:click={()=>importVoice(engine.id)}><Icon name="upload"/>Importuj głos</button>
    </div>
   {:else}
    <h2 id="voice-import-heading">Import głosu</h2>
    <div class="button-row">
     <button type="button" disabled={locked} on:click={()=>importVoice(engine.id)}><Icon name="upload"/>Importuj głos</button>
    </div>
   {/if}
   {#if locked}<p class="hint">Zarządzanie głosami jest dostępne po zakończeniu bieżącej operacji.</p>{/if}
  </section>
 </div>
{:else}
 <section class="panel"><p class="hint">Lista silników mowy jest jeszcze niedostępna.</p></section>
{/if}

<style>
 .voice-library{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:12px;align-items:start;margin-top:12px}
 .voice-engines{display:flex;flex-wrap:wrap;gap:6px}
 .voice-engines button[aria-current]{font-weight:650}
 .voice-group{margin:8px 0 0;font-size:13px}
 .voice-list{list-style:none;margin:0;padding:0}
 .voice-entry{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;padding:8px 0;border-top:1px solid var(--line,#303033)}
 .voice-name{display:flex;flex-direction:column;gap:2px;min-width:0;overflow-wrap:anywhere}
 .engine-missing p{display:inline-flex;align-items:center;gap:6px;margin:0}
 .voice-facts{display:grid;gap:6px;margin:0}
 .voice-facts div{display:flex;justify-content:space-between;gap:8px}
 .voice-facts dt{color:var(--muted,#a1a1a6)}
 .voice-facts dd{margin:0}
 .visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
 @media (max-width:860px){.voice-library{grid-template-columns:minmax(0,1fr)}}
</style>
