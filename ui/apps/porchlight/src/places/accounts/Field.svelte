<script lang="ts">
  /** A labelled field. The error is one short phrase under it, and only after it was touched. */
  let { label, value = $bindable(''), type = 'text', prefix = '', error = '', inputmode, hint = '', multi = false, id }: { label: string; value?: string; type?: 'text' | 'date'; prefix?: string; error?: string; inputmode?: 'decimal' | 'numeric' | 'text'; hint?: string; multi?: boolean; id?: string } = $props();
  const uid = $props.id(); const fid = $derived(id ?? uid + 'f');
  let touched = $state(false);
</script>
<div class="f" class:bad={touched && !!error}>
  <label class="t-meta" for={fid}>{label}</label>
  <span class="box">{#if prefix}<span class="px" aria-hidden="true">{prefix}</span>{/if}{#if multi}<textarea id={fid} rows="2" bind:value onblur={() => { touched = true; }}></textarea>{:else}<input id={fid} {type} {inputmode} autocomplete="off" bind:value onblur={() => { touched = true; }} aria-invalid={touched && !!error} aria-describedby={hint || error ? fid + 'h' : undefined} />{/if}</span>
  {#if (touched && error) || hint}<span class="t-meta h" id={fid + 'h'}>{touched && error ? error : hint}</span>{/if}
</div>
<style>
  .f { display: grid; gap: 5px; min-width: 0; align-content: start; } label { font-weight: 560; }
  .box { display: flex; align-items: center; gap: 3px; min-height: 48px; padding: 0 13px; border-radius: var(--r-m); background: var(--press); } .box:focus-within { outline: 2.5px solid var(--lamp-mark); outline-offset: 1px; } .px { color: var(--ink-2); font-weight: 600; }
  input, textarea { flex: 1; min-width: 0; width: 100%; border: 0; background: none; outline: none; font-size: 1rem; font-weight: 580; padding: 0; min-height: 46px; font-feature-settings: 'tnum'; } textarea { padding: 12px 0; resize: vertical; line-height: 1.35; font-weight: 500; }
  .bad .box { box-shadow: inset 0 0 0 1.5px var(--down); } .bad .h { color: var(--down); font-weight: 600; }
</style>
