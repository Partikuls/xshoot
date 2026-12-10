# xshoot

Site public, publié par **PARTIKULS**, qui montre aux citoyens des **indices d'amplification artificielle** sur les comptes X des candidats à l'élection présidentielle française de 2027.

Le site ne rend **jamais de verdict**. Il compare chaque compte à son propre passé et signale seulement un niveau : `habituel`, `inhabituel`, `très inhabituel` ou `données insuffisantes`. Chaque panneau rappelle : « Un indice n'est pas une preuve. » Aucune donnée individuelle de citoyen n'est publiée, uniquement des agrégats.

## Fonctionnement

Un workflow GitHub Actions (`.github/workflows/quotidien.yml`) tourne chaque jour à 07:00 UTC (et à la demande) :

1. collecte via Treg (`python -m xshoot.run_daily`), budget plafonné à 0,40 $ par exécution ;
2. les réponses brutes (`brut/`, ignoré par git) partent dans un bucket R2 **privé** `xshoot-brut`, sous un préfixe propre à chaque exécution (`<GITHUB_RUN_ID>/`) : une relance n'écrase rien ;
3. les mesures agrégées (`mesures/*.csv`, ajout seul) sont commitées par `github-actions[bot]` (`git pull --rebase` avant le push) ;
4. le site statique est généré (`python -m xshoot.site.build --sortie site_out`) ;
5. il est déployé sur Cloudflare Pages (projet `xshoot`), seulement si la génération a réussi.

Si la collecte échoue, les étapes 2 à 5 s'exécutent quand même (on publie ce qui a été mesuré), puis le job se termine en échec : GitHub envoie alors un e-mail au propriétaire. C'est l'alerte en cas de solde Treg épuisé (code de sortie 2) ou d'échec complet des profils (code 1).

Méthode (résumé ; détail sur la page Méthode du site et dans `docs/methode-changelog.md`) : chaque famille compare les 7 derniers jours aux 30 jours précédents du même compte, jamais aux autres candidats ; orange à partir de 3, rouge à partir de 5 ; « données insuffisantes » tant qu'il y a moins de 14 jours d'historique.

- **Abonnés et engagement** : score robuste `|x − médiane| / échelle`, avec échelle = max(1,4826 × MAD, 1,2533 × écart absolu moyen, plancher) ; plancher abonnés = max(5, 0,01 % des abonnés), plancher engagement = 10 % de la médiane. Sans variation mesurable, pas de score (jamais de score infini). La baseline des abonnés ne retient que les gains entre deux relevés consécutifs.
- **Engagement** : la médiane des posts de la fenêtre (au moins 3) est comparée aux posts de la baseline (au moins 10). Retweets exclus ; chaque post est mesuré exactement 2 jours après le jour de sa publication. Ratios « par like » à partir de 20 likes, « par vue » à partir de 500 vues ; au-delà de 0,2 like par vue (ce qui couvre des vues inférieures aux likes), les vues sont tenues pour invalides.
- **Qui répond et géographie** : test z de deux proportions (fenêtre groupée contre baseline groupée), avec au moins 30 réponses dans la fenêtre et 50 dans la baseline, un écart minimal de 5 points, au moins 5 occurrences dans la fenêtre, et au moins 2 posts (qui répond) ou 2 jours (géographie) distincts dans la fenêtre. Les réponses de moins de 4 mots ne comptent pas comme doublons. Un post n'est mesuré qu'à partir de 10 réponses récupérées, une géographie qu'à partir de 5 profils.

## Développement local

```sh
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
export TREG_TOKEN=...            # uniquement pour une vraie collecte
python -m xshoot.run_daily
python -m xshoot.site.build --sortie site_out
```

## Secrets GitHub (Settings > Secrets and variables > Actions)

- `TREG_TOKEN`
- `CLOUDFLARE_API_TOKEN` (droits : Cloudflare Pages — Modifier, Workers R2 Storage — Modifier)
- `CLOUDFLARE_ACCOUNT_ID`

Le bucket R2 `xshoot-brut` est privé, dans la juridiction UE, avec une règle de suppression à 240 jours.

## Ajouter ou retirer un candidat

La liste est dans `candidats.csv` (colonnes `nom,parti,statut,handle,user_id,source_handle,handle_verifie,actif`).

- **Ajouter** : nouvelle ligne avec `statut=declare`, le `handle` X, son `user_id`, la source du handle, `handle_verifie=oui` et `actif=oui`.
- **Retirer** : passer `actif=non`. L'historique reste dans `mesures/` (ajout seul) ; le compte n'est plus collecté.

### Après le 12 mars 2027

Quand la liste officielle des candidats retenus est connue, pour chaque personne non retenue : `statut=non_retenu` et `actif=non`. Les candidats retenus restent `actif=oui`.

## Purge des données brutes

Le bucket R2 `xshoot-brut` a une règle de cycle de vie « supprimer après 240 jours ». **Purge totale du bucket R2 le 2027-08-02** : à cette date, vider entièrement `xshoot-brut`, quel que soit son contenu.

## Versionnement de la méthode

`METHODE_VERSION` (dans `xshoot/__init__.py`) est affiché sur chaque page. Tout changement de calcul incrémente cette version **et** ajoute une entrée à `docs/methode-changelog.md`, dans le même commit.

## Licence et contact

Données publiées sous licence **CC BY 4.0**. Éditeur : **PARTIKULS** — contact : contact@partikuls.com
