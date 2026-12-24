# Vérification sur un deuxième PC

**Préversion publique `0.3.0a5` : checklist à exécuter.** Ce document n’est pas un résultat de test. L’objectif est de vérifier qu’une autre personne peut lancer Doctor depuis une copie propre et comprendre ce qu’il indique. Aucun abonnement, compte, moteur IA, GPU ou accès Internet n’est nécessaire après réception de l’archive. Choisis l’essai du **portable Windows** ou le parcours **depuis les sources** (Python 3.9+). Ils se notent séparément.

## Portable Windows x64 : essai sur un autre PC sans Python

Le but est d’essayer **l’archive portable**, pas les sources. Si possible, utilise un autre PC Windows x64, ou un environnement de test Windows propre sans Python installé ; ne désinstalle rien pour cocher une case. Note séparément un lancement visible sur ton PC Windows habituel, le test masqué du build et l’essai sur un deuxième PC sans Python. Masquer Python du `PATH` sur la machine de build ne remplace aucun de ces essais.

- [ ] J’ai comparé le SHA-256 de l’archive avec l’empreinte reçue, puis j’ai utilisé **Extraire tout** sans séparer les fichiers. Si une protection bloque l’archive ou le binaire, je note le message sans la désactiver.
- [ ] En double-cliquant sur **LocalAIDoctor.exe**, la fenêtre apparaît et le titre indique `0.3.0a5`, sans installation ou demande d’administration.
- [ ] La fenêtre affiche Windows et l’anglais par défaut au premier lancement. Je peux passer en français depuis le sélecteur, choisir un moteur et modifier un champ sans lancer de diagnostic ; aucun moteur n’a été démarré.
- [ ] Je ferme la fenêtre sans cliquer sur **Voir les modèles**, **Diagnostiquer** ou **Démarrer [moteur]**. L’essai suffit pour vérifier l’ouverture, pas l’API d’un moteur.

Le [contrôle d’un serveur réel déjà disponible](#3-seulement-si-un-service-local-de-test-est-déjà-disponible) est facultatif et séparé. Pour le CLI ou le rapport HTML fictif, utilise le parcours source ci-dessous si Python est déjà disponible.

## 1. Partir d’une copie propre des sources

Extrais l’archive de travail reçue, puis ouvre un terminal à la racine du dossier, là où se trouvent `README.md`, `local_ai_doctor/` et `tests/`. Ne recopie pas les configurations ni les journaux d’une autre machine. Si tu veux vérifier Windows **et** WSL, utilise un terminal et une copie de travail séparés pour chacun. Si l’un des deux n’est pas disponible, note `non tenté` ; n’installe rien pour cocher une case.

## 2. Vérifier la démo et les tests hors ligne

**Windows PowerShell**

```powershell
py -3 --version
py -3 -m local_ai_doctor --version
py -3 -m local_ai_doctor --help
py -3 -m local_ai_doctor demo --json
py -3 -m unittest discover -s tests -v
$html = py -3 -m local_ai_doctor report --input examples/demo.result.json --lang fr
[IO.File]::WriteAllLines((Join-Path $PWD.Path 'demo-report.local.html'), [string[]]$html, [Text.UTF8Encoding]::new($false))
```

Si le lanceur `py` manque mais que `python --version` affiche Python 3.9+, remplace `py -3` par `python`.

**WSL**

```sh
python3 --version
python3 -m local_ai_doctor --version
python3 -m local_ai_doctor --help
python3 -m local_ai_doctor demo --json
python3 -m unittest discover -s tests -v
python3 -m local_ai_doctor report --input examples/demo.result.json --lang fr > demo-report.local.html
```

- [ ] Le numéro de version affiché par Doctor est `0.3.0a5`.
- [ ] L’aide présente `demo`, `check`, `compare` et `report`.
- [ ] La démo sort avec le code 0 et affiche `"mode":"demo"`, `"status":"ok"` et `"network_used":false` (les espaces peuvent varier).
- [ ] La suite de tests se termine sans échec. Note le nombre exécuté et le nombre éventuellement ignoré.
- [ ] Le rapport HTML s’ouvre localement dans un navigateur. Il indique clairement la simulation hors ligne et ne se présente pas comme un test réel. Tu peux conserver le fichier hors du dépôt après la vérification.

Ce parcours ne vérifie ni la connectivité d’un service existant, ni la génération de texte, ni le trajet complet entre une application et le modèle.

## Facultatif : fenêtre locale

Si tu utilises les sources avec Tk et un affichage graphique déjà disponibles, lance `py -3 -m local_ai_doctor.gui` sous Windows ou `python3 -m local_ai_doctor.gui` depuis la distribution WSL. Vérifie que le contexte affiché correspond au terminal utilisé. Avant tout contrôle :

- [ ] En saisie manuelle, je peux choisir **PolyStrata**, puis **Strata**. Les deux proposent `http://127.0.0.1:8080/v1` et aucun contrôle ne démarre. Ce n’est pas une détection de moteur.
- [ ] Je peux modifier le port sans perdre le moteur choisi. Aucun contrôle ne part à la saisie et aucun ancien résultat ne s’applique à la nouvelle adresse.
- [ ] Je sais où chercher le port et l’identifiant exact de mon modèle, même si mon moteur n’est pas proposé. Sinon, je note le premier libellé qui m’a bloqué.

Ferme la fenêtre **sans cliquer sur Voir les modèles, sur Diagnostiquer ni sur Démarrer [moteur]** pour terminer cet essai hors ligne. Si la fenêtre ne peut pas s’ouvrir, note `non tenté (Tk ou affichage absent)` seulement si cette cause est confirmée, ou note l’échec observé. La CLI reste le parcours de référence ; ne modifie pas le réseau et n’installe pas de dépendance pour cocher cette case.

## 3. Seulement si un service local de test est déjà disponible

Ne démarre ni n’arrête un service pour ce test. Si tu choisis ce volet, utilise uniquement le point d’accès sur boucle locale que tu connais déjà, sans clé ni donnée sensible. Suis la section « Ligne de commande » du [README français](README.fr.md) dans le contexte où ce service est attendu. Si aucun service n’est disponible, note `non tenté` : cela ne fait pas échouer le test de base. Si Ollama tourne sans modèle téléchargé, une liste vide suffit pour contrôler la connexion ; ne télécharge pas de modèle pour cet essai.

| Observation | Conclusion autorisée |
| --- | --- |
| `ok` | L’API utilisée liste l’identifiant attendu. |
| `model_missing` | L’API a renvoyé une liste valide sans l’identifiant attendu. |
| `not_api` | La liste attendue n’a pas pu être confirmée, par exemple si la réponse est lente, interrompue, mal formée ou ne contient pas de liste valide. Note le code HTTP s’il est disponible. |
| `unreachable` | La connexion n’a pas été établie. Note si elle a été refusée ou si le délai a expiré, sans en déduire que le moteur est arrêté. |

Si la fenêtre est disponible et que le service local répond déjà sans clé, tu peux aussi vérifier la sélection du modèle :

- [ ] En saisie manuelle, je vérifie l’adresse du service et clique sur **Voir les modèles**.
- [ ] Des identifiants apparaissent si le serveur en annonce. Je saisis quelques caractères dans **Filtrer les suggestions (facultatif)** : **Identifiant exact du modèle (à choisir ou saisir)** ne change pas et aucune requête supplémentaire ne part. Je sélectionne l’identifiant complet ou le saisis moi-même dans le champ attendu.
- [ ] **Diagnostiquer** lance une vérification distincte et confirme si le serveur liste cet identifiant. Ce test n’envoie aucun prompt.

Ne compare deux rapports que si tu as exécuté un contrôle réel sous Windows et un sous WSL. Windows et WSL sur un seul ordinateur comptent comme deux contextes, pas deux PC. Une simulation ne sert pas de deuxième mesure. Un test de l’application reste à noter séparément d’un test de son API.

## Facultatif : vérifier le démarrage manuel sous Windows

Ce volet est séparé du test hors ligne et du contrôle sur un serveur déjà en route. Ne l’essaie que si tu as **déjà un moteur arrêté que tu veux démarrer** et son lanceur de confiance sur ce PC. Ne coupe pas un serveur pour cocher cette case. Sous WSL, Linux ou macOS, note `non tenté`.

- [ ] En saisie manuelle, je choisis le moteur nommé, avec le port réellement configuré et l’hôte local du préréglage. Je peux d’abord utiliser **Trouver un lanceur**. Si les propositions ne conviennent pas, je peux utiliser **Chercher dans un dossier…**, arrêter la recherche avec **Annuler la recherche**, ou employer **Choisir un lanceur local…**. Je n’associe qu’un fichier que je reconnais ; aucune de ces actions ne l’ouvre.
- [ ] Je peux **Enregistrer comme favori**, retrouver son nom avec **Voir le favori** après réouverture, puis **Retirer le favori**. Il n’est pas réutilisé pour un autre moteur ; sans enregistrement explicite, aucun chemin n’est conservé après fermeture. Je peux vérifier ces actions sans interroger ni démarrer de moteur.
- [ ] Je tente **Voir les modèles**. Seule une connexion explicitement refusée à l’adresse actuelle rend **Démarrer [moteur]** disponible pour le lanceur choisi. Un délai dépassé ou une réponse invalide ne suffit pas. Si je corrige le port, le lanceur reste associé au moteur, mais **Démarrer** reste désactivé jusqu’à un nouveau refus de connexion. Je ne déduis pas du refus que le moteur est arrêté.
- [ ] Je clique une fois sur **Démarrer [moteur]** ou, si je veux utiliser le favori, sur **Démarrer le favori** et je vérifie le chemin avant de confirmer. Le message confirme une demande, pas une mise en route réussie. Doctor ne relance pas le contrôle.
- [ ] Une fois le moteur prêt, je clique sur **Voir les modèles**. Je note séparément si le service répond. Un changement de moteur ou de mode met fin à l’association en cours. Un favori enregistré reste disponible pour son seul moteur jusqu’à ce que je l’oublie.

## 4. Consigner ce qui s’est réellement passé

Ce modèle de note ne contient ni destinataire ni action automatique. Rien n’est envoyé par Doctor. Ne partage une note expurgée que si tu le souhaites.

```text
Archive ou version indiquée :
Date du test :
Contexte essayé : Windows / WSL / les deux
Machine de build / PC Windows habituel / deuxième PC propre :
Version et architecture Windows :
Parcours : portable / sources
Python présent : oui / non / seulement absent du PATH / inconnu
Fenêtre portable ouverte : réussite / échec / non tentée
Langue par défaut et passage au français : réussite / échec / non tentés
Version Python (pour le parcours source) :
Aide : réussite / échec / non tenté
Démo : réussite / échec / non tenté ; temps approximatif jusqu'au premier résultat
Tests : exécutés / réussis / échoués / ignorés
Rapport HTML fictif : réussite / échec / non tenté
Fenêtre locale facultative : réussite / échec / non tentée
Adresse et modèle : je sais où les trouver / ce n’était pas clair / non tenté
Installation optionnelle : réussite / échec / non tentée
Liste des modèles et choix dans la fenêtre : réussite / échec / non tentés
Recherche locale et favori sous Windows : réussite / échec / non tentés
Démarrage manuel sous Windows : demandé / échec / non tenté ; réponse API vérifiée séparément
Contrôle API local optionnel : état et code HTTP, ou non tenté
Première étape qui n’était pas claire :
Résultat attendu / résultat observé :
```

Ne joins ni configuration réelle, ni adresse, ni modèle réel, ni nom de poste, ni empreinte, ni chemin personnel. Si une commande échoue, garde le premier message utile et expurge les détails propres au poste. Un retour sur une autre machine constitue une observation ; ce n’est ni une mesure d’adoption, ni une validation de candidature.

## English summary

For the Windows x64 bundle, extract all files and double-click **LocalAIDoctor.exe**. Record a visible window on your usual Windows PC, the hidden build test, and a visible window on a second Windows PC without Python as separate checks. For the source copy, run the Windows or WSL commands above with Python 3.9+. The offline demo and automated tests need no AI service, credentials, subscription or internet. In the optional window, check that PolyStrata and Strata suggest the same address without a probe, that editing a port preserves the selected engine without making a request, and that you know where to find the exact model ID. Do not select **Show models**, **Diagnose** or **Start [engine]** during the offline walkthrough. If a known loopback service is already running without credentials, you can load its advertised IDs, filter without changing **Exact model ID (select or enter it)**, select an exact ID and diagnose it separately. Launcher discovery, folder search, canceling and saving or forgetting a favorite can be checked without starting anything. The separate optional Windows manual-start test requires an already installed engine you want to start and its trusted local launcher. With a launcher selected, only a fresh local connection refusal makes **Start [engine]** available after an address change; it is not proof the engine is stopped or that the API is ready: verify separately via **Show models**. Windows and WSL on one computer are not two independent PCs. Record pass, fail or not run for each environment and remove personal or real configuration details from any result you choose to share. This document does not record a completed test.
