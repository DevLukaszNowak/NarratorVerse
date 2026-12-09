<script lang="ts">
 import Icon from './Icon.svelte';
 import {audioBalanceLabels as b,type AudioTarget} from './audioBalance';

 export let id:string;
 export let values:Record<string,any>={};
 export let locked=false;
 export let lockedHint='';
 export let targets:AudioTarget[]=[];
 export let loading=false;
 export let loaded=false;
 export let loadError='';
 export let refreshBlocked=false;
 export let message='';
 export let liveState='';
 export let showNormalize=false;
 export let edit:(key:string,value:unknown)=>void;
 export let refresh:()=>void;
 export let reset:()=>void;

 $: target=values.audio_balance_target||'';
 $: enabled=values.audio_balance_enabled??false;
</script>

<section class="panel stack" id={id} aria-labelledby={id+'-heading'}>
 <div class="between"><h2 id={id+'-heading'}>{b.title}</h2>{#if enabled}<span class="status" class:live={!!target} class:warn={!target}>{target?(targets.find(item=>item.target===target)?.label||b.saved):b.choose}</span>{/if}</div>
 <label class="check"><input type="checkbox" checked={enabled} disabled={locked} on:change={e=>edit('audio_balance_enabled',e.currentTarget.checked)}/><span>{b.enabled}</span></label>
 <p class="hint">{b.hint}</p>
 <div class="fields">
  <label>{b.application}<select value={target} disabled={locked||loading} on:change={e=>edit('audio_balance_target',e.currentTarget.value)}><option value="">{b.choose}</option>{#if target&&!targets.some(item=>item.target===target)}<option value={target}>{b.saved}</option>{/if}{#each targets as item (item.target)}<option value={item.target} disabled={item.ambiguous}>{item.label}{item.state&&item.state!=='ready'?' · '+b[item.state]:''}</option>{/each}</select></label>
  <label>{b.depth}<select value={values.audio_balance_db??-12} disabled={locked} on:change={e=>edit('audio_balance_db',Number(e.currentTarget.value))}><option value={-6}>{b.gentle}</option><option value={-12}>{b.balanced}</option><option value={-18}>{b.strong}</option></select></label>
 </div>
 <div class="actions"><button disabled={loading||refreshBlocked} on:click={refresh}><Icon name="refresh"/>{b.refresh}</button></div>
 {#if loadError}<p class="inline-error" role="alert">{b.loadError} · {loadError}</p>{:else if loading}<p class="hint" role="status">{b.loading}</p>{:else if !loaded}<p class="hint">{b.notLoaded}</p>{:else if !targets.length}<p class="hint">{b.missing}</p>{/if}
 {#if message}<p class="hint" role="status">{message}</p>{:else if liveState&&enabled}<p class="hint" role="status">{b[liveState]||liveState}</p>{/if}
 {#if showNormalize}<label class="check"><input type="checkbox" checked={values.normalize_narrator??false} disabled={locked} on:change={e=>edit('normalize_narrator',e.currentTarget.checked)}/><span>{b.normalize}</span></label><p class="hint">{b.normalizeHint}</p>{/if}
 {#if lockedHint}<p class="hint">{lockedHint}</p>{/if}
 <details><summary>Jak działa balans?</summary><p class="hint">{b.baseline}</p></details>
 <div class="panel-foot"><button disabled={locked} on:click={reset}><Icon name="reset"/>Przywróć ustawienia audio</button></div>
</section>
