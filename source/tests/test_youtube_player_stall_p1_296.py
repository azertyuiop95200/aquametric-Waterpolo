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
const segmentStarts=[],segmentEnds=[],currentTimes=[],ytReady=[],ytPlayers=[];
const stalls=SCEN.stalls; // [{player, from (s de lecture du contenu), dur (s réelles)}]
for(let i=0;i<parallelSegments;i++){
  segmentStarts.push(i*1000);segmentEnds.push(i*1000+900);currentTimes.push(i*1000);ytReady.push(true);
  const p={i,t:i*1000,playing:false,stallLeft:0,stallDone:{},state(){return this.stallLeft>0?1:(this.playing?1:2)},
    getCurrentTime(){return this.t},getPlayerState(){return this.state()},getPlaybackQuality(){return 'hd720'},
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
startedAt=NOW;recorder.state='recording';ytPlayers.forEach(p=>p.playVideo());
const STEP=100;let maxErr=0;
for(let ms=0;ms<SCEN.total_ms;ms+=STEP){
  NOW+=STEP;
  if(recorder.state==='recording')recorder.recordedMs+=STEP;
  for(const p of ytPlayers){
    // un gel (publicité) démarre quand le contenu atteint `from` ; pendant le gel le lecteur joue la pub
    for(const [k,s] of stalls.entries()){if(s.player===p.i&&!p.stallDone[k]&&p.t-segmentStarts[p.i]>=s.from&&p.playing){p.stallDone[k]=true;p.stallLeft=s.dur*1000}}
    if(p.stallLeft>0){p.stallLeft-=STEP;continue}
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
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_un_lecteur_fige_30_s_ne_decale_pas_la_chronologie():
    res = _run({"segments": 1, "total_ms": 80_000, "stalls": [{"player": 0, "from": 10, "dur": 30}]})
    assert res["stallPauseCount"] == 1
    assert res["qualityPaused"] is False and res["recorder"] == "recording"
    # décalage borné par le délai de détection pendant le gel, et ~0 après la reprise (jamais 30 s)
    assert res["maxErr"] < 2.0, res
    assert abs(res["finalErr"][0]) < 0.3, res  # après la reprise : plus aucun décalage
    assert any("figé" in s for s in res["status"])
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
    assert res["maxErr"] < 2.0, res
    assert all(abs(e) < 0.3 for e in res["finalErr"]), res


def test_lecture_normale_aucune_pause():
    res = _run({"segments": 4, "total_ms": 60_000, "stalls": []})
    assert res["stallPauseCount"] == 0
    assert res["maxErr"] < 0.2


def test_lecteur_jamais_reparti_reprise_forcee_signalee():
    res = _run({"segments": 1, "total_ms": 130_000, "stalls": [{"player": 0, "from": 5, "dur": 200}]})
    assert res["recorder"] == "recording" or res["stallPauseCount"] >= 1
    assert any("reprise forcée" in s and "vérifier" in s for s in res["status"])
