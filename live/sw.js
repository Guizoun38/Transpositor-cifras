// Guarda a página no aparelho, para abrir sem internet. Os dados (dados.bin) são guardados pela própria página.
const SHELF='pagina-VERSAO';
const FILES=['./','manifest.webmanifest','icone-192.png','icone-512.png','fonts/inter-latin-wght-normal.woff2','fonts/space-grotesk-latin-wght-normal.woff2','fonts/jetbrains-mono-latin-wght-normal.woff2'];
self.addEventListener('install',e=>e.waitUntil(caches.open(SHELF).then(c=>c.addAll(FILES.map(f=>new Request(f,{cache:'reload'})))).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(n=>n.startsWith('pagina-')&&n!==SHELF).map(n=>caches.delete(n)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{
  const u=new URL(e.request.url);
  if(e.request.method!=='GET'||u.origin!==location.origin||u.pathname.endsWith('dados.bin'))return;
  e.respondWith(caches.open(SHELF).then(c=>c.match(e.request.mode==='navigate'?'./':e.request)).then(r=>r||fetch(e.request)));
});
