"""P2-1184 : tableau « Chronologie codée » de la page d'analyse : période « 5 » / « 6 » pour les prolongations (le
reste du rapport dit « Prol. 1 / 2 ») ; séance « TAB » et périodes réglementaires inchangées."""
import re
from pathlib import Path

from jinja2 import Environment

from analytics.app_bridge import coding_summary

SRC = (Path(__file__).resolve().parents[1] / "templates" / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
H = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
CSV = H + ''.join(l + '\n' for l in [
    '1,7:00,A,5,tir,but,,,,,,', '5,2:00,A,7,tir,but,,,,,,', '6,1:00,B,3,tir,but,,,,,,',
    '9,0:00,A,5,tir,but,tirs_au_but,,,,,'])


def test_coded_timeline_cells_name_overtimes():
    start = SRC.index("{% for e in stats_summary.timeline %}")
    block = SRC[start:SRC.index("{% endfor %}", start) + len("{% endfor %}")]
    summary = coding_summary(CSV, names={'A': 'Lyon', 'B': 'Nice'})
    summary = {**summary, 'names': {'A': 'Lyon', 'B': 'Nice'}}
    html = Environment().from_string(block).render(stats_summary=summary, has_video=False, vclock=str, match=None)
    first = re.findall(r"<tr><td>(.*?)</td>", html)
    assert first == ['1', 'Prol. 1', 'Prol. 2', 'TAB'], first
