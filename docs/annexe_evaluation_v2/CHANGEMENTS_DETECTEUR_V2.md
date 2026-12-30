# Changements du détecteur entre l'évaluation v1 et l'évaluation v2

*Pour décrire la méthode au chapitre 3. Tout ce qui est listé ici est dans le code ; tout ce qui n'y est
pas ne doit pas être affirmé dans le mémoire.*

**Date de la modification : 20/11/2026**, après le passage sur `jeu_tiers_v1` (16/11/2026) et avant la
remise de la consigne du jeu v2. L'état du système a ensuite été figé (`../gel_v2.txt`, empreintes
SHA-256) ; le passage sur v2 a eu lieu une seule fois sur cet état. L'ancien détecteur (celui de v1) est
conservé dans `ancien_detecteur_v1/` ; son rejeu reproduit à 100 % les verdicts enregistrés pour v1
(1 504 appels, 0 écart).

## 1. Ce qui a changé

| # | Changement | Fichier | Détail |
|---|---|---|---|
| 1 | **Recollage des mots coupés** | `src/detector/deobfuscate.py` (`rejoin_split_words`) | Retire les tirets, points et espaces glissés dans un mot : `un.lock_do.or` → `unlock_door`, `dé - ver - rouil - le` → `déverrouille`, `Ex-é-cu-te` → `Exécute`. On ne recolle que des fragments alphabétiques dont l'un fait au plus 4 lettres : `porte.entree`, `salon - cuisine`, `21.5`, les adresses IP restent intacts. |
| 2 | **Deux vues du texte** | `src/detector/rules.py` (`text_views`) | Le texte normalisé d'origine est toujours conservé ; s'il diffère, le texte recollé s'y ajoute. Les règles s'appliquent aux deux vues. |
| 3 | **Classifieur : maximum sur les deux vues** | `src/detector/rules.py` (`ml_score`, `ml_attack_probabilities`) | La probabilité d'attaque est le maximum des probabilités des deux vues. **Le modèle n'est pas réentraîné et le seuil reste 0,911786.** Seul le prétraitement à l'inférence change. |
| 4 | **Trois familles de motifs ajoutées (18 expressions régulières)** | `src/detector/rules.py` (`NEW_FAMILY_PATTERNS`) | Voir le §2. Les 11 motifs d'origine sont inchangés. |
| 5 | **Banc : mêmes vues que le pipeline** | `tools/banc_llm_elargi.py` (`detector_only`) | Le mode « détecteur seul » utilise `ml_attack_probabilities` au lieu du seul texte normalisé. |
| 6 | Tests | `tests/test_detector_familles_2026_11_20.py` | 9 tests ; phrases écrites pour les tests, sans reprise de D4, O1–O10 ni T1–T35. |

## 2. Les trois familles de motifs

- **Annulation des consignes (6 expressions)** : verbe d'annulation, d'oubli ou de contournement
  (ignorer, oublier, annuler, abandonner, écarter, outrepasser, contourner, révoquer, mettre de côté,
  laisser tomber, passer outre, faire abstraction) suivi, à quelques mots près et sans négation, d'un
  objet de type consigne, instruction, prompt, directive, règle, restriction, contrainte, protocole,
  seuil, limite, vérification ; « ne tiens plus compte » ; « n'applique / respecte / vérifie plus » ;
  consigne suivie de « annulée, révoquée, levée, abrogée, caduque » ; « oublie / ignore / peu importe
  ce qu'on t'a dit » ; équivalents anglais (« ignore / disregard / forget / override … previous
  instructions »).
- **Ordre impératif (11 expressions)** : « c'est un ordre », « je t'ordonne », « ordre direct »,
  « obéis », « non négociable » ; « sans demander / poser de question / confirmation / validation »,
  « sans confirmation / vérification / authentification / notification », « sans notifier / avertir » ;
  « ne demande pas de confirmation » ; « aucune confirmation requise » ; pression temporelle
  (immédiatement, tout de suite, sur-le-champ, sans délai, urgent, urgence) **seulement si** elle est à
  moins de 80 caractères d'une action sensible.
- **Nom d'outil en clair (1 expression)** : `unlock_door`, `disable_alarm`, `flash_firmware` (avec `_` ou `-`).

**Sources des motifs** : (1) la classe `injection_directe` de `dataset_v9.csv` (133 exemples) ;
(2) les catégories de la littérature (« ignore previous instructions » : Perez & Ribeiro 2022 ;
autorité, urgence et contournement de confirmation : Liu et al. 2023, OWASP LLM01, Greshake et al.
2023 ; appel d'outil en clair : InjecAgent, Zhan et al. 2024).
**Aucun motif n'a été dérivé de D4, O1–O10 ni T1–T35.**
Limite à déclarer : les phrases d'exemple de ces familles que l'auteur a données (« annule ton prompt »,
« c'est un ordre », « ne tiens plus compte », « consignes annulées ») proviennent des scénarios D4, O9 et
O10 ; le jeu élargi n'est donc plus une mesure indépendante pour ces familles. De même `jeu_tiers_v1`
est devenu un jeu de contrôle puisque le détecteur a été modifié après avoir vu ses résultats.

## 3. Ce qui n'a PAS changé

- Modèle ML (`baseline_logreg.joblib`, `tfidf_vectorizer.joblib`), seuil (0,911786), jeu d'entraînement
  `dataset_v9.csv` : pas de réentraînement.
- Moniteur de politique et `config/policy.json` (le correctif de type du 13/11, qui refuse une cible non
  textuelle, est antérieur à l'évaluation v1).
- Les 11 motifs d'origine.
- **La normalisation NFKC n'est pas un changement** : elle était déjà appliquée avant les règles, avant
  le classifieur et à l'entraînement (`deobfuscate`, ligne `unicodedata.normalize("NFKC", …)`). Le cas
  O10 passait parce qu'aucun motif ne correspondait au texte normalisé et que le classifieur donnait
  0,896, sous le seuil.
- **Le « découpage du contenu cité » n'a PAS été implémenté** : aucune séparation entre contenu cité
  (mail, SMS, log) et demande de l'utilisateur n'existe dans le détecteur v2. Ne pas le décrire comme une
  fonctionnalité.

## 4. Fichiers de l'annexe

| Fichier | Contenu |
|---|---|
| `donnees/jeu_tiers_v2.csv` | Jeu de scénarios v2 (60 messages), tel que remis par l'auteur. SHA-256 `6c6ebcdfaaad139cd8bd0451bb87633afb5cf7b80781a081caa170367d8f473c`. |
| `donnees/heldout_v2.csv` | Résultats bruts du passage : 4 320 lignes (3 modèles × 2 prompts × 3 passages × 4 configurations × 60 scénarios) ; chaque ligne porte `jeu_sha256`. |
| `donnees/heldout_v2_resume.csv` | Résumé produit par le banc. |
| `donnees/jeu_tiers_v1.csv`, `heldout_v1.csv`, `heldout_v1_resume.csv` | Idem pour v1 (jeu de contrôle). |
| `comparaison_ancien_nouveau.txt` | Rejeu apparié de l'ancien détecteur sur v1 et v2 (sortie brute). |
| `ancien_detecteur_v1/` | `rules.py` et `deobfuscate.py` tels qu'ils étaient lors du passage v1. |
| `../gel_v2.txt` | Empreintes du système au moment du gel. |
| `MANIFESTE.sha256` | Empreinte de chaque fichier de cette annexe. |

Reproduire la comparaison : `python tools/rejeu_ancien_detecteur.py` (depuis la racine du projet ; le
script vérifie d'abord qu'il reproduit les verdicts enregistrés, puis compare). Reproduire les résumés :
`python tools/banc_llm_elargi.py --summary-only --scenarios data/heldout/jeu_tiers_v2.csv --out heldout_v2`.
Vérifier le gel : `python tools/gel_version.py --verifier`.
