<script lang="ts">
 import Icon from './Icon.svelte';
 import type {Component} from './ipc';
 import {labels as t} from './i18n';
 import {ui as u} from './ui';

 type Action='install'|'repair'|'verify'|'remove';
 export let components:Component[]=[];
 export let blocked=false;
 export let busy=false;
 export let refreshing=false;
 export let componentJob:string|null=null;
 export let download:{bytes?:number,total?:number,status?:string}|null=null;
 export let refresh:()=>void;
 export let run:(component:Component,action:Action)=>void;
 export let cancel:()=>void;

 const groupDefinitions=[
  {id:'recognition',title:'Rozpoznawanie',prefixes:['ocr.','asr.']},
  {id:'translation',title:'Tłumaczenie',prefixes:['translation.','experimental.quickmt']},
  {id:'speech',title:'Synteza mowy',prefixes:['tts.']},
  {id:'runtime',title:'Środowisko aplikacji',prefixes:['capture.','audio.']}
 ];
 const warning=new Set(['not_installed','missing','unavailable','broken','corrupt','partial','unsupported','update_available','error','needs_runtime']);

 $: groups=groupComponents(components);
 $: operationBlocked=blocked||busy||refreshing||!!componentJob;

 function groupOf(id:string){
  return groupDefinitions.find(group=>group.prefixes.some(prefix=>id.startsWith(prefix)))?.id||'other';
 }
 function groupComponents(list:Component[]){
  const result=[...groupDefinitions,{id:'other',title:'Pozostałe',prefixes:[]}]
   .map(group=>({id:group.id,title:group.title,items:[] as Component[]}));
  for(const item of list)result.find(group=>group.id===groupOf(item.component_id))?.items.push(item);
  return result.filter(group=>group.items.length);
 }
 function label(key:string,dictionary:Record<string,string>){return dictionary[key]||key;}
 function mib(bytes:number){
  return (bytes/1048576).toLocaleString('pl-PL',{minimumFractionDigits:1,maximumFractionDigits:1})+' MiB';
 }
 function nameOf(id:string){return components.find(item=>item.component_id===id)?.name||id;}
 function show(id:string){document.getElementById('component-'+id)?.scrollIntoView({behavior:'smooth',block:'center'});}
 function size(item:Component){
  if(item.installed_size_bytes!=null)return u.installedSize+': '+mib(item.installed_size_bytes);
  if(item.download_size_bytes!=null)return u.downloadSize+': '+mib(item.download_size_bytes);
  return u.unknownSize;
 }
</script>

<div class="section-heading component-toolbar">
 <p class="hint">{t.deleteHint}</p>
 <button type="button" disabled={busy||refreshing||!!componentJob} on:click={refresh}><Icon name="refresh"/>{t.refresh}</button>
</div>
{#if refreshing}<p class="hint" role="status">{u.checking}</p>{/if}

{#if !components.length}
 <section class="panel"><p class="hint">{refreshing?u.checking:'Lista komponentów jest jeszcze niedostępna.'}</p></section>
{:else}
 <div class="component-groups">
  {#each groups as group (group.id)}
   <section class="panel component-group" aria-labelledby={'component-group-'+group.id}>
    <h2 id={'component-group-'+group.id}>{group.title}</h2>
    {#each group.items as c (c.component_id)}
     {@const pocket=c.component_id==='tts.pocket'}
     {@const running=componentJob===c.component_id}
     {@const state=running?'installing':c.state}
     <article id={'component-'+c.component_id} class="component-row" aria-labelledby={'component-name-'+c.component_id}>
      <div class="component-main">
       <div class="component-title">
        <h3 id={'component-name-'+c.component_id}>{c.name}</h3>
        <p class="hint component-minor">{label(c.origin,u)} · {size(c)}</p>
        {#if c.summary}<p class="hint component-minor">{c.summary}</p>{/if}
       </div>
       <div class="button-row">
        <span class="badge" class:warning={warning.has(state)}>{label(state,t)}</span>
        {#if c.origin!=='bundled'||c.installable||c.managed}
         <button type="button" class:primary={!c.managed} disabled={!c.installable||operationBlocked} on:click={()=>run(c,c.managed?'repair':'install')}><Icon name={c.managed?'refresh':'download'}/>{pocket?(c.managed?'Włącz ponownie':'Włącz'):c.managed?t.repair:t.install}</button>
        {/if}
       </div>
      </div>
      {#if c.message}<p class="hint">{c.message}</p>{/if}
      {#if c.state==='needs_runtime'}
       {#each c.requires||[] as id}
        <div class="button-row"><button type="button" class="link" on:click={()=>show(id)}><Icon name="components"/>Pokaż: {nameOf(id)}</button></div>
       {/each}
      {/if}
      {#if running&&!pocket}
       <div class="download">
        <progress max={download?.total||1} value={download?.bytes||0} aria-label={'Postęp: '+c.name}></progress>
        {#if download?.status}<p class="hint" role="status">{download.status}</p>{/if}
        <div class="button-row">
         <span class="hint tabular">{t.download}: {mib(download?.bytes||0)}{download?.total?' / '+mib(download.total):''}</span>
         <button type="button" on:click={cancel}><Icon name="close"/>{t.cancel}</button>
        </div>
       </div>
      {/if}
      <details>
       <summary>Szczegóły</summary>
       <dl class="component-facts">
        <div><dt>Pochodzenie</dt><dd>{label(c.origin,u)}</dd></div>
        {#if c.version}<div><dt>Wersja</dt><dd>{c.version}</dd></div>{/if}
        <div><dt>Licencja</dt><dd>{c.license_id||'Brak informacji'}</dd></div>
        <div><dt>Autorstwo</dt><dd>{c.attribution||'Brak informacji'}</dd></div>
        <div><dt>Rozmiar</dt><dd>{size(c)}</dd></div>
       </dl>
       {#if c.managed}
        <div class="button-row">
         <button type="button" disabled={operationBlocked} on:click={()=>run(c,'verify')}><Icon name="shield"/>{t.verify}</button>
         <button type="button" class="danger" disabled={operationBlocked} on:click={()=>run(c,'remove')}><Icon name="trash"/>{pocket?'Wyłącz':t.remove}</button>
        </div>
       {:else if c.origin==='bundled'}
        <p class="hint">Element pakietu aplikacji. Stan sprawdzisz przyciskiem Odśwież.</p>
       {/if}
      </details>
     </article>
    {/each}
   </section>
  {/each}
 </div>
{/if}

<style>
 .component-groups{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:12px;align-items:start}
 .component-group{padding:0;overflow:hidden}
 .component-group>h2{margin:0;padding:11px 15px}
 .component-row{border-top:1px solid var(--line,#303033);padding:11px 15px;display:grid;gap:6px}
 .component-main{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px}
 .component-title{min-width:0}
 .component-title h3{margin:0;font-size:14px}
 .component-minor{margin:3px 0 0;overflow-wrap:anywhere}
 .component-row p{margin:0}
 .component-row details{padding-top:2px}
 .component-facts{display:grid;gap:4px;margin:6px 0}
 .component-facts div{display:grid;grid-template-columns:minmax(90px,auto) 1fr;gap:8px}
 .component-facts dt{color:var(--muted,#a1a1a6)}
 .component-facts dd{margin:0;overflow-wrap:anywhere}
 .download{display:grid;gap:6px}
 .download progress{width:100%}
 .tabular{font-variant-numeric:tabular-nums}
 .badge.warning{border-color:var(--warning,#d8a64a);color:var(--warning,#d8a64a)}
 @media (max-width:860px){.component-groups{grid-template-columns:minmax(0,1fr)}.component-row,.component-group>h2{padding-inline:12px}}
</style>
