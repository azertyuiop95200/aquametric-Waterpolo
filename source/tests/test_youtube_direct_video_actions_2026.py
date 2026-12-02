"""Direct public-YouTube to provider, local clip timestamps, resumed stats, auth."""
import json
import time
import uuid
from unittest.mock import patch

import httpx
import pytest
from services.video_action_provider import VideoActionError
from fastapi.testclient import TestClient

from main import app
from db import SessionLocal
from models import VideoActionAnalysis
from services import youtube_direct_actions as yt
from services.video_action_schema import ActionObservation, SegmentObservation
from services.video_action_runner import normalize_observations


def login(client):
    email=f"youtube-direct-{uuid.uuid4().hex}@example.com"
    signed=client.post("/register",data={"email":email,"password":"Password123!"},follow_redirects=False)
    assert signed.status_code==303


def create_match(client):
    created=client.post("/analysis/url/create",data={
        "team_name":"Club de test","opponent":"Adversaire de test",
        "video_url":"https://www.youtube.com/watch?v=f_WzRHjybgU",
        "input_device":"phone"},follow_redirects=False)
    assert created.status_code==303
    return int(created.headers["location"].split("/matches/")[1].split("/")[0])


def observation(kind="goal",second=12,side="for"):
    return ActionObservation(second=second,event_type=kind,side=side,confidence=.94,
        evidence="Action synthétique utilisée pour valider le transport API uniquement.",
        team_evidence="La tenue du joueur permet de déterminer l'équipe de test.").model_dump()


def test_youtube_url_allowlist_no_ssrf_and_no_timestamp_loss():
    ok=[
      "https://www.youtube.com/watch?v=f_WzRHjybgU&t=40",
      "https://youtu.be/f_WzRHjybgU",
      "https://m.youtube.com/watch?v=f_WzRHjybgU",
      "https://www.youtube.com/live/f_WzRHjybgU",
    ]
    assert all(yt.canonical_public_youtube(x)=="https://www.youtube.com/watch?v=f_WzRHjybgU" for x in ok)
    for url in [
      "http://www.youtube.com/watch?v=f_WzRHjybgU",
      "https://youtube.com.evil.test/watch?v=f_WzRHjybgU",
      "https://www.youtube.com@evil.test/watch?v=f_WzRHjybgU",
      "https://www.youtube.com/watch?v=f_WzRHjybgU&v=other_id1",
      "https://www.youtube.com/watch?v=../../private",
      "https://127.0.0.1/watch?v=f_WzRHjybgU",
    ]:
        with pytest.raises(ValueError):
            yt.canonical_public_youtube(url)
    import os
    os.environ["AQUAMETRIC_PASSING_PASS"]="0"
    try:
        plans=yt.action_plan(125)
    finally:
        os.environ.pop("AQUAMETRIC_PASSING_PASS",None)
    assert [(s["start"],s["end"]) for s in plans]==[(0,60),(60,120),(120,125)]
    with pytest.raises(ValueError):
        yt.action_plan(4*3600+1)
    with pytest.raises(ValueError):
        yt.action_plan(float("nan"))


def test_gemini_youtube_request_uses_clipped_video_uri_and_validated_events(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS","1")
    monkeypatch.setenv("GEMINI_API_KEY","fake-for-unit-test")
    observed=[]
    def transport(request):
        observed.append(json.loads(request.content))
        return httpx.Response(200,json={"status":"completed","steps":[{
            "type":"model_output","content":[{"type":"text",
             "text":SegmentObservation(scene="water_polo",actions=[
                ActionObservation.model_validate(observation(second=8))],
                observability=[],summary="Action fictive de test").model_dump_json()}]}]})
    original=httpx.Client
    with patch("httpx.Client",side_effect=lambda **kwargs:original(
        transport=httpx.MockTransport(transport),**kwargs)):
        clip={"index":1,"start":60,"end":120,"clip_start":60,"clip_end":120}
        result=yt.analyze_public_youtube_segment("https://youtu.be/f_WzRHjybgU",clip,
              team="Équipe A",opponent="Équipe B")
    assert result["actions"][0]["second"]==68
    sent=observed[0]
    assert sent["input"][0]["uri"]=="https://www.youtube.com/watch?v=f_WzRHjybgU"
    assert sent["input"][0]["processing"]["start_offset"] in (60, "60s")
    assert sent["input"][0]["processing"]["end_offset"] in (120, "120s")
    assert sent["model"]=="gemini-3.8-flash"
    assert "fake-for-unit-test" not in json.dumps(sent)


def test_autostart_youtube_direct_without_capture_and_resume_idempotently(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS","1")
    monkeypatch.setenv("GEMINI_API_KEY","fake-for-test")
    invoked=[]
    def provider(url,segment,*,team,opponent,timeout):
        invoked.append(segment["index"])
        return normalize_observations({"scene":"water_polo","actions":[observation(
            kind="goal" if segment["index"]==0 else "save",second=11,
            side="for" if segment["index"]==0 else "against")],
            "observability":[],"summary":"Clip synthétique de test"},
            segment)
    monkeypatch.setattr(yt,"analyze_public_youtube_segment",provider)
    with TestClient(app) as coach:
        login(coach)
        match_id=create_match(coach)
        before=coach.get(f"/matches/{match_id}/analysis/actions/live").json()
        assert before["counted_events"]==0
        with patch.object(yt,"analyze_public_youtube_segment",provider):
            start=coach.post(f"/matches/{match_id}/analysis/youtube/direct",
                data={"duration_minutes":"2"},follow_redirects=False)
        assert start.status_code==303,start.text
        assert sorted(invoked)==[0,1]
        result=coach.get(f"/matches/{match_id}/analysis/actions/live").json()
        assert result["completed"]==2 and result["total"]==2
        assert result["sides"]["for"]["goals"]==1
        assert result["sides"]["for"]["shots"]==1
        assert result["sides"]["against"]["saves"]==1
        assert result["sources"][0]["coverage_percent"]==100
        assert len(result["recent_events"])==2
        with SessionLocal() as db:
            from models import Match
            match=db.get(Match,match_id)
            assert not match.events
            run=db.query(VideoActionAnalysis).filter(
                VideoActionAnalysis.match_id==match_id).first()
            assert run.source_kind=="youtube_direct"
        report=coach.get(f"/matches/{match_id}/analysis/result")
        assert report.status_code==200
        assert 'id="directYoutubeAnalysis"' in report.text
        # Repeated submit cannot re-request/charge already completed intervals.
        again=coach.post(f"/matches/{match_id}/analysis/youtube/direct",
            data={"duration_minutes":"2"},follow_redirects=False)
        assert again.status_code==303 and sorted(invoked)==[0,1]
        url=coach.get(f"/matches/{match_id}/analysis/actions/{run.id}/{result['recent_events'][0].get('key','irrelevant')}/clip",follow_redirects=False)
        # Above UI doesn't expose the action key; get an actual one from report.
        from services.video_action_report import action_report
        with SessionLocal() as db:
            match=db.get(Match,match_id)
            key=action_report(db,match,run=db.get(VideoActionAnalysis,run.id))["events"][0]["key"]
        clip=coach.get(f"/matches/{match_id}/analysis/actions/{run.id}/{key}/clip",follow_redirects=False)
        assert clip.status_code==307
        assert "youtube.com/watch" in clip.headers["location"]
        assert "t=11s" in clip.headers["location"]
        with TestClient(app) as outsider:
            login(outsider)
            assert outsider.post(f"/matches/{match_id}/analysis/youtube/direct",
                data={"duration_minutes":"2"},follow_redirects=False).status_code==404
            assert outsider.get(f"/matches/{match_id}/analysis/actions/live").status_code==404


def test_direct_youtube_without_provider_never_fabricates_stats(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY",raising=False)
    with TestClient(app) as coach:
        login(coach);mid=create_match(coach)
        not_ready=coach.post(f"/matches/{mid}/analysis/youtube/direct",
            data={"duration_minutes":"80"},follow_redirects=False)
        assert not_ready.status_code==503
        empty=coach.get(f"/matches/{mid}/analysis/actions/live").json()
        assert empty["counted_events"]==0
        assert empty["sides"]["for"]["goals"]==0
        assert empty["accuracy_verified"] is False


def test_separate_youtube_quarters_preserved_without_double_counting_primary_capture(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS","1")
    monkeypatch.setenv("GEMINI_API_KEY","unit-test-placeholder")
    def provider(url,segment,*,team,opponent,timeout):
        return normalize_observations({
            "scene":"water_polo","actions":[observation("goal",second=7)],
            "observability":[],"summary":"Point synthétique pour la suite de tests"},
            segment)
    monkeypatch.setattr(yt,"analyze_public_youtube_segment",provider)
    with TestClient(app) as client:
        login(client);mid=create_match(client)
        # Simulate a valid prior browser capture of the PRIMARY YouTube only.
        monkeypatch.setenv("AQUAMETRIC_PASSING_PASS","0")
        plan=yt.action_plan(60)
        plan[0]["status"]="complete"
        plan[0]["result"]=normalize_observations({
            "scene":"water_polo","actions":[observation("goal",second=7)],
            "observability":[],"summary":"Capture fictive primaire"},plan[0])
        with SessionLocal() as db:
            db.add(VideoActionAnalysis(match_id=mid,fingerprint=uuid.uuid4().hex,
                status="complete",model="synthetic-fixture",
                source_kind="browser_capture",source_path="/tmp/capture-primary.webm",
                segments_json=json.dumps(plan),duration_seconds=60,updated_at=time.time()))
            db.commit()
        link="https://www.youtube.com/watch?v=abc123XYZ_2"
        added=client.post(f"/matches/{mid}/segments",data={
            "period":"2","label":"Q2","video_url":link,
            "youtube_duration_minutes":"1"},follow_redirects=False)
        assert added.status_code==303,added.text
        rows=client.get(f"/api/matches/{mid}/segments").json()["segments"]
        q2=next(s for s in rows if s["period"]==2)
        assert q2["source_type"]=="youtube"
        stats=client.get(f"/matches/{mid}/analysis/actions/live").json()
        assert stats["completed"]==2
        assert stats["sides"]["for"]["goals"]==2  # primary capture + Q2 direct, two different quarters
        report=client.get(f"/matches/{mid}/analysis/result")
        assert report.status_code==200
        assert f"/matches/{mid}/segments/{q2['id']}/youtube/direct" in report.text
        # The direct route for appended Q2 is idempotent.
        again=client.post(f"/matches/{mid}/segments/{q2['id']}/youtube/direct",
            data={"duration_minutes":"1"},follow_redirects=False)
        assert again.status_code==303
        # Primary direct analysis supersedes primary capture, but NOT Q2.
        primary=client.post(f"/matches/{mid}/analysis/youtube/direct",
            data={"duration_minutes":"1"},follow_redirects=False)
        assert primary.status_code==303
        after=client.get(f"/matches/{mid}/analysis/actions/live").json()
        assert after["completed"]==2
        assert after["sides"]["for"]["goals"]==2
        assert len(after["sources"])==2


def test_offset_format_fallback_and_precise_error(monkeypatch):
    """400 sur le format des bornes -> nouvel essai avec l'autre format ; autre 400 -> erreur détaillée."""
    import services.video_action_provider as vp
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS","1")
    monkeypatch.setenv("GEMINI_API_KEY","AQ.fake-secret-for-unit-test")
    vp._OFFSET_STYLE["value"]="number"
    seen=[]
    def transport(request):
        body=json.loads(request.content); seen.append(body["input"][0]["processing"]["start_offset"])
        if isinstance(seen[-1],(int,float)):
            return httpx.Response(400,json={"error":{"message":"Invalid value at 'input[0].processing.start_offset'"}})
        return httpx.Response(400,json={"error":{"message":"Model is overloaded key=AQ.fake-secret-for-unit-test"}})
    original=httpx.Client
    with patch("httpx.Client",side_effect=lambda **kwargs:original(transport=httpx.MockTransport(transport),**kwargs)):
        clip={"index":1,"start":60,"end":120,"clip_start":60,"clip_end":120}
        with pytest.raises(VideoActionError) as info:
            yt.analyze_public_youtube_segment("https://youtu.be/f_WzRHjybgU",clip,team="A",opponent="B")
    assert seen==[60.0,"60s"]
    assert info.value.code=="request_rejected" and "HTTP 400" in str(info.value)
    assert "fake-secret" not in str(info.value)
    vp._OFFSET_STYLE["value"]="number"


def test_overloaded_model_falls_back_to_next_model(monkeypatch):
    import services.video_action_provider as vp
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS","1")
    monkeypatch.setenv("GEMINI_API_KEY","fake-key")
    monkeypatch.setenv("AQUAMETRIC_VIDEO_MODEL_FALLBACKS","backup-model")
    monkeypatch.setattr("time.sleep",lambda s:None)
    vp._MODEL_STATE["active"]=None
    models=[]
    def transport(request):
        body=json.loads(request.content); models.append(body["model"])
        if body["model"]=="gemini-3.8-flash":
            return httpx.Response(503,json={"error":{"message":"gemini-3.8-flash is currently experiencing high demand"}})
        return httpx.Response(200,json={"status":"completed","steps":[{"type":"model_output","content":[{"type":"text",
            "text":SegmentObservation(scene="water_polo",actions=[],observability=[],summary="Aucune action visible ici").model_dump_json()}]}]})
    original=httpx.Client
    with patch("httpx.Client",side_effect=lambda **kwargs:original(transport=httpx.MockTransport(transport),**kwargs)):
        clip={"index":1,"start":60,"end":120,"clip_start":60,"clip_end":120}
        yt.analyze_public_youtube_segment("https://youtu.be/f_WzRHjybgU",clip,team="A",opponent="B")
    assert models==["gemini-3.8-flash","gemini-3.8-flash","backup-model"]
    assert vp._MODEL_STATE["active"]=="backup-model"
    vp._MODEL_STATE["active"]=None


def test_schema_too_complex_retries_without_schema(monkeypatch):
    import services.video_action_provider as vp
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS","1")
    monkeypatch.setenv("GEMINI_API_KEY","fake-key")
    vp._MODEL_STATE["active"]=None
    sent=[]
    def transport(request):
        body=json.loads(request.content); sent.append("schema" in body["response_format"])
        if "schema" in body["response_format"]:
            return httpx.Response(400,json={"error":{"message":"The specified schema produces a constraint that has too many states for serving."}})
        return httpx.Response(200,json={"status":"completed","steps":[{"type":"model_output","content":[{"type":"text",
            "text":SegmentObservation(scene="water_polo",actions=[],observability=[],summary="Aucune action visible ici").model_dump_json()}]}]})
    original=httpx.Client
    with patch("httpx.Client",side_effect=lambda **kwargs:original(transport=httpx.MockTransport(transport),**kwargs)):
        clip={"index":1,"start":60,"end":120,"clip_start":60,"clip_end":120}
        out=yt.analyze_public_youtube_segment("https://youtu.be/f_WzRHjybgU",clip,team="A",opponent="B")
    assert sent==[True,False] and out["scene"]=="water_polo"


def test_tolerant_parsing_keeps_valid_actions_and_drops_invalid_ones():
    from services.video_action_schema import parse_segment_observation
    text = '```json\n{"scene":"water_polo","actions":[' \
        '{"second":3,"event_type":"goal","side":"for","confidence":0.9,"evidence":"Ballon lâché vers la cage puis dans le filet","team_evidence":"bonnet blanc attaque à droite","zone":"near_post"},' \
        '{"second":5,"event_type":"swim","side":"for","confidence":0.5,"evidence":"nage seule","team_evidence":"x"}],"summary":"ok"}\n```'
    parsed, dropped = parse_segment_observation(text)
    assert dropped == 1 and [a["event_type"] for a in parsed["actions"]] == ["goal"]
    assert parsed["actions"][0]["zone"] == "unknown"
    empty, _ = parse_segment_observation('{"actions":[]}')
    assert empty["scene"] == "unreadable" and empty["actions"] == []


def test_per_minute_rate_limit_waits_and_retries(monkeypatch):
    import services.video_action_provider as vp
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS","1")
    monkeypatch.setenv("GEMINI_API_KEY","fake-key")
    slept=[]
    monkeypatch.setattr("time.sleep",lambda s:slept.append(s))
    vp._MODEL_STATE["active"]=None; vp._RATE.update(rpm=0, next=0.0)
    calls=[]
    def transport(request):
        calls.append(1)
        if len(calls)==1:
            return httpx.Response(429,json={"error":{"message":"Rate limit exceeded for model gemini-3-flash (limit: 5 requests per minute on Free Tier). Please retry in 33s"}})
        return httpx.Response(200,json={"status":"completed","steps":[{"type":"model_output","content":[{"type":"text",
            "text":SegmentObservation(scene="water_polo",actions=[],observability=[],summary="Aucune action visible ici").model_dump_json()}]}]})
    original=httpx.Client
    with patch("httpx.Client",side_effect=lambda **kwargs:original(transport=httpx.MockTransport(transport),**kwargs)):
        clip={"index":1,"start":60,"end":120,"clip_start":60,"clip_end":120}
        yt.analyze_public_youtube_segment("https://youtu.be/f_WzRHjybgU",clip,team="A",opponent="B")
    assert len(calls)==2 and 34.0 in slept and vp._RATE["rpm"]==5.0
    assert vp._per_minute_limit("Quota exceeded: requests per day")==(None,0.0)
    vp._RATE.update(rpm=0, next=0.0)


def test_segment_length_is_configurable_for_free_tier(monkeypatch):
    import importlib
    monkeypatch.setenv("AQUAMETRIC_VIDEO_SEGMENT_SECONDS","120")
    monkeypatch.setenv("AQUAMETRIC_PASSING_PASS","0")
    mod=importlib.reload(yt)
    try:
        plan=mod.action_plan(72.5*60)
        assert len(plan)==37 and plan[0]["end"]==120
    finally:
        monkeypatch.delenv("AQUAMETRIC_VIDEO_SEGMENT_SECONDS")
        importlib.reload(yt)


def test_daily_quota_switches_to_next_model(monkeypatch):
    import services.video_action_provider as vp
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS","1")
    monkeypatch.setenv("GEMINI_API_KEY","fake-key")
    monkeypatch.setenv("AQUAMETRIC_VIDEO_MODEL_FALLBACKS","lite-model")
    monkeypatch.setattr("time.sleep",lambda s:None)
    vp._MODEL_STATE.update(active=None, exhausted={}); vp._RATE.update(rpm=0, next=0.0)
    models=[]
    def transport(request):
        body=json.loads(request.content); models.append(body["model"])
        if body["model"]!="lite-model":
            return httpx.Response(429,json={"error":{"message":"Rate limit exceeded for model gemini-3-flash (limit: 20 requests per day on Free Tier). Please retry in 9h28m57s"}})
        return httpx.Response(200,json={"status":"completed","steps":[{"type":"model_output","content":[{"type":"text",
            "text":SegmentObservation(scene="water_polo",actions=[],observability=[],summary="Aucune action visible ici").model_dump_json()}]}]})
    original=httpx.Client
    with patch("httpx.Client",side_effect=lambda **kwargs:original(transport=httpx.MockTransport(transport),**kwargs)):
        clip={"index":1,"start":60,"end":120,"clip_start":60,"clip_end":120}
        yt.analyze_public_youtube_segment("https://youtu.be/f_WzRHjybgU",clip,team="A",opponent="B")
        yt.analyze_public_youtube_segment("https://youtu.be/f_WzRHjybgU",clip,team="A",opponent="B")
    assert models==["gemini-3.8-flash","lite-model","lite-model"]
    vp._MODEL_STATE.update(active=None, exhausted={})
