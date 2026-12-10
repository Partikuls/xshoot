import re
from datetime import date, datetime, timedelta, timezone
from xml.etree import ElementTree

from xshoot.site.charts import barre_comparee, barres_gains, nuage_engagement

D0 = date(2026, 12, 1)


def _serie():
    return [
        (D0, 100.0),
        (D0 + timedelta(days=1), 200.0),
        (D0 + timedelta(days=2), None),
        (D0 + timedelta(days=3), 1200.0),
        (D0 + timedelta(days=4), -50.0),
    ]


def test_barres_trou_et_anomalie():
    svg = barres_gains(_serie(), {D0 + timedelta(days=3)}, [])
    ElementTree.fromstring(svg)
    assert 'role="img"' in svg and "viewBox" in svg and "<title>" in svg
    rects = re.findall(r'<rect class="([^"]*)"', svg)
    assert len(rects) == 4
    assert sum("anomalie" in r for r in rects) == 1
    assert all(r.startswith("barre") for r in rects)


def test_barres_tooltip_francais_et_negatif():
    svg = barres_gains(_serie(), set(), [])
    assert "4 déc. 2026 : +1 200 abonnés" in svg
    assert "5 déc. 2026 : -50 abonnés" in svg


def test_barres_evenement_titre_echappe():
    svg = barres_gains(_serie(), set(), [(D0 + timedelta(days=1), "Meeting <b>")])
    ElementTree.fromstring(svg)
    assert "<title>2 déc. 2026 : Meeting &lt;b&gt;</title>" in svg
    assert "<b>" not in svg
    assert 'class="evenement"' in svg


def test_barres_negatif_sous_la_ligne_zero():
    svg = barres_gains(_serie(), set(), [])
    y0 = float(re.search(r'<line class="zero"[^>]* y1="([\d.]+)"', svg).group(1))
    haut = re.findall(r'<rect class="barre[^"]*" x="[\d.]+" y="([\d.]+)" width="[\d.]+" height="([\d.]+)"', svg)
    y_neg, h_neg = [(float(y), float(h)) for y, h in haut][-1]
    assert y_neg >= y0 - 0.01 and h_neg > 0


def test_barres_vide():
    for serie in ([], [(D0, None)]):
        svg = barres_gains(serie, set(), [])
        ElementTree.fromstring(svg)
        assert "Pas encore de données" in svg and 'role="img"' in svg


def test_nuage():
    t = datetime(2026, 12, 3, 10, tzinfo=timezone.utc)
    pts = [(t, 0.02, False), (t + timedelta(hours=5), 0.5, True), (t + timedelta(days=1), 0.0, False)]
    svg = nuage_engagement(pts)
    ElementTree.fromstring(svg)
    circles = re.findall(r'<circle class="(point[^"]*)"', svg)
    assert len(circles) == 3
    assert sum("anomalie" in c for c in circles) == 1
    assert 'role="img"' in svg and "<title>" in svg


def test_nuage_vide_et_point_unique():
    assert "Pas encore de données" in nuage_engagement([])
    t = datetime(2026, 12, 3, tzinfo=timezone.utc)
    svg = nuage_engagement([(t, 0.1, False)])
    ElementTree.fromstring(svg)
    assert "nan" not in svg.lower()


def test_barre_comparee():
    svg = barre_comparee(0.22, 0.09, "Réponses <b>")
    ElementTree.fromstring(svg)
    assert "22 %" in svg and "9 %" in svg
    assert "&lt;b&gt;" in svg and "<b>" not in svg
    assert 'class="valeur"' in svg and 'class="reference"' in svg
    assert 'role="img"' in svg and "<title>" in svg


def test_barre_comparee_clamp():
    svg = barre_comparee(1.7, -0.2, "x")
    assert "100 %" in svg and "0 %" in svg


def test_anomalies_signalees_sans_couleur():
    svg = barres_gains(_serie(), {D0, D0 + timedelta(days=4)}, [])
    assert svg.count("marque-anomalie") == 2
    assert svg.count("— inhabituel</title>") == 2
    assert "1 déc. 2026 : +100 abonnés — inhabituel" in svg
    assert "2 déc. 2026 : +200 abonnés</title>" in svg
    t = datetime(2026, 12, 3, tzinfo=timezone.utc)
    n = nuage_engagement([(t, 0.1, True), (t + timedelta(days=1), 0.2, False)])
    assert n.count("— inhabituel</title>") == 1
    assert n.count('class="anneau"') == 1


def test_non_finis_ignores():
    nan, inf = float("nan"), float("inf")
    svg = barres_gains([(D0, nan), (D0 + timedelta(days=1), 5.0), (D0 + timedelta(days=2), inf)], set(), [])
    assert len(re.findall(r'<rect class="barre', svg)) == 1 and "nan" not in svg.lower()
    assert "Pas encore de données" in barres_gains([(D0, nan)], set(), [])
    t = datetime(2026, 12, 3, tzinfo=timezone.utc)
    assert "Pas encore de données" in nuage_engagement([(t, nan, False)])
    svg = barre_comparee(nan, inf, "x")
    assert "nan" not in svg.lower() and "0 %" in svg


def test_label_100_dans_viewbox():
    svg = barre_comparee(1.0, 1.0, "x")
    xs = [float(m) for m in re.findall(r'<text x="([\d.]+)" y="[\d.]+" fill="currentColor" font-size="12">\d+ %', svg)]
    assert xs and max(xs) + 40 <= 640
