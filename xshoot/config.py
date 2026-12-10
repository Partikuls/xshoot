from datetime import date
from pathlib import Path

MAX_SPEND_MICRO = 400_000
SEUIL_ORANGE = 3.0
SEUIL_ROUGE = 5.0
FENETRE_JOURS = 7
BASELINE_JOURS = 30
HISTORIQUE_MIN_JOURS = 14
EDITEUR = "Partikuls"
DIRECTEUR_PUBLICATION = "Khelil BEN OSMAN"
CONTACT_EMAIL = "contact@partikuls.com"
LICENCE = "CC BY 4.0"
MESURES_DIR = Path("mesures")
BRUT_DIR = Path("brut")
DEBUT_COLLECTE = date(2026, 12, 9)               # premier relevé de la série publique
DEBUT_COLLECTE_COMPLETE = date(2026, 12, 10)     # premier relevé complet (posts, réponses, géo)
SUPPRESSION_DONNEES_BRUTES = date(2027, 8, 2)   # 3 mois après le second tour (2 mai 2027)
