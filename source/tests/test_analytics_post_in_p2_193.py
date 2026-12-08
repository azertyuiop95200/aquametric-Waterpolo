"""P2-193 : « Poteau rentrant » / « Post and in » = but (avant : issue de tir inconnue, ligne rejetée)."""
import pytest

from analytics.app_bridge import merge_csv_files


@pytest.mark.parametrize("value", ["Poteau rentrant", "Barre rentrante", "Post and in", "post-in"])
def test_post_in_is_a_goal(value):
    text = f"periode,chrono,equipe,joueur,type,issue\n1,5:00,A,7,tir,{value}\n".encode()
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    assert errors == [] and [r["issue"] for r in parsed] == ["but"]
