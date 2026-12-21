"""P1-287 : une plage d'analyse « inf » / « nan » (chaîne ou littéral JSON Infinity / NaN) était acceptée par la
calibration du suivi vidéo (début infini = aucune image analysée, NaN = comparaisons toujours fausses)."""
import pytest

pytest.importorskip("cv2")

from analytics.pool import Pool
from services.tracking_setup import validate_calibration
from tests import synthetic_pool_video as sv

POOL = Pool.for_category("femmes")


def _payload(**extra):
    return dict({"image_cle_s": 0, "points": sv.calibration()["points"], "attaque_A": "droite", "pas_s": 0.5}, **extra)


@pytest.mark.parametrize("extra", [{"debut_s": "inf"}, {"debut_s": "nan"}, {"debut_s": float("nan")},
                                   {"fin_s": "inf"}, {"fin_s": "nan"}, {"debut_s": 10, "fin_s": float("inf")}])
def test_non_finite_range_is_refused(extra):
    with pytest.raises(ValueError, match="Plage d'analyse invalide"):
        validate_calibration(_payload(**extra), POOL, (1280, 720), 600)


def test_finite_range_still_accepted():
    cal = validate_calibration(_payload(debut_s=10, fin_s=300), POOL, (1280, 720), 600)
    assert cal["debut_s"] == 10 and cal["fin_s"] == 300
