// Seite des Einrichtungsportals. Alles in einer Datei, das Handy hat dabei kein Internet.
#pragma once
#include <pgmspace.h>

static const char PORTALSEITE[] PROGMEM = R"HTML(<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PrintChat einrichten</title>
<style>
:root{color-scheme:light dark;--paper:#eef3f9;--card:#fff;--ink:#16264c;--soft:#56648a;--line:#cbd6e6;--red:#c9262f;--blue:#2459a6;--ok:#1a6b43}
@media(prefers-color-scheme:dark){:root{--paper:#0f1830;--card:#1a2644;--ink:#e9effa;--soft:#a3b1d1;--line:#33436b;--red:#ff7a7f;--blue:#8fb8f5;--ok:#7fd6a8}}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--paper);color:var(--ink);font:400 1.0625rem/1.5 system-ui,sans-serif;-webkit-text-size-adjust:100%}
.rand{height:8px;background:repeating-linear-gradient(-45deg,#d8343c 0 14px,#fff 14px 24px,#2c63b5 24px 38px,#fff 38px 48px)}
main{max-width:30rem;margin:0 auto;padding:1.25rem 1.25rem 3rem}
h1{font-size:1.8rem;line-height:1.15;margin:0 0 .5rem}
h2{font-size:1.15rem;margin:1.75rem 0 .5rem}
p{margin:0 0 1rem}.leise{color:var(--soft);font-size:.9rem}
label{display:block;margin-bottom:1rem}label>span{display:block;font-size:.9rem;font-weight:600;margin-bottom:.3rem}
input,select,button{font:inherit;color:inherit;width:100%;min-height:3rem;border:1.5px solid var(--line);border-radius:.6rem;background:var(--card);padding:.6rem .8rem}
button{font-weight:600;cursor:pointer}button:disabled{opacity:.55}
.haupt{background:var(--ink);border-color:var(--ink);color:var(--paper);min-height:3.4rem;font-size:1.125rem}
.still{width:auto;border:0;background:none;color:var(--blue);padding:.3rem 0;min-height:2.75rem;margin:-.5rem 0 .5rem}
:focus-visible{outline:3px solid var(--blue);outline-offset:2px}
#meldung{border-left:4px solid var(--blue);background:var(--card);padding:.8rem 1rem;border-radius:.3rem;margin:1rem 0}
#meldung.gut{border-color:var(--ok)}#meldung.schlecht{border-color:var(--red)}
</style></head><body><div class="rand"></div><main>
<h1>Drucker einrichten</h1>
<p class="leise" id="name">PrintChat</p>
<form id="f">
<h2>1. Dein WLAN</h2>
<label><span>WLAN</span><select id="wahl"><option value="">Suche WLANs …</option></select></label>
<label id="selbst" hidden><span>Name des WLANs</span><input id="ssid" maxlength="32" autocapitalize="none" autocorrect="off" spellcheck="false"></label>
<button type="button" class="still" id="neu">Neu suchen</button>
<label id="pwfeld"><span>WLAN-Passwort</span><input id="pw" type="password" maxlength="63" autocomplete="off"></label>
<button type="button" class="still" id="zeig" aria-pressed="false">Passwort anzeigen</button>
<p class="leise">Nur WLANs mit 2,4 GHz. Die meisten Router senden auf beiden Frequenzen.</p>
<h2>2. PrintChat-Server</h2>
<label><span>Serveradresse</span><input id="server" inputmode="url" maxlength="190" autocapitalize="none" autocorrect="off" spellcheck="false" placeholder="https://…"></label>
<label><span>Geräteschlüssel</span><input id="key" maxlength="40" autocapitalize="characters" autocorrect="off" autocomplete="off" spellcheck="false" placeholder="XXXXX-XXXXX-XXXXX-XXXXX-XXXXX"></label>
<p class="leise">Beides bekommst du von der Person, die PrintChat betreibt.</p>
<div id="meldung" role="status" hidden></div>
<button class="haupt" id="los">Speichern und prüfen</button>
</form></main>
<script>
const $=i=>document.getElementById(i);let alt={},laeuft=false;
function sag(t,k){$('meldung').hidden=!t;$('meldung').textContent=t;$('meldung').className=k||''}
function frei(b){laeuft=!b;$('los').disabled=!b}
async function hol(u,o){const c=new AbortController(),t=setTimeout(()=>c.abort(),5000);try{return await fetch(u,{...o,signal:c.signal})}finally{clearTimeout(t)}}
const warte=ms=>new Promise(r=>setTimeout(r,ms));
function name(){return $('wahl').value==='?'?$('ssid').value:$('wahl').value.slice(1)}
function felder(){const o=$('wahl').selectedOptions[0];$('selbst').hidden=$('wahl').value!=='?';
 $('pwfeld').hidden=$('zeig').hidden=!!(o&&o.dataset.offen);$('pw').placeholder=alt.ssid&&name()===alt.ssid?'gespeichert, leer lassen':'';
 $('key').placeholder=alt.schluessel&&$('server').value.trim()===alt.server?'gespeichert, leer lassen':'XXXXX-XXXXX-XXXXX-XXXXX-XXXXX'}
function option(w,t){const o=document.createElement('option');o.value=w;o.textContent=t;$('wahl').append(o);return o}
async function suche(neu){$('neu').disabled=true;const vor=$('wahl').value||(alt.ssid?'='+alt.ssid:'');$('wahl').replaceChildren();option('','Suche WLANs …');
 let l=null;for(let i=0;i<20&&!l;i++){try{const d=await(await hol('/netze'+(neu&&!i?'?neu=1':''))).json();l=d.netze}catch(e){}if(!l)await warte(1000)}
 $('wahl').replaceChildren();option('',l&&l.length?'Bitte auswählen':'Kein WLAN gefunden');
 for(const n of l||[]){const o=option('='+n.ssid,n.ssid+(n.rssi<-80?' (schwach)':''));if(n.offen)o.dataset.offen=1}
 option('?','Anderes WLAN eingeben …');
 if(vor.startsWith('=')&&![...$('wahl').options].some(o=>o.value===vor))option(vor,vor.slice(1)+' (nicht in Reichweite)');
 $('wahl').value=vor;$('neu').disabled=false;felder()}
async function verfolge(){const ende=Date.now()+90000;let da=true;while(Date.now()<ende){await warte(1500);try{const d=await(await hol('/stand')).json();da=true;
 if(d.lauf==='wlan')sag('Verbinde mit dem WLAN …');else if(d.lauf==='server')sag('Das WLAN klappt. Prüfe den Server …');
 else if(d.lauf==='fertig'){alt=d;sag(d.meldung+' Du kannst diese Seite schließen.','gut');frei(true);return}
 else if(d.lauf==='fehler'){alt=d;felder();sag(d.meldung,'schlecht');frei(true);return}}catch(e){if(da)sag('Das Handy hat kurz keine Verbindung zum Gerät. Bitte warten oder wieder mit dem WLAN „'+(alt.name||'PrintChat')+'“ verbinden.');da=false}}
 sag('Keine Antwort mehr. Blinkt die Lampe am Gerät nicht mehr, hat alles geklappt. Blinkt sie, verbinde dich neu mit dem WLAN „'+(alt.name||'PrintChat')+'“.','schlecht');frei(true)}
$('wahl').onchange=()=>{felder();if($('wahl').value==='?')$('ssid').focus()};$('ssid').oninput=$('server').oninput=felder;$('neu').onclick=()=>suche(true);
$('zeig').onclick=()=>{const z=$('pw').type==='password';$('pw').type=z?'text':'password';$('zeig').textContent=z?'Passwort verbergen':'Passwort anzeigen';$('zeig').setAttribute('aria-pressed',z)};
$('f').onsubmit=async e=>{e.preventDefault();if(laeuft)return;if(!name())return sag('Bitte ein WLAN auswählen.','schlecht');frei(false);
 sag('Einen Moment. Das Handy kann dabei kurz die Verbindung verlieren.');
 const b=new URLSearchParams({ssid:name(),passwort:$('pwfeld').hidden?'':$('pw').value,server:$('server').value,schluessel:$('key').value});
 try{const r=await hol('/speichern',{method:'POST',body:b});if(!r.ok){const d=await r.json().catch(()=>({}));sag(d.fehler||'Das hat nicht geklappt.','schlecht');return frei(true)}}catch(x){}
 verfolge()};
(async()=>{for(let i=0;i<5;i++){try{alt=await(await hol('/stand')).json();break}catch(e){await warte(500)}}
 if(alt.name)$('name').textContent=alt.name;$('server').value=alt.server||'';felder();
 if(alt.lauf==='fehler')sag(alt.meldung,'schlecht');if(alt.lauf==='wlan'||alt.lauf==='server'){frei(false);verfolge()}suche(false)})();
</script></body></html>)HTML";
