# Barcelona Bus – Monitor TMB

Webapp statica (GitHub Pages) per autobus TMB di Barcellona: ricerca fermate, display arrivi,
linee con andata/ritorno, percorso a piedi + bus, fermate vicine, preferiti.

## Architettura
```
GitHub Pages (index.html)  ->  Cloudflare Worker (worker.js, chiavi segrete)  ->  api.tmb.cat
```
Le chiavi TMB **non** sono nel repository.

## 1. Cloudflare Worker
1. Cloudflare dashboard > Workers & Pages > Create > Worker, nome `tmb-proxy` > Deploy.
2. Edit code: incolla `worker.js` > Deploy.
3. Settings > Variables and Secrets > Add:
   - `TMB_APP_ID` (Secret)
   - `TMB_APP_KEY` (Secret)
   - `ALLOWED_ORIGINS` (Text) = `https://TUONOME.github.io,http://localhost:8000`
     (solo dominio, senza /nome-repo e senza barra finale)
4. Test: apri `https://tmb-proxy.TUO-ACCOUNT.workers.dev/transit/linies/bus/`
   (dal browser diretto risponde 403 se ALLOWED_ORIGINS è impostato: è corretto).

## 2. index.html
Modifica solo questa riga in cima allo script:
```js
const CONFIG={PROXY_URL:'https://tmb-proxy.TUO-ACCOUNT.workers.dev/'};
```

## 3. GitHub Pages
1. Carica `index.html` e `README.md` nel repository (NON serve caricare worker.js, ma non contiene segreti).
2. Settings > Pages > Source: Deploy from a branch > `main` / `(root)` > Save.
3. Dopo 1-2 minuti: `https://TUONOME.github.io/NOME-REPO/`

## Test in locale
```
python -m http.server 8000
```
e apri http://localhost:8000 (l'origine deve essere in ALLOWED_ORIGINS).

## Note
- Se le chiavi finiscono per errore in un commit, rigenerale su developer.tmb.cat.
- Destinazione: se l'API restituisce `desti_trajecte` vuota o solo numerica, l'app la ricava dai
  capolinea della linea e la segna con "⚠ dedotta".
