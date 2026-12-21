"""P1-296 : lecteur YouTube intégré figé sans état « buffering » (publicité, image bloquée).

Le JavaScript de pause qualité (``capture_turbo_routes_v7``) est extrait du source et exécuté sous
Node avec des lecteurs simulés et une horloge simulée : aucun accès YouTube nécessaire.
Vérité attendue : le temps actif (``activeWallSeconds``, qui donne l'instant source des images)
doit rester égal au temps réellement lu par la vidéo, à la détection près, même si le lecteur
reste figé 30 s.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node absent")


def _quality_js() -> str:
    source = (ROOT / "capture_turbo_routes_v7.py").read_text(encoding="utf-8")
    match = re.search(r"quality_js = r'''(.*?)'''", source, re.S)
    assert match, "bloc quality_js introuvable"
    return match.group(1)


HARNESS = r"""
let NOW=1000000;const timers=[];
Date.now=()=>NOW;
function setTimeout(fn,ms){const t={at:NOW+ms,fn,dead:false};timers.push(t);return t}
function clearTimeout(t){if(t)t.dead=true}
const SCEN=__SCEN__;
const parallelSegments=SCEN.segments,playbackRate=1;
const sourceDuration=SCEN.sourceDuration||0;
const segmentStarts=[],segmentEnds=[],currentTimes=[],ytReady=[],ytPlayers=[];
const stalls=SCEN.stalls; // [{player, from (s de lecture du contenu), dur (s réelles)}]
for(let i=0;i<parallelSegments;i++){
  segmentStarts.push(i*1000);segmentEnds.push(i*1000+900);currentTimes.push(i*1000);ytReady.push(true);
  const p={i,t:i*1000,playing:false,stallLeft:0,stallAd:false,adT:0,stallDone:{},lossLeft:0,nextLoss:0,
    state(){return this.stallLeft>0?1:(this.playing?1:2)},
    getCurrentTime(){return this.stallLeft>0&&this.stallAd?this.adT:this.t},getDuration(){return this.stallLeft>0&&this.stallAd?30:3600},
    getPlayerState(){return this.state()},getPlaybackQuality(){return 'hd720'},
    playVideo(){this.playing=true},pauseVideo(){this.playing=false},mute(){},setPlaybackRate(){},seekTo(x){this.t=x;this.seeks=(this.seeks||0)+1}};
  ytPlayers.push(p);
}
let externalFallback=false,stopping=false,startedAt=0,statusLog=[];
let qualityPaused=false,qualityPauseStarted=0,qualityPausedMs=0,qualityRetryTimer=null,lastQualityPauseAt=0;
const recorder={state:'inactive',recordedMs:0,pause(){this.state='paused'},resume(){this.state='recording'}};
function pausePlayers(){ytPlayers.forEach(p=>p.pauseVideo())}
function setStatus(s){statusLog.push(s)}
__JS__
// démarrage : enregistrement + lecture
startedAt=NOW;recorder.state='recording';
const startDelay=SCEN.start_delay_ms||0;if(!startDelay)ytPlayers.forEach(p=>p.playVideo());
for(const p of ytPlayers){const pre=(SCEN.preroll||[]).find(r=>r.player===p.i);if(pre){p.playing=true;p.stallLeft=pre.dur*1000;p.stallAd=true;p.adT=0}}
const STEP=100;let maxErr=0;
for(let ms=0;ms<SCEN.total_ms;ms+=STEP){
  NOW+=STEP;
  if(startDelay&&ms===startDelay)ytPlayers.forEach(p=>{if(!p.playing){p.seekTo(segmentStarts[p.i]);p.seeks=0;p.playVideo()}});
  if(recorder.state==='recording')recorder.recordedMs+=STEP;
  for(const p of ytPlayers){
    // un gel (publicité) démarre quand le contenu atteint `from` ; pendant le gel le lecteur joue la pub
    for(const [k,s] of stalls.entries()){if(s.player===p.i&&!p.stallDone[k]&&p.t-segmentStarts[p.i]>=s.from&&p.playing){p.stallDone[k]=true;p.stallLeft=s.dur*1000;p.stallAd=!!s.ad;p.adT=0}}
    if(p.stallLeft>0){p.stallLeft-=STEP;p.adT+=STEP/1000;continue}
    // micro-coupures sans état « buffering » : le lecteur perd `lose` s toutes les `every` s de lecture
    const mb=(SCEN.micro||[]).find(m=>m.player===p.i);
    if(mb&&p.playing){if(p.lossLeft>0){p.lossLeft-=STEP;continue}if(p.t-segmentStarts[p.i]>=p.nextLoss+mb.every){p.nextLoss=p.t-segmentStarts[p.i];p.lossLeft=mb.lose*1000;continue}}
    if(p.playing)p.t+=STEP/1000;
  }
  timers.filter(t=>!t.dead&&t.at<=NOW).forEach(t=>{t.dead=true;t.fn()});
  if(ms%500===0)adaptiveQualityGuard();
  // erreur = instant source supposé (start + temps actif) − instant réellement lu, pour chaque lecteur
  for(const p of ytPlayers){const err=Math.abs((segmentStarts[p.i]+activeWallSeconds())-p.t);if(err>maxErr)maxErr=err}
}
console.log(JSON.stringify({maxErr,finalErr:ytPlayers.map(p=>(segmentStarts[p.i]+activeWallSeconds())-p.t),
  stallPauseCount,qualityPaused,recorder:recorder.state,status:statusLog,seeks:ytPlayers.map(p=>p.seeks||0)}));
"""


def _run(scenario: dict, js: str | None = None) -> dict:
    code = HARNESS.replace("__SCEN__", json.dumps(scenario)).replace("__JS__", js if js is not None else _quality_js())
    # --jitless : quatre échecs ponctuels en CI (stallPauseCount 3 au lieu de 1) alors que tout est simulé ; seule la compilation à
    # la volée de Node dépend de la charge de la machine. Interpréteur seul = même calcul à chaque exécution.
    out = subprocess.run([NODE, "--jitless", "-e", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    # diagnostic d'un échec ponctuel vu une fois en CI (passage 394) : version de Node et sortie d'erreur
    res["_node"] = subprocess.run([NODE, "--version"], capture_output=True, text=True).stdout.strip()
    res["_stderr"] = out.stderr[-500:]
    return res


def test_un_lecteur_fige_30_s_ne_decale_pas_la_chronologie():
    res = _run({"segments": 1, "total_ms": 80_000, "stalls": [{"player": 0, "from": 10, "dur": 30}]})
    assert res["stallPauseCount"] == 1, json.dumps(res, ensure_ascii=False)
    assert res["qualityPaused"] is False and res["recorder"] == "recording", json.dumps(res, ensure_ascii=False)
    # décalage borné par le délai de détection pendant le gel, et ~0 après la reprise (jamais 30 s)
    assert res["maxErr"] < 2.0, json.dumps(res, ensure_ascii=False)
    assert abs(res["finalErr"][0]) < 0.3, json.dumps(res, ensure_ascii=False)  # après la reprise : plus aucun décalage
    assert any("figé ou décalé" in s for s in res["status"])
    assert any("reparti" in s for s in res["status"])


def test_sans_correctif_le_gel_decale_tout_le_reste_du_match():
    """Témoin : l'ancienne garde (état 3 / qualité « small » seulement) laisse filer 30 s de décalage."""
    js = _quality_js()
    js = js.replace("const stalled=embeddedPlayersStalled();if(stalled.length)enterStallPause(stalled)", "")
    res = _run({"segments": 1, "total_ms": 80_000, "stalls": [{"player": 0, "from": 10, "dur": 30}]}, js)
    assert res["maxErr"] > 25.0


def test_mosaique_seul_le_lecteur_fige_continue_les_autres_attendent():
    res = _run({"segments": 4, "total_ms": 90_000,
                "stalls": [{"player": 2, "from": 15, "dur": 20}, {"player": 0, "from": 40, "dur": 8}]})
    assert res["stallPauseCount"] == 2
    assert res["maxErr"] < 2.0, json.dumps(res, ensure_ascii=False)
    assert all(abs(e) < 0.3 for e in res["finalErr"]), json.dumps(res, ensure_ascii=False)


def test_lecture_normale_aucune_pause():
    res = _run({"segments": 4, "total_ms": 60_000, "stalls": []})
    assert res["stallPauseCount"] == 0
    assert res["maxErr"] < 0.2


def test_lecteur_jamais_reparti_reprise_forcee_signalee():
    res = _run({"segments": 1, "total_ms": 130_000, "stalls": [{"player": 0, "from": 5, "dur": 200}]})
    assert any("reprise forcée" in s and "vérifier" in s for s in res["status"])
    # contrôle abandonné pour ce lecteur : pas de boucle de pauses de 90 s, l'enregistrement continue
    assert res["stallPauseCount"] == 1 and res["recorder"] == "recording" and res["qualityPaused"] is False


def test_publicite_qui_remplace_la_video_et_son_temps():
    """Pendant une publicité, le lecteur peut renvoyer le temps et la durée de la publicité (qui avancent)."""
    res = _run({"segments": 1, "total_ms": 80_000, "stalls": [{"player": 0, "from": 12, "dur": 25, "ad": True}]})
    assert res["stallPauseCount"] == 1
    assert abs(res["finalErr"][0]) < 0.3, json.dumps(res, ensure_ascii=False)


def test_publicite_temps_avance_sans_correctif_decale():
    js = _quality_js().replace("const stalled=embeddedPlayersStalled();if(stalled.length)enterStallPause(stalled)", "")
    res = _run({"segments": 1, "total_ms": 80_000, "stalls": [{"player": 0, "from": 12, "dur": 25, "ad": True}]}, js)
    assert abs(res["finalErr"][0]) > 20.0


def test_micro_coupures_accumulees_restent_bornees():
    """0,4 s perdues toutes les 5 s sans état « buffering » : 7 s de dérive en 90 s sans correctif."""
    scen = {"segments": 2, "total_ms": 90_000, "stalls": [], "micro": [{"player": 1, "every": 5, "lose": 0.4}]}
    res = _run(scen)
    assert res["maxErr"] < DRIFT_BOUND, json.dumps(res, ensure_ascii=False)
    assert all(abs(e) < DRIFT_BOUND for e in res["finalErr"]), json.dumps(res, ensure_ascii=False)
    js = _quality_js().replace("const stalled=embeddedPlayersStalled();if(stalled.length)enterStallPause(stalled)", "")
    assert _run(scen, js)["maxErr"] > 5.0


DRIFT_BOUND = 1.7  # seuil de détection 1,2 s + une période de contrôle (0,5 s)


def test_retard_de_demarrage_des_lecteurs_rattrape():
    """Le lecteur démarre 1,8 s après l'enregistrement (rappel de playPlayers) : décalage permanent sans correctif."""
    scen = {"segments": 2, "total_ms": 40_000, "stalls": [], "start_delay_ms": 1800}
    res = _run(scen)
    assert all(abs(e) < 0.3 for e in res["finalErr"]), json.dumps(res, ensure_ascii=False)
    js = _quality_js().replace("const stalled=embeddedPlayersStalled();if(stalled.length)enterStallPause(stalled)", "")
    assert all(abs(e) > 1.5 for e in _run(scen, js)["finalErr"])


def test_publicite_d_avant_match_rattrapee():
    scen = {"segments": 1, "total_ms": 70_000, "stalls": [], "sourceDuration": 900,
            "preroll": [{"player": 0, "dur": 20}]}
    res = _run(scen)
    assert abs(res["finalErr"][0]) < 0.3, json.dumps(res, ensure_ascii=False)
    js = _quality_js().replace("const stalled=embeddedPlayersStalled();if(stalled.length)enterStallPause(stalled)", "")
    assert abs(_run(scen, js)["finalErr"][0]) > 15
