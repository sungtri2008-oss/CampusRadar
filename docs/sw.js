'use strict';
const CACHE='campus-radar-v3-1';
const SHELL=['./','index.html','app.css','app.js','icon.svg','manifest.webmanifest'];
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(SHELL)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>key.startsWith('campus-radar-')&&key!==CACHE).map(key=>caches.delete(key)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',event=>{
 const request=event.request,url=new URL(request.url),scope=new URL(self.registration.scope);
 if(request.method!=='GET'||url.origin!==scope.origin||!url.pathname.startsWith(scope.pathname)||url.pathname.includes('/api/'))return;
 const relative=url.pathname.slice(scope.pathname.length);
 if(!['','index.html','app.css','app.js','icon.svg','manifest.webmanifest','events.json'].includes(relative)&&request.mode!=='navigate')return;
 event.respondWith((async()=>{const cache=await caches.open(CACHE);try{const response=await fetch(request);if(response.ok)await cache.put(request,response.clone());return response}catch(err){const saved=await cache.match(request,{ignoreSearch:true});if(saved)return saved;if(request.mode==='navigate')return await cache.match('./')||Response.error();return Response.error()}})());
});
