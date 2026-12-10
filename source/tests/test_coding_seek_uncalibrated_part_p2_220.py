"""P2-220 : page « Coder le match » d'un match en plusieurs liens YouTube. Dans une partie dont les parties précédentes
n'ont jamais été ouvertes (durées inconnues, instant de chronologie NaN), les boutons « −5 s / +5 s » et les flèches
du clavier ne faisaient RIEN (NaN + 5 refusé par le lecteur). Ils se déplacent maintenant dans la partie ; l'instant
de chronologie reste non enregistré (jamais deviné)."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

STUB = """window.YT={Player:function(id,o){const s=this;s.t=0;s.calls=[];window.__yt=s;s.d=0;
s.getCurrentTime=()=>s.t;s.seekTo=(x)=>{s.calls.push(['seek',x]);s.t=x};
s.loadVideoById=(a)=>{s.calls.push(['load',a.videoId]);s.t=a.startSeconds||0};s.getDuration=()=>s.d;
s.getPlayerState=()=>2;s.pauseVideo=()=>{};s.playVideo=()=>{};s.setPlaybackRate=()=>{};
setTimeout(()=>o.events.onReady&&o.events.onReady(),10)}};setTimeout(()=>window.onYouTubeIframeAPIReady(),0);"""


def _coding_html():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2220-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "extra_video_urls": "https://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/CCCCCCCCCCC", "input_device": "phone"},
        follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    return client.get(f"/matches/{match_id}/codage").text


def _run(calibrate_first: bool):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    html = _coding_html()

    def handle(route):
        url = route.request.url
        if "iframe_api" in url:
            return route.fulfill(body=STUB, content_type="text/javascript")
        if url == "http://aqua.test/codage":
            return route.fulfill(body=html, content_type="text/html")
        return route.fulfill(body="")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", handle)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("http://aqua.test/codage")
        page.wait_for_timeout(300)
        if calibrate_first:  # partie 1 ouverte : le lecteur relève sa durée
            page.evaluate("window.__yt.d=600")
            page.wait_for_timeout(400)
            page.evaluate("window.__yt.d=0")
        page.click('[data-part="1"]')
        page.evaluate("window.__yt.t=30")
        page.click('[data-seek="5"]')
        page.keyboard.press("ArrowRight")
        page.click('[data-seek="-5"]')
        state = page.evaluate("({calls: window.__yt.calls, info: document.getElementById('ytPartInfo').textContent})")
        browser.close()
    assert not errors, errors
    return state


def test_seek_buttons_move_inside_an_uncalibrated_part():
    state = _run(calibrate_first=False)
    seeks = [c[1] for c in state["calls"] if c[0] == "seek"]
    assert seeks == [35, 40, 35], state
    assert "ouvrir d'abord les parties précédentes" in state["info"]


def test_seek_buttons_unchanged_in_a_calibrated_part():
    state = _run(calibrate_first=True)
    seeks = [c[1] for c in state["calls"] if c[0] == "seek"]
    assert seeks == [35, 40, 35], state
    assert "début à 10:00" in state["info"]
