/**
 * Cloudflare Worker - proxy per le API TMB (Barcelona Bus)
 * Le credenziali NON stanno su GitHub: sono variabili segrete del Worker.
 *   TMB_APP_ID       (secret)
 *   TMB_APP_KEY      (secret)
 *   ALLOWED_ORIGINS  (testo, es. "https://tuonome.github.io,http://localhost:8000")
 */
const TMB_BASE = 'https://api.tmb.cat/v1/';
const ALLOWED_PATHS = /^(transit|itransit)\//;   // solo dati rete e tempo reale

export default {
  async fetch(request, env, ctx) {
    const origin = request.headers.get('Origin') || '';
    const allowed = (env.ALLOWED_ORIGINS || '').split(',').map(s => s.trim()).filter(Boolean);
    const originOk = allowed.length === 0 || allowed.includes(origin);
    const cors = {
      'Access-Control-Allow-Origin': allowed.length === 0 ? '*' : (originOk ? origin : 'null'),
      'Access-Control-Allow-Methods': 'GET, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type',
      'Vary': 'Origin'
    };
    const json = (obj, status) => new Response(JSON.stringify(obj), {
      status, headers: { ...cors, 'Content-Type': 'application/json; charset=utf-8' }
    });

    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    if (request.method !== 'GET') return json({ error: 'Metodo non consentito' }, 405);
    if (!originOk) return json({ error: 'Origine non autorizzata' }, 403);
    if (!env.TMB_APP_ID || !env.TMB_APP_KEY) return json({ error: 'Credenziali TMB non configurate nel Worker' }, 500);

    const url = new URL(request.url);
    const path = url.pathname.replace(/^\/+/, '');
    if (!ALLOWED_PATHS.test(path)) return json({ error: 'Percorso non consentito', path }, 404);

    const target = new URL(TMB_BASE + path);
    url.searchParams.forEach((v, k) => { if (k !== 'app_id' && k !== 'app_key') target.searchParams.set(k, v); });

    // Cache: tempo reale 15 s, dati di rete 24 h (su *.workers.dev la cache potrebbe non essere attiva)
    const ttl = path.startsWith('itransit/') ? 15 : 86400;
    const cacheKey = new Request(target.toString());
    const cache = caches.default;
    let res = await cache.match(cacheKey);

    if (!res) {
      target.searchParams.set('app_id', env.TMB_APP_ID);
      target.searchParams.set('app_key', env.TMB_APP_KEY);
      const up = await fetch(target.toString(), { headers: { Accept: 'application/json' } });
      res = new Response(up.body, {
        status: up.status,
        headers: {
          'Content-Type': up.headers.get('Content-Type') || 'application/json',
          'Cache-Control': `public, max-age=${ttl}`
        }
      });
      if (up.ok) ctx.waitUntil(cache.put(cacheKey, res.clone()));
    }

    const out = new Response(res.body, res);
    Object.entries(cors).forEach(([k, v]) => out.headers.set(k, v));
    return out;
  }
};
