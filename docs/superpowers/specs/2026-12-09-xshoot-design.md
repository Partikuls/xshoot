# xshoot — Observatoire citoyen de l'amplification artificielle sur X, présidentielle 2027

*Conception — 2026-12-09. Nom de travail : xshoot.*

## 1. Intention

Un site **public, gratuit, à destination de tous les citoyens**, qui rend visibles les indices
d'une **audience artificiellement gonflée** sur les comptes X des candidats à l'élection
présidentielle d'avril 2027 (1er tour le 18 avril 2027) : faux abonnés, likes et vues achetés,
amplification coordonnée (astroturfing).

Pourquoi maintenant : on parle beaucoup d'ingérences et de manipulations pendant cette campagne,
mais le citoyen n'a aucun moyen simple de voir les signaux par lui-même. L'outil doit lui donner
ces signaux, de façon compréhensible et vérifiable.

**Réussite :** un citoyen non spécialiste comprend en une minute si l'audience d'un candidat
présente des signes inhabituels, peut comparer les candidats entre eux, et peut vérifier la
méthode et les données.

## 2. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
- Suivre chaque jour les comptes X de tous les candidats déclarés et pressentis.
- Mesurer et afficher quatre familles d'indices : abonnés, engagement, comptes qui répondent,
  géographie & langues (détail § 5).
- Comparer chaque candidat **à lui-même dans le temps** et **aux autres candidats**.
- Publier la méthode et les données dérivées, téléchargeables.

**Non-objectifs (pour cette version)**
- **La conversation autour des candidats** (hashtags, campagnes de comptes tiers, mots-clés) :
  c'est la phase B, prévue ensuite. Le modèle de données ne doit pas l'empêcher, mais rien n'est
  construit pour elle maintenant.
- Les autres réseaux (TikTok, Instagram, Facebook…).
- L'analyse à la demande d'un compte quelconque par l'internaute.
- Le temps réel : une mise à jour par jour suffit.

**Anti-objectifs (échec même si « ça marche »)**
- **Accuser.** L'outil montre des *indices*, jamais des *verdicts* (« ce candidat a acheté des
  abonnés »). Un candidat suivi par des bots ne les a pas forcément achetés : un adversaire peut
  en acheter pour le discréditer. Chaque indice doit le rappeler.
- **Ficher des citoyens.** Aucun compte de particulier n'est nommé ni listé sur le site ; on ne
  publie que des agrégats (« 22 % des comptes qui répondent ont moins de 30 jours »). Les opinions
  politiques sont des données sensibles (RGPD art. 9).
- **Être partial**, ou en avoir l'air : même traitement, même mise en page, mêmes seuils pour tous
  les candidats.
- Une méthode opaque ou des données retouchées après coup.

## 3. Contraintes

- **Calendrier :** en ligne en janvier ou février 2027 pour être utile pendant la campagne ; la
  liste des candidats bouge jusqu'au 12 mars 2027 (clôture des parrainages), puis se fige.
- **Source de données : treg.to uniquement** (décision du porteur). CLI `treg` et API HTTP
  (`https://treg.to`, en-tête `X-Treg-Token`). Chaque appel est facturé au solde de l'équipe.
- **Pas d'historique disponible** : aucune source ne fournit l'historique du nombre d'abonnés
  (Social Blade a abandonné X en 2025, la Wayback Machine est inexploitable après 2023). La série
  temporelle commence avec nos propres relevés (premier relevé le 2026-12-09, voir § 8).
- **Budget données :** ≈ 8-9 $/mois validé par le porteur (l'âge des comptes qui répondent impose le
  fournisseur à 0,001 $/page) ; plafond dur via une clé Treg dédiée (§ 5.4).
- **Éditeur du site : Partikuls** (mentions légales, responsable du traitement RGPD des données
  brutes privées). Pages requises : mentions légales, politique de confidentialité, contact.
- **Trafic :** pics possibles (soirs de débat, article viral) ; le site doit tenir sans
  intervention.
- **Sécurité :** cible potentielle d'attaques en période électorale → pas de serveur applicatif
  ni de base exposée.

## 4. Approches envisagées

1. **Site statique régénéré chaque jour — RETENUE.** Collecte et calcul par un job planifié
   (GitHub Actions), données dérivées versionnées dans le dépôt public, site statique déployé sur
   Cloudflare Pages. Robuste aux pics, rien à attaquer, historique des données vérifiable par tous
   (argument de crédibilité). Limite : rafraîchissement quotidien, pas d'analyse à la demande.
2. *Application web dynamique* (ex. Next.js + Supabase) : plus souple, mais serveur et base à
   maintenir et sécuriser, coût lié au trafic, surface d'attaque en période électorale.
   Complexité injustifiée pour un besoin quotidien.
3. *Données brutes + outil d'exploration* (type Datasette) : rapide et transparent, mais
   interface pour spécialistes ; perd le tableau comparatif et les fiches choisis.

## 5. Ce qui a été décidé

### 5.1 Pages du site (choix validés sur maquettes)

**Accueil = tableau comparatif.** Une ligne par candidat : nom, parti, nombre d'abonnés, puis une
pastille par famille d'indices (abonnés, engagement, réponses, géographie). Pastilles :
gris = habituel, orange = inhabituel, rouge = très inhabituel, hachuré = données insuffisantes.
Tri par nom, abonnés, ou niveau d'anomalie. Lien bien visible « comment c'est calculé ».
Un clic sur une ligne ouvre la fiche.

**Fiche candidat = tableau de bord.** En-tête : nom, compte, parti, abonnés, rappel des
pastilles. Quatre panneaux côte à côte :
1. *Nouveaux abonnés par jour* (barres), jours anormaux en rouge.
2. *Engagement par post* (nuage de points sur les 30 derniers jours), posts anormaux mis en évidence
   et cliquables vers le post sur X.
3. *Qui répond* : part de comptes récents, de photos par défaut, de pseudos générés, de réponses
   dupliquées, de réponses en rafale ; chaque valeur à côté de la moyenne des candidats.
4. *Géographie & langues* : répartition des localisations déclarées (France / étranger / non
   renseignée / fantaisiste) et des langues des réponses.

Chaque panneau porte une icône ⓘ qui explique en deux phrases comment le lire et rappelle
qu'un indice n'est pas une preuve. Pied de fiche : liens « Méthode » et « Télécharger les données ».

**Page Méthode.** Sources, calculs, seuils, limites connues, ce que les indices ne prouvent pas,
date de dernière mise à jour.

### 5.2 Indices (définitions)

Notation : *baseline propre* = valeurs du candidat sur les 30 jours précédents ;
*baseline collective* = valeurs de l'ensemble des candidats sur la même période.

**Abonnés** (source : relevé quotidien du profil)
- Gain net par jour ; anomalie si l'écart à la baseline propre est fort (hausse **ou** baisse —
  une chute brutale peut révéler une purge de faux comptes par X).
- Contexte manuel : un fichier d'événements (débat, passage télé, annonce) affiché sur le
  graphique pour que le lecteur juge si un pic s'explique.

**Engagement** (source : posts du candidat)
- Par post : likes/vue, retweets/like, réponses/like, vues/abonné.
- Les posts sont mesurés **à âge comparable** : le job du jour D mesure les posts publiés le
  jour D-2 (≈ 31 à 55 h d'âge avec un relevé à 7 h UTC, engagement quasi stabilisé ; filtrage par date de création côté code).
- Anomalie si un post s'écarte fortement de la baseline propre du candidat.

**Qui répond** (source : réponses aux posts du candidat)
- Âge des comptes : **dérivé gratuitement de l'identifiant X** (identifiant « snowflake » :
  `(id >> 22) + 1288834974657` = horodatage de création en ms ; vérifié 89/89 exact). Les comptes
  antérieurs à ~2014 n'ont pas d'identifiant de ce type : ils sont classés « anciens ».
- Indicateurs : part de comptes < 30 jours et < 90 jours ; photo par défaut (URL contenant
  `default_profile_images`) ; pseudo généré (motif nom + ≥ 6 chiffres) ; réponses quasi
  identiques publiées par des auteurs distincts ; part des réponses arrivées dans les 5 minutes
  suivant le post.
- Comparaison à la baseline collective (et propre quand l'historique suffit).

**Géographie & langues** — indice **secondaire**, présenté comme tel
- Langue de chaque réponse (fournie par X, gratuite).
- Localisation déclarée (texte libre, falsifiable, renseignée par ~45 % des comptes) : sur
  l'échantillon d'abonnés visibles et sur un échantillon hebdomadaire d'auteurs de réponses.
  Classement : France / étranger (pays) / non renseignée / fantaisiste.
- Le vrai pays de connexion (« À propos de ce compte » de X, depuis nov. 2025) n'est fourni par
  aucune source Treg aujourd'hui ; une demande a été déposée au catalogue. Prévoir sa place pour
  l'ajouter s'il devient disponible.

### 5.3 Collecte (endpoints Treg vérifiés le 2026-12-08/09)

| Donnée | Endpoint | Prix constaté | Remarques |
|---|---|---|---|
| Profil (compteurs) | `treg.x.user.profile` `{"username"}` | ~0,0002 $ | Routé, servi par crawl4ai. Ne donne pas la localisation. |
| Posts d'un candidat | `treg.x.search.posts` `{"q":"from:HANDLE since:… until:…"}` | ~0,0004 $ / 20 posts | Paginé (`next_cursor`). Champs : likes, retweets, citations, réponses, vues, favoris, langue, isReply, conversationId. `treg.x.user.posts` **ne pagine pas** (20 posts max) : ne pas l'utiliser pour l'historique. |
| Réponses à un post | `treg.x.post.comments` `{"tweet_id"}` | ~0,0002-0,0005 $ / ~36 réponses | Routé (anyapi d'abord). Pour l'identifiant de l'auteur (nécessaire à l'âge), `tikhub.x.twitter-web-fetch-post-comments?tweet_id=` (~0,001 $) renvoie `author.rest_id` et l'image ; la réponse anyapi ne contient **pas** l'identifiant (vérifié) : utiliser tikhub. |
| Profil avec localisation | `anyapi.x.user.profile` (`location`, `createdUtc`) | ~0,0002 $ | Pour l'échantillon hebdomadaire géographie. |
| Abonnés visibles | `anyapi.twitter.followers` / `tikhub.x.twitter-web-fetch-user-followers` | ~0,0005-0,001 $ / page | **Plafonné à ~120-220 comptes et pas en ordre chronologique** : utilisable seulement comme échantillon (localisation, âge), pas pour reconstituer des vagues d'abonnés. |

Règles d'appel : un 4xx ne se relance pas chez un autre fournisseur (c'est la requête qui est
fausse) ; 429/5xx/timeout → fournisseur suivant. Toujours enregistrer l'identifiant d'appel
(`X-Treg-Call-Id`) et le fournisseur qui a servi. Utiliser `Idempotency-Key` pour les reprises.

Volumes et coût cibles (≈ 35 comptes) : profils 35/jour ; posts de J-2 ≈ 35-50 appels/jour ;
réponses : pour chaque candidat, les **2 posts de J-2 ayant le plus de réponses**, jusqu'à
3 pages chacun (≈ 210 appels/jour) ; géographie : 100 auteurs de réponses par candidat et par
semaine + 1 page d'abonnés visibles. Total ≈ 0,25-0,30 $/jour (≈ 8-9 $/mois), dont ≈ 0,21 $ pour les réponses via tikhub.

### 5.4 Architecture

- **Dépôt GitHub public** : code, liste des candidats, données dérivées, site.
- **Job quotidien (GitHub Actions, cron le matin)** : collecte → calcul des indices → génération
  du site → déploiement Cloudflare Pages. Relance manuelle possible.
- **Données dérivées versionnées dans le dépôt** (CSV/JSON, une ligne par relevé, ajout seul,
  jamais de réécriture) : relevés de profils, posts et leurs métriques, agrégats « qui répond »
  par post, agrégats géographie. C'est la piste d'audit publique.
- **Réponses brutes des fournisseurs** : compressées, **hors du dépôt** (≈ 10-15 Mo/jour non
  compressé ; contiennent des pseudos de citoyens). Stockées dans un bucket privé
  (Cloudflare R2), conservées jusqu'à la fin de la campagne pour pouvoir recalculer.
- **Clé Treg dédiée** au projet (`treg org agent-new xshoot-bot --cap …`), en secret GitHub, avec
  plafond d'appels quotidien ; alerte si le solde Treg passe sous un seuil.
- **Liste des candidats** : fichier `candidats.csv` dans le dépôt (nom, parti, statut
  déclaré/pressenti, compte X, source du compte, vérifié, actif), mis à jour à la main ; reprendre
  celui de `collecte/` (§ 8). Les comptes Wikidata peuvent être périmés : tout nouveau compte est
  vérifié par un appel profil avant activation.

## 6. Décisions prises par Claude (à relire par le porteur)

- **Seuils d'anomalie :** orange ≥ 3, rouge ≥ 5 ; pastille hachurée tant qu'il y a moins de
  14 jours de données. Valeurs de départ, à ajuster sur les premières semaines et à publier dans
  la Méthode.
  - *Abonnés et engagement* : score robuste `|x − médiane| / échelle`, échelle =
    max(1,4826 × MAD, 1,2533 × écart absolu moyen, plancher) — plancher abonnés
    = max(5, 0,01 % des abonnés), plancher engagement = 10 % de la médiane. Jamais de score
    infini : sans variation mesurable, pas de score. La baseline des abonnés ne retient que
    les gains entre deux relevés consécutifs (les jours reconstitués ne l'élargissent pas).
    L'engagement compare la **médiane** des posts de la fenêtre (≥ 3) aux posts de la
    baseline (≥ 10), posts âgés d'exactement 2 jours (retweets exclus ; le fournisseur
    ignorant `until:`, la fenêtre de création est filtrée côté code), sans reprise
    d'historique en v1, ratios « par like » seulement à partir de
    20 likes, « par vue » à partir de 500 vues ; des vues inférieures aux likes sont tenues
    pour une donnée invalide.
  - *Qui répond et géographie* exigent au moins 2 posts (ou 2 jours) distincts dans la
    fenêtre : un seul post viral ne suffit pas.
  - *Qui répond et géographie* : test z de deux proportions (fenêtre groupée contre baseline
    groupée), avec au moins 30 réponses dans la fenêtre et 50 dans la baseline, un écart
    minimal de 5 points et au moins 5 occurrences dans la fenêtre pour compter. Les réponses de
    moins de 4 mots ne comptent pas comme doublons (« Bravo ! » n'est pas une campagne). (Révisé le 2026-12-09 avant publication : la formule
    initiale produisait de fausses alertes sur les petits comptes et les baselines à zéro.)
- **Mesure des posts à J+2** pour comparer à âge égal.
- **Échantillonnage des réponses** (2 posts/candidat/jour, 3 pages max) pour tenir le budget.
- **Données brutes hors du dépôt public** (volume + pseudos de citoyens) ; seuls les agrégats
  sont publics.
- **Fichier d'événements manuel** pour contextualiser les pics d'abonnés. Il **annote**
  seulement le graphique ; il ne baisse jamais une couleur (le lecteur juge, l'outil ne
  « excuse » pas un pic).
- **Calcul d'une pastille par famille :** la pastille reflète l'indicateur le plus anormal de la
  famille sur les **7 derniers jours** (pire score). La couleur est toujours calculée **par
  rapport au passé du candidat lui-même** (évite qu'un gros compte reste orange en permanence
  par simple effet de taille) ; la comparaison aux autres candidats est affichée comme contexte
  dans la fiche, sans colorer. Tant que l'historique propre est < 14 jours : hachuré.
  Géographie : part étranger + fantaisiste, et part des langues autres que le français, comparées
  au passé du candidat. Tri « niveau d'anomalie » de l'accueil : nombre de pastilles rouges, puis
  orange, puis score maximal.
- **Versionnage de la méthode :** les **mesures** (relevés, métriques de posts, agrégats de
  réponses) sont en ajout seul, jamais réécrites. Les **scores et pastilles** sont recalculés à
  chaque génération à partir des mesures ; chaque génération porte un numéro de version de méthode,
  et un journal des changements de méthode est publié sur la page Méthode. Les données brutes
  privées permettent de recalculer les agrégats si une définition change (nouvelle version de
  méthode, jamais en silence).
- **Liste affichée dans le temps :** les candidats sans compte X apparaissent dans le tableau
  avec la mention « pas de compte X » (équité de traitement). Après le 12 mars 2027, ceux qui ne
  figurent pas sur la liste officielle passent dans une section « Candidatures retirées ou non
  retenues » avec données figées, et sortent des moyennes de comparaison.
- **Conservation des données brutes privées :** jusqu'à 3 mois après le second tour
  (2 mai 2027), puis suppression ; les agrégats publics restent.
- **Licence des données publiées :** CC BY 4.0. Point de vigilance : vérifier que les conditions
  des fournisseurs Treg n'interdisent pas la republication de métriques dérivées.
- **Fournisseur des réponses :** la réponse anyapi (`treg.x.post.comments`) contient le pseudo
  de l'auteur mais **pas son identifiant** (vérifié) → l'âge des comptes impose
  `tikhub.x.twitter-web-fetch-post-comments` (~0,001 $/page). Si le plafond quotidien est atteint
  en cours de job, l'ordre de priorité est : profils (série d'abonnés) > posts > réponses >
  géographie.
- **Un formulaire/adresse de contact** sur le site pour que les équipes de campagne ou les
  citoyens signalent une erreur (bonne pratique pour un outil public pendant une élection).

## 7. Laissé au constructeur

- Générateur de site statique et bibliothèque de graphiques (critères : pages statiques,
  graphiques lisibles sur mobile, rapide).
- Format exact des fichiers de données et découpage du code.
- Détection des réponses quasi identiques (méthode et seuil), classement des localisations
  (géocodage simple, liste de lieux français).
- Design visuel (sobre, neutre, couleurs des pastilles accessibles aux daltoniens).

## 8. Existant

- `collecte/` : relevé quotidien **provisoire** lancé le 2026-12-09 (script `releve.py`,
  `candidats.csv` de 38 personnalités dont 35 avec compte X, données dans
  `collecte/donnees/releves.csv`, planifié par launchd sur le Mac du porteur à 9 h). Ces données
  sont le début de la série d'abonnés : **les reprendre dans le dépôt** et ne pas interrompre la
  série lors de la bascule vers GitHub Actions (faire tourner les deux en parallèle un jour, puis
  arrêter launchd).
- Maquettes validées : `.superpowers/brainstorm/` (accueil A, fiche 1).
