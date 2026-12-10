"""Graphiques SVG autonomes (fonctions pures). Couleurs via classes CSS uniquement."""
from __future__ import annotations

import math
from datetime import date, datetime
from html import escape

_MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin",
         "juil.", "août", "sept.", "oct.", "nov.", "déc."]
_ESPACE_FINE = " "
_VIDE = "Pas encore de données"

_L, _H = 640, 220
_MG, _MD, _MH, _MB = 40, 10, 12, 24


def _nombre(valeur: float, signe: bool = False) -> str:
    entier = round(valeur)
    texte = f"{abs(entier):,}".replace(",", _ESPACE_FINE)
    prefixe = "-" if entier < 0 else ("+" if signe else "")
    return prefixe + texte


def _date_fr(jour: date) -> str:
    return f"{jour.day} {_MOIS[jour.month - 1]} {jour.year}"


def _entete(titre: str, largeur: int = _L, hauteur: int = _H) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" role="img" '
            f'viewBox="0 0 {largeur} {hauteur}" preserveAspectRatio="xMidYMid meet">'
            f"<title>{escape(titre)}</title>")


def _vide(titre: str) -> str:
    return (_entete(titre)
            + f'<text x="{_L // 2}" y="{_H // 2}" text-anchor="middle" '
              f'fill="currentColor">{_VIDE}</text></svg>')


def barres_gains(serie: list[tuple[date, float | None]], anormaux: set[date],
                 evenements: list[tuple[date, str]]) -> str:
    titre = f"Nouveaux abonnés par jour, {len(serie)} derniers jours"
    serie = [(j, v if v is not None and math.isfinite(v) else None) for j, v in serie]
    valeurs = [v for _, v in serie if v is not None]
    if not valeurs:
        return _vide("Nouveaux abonnés par jour")
    vmax = max(0.0, *valeurs)
    vmin = min(0.0, *valeurs)
    etendue = (vmax - vmin) or 1.0
    zone_h = _H - _MH - _MB
    zone_l = _L - _MG - _MD
    y0 = _MH + zone_h * vmax / etendue
    pas = zone_l / len(serie)
    larg = max(pas * 0.8, 1.0)
    out = [_entete(titre)]
    out.append(f'<line class="zero" x1="{_MG}" y1="{y0:.2f}" x2="{_L - _MD}" y2="{y0:.2f}" '
               f'stroke="currentColor" stroke-width="1"/>')
    out.append(f'<text x="{_MG - 4}" y="{_MH + 8}" text-anchor="end" fill="currentColor" '
               f'font-size="10">{_nombre(vmax)}</text>')
    if vmin < 0:
        out.append(f'<text x="{_MG - 4}" y="{_H - _MB}" text-anchor="end" fill="currentColor" '
                   f'font-size="10">{_nombre(vmin)}</text>')
    index = {}
    for i, (jour, valeur) in enumerate(serie):
        x = _MG + i * pas + (pas - larg) / 2
        index[jour] = _MG + i * pas + pas / 2
        if valeur is None:
            continue
        h = zone_h * abs(valeur) / etendue
        y = y0 - h if valeur >= 0 else y0
        anormal = jour in anormaux
        classe = "barre anomalie" if anormal else "barre"
        info = f"{_date_fr(jour)} : {_nombre(valeur, True)} abonnés"
        if anormal:
            info += " — inhabituel"
        info = escape(info)
        out.append(f'<rect class="{classe}" x="{x:.2f}" y="{y:.2f}" width="{larg:.2f}" '
                   f'height="{h:.2f}" fill="currentColor"><title>{info}</title></rect>')
        if anormal:
            cx = x + larg / 2
            if valeur >= 0:
                ty = y - 2
                d = f"M{cx - 4:.2f} {ty - 6:.2f}L{cx + 4:.2f} {ty - 6:.2f}L{cx:.2f} {ty:.2f}Z"
            else:
                ty = y + h + 2
                d = f"M{cx - 4:.2f} {ty + 6:.2f}L{cx + 4:.2f} {ty + 6:.2f}L{cx:.2f} {ty:.2f}Z"
            out.append(f'<path class="marque-anomalie" d="{d}" fill="currentColor"/>')
    for jour, libelle in evenements:
        if jour not in index:
            continue
        x = index[jour]
        out.append(f'<line class="evenement" x1="{x:.2f}" y1="{_MH}" x2="{x:.2f}" '
                   f'y2="{_H - _MB}" stroke="currentColor" stroke-dasharray="3 3">'
                   f"<title>{escape(_date_fr(jour) + ' : ' + libelle)}</title></line>")
    out.append(f'<text x="{_MG}" y="{_H - 6}" fill="currentColor" font-size="10">'
               f"{escape(_date_fr(serie[0][0]))}</text>")
    out.append(f'<text x="{_L - _MD}" y="{_H - 6}" text-anchor="end" fill="currentColor" '
               f'font-size="10">{escape(_date_fr(serie[-1][0]))}</text>')
    out.append("</svg>")
    return "".join(out)


def nuage_engagement(points: list[tuple[datetime, float, bool]]) -> str:
    titre = "Engagement par post (mentions j'aime par vue)"
    points = [p for p in points if math.isfinite(p[1])]
    if not points:
        return _vide(titre)
    ts = [p[0].timestamp() for p in points]
    vs = [p[1] for p in points]
    t0, t1 = min(ts), max(ts)
    vmax = max(0.0, *vs) or 1.0
    zone_h = _H - _MH - _MB
    zone_l = _L - _MG - _MD
    out = [_entete(titre)]
    out.append(f'<line class="zero" x1="{_MG}" y1="{_H - _MB}" x2="{_L - _MD}" y2="{_H - _MB}" '
               f'stroke="currentColor" stroke-width="1"/>')
    maxi = f"{vmax * 100:.1f}".replace(".", ",")
    out.append(f'<text x="{_MG - 4}" y="{_MH + 8}" text-anchor="end" fill="currentColor" '
               f'font-size="10">{maxi} %</text>')
    for (quand, valeur, anormal), t in zip(points, ts):
        x = _MG + (zone_l / 2 if t1 == t0 else zone_l * (t - t0) / (t1 - t0))
        y = _H - _MB - zone_h * max(valeur, 0.0) / vmax
        classe = "point anomalie" if anormal else "point"
        pct = f"{valeur * 100:.2f}".replace(".", ",")
        info = f"{_date_fr(quand.date())} : {pct} % de j'aime par vue"
        if anormal:
            info += " — inhabituel"
        info = escape(info)
        if anormal:
            out.append(f'<circle class="anneau" cx="{x:.2f}" cy="{y:.2f}" r="9" '
                       f'fill="none" stroke="currentColor" stroke-width="1.5"/>')
        rayon = 7 if anormal else 3.5
        out.append(f'<circle class="{classe}" cx="{x:.2f}" cy="{y:.2f}" r="{rayon}" '
                   f'fill="currentColor"><title>{info}</title></circle>')
    out.append("</svg>")
    return "".join(out)


def barre_comparee(valeur: float, reference: float, libelle: str) -> str:
    def _borne(x: float) -> float:
        return min(max(x, 0.0), 1.0) if math.isfinite(x) else 0.0

    v = _borne(valeur)
    r = _borne(reference)
    larg_max = _L - 2 * _MG - 120
    haut = 90
    out = [_entete(libelle, _L, haut)]
    for i, (classe, nom, part) in enumerate((("valeur", "Ce compte", v),
                                             ("reference", "Référence", r))):
        y = 14 + i * 36
        out.append(f'<text x="0" y="{y + 14}" fill="currentColor" font-size="12">{nom}</text>')
        out.append(f'<rect class="{classe}" x="{_MG + 60}" y="{y}" width="{larg_max * part:.2f}" '
                   f'height="20" fill="currentColor"/>')
        out.append(f'<text x="{_MG + 66 + larg_max * part:.2f}" y="{y + 15}" '
                   f'fill="currentColor" font-size="12">{round(part * 100)} %</text>')
    out.append("</svg>")
    return "".join(out)
