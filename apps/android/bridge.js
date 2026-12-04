/* Installed before the unchanged React bundle. No real bearer enters the WebView. */
(() => {
  'use strict';
  const pending = new Map();
  let sequence = 0;
  const session = Ad5xNative.session();
  sessionStorage.setItem('ad5x-token', 'native-keystore');
  const remove = Storage.prototype.removeItem;
  Storage.prototype.removeItem = function (key) {
    remove.call(this, key);
    if (this === sessionStorage && key === 'ad5x-token') Ad5xNative.disconnect(session);
  };
  window.__ad5xResult = (id, status, body, contentType, error, identity) => {
    if (identity !== session) return;
    const item = pending.get(id);
    if (!item) return;
    pending.delete(id); item.cleanup();
    if (error) { item.reject(new TypeError(error)); return; }
    const bytes = Uint8Array.from(atob(body), c => c.charCodeAt(0));
    item.resolve(new Response(status === 204 ? null : bytes, {status, headers:{'Content-Type':contentType}}));
  };
  window.fetch = async (input, options = {}) => {
    const path = typeof input === 'string' ? input : input.url;
    if (!/^\/api\/v1\/[A-Za-z0-9_./-]+$/.test(path) || path.includes('..'))
      throw new TypeError('Only relative AD5X Link API requests are permitted.');
    const signal = options.signal;
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    const method = (options.method || 'GET').toUpperCase();
    const headers = new Headers(options.headers);
    let body = '', contentType = headers.get('Content-Type') || '';
    if (options.body != null) {
      const serialized = new Response(options.body);
      const bytes = new Uint8Array(await serialized.arrayBuffer());
      if (bytes.length > 8 * 1024 * 1024 + 65536) throw new TypeError('Android imports are limited to 8 MiB.');
      contentType ||= serialized.headers.get('Content-Type') || 'application/octet-stream';
      // Avoid stack overflow for file uploads: only spread small chunks.
      let binary = '';
      for (let i=0; i<bytes.length; i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192));
      body = btoa(binary);
    }
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    return new Promise((resolve,reject) => {
      const id = ++sequence;
      const cancel = () => {try {Ad5xNative.cancel(session,id);} catch (_) { /* native teardown */ }};
      const abort = () => {pending.delete(id); cleanup(); cancel(); reject(new DOMException('Aborted','AbortError'));};
      const timer = setTimeout(() => {pending.delete(id);cleanup();cancel();reject(new TypeError('Native request timed out.'));},45000);
      const cleanup = () => {clearTimeout(timer);signal?.removeEventListener('abort',abort);};
      pending.set(id,{resolve,reject,cleanup});signal?.addEventListener('abort',abort,{once:true});
      try {Ad5xNative.request(JSON.stringify({session,id,path,method,contentType,body}));}
      catch (error) {pending.delete(id);cleanup();reject(error);}
    });
  };
})();
