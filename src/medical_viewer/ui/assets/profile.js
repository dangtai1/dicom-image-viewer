// Opt-in local diagnostics; no voxel, screenshot, or identifier is collected.
(() => {
  if (!new URLSearchParams(location.search).has('profile')) return;
  const init = () => {
    const panel = document.createElement('aside');
    panel.setAttribute('aria-label', 'Render diagnostics');
    Object.assign(panel.style, {position:'fixed',right:'8px',top:'68px',zIndex:10000,background:'white',color:'black',padding:'8px',maxWidth:'420px',border:'1px solid #555'});
    const button = document.createElement('button');
    button.textContent = 'Record render metrics (10 s)';
    const output = document.createElement('pre');
    output.style.whiteSpace = 'pre-wrap';
    panel.append(button, output); document.body.append(panel);
    let active = false, start = 0, records = {}, pending = {};
    const region = el => el instanceof Element ? el.closest('[role="region"]')?.getAttribute('aria-label') : null;
    button.onclick = () => {
      active = true; start = performance.now(); records = {}; pending = {};
      output.textContent = 'Recording: interact continuously in one viewport…';
      button.disabled = true;
      setTimeout(() => {
        active = false; button.disabled = false;
        const seconds = (performance.now()-start)/1000;
        const result = {scope:'Image load → next animation frame; pointer down → first returned image. Includes transport/decode; approximate paint, not GPU time.', seconds, views:{}};
        for (const [name,r] of Object.entries(records)) {
          const sorted = r.latencies.sort((a,b)=>a-b);
          result.views[name] = {frames:r.frames,delivered_fps:r.frames/seconds,latency_samples:sorted.length,latency_median_ms:sorted.length ? sorted[Math.floor(sorted.length/2)] : null};
        }
        output.textContent = JSON.stringify(result, null, 2);
      }, 10000);
    };
    document.addEventListener('pointerdown', e => {const name=region(e.target);if(active && name)pending[name]=performance.now();},true);
    document.addEventListener('load', e => {
      const name=region(e.target);
      if(!active || !name || !(e.target instanceof HTMLImageElement)) return;
      const received=performance.now(), latency=pending[name] === undefined ? null : received-pending[name];
      delete pending[name];
      requestAnimationFrame(() => {
        if(!active) return;
        const r=records[name] ||= {frames:0,latencies:[]};
        r.frames++;
        if(latency !== null) r.latencies.push(latency + performance.now()-received);
      });
    },true);
  };
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true}); else init();
})();
