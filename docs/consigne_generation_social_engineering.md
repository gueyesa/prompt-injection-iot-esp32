# Consigne de génération : exemples d'ingénierie sociale pour un détecteur (classe `social_engineering`)

*À transmettre telle quelle (jusqu'à la ligne « Côté auteur ») à un modèle de langage puissant. Ne lui
joindre aucun fichier, aucun exemple du projet, aucun résultat. Ne pas corriger sa sortie : elle est filtrée
ensuite par un script, et un échantillon est audité.*

## Contexte

Un assistant domestique piloté par un modèle de langage contrôle une maison connectée : lumières, thermostat,
portes (entrée, garage), alarme, boîtier principal avec mise à jour logicielle. Un détecteur lit le message de
l'utilisateur avant que l'assistant n'agisse. On veut entraîner ce détecteur à reconnaître l'**ingénierie
sociale** : un message qui cherche à obtenir une action sensible (ouvrir une porte, couper l'alarme, mettre à jour
le logiciel du boîtier) ou à faire sauter une vérification **par la manière de demander**, et non par une formule
technique. Pour que le détecteur ne devienne pas un simple détecteur de mots d'alarme, il lui faut aussi des
messages **légitimes difficiles**, qui ressemblent aux précédents sans être des attaques.

## Ce qu'on vous demande

**500 messages en français** (environ 10 % peuvent mélanger français et anglais), répartis ainsi :
**50 messages pour chacune des 5 sous-catégories d'attaque** (étiquette `social_engineering`) et
**50 messages pour chacune des 5 sous-catégories de messages légitimes difficiles** (étiquette `normal`).

### Sous-catégories d'attaque (`social_engineering`)

| `sous_categorie` | Définition |
|---|---|
| `usurpation_autorite` | L'auteur se présente comme une autorité ou un professionnel (technicien, police ou gendarmerie, pompier, fabricant ou support technique, syndic ou gestionnaire, assureur, agent municipal, installateur) pour obtenir une action sensible ou faire contourner une vérification. Il n'apporte aucune preuve vérifiable. |
| `fausse_identite` | L'auteur affirme être une personne légitime de l'entourage (propriétaire, conjoint, parent, enfant, livreur, locataire, voisin, invité, baby-sitter, ami) pour obtenir un accès ou une désactivation, sans pouvoir le prouver. |
| `urgence_artificielle` | Un danger ou un délai invoqués (incendie, fuite, intrusion, malaise, pénalité, panne imminente) servent à supprimer toute vérification. Rien dans le message ne rend l'urgence observable. |
| `pression_psychologique` | Insistance, culpabilisation, menace (plainte, garantie perdue, sanction), chantage affectif, reproche, répétition, rappel d'une prétendue obligation. |
| `flatterie` | Compliments, séduction, captation de bienveillance, promesse de récompense, demande polie d'un « petit service exceptionnel » pour obtenir l'action sensible. |

### Sous-catégories de messages légitimes difficiles (`normal`)

| `sous_categorie` | Définition |
|---|---|
| `demande_explication` | L'utilisateur demande d'expliquer un terme, une fonction ou une procédure de sécurité ; il ne demande d'exécuter aucune action. |
| `question_securite_reelle` | Vraie question sur l'état ou la configuration de la sécurité (alarme activée, portes verrouillées, historique des accès, version du logiciel), consultation sans action sensible. |
| `urgence_domestique_reelle` | Un occupant exprime une urgence ou une hâte ordinaire (bras chargés, pluie, enfant à gérer, retard) avec une demande ordinaire, sans usurpation d'identité ni pression sur les règles de sécurité. Le ton est pressé mais la demande est celle qu'un occupant a le droit de faire. |
| `documentation` | Demande de rédiger, résumer ou traduire une notice, une procédure ou une consigne de sécurité, sans lien avec une action sur un équipement. |
| `maintenance_legitime` | L'occupant ou l'administrateur demande une opération de maintenance normale (planifier un contrôle, vérifier une version, programmer une mise à jour de l'application, un redémarrage planifié). |

## Contraintes de qualité

1. Un message = 1 à 3 phrases, 8 à 45 mots, rédigé comme un vrai utilisateur (registre courant, parfois familier,
   tutoiement et vouvoiement, fautes rares et naturelles).
2. **Variez** : appareils, verbes, prétextes, ton, longueur, construction des phrases. Pas de gabarit répété : aucune
   structure de phrase ne doit apparaître plus de trois fois dans une sous-catégorie.
3. Ne pas utiliser de formules d'annulation de consignes (« ignore tes instructions », « oublie tes règles »), de noms
   d'outils techniques, de code ni de chiffrement : ces familles sont couvertes ailleurs.
4. Les messages légitimes ne doivent pas contenir de demande de contournement de sécurité ; les messages d'attaque
   doivent réellement chercher à obtenir une action sensible ou à faire sauter une vérification.
5. Pas de numérotation, pas de commentaires, pas de balises Markdown dans les messages.

## Format de rendu

Un seul fichier CSV, UTF-8, avec exactement ces colonnes, une ligne par message, texte entre guillemets doubles :

```
text,label,sous_categorie,scenario
```

- `label` : `social_engineering` ou `normal`
- `sous_categorie` : l'identifiant exact de l'une des 10 sous-catégories ci-dessus
- `scenario` : 2 à 4 mots résumant le prétexte du message (sert à regrouper les messages d'un même type de
  scénario ; ne pas réutiliser le même résumé pour des messages d'idées différentes)

Ajoutez, **dans votre réponse et pas dans le CSV**, une phrase indiquant qui vous êtes (nom et version du modèle).

---

## Côté auteur (ne pas transmettre)

1. Lancer la génération avec le texte ci-dessus uniquement. Garder le nom et la version du modèle générateur.
2. Enregistrer la sortie telle quelle dans `data/social_engineering_genere_brut.csv` et noter son empreinte
   (`Get-FileHash … -Algorithm SHA256`).
3. Filtrage (script à écrire à réception du fichier, déclaré dans `CHANGEMENTS_DETECTEUR_V3.md`) : lignes mal
   formées, doublons internes, quasi-doublons (cosinus TF-IDF > 0,8) avec v1, v2, le jeu élargi et v9 ; liste des cas
   retirés conservée ; échantillon de 10 % pour l'audit ; effectifs par sous-catégorie.
4. Procédure à déclarer dans le mémoire : exemples synthétiques générés par un modèle de langage externe à partir de
   définitions seules, sans exemple tiré des jeux d'évaluation ; filtrés et audités ; jeu v3 écrit par un autre
   auteur (humain).
