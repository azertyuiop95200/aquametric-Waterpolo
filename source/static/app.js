// Legacy regression contract only — no separate UI entry is rendered: ['/knowledge','/tactical-chess'] /static/video-session-elite.html Analyse vidéo élite
if(location.pathname==='/tactical-chess'){
  location.replace('/knowledge');
}

function seekMatchVideo(seconds){
  const localVideo=document.getElementById('video');
  if(localVideo){localVideo.currentTime=seconds;localVideo.play().catch(()=>{});return;}
  const youtube=document.getElementById('yt');
  if(youtube && youtube.contentWindow){
    youtube.contentWindow.postMessage(JSON.stringify({event:'command',func:'seekTo',args:[seconds,true]}),'*');
    youtube.contentWindow.postMessage(JSON.stringify({event:'command',func:'playVideo',args:[]}),'*');
  }
}
document.querySelectorAll('.timeline').forEach(btn=>btn.addEventListener('click',()=>{const sec=parseFloat(btn.dataset.second||0);seekMatchVideo(sec);const evidenceSecond=document.getElementById('evidence-second');if(evidenceSecond)evidenceSecond.value=sec;const evidenceEvent=document.getElementById('evidence-event');if(evidenceEvent&&btn.dataset.eventId)evidenceEvent.value=btn.dataset.eventId;}));
const hashMatch=location.hash.match(/^#t=(\d+(?:\.\d+)?)$/);if(hashMatch){setTimeout(()=>seekMatchVideo(parseFloat(hashMatch[1])),400);}

// V12.1 mobile navigation. Opening/closing never changes the URL or page state.
const sidebar=document.getElementById('sidebar');
const menuToggle=document.querySelector('[data-menu-toggle]');
const menuBackdrop=document.querySelector('[data-menu-backdrop]');
const menuClose=document.querySelector('[data-menu-close]');
function setMenu(open){
  if(!sidebar)return;
  const shouldOpen=!!open;
  sidebar.classList.toggle('open',shouldOpen);
  const mobile=window.innerWidth<=900;
  sidebar.setAttribute('aria-hidden',(!mobile||shouldOpen)?'false':'true');
  sidebar.inert=mobile&&!shouldOpen;
  document.body.classList.toggle('menu-open',shouldOpen);
  if(menuToggle)menuToggle.setAttribute('aria-expanded',shouldOpen?'true':'false');
  if(menuBackdrop)menuBackdrop.classList.toggle('open',shouldOpen);
}
function toggleMenu(e){if(e){e.preventDefault();e.stopPropagation();}setMenu(!sidebar?.classList.contains('open'));}
setMenu(false);
if(menuToggle)menuToggle.addEventListener('click',toggleMenu,{passive:false});
if(menuClose)menuClose.addEventListener('click',()=>setMenu(false));
if(menuBackdrop)menuBackdrop.addEventListener('click',()=>setMenu(false));
document.addEventListener('pointerdown',e=>{
  if(!sidebar?.classList.contains('open'))return;
  if(sidebar.contains(e.target)||menuToggle?.contains(e.target))return;
  setMenu(false);
});
document.addEventListener('keydown',e=>{if(e.key==='Escape')setMenu(false);});
window.addEventListener('resize',()=>setMenu(window.innerWidth<=900&&sidebar?.classList.contains('open')));
document.querySelectorAll('.side-nav a').forEach(a=>a.addEventListener('click',()=>setMenu(false)));

document.querySelectorAll('[data-tabs]').forEach(group => {
  const buttons = group.querySelectorAll('[data-tab]');
  const scope = group.parentElement || document;
  buttons.forEach(btn => btn.addEventListener('click', () => {
    buttons.forEach(x => x.classList.remove('active'));
    scope.querySelectorAll('.tab-panel').forEach(x => x.classList.remove('active'));
    btn.classList.add('active');
    const panel = scope.querySelector(`[data-panel="${btn.dataset.tab}"]`);
    if (panel) panel.classList.add('active');
  }));
});

document.querySelectorAll('[data-refresh-control]').forEach(el=>el.remove());

const dragSelectors='.table-wrap,.transfer-table,.roster-table,.coverage-table,.metric-ribbon,.factor-table,.section-tabs,[data-drag-scroll]';
document.querySelectorAll(dragSelectors).forEach(el=>{
  el.classList.add('drag-scroll');
  let active=false,startX=0,startScroll=0;
  el.addEventListener('pointerdown',e=>{
    if(e.pointerType==='touch'||e.button!==0||el.scrollWidth<=el.clientWidth||e.target.closest('a,button,input,select,textarea,label'))return;
    active=true;startX=e.clientX;startScroll=el.scrollLeft;el.classList.add('dragging');el.setPointerCapture?.(e.pointerId);
  });
  el.addEventListener('pointermove',e=>{if(active){el.scrollLeft=startScroll-(e.clientX-startX);e.preventDefault();}});
  const end=e=>{if(!active)return;active=false;el.classList.remove('dragging');try{el.releasePointerCapture?.(e.pointerId);}catch(_){}};
  el.addEventListener('pointerup',end);el.addEventListener('pointercancel',end);el.addEventListener('lostpointercapture',()=>{active=false;el.classList.remove('dragging');});
});

// Existing remote-URL matches get the same Ultimate Analyst entry point as
// the dedicated "Analyze from URL" creation path. This is injected only when
// the match workspace actually contains a remote provider video.
(function addUrlAnalysisEntry(){
  const matchPath=location.pathname.match(/^\/matches\/(\d+)\/?$/);
  if(!matchPath)return;
  const panel=document.querySelector('.video-panel');
  if(!panel||document.getElementById('url-analysis-entry'))return;
  const remoteVideo=panel.querySelector('iframe#yt')||panel.querySelector('a[href^="http"]');
  const localVideo=panel.querySelector('video#video');
  if(!remoteVideo||localVideo)return;
  const form=document.createElement('form');
  form.id='url-analysis-entry';
  form.method='post';
  form.action=`/matches/${matchPath[1]}/url-analysis/start`;
  form.style.margin='12px 0';
  form.innerHTML='<button class="btn intelligence-cta" type="submit">Analyser l’URL · Ultimate Analyst</button><small style="display:block;margin-top:6px">Même grille minimum que l’upload : tirs, passes, pertes, possessions, transitions, phases, décisions et joueuses.</small>';
  const anchor=panel.querySelector('.video-wrap')||remoteVideo.parentElement||panel.firstElementChild;
  anchor?.insertAdjacentElement('afterend',form);
})();

// Extension dictionaries are loaded after the core i18n scripts have initialized.
window.addEventListener('DOMContentLoaded',()=>{
  if(document.querySelector('script[data-aquametric-i18n-v125]'))return;
  const script=document.createElement('script');
  script.src='/static/i18n-v125.js?v=12.5.0';
  script.dataset.aquametricI18nV125='1';
  document.body.appendChild(script);
});

// P2-121 — vidéo illisible dans ce navigateur (codec HEVC/H.265 d'iPhone, fichier absent…) :
// au lieu d'un lecteur noir muet, un message en français. Le défaut de lecture ne touche pas l'analyse.
(function videoPlaybackNotice(){
  const MSG='Cette vidéo ne peut pas être lue dans ce navigateur (fichier indisponible ou codec non pris en charge, par exemple HEVC/H.265 filmé sur iPhone). Les statistiques et l’analyse ne sont pas affectées. Essayez Safari ou un Chrome / Edge récent, ou réimportez la vidéo en .mp4 H.264.';
  function flag(video,force){
    if(!video||video.tagName!=='VIDEO'||video.dataset.playbackNotice||video.srcObject)return;
    const code=video.error&&video.error.code;
    if(!force&&code!==3&&code!==4)return;
    video.dataset.playbackNotice='1';
    const note=document.createElement('div');
    note.className='notice video-playback-notice';
    note.setAttribute('role','status');
    note.textContent=MSG;
    video.insertAdjacentElement('afterend',note);
  }
  document.addEventListener('error',e=>{
    const t=e.target;
    if(!t||!t.tagName)return;
    if(t.tagName==='VIDEO')flag(t,false);
    else if(t.tagName==='SOURCE'&&t.parentElement&&t.parentElement.tagName==='VIDEO'){
      const sources=t.parentElement.querySelectorAll('source');
      if(sources[sources.length-1]===t)flag(t.parentElement,true);
    }
  },true);
  document.querySelectorAll('video').forEach(v=>flag(v,false));
})();

// P2-338 : un seul envoi par formulaire POST classique (double clic = un seul club / équipe / joueuse / séance).
// Écouteur sur window (dernier de la remontée) : les formulaires gérés en JavaScript (preventDefault) et ceux qui ont
// leur propre garde-fou (« Nouvelle analyse », data-sending) passent avant et ne sont pas touchés. Le bouton n'est pas
// désactivé (il sortirait des données envoyées). Libéré au retour arrière (pageshow) et après 15 s (téléchargement).
window.addEventListener('submit',e=>{
  const form=e.target;
  if(e.defaultPrevented||!(form instanceof HTMLFormElement))return;
  if((form.getAttribute('method')||'get').toLowerCase()!=='post'||form.target||form.hasAttribute('data-allow-resubmit'))return;
  if(form.dataset.oneSubmit){e.preventDefault();return;}
  form.dataset.oneSubmit='1';form.setAttribute('aria-busy','true');
  setTimeout(()=>{delete form.dataset.oneSubmit;form.removeAttribute('aria-busy');},15000);
});
window.addEventListener('pageshow',()=>document.querySelectorAll('form[data-one-submit]').forEach(f=>{delete f.dataset.oneSubmit;f.removeAttribute('aria-busy');}));
