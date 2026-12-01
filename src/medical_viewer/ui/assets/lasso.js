// Local-only preview: two RPCs per completed stroke, never one RPC per point.
(() => {
  const sessions = new WeakMap();
  let active = null;
  let committing = false;
  const clear = canvas => {
    const ctx = canvas.getContext('2d');
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
  };
  const paint = session => {
    session.frame = null;
    if (!session.active || !session.canvas.isConnected) return;
    const {canvas, points, ratio} = session;
    clear(canvas);
    const ctx = canvas.getContext('2d');
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.beginPath();
    points.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.strokeStyle = '#5ee7ff';
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.stroke();
    if (points.length > 2) {
      ctx.closePath();
      ctx.fillStyle = 'rgba(94, 231, 255, 0.12)';
      ctx.fill('evenodd');
      ctx.setLineDash([5, 4]);
      ctx.stroke();
    }
  };
  const point = (session, event) => {
    const rect = session.canvas.getBoundingClientRect();
    if (Math.abs(rect.width-session.width) > .5 || Math.abs(rect.height-session.height) > .5) return null;
    return [Math.max(0, Math.min(rect.width, event.clientX-rect.left)),
            Math.max(0, Math.min(rect.height, event.clientY-rect.top))];
  };
  const release = session => {
    session.active = false;
    if (session.frame) cancelAnimationFrame(session.frame);
    if (session.canvas.hasPointerCapture(session.pointer)) session.canvas.releasePointerCapture(session.pointer);
    if (active === session) active = null;
  };
  const cancel = async session => {
    if (!session?.active) return;
    release(session);
    clear(session.canvas);
    try {
      const token = await session.pending;
      if (token) await session.trigger(session.cancel, [token]);
    } catch (error) { console.error('Unable to cancel lasso', error); }
  };
  window.medicalLasso = {
    start(event, trigger, begin, apply, cancelTrigger) {
      if (event.button !== 0 || active || committing) return;
      const canvas = event.currentTarget;
      const rect = canvas.getBoundingClientRect();
      if (rect.width < 1 || rect.height < 1) return;
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.round(rect.width*ratio);
      canvas.height = Math.round(rect.height*ratio);
      const session = {canvas, trigger, apply, cancel:cancelTrigger, active:true,
                       width:rect.width, height:rect.height, ratio, pointer:event.pointerId, points:[]};
      session.points.push(point(session, event));
      sessions.set(canvas, session);
      active = session;
      canvas.focus({preventScroll:true});
      canvas.setPointerCapture(event.pointerId);
      session.pending = trigger(begin, [Math.round(rect.width), Math.round(rect.height)]).catch(error => {
        console.error('Unable to start lasso', error);
        release(session);
        clear(canvas);
        return null;
      });
      paint(session);
    },
    move(event) {
      const session = sessions.get(event.currentTarget);
      if (!session?.active || session.pointer !== event.pointerId) return;
      const next = point(session, event);
      if (!next) {void cancel(session); return;}
      const last = session.points[session.points.length-1];
      if (Math.hypot(next[0]-last[0], next[1]-last[1]) < 2) return;
      session.points.push(next);
      if (session.points.length >= 2048) session.points = session.points.filter((_, i) => i%2 === 0);
      if (!session.frame) session.frame = requestAnimationFrame(() => paint(session));
    },
    async end(event) {
      const session = sessions.get(event.currentTarget);
      if (!session?.active || session.pointer !== event.pointerId) return;
      const last = point(session, event);
      if (!last || session.points.length < 3) {await cancel(session); return;}
      session.points.push(last);
      const points = session.points.map(([x,y]) => [x/session.width, y/session.height]);
      release(session);
      committing = true;
      try {
        const token = await session.pending;
        if (token) await session.trigger(session.apply, [token, points]);
      } catch (error) {console.error('Unable to apply lasso', error);}
      finally {committing = false; clear(session.canvas);}
    },
    cancel(event) {void cancel(sessions.get(event.currentTarget));},
    key(event) {if (event.key === 'Escape') {event.preventDefault(); void cancel(sessions.get(event.currentTarget));}},
  };
  window.addEventListener('blur', () => void cancel(active));
  window.addEventListener('resize', () => void cancel(active));
  document.addEventListener('visibilitychange', () => {if (document.hidden) void cancel(active);});
})();
