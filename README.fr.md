# Local AI Doctor

[English](README.md) · [Checklist de test](TESTER_CHECKLIST.md) · [Contribuer](CONTRIBUTING.md)

**Vérifie si une API d’IA locale répond et liste le modèle attendu.** Doctor contrôle une adresse depuis le contexte Windows ou WSL où il s’exécute. Il n’envoie pas de prompt et ne génère pas de texte.

Préversion publique · `0.3.0a6`

## Démarrer sous Windows

Télécharge le **ZIP Windows x64** sur la [page de la version v0.3.0a6](https://github.com/KrPdev/local-ai-doctor-public/releases/tag/v0.3.0a6). Doctor nécessite Windows 10/11 x64. Si le **redistribuable Microsoft Visual C++ v14 (x64)** n’est pas déjà installé, installe-le séparément depuis [Microsoft Learn](https://learn.microsoft.com/fr-fr/cpp/windows/latest-supported-vc-redist). Consulte les [prérequis Windows](WINDOWS_RUNTIME.md#fran%C3%A7ais) pour les détails. Pas besoin d’installer Python.

1. Dans l’Explorateur, clique sur **Extraire tout** pour décompresser l’archive portable Windows x64 dans un nouveau dossier. Ouvre **LocalAIDoctor** et double-clique sur **LocalAIDoctor.exe**. Garde le dossier **`_internal`** à côté de l’EXE.
2. Au premier lancement, la fenêtre est en **anglais** par défaut. Choisis **Français** dans le sélecteur pour changer de langue. Sous Windows, Doctor peut retenir ce choix pour ton profil Windows local.
3. Choisis ton moteur ou saisis l’adresse de son API locale. Clique sur **Voir les modèles**, puis choisis ou saisis l’identifiant exact du modèle et clique sur **Diagnostiquer**. Tu peux découvrir la fenêtre sans démarrer de moteur. Si Ollama tourne déjà sans modèle téléchargé, un catalogue vide est normal et suffit à vérifier la connexion. Pour contrôler un identifiant exact, il faut un modèle déjà listé ; inutile de télécharger ou de lancer un gros modèle pour le test de connexion.

L’exécutable n’est pas signé : Windows SmartScreen peut afficher un avertissement. Avant d’ouvrir le ZIP, lance `Get-FileHash -Algorithm SHA256 .\NOM_DU_ZIP.zip` dans PowerShell et compare le résultat à `SHA256SUMS.txt` sur la page de publication. Si SmartScreen ou l’antivirus le bloque, laisse les protections actives et signale le message exact. **LocalAIDoctor.exe** ouvre Doctor ; ce n’est pas le lanceur de ton moteur.

## Comprendre le résultat

- Un moteur présélectionné propose une **adresse modifiable**. Utilise le port indiqué dans les réglages de ton moteur ; le nom sélectionné n’identifie pas le logiciel qui écoute. Doctor accepte une URL HTTP sur la boucle locale avec un port explicite et `/v1`, par exemple `http://127.0.0.1:8765/v1` avec un **port fictif**, sans `/models` ni identifiant de connexion.
- **Voir les modèles** lit le catalogue annoncé par l’API. Un modèle listé n’est pas forcément chargé, actif ou capable de générer. Le filtre agit sur cette liste en mémoire ; il ne modifie pas l’identifiant exact utilisé par **Diagnostiquer**.
- Une connexion refusée, un délai dépassé et une réponse inexploitable sont des constats différents. Aucun ne prouve que le moteur est arrêté ou qu’un modèle est absent. **Absent de la liste** signifie qu’une liste valide ne contenait pas l’identifiant exact.
- Sous Windows seulement, tu peux choisir un lanceur de confiance pour un démarrage **manuel**. Un nouveau contrôle doit constater un refus explicite de connexion à l’adresse actuelle, puis tu dois cliquer sur **Démarrer**. Modifier le port efface le résultat précédent sans détacher le lanceur du moteur choisi. Doctor ne démarre jamais un moteur automatiquement.

## Dépannage

- **Connexion refusée :** rien n’a accepté la connexion à cette adresse et à ce port. Compare le port avec les réglages de ton moteur et vérifie que son serveur d’API local est activé.
- **Absent de la liste :** l’identifiant doit être exact, y compris un suffixe comme `:latest`. Choisis-le avec **Voir les modèles** au lieu de le taper.
- **Ça marche sous Windows mais pas sous WSL, ou l’inverse :** la même adresse `127.0.0.1` peut mener à des services différents. Lance le contrôle là où tourne ton application.
- **Doctor liste le modèle, mais ton application échoue :** Doctor ne teste pas la génération. Vérifie l’adresse et l’identifiant dans l’application.

## Ligne de commande : Windows PowerShell ou WSL

Le ZIP portable contient seulement la fenêtre. Pour la ligne de commande, [télécharge le code source](https://github.com/KrPdev/local-ai-doctor-public/archive/refs/heads/main.zip), décompresse-le et ouvre un terminal dans ce dossier. La commande nécessite Python 3.9 ou ultérieur, sans paquet supplémentaire.

| Action | Windows PowerShell | WSL |
| --- | --- | --- |
| Démo hors ligne, sans API ni requête réseau | `py -3 -m local_ai_doctor demo --json` | `python3 -m local_ai_doctor demo --json` |
| Voir l’aide et les commandes | `py -3 -m local_ai_doctor --help` | `python3 -m local_ai_doctor --help` |
| Ouvrir la fenêtre depuis les sources, avec Tk et un affichage | `py -3 -m local_ai_doctor.gui` | `python3 -m local_ai_doctor.gui` |

Pour un contrôle réel, fais une **nouvelle copie locale** de `examples/windows.config.json` ou `examples/wsl.config.json` sous le nom `config.windows.local.json` ou `config.wsl.local.json`, respectivement. Renseigne l’adresse et l’identifiant exact du modèle sans ajouter de secret. Exécute la commande dans le contexte que tu veux vérifier :

```powershell
py -3 -m local_ai_doctor check --config config.windows.local.json --json
```

```sh
python3 -m local_ai_doctor check --config config.wsl.local.json --json
```

Windows et WSL peuvent voir des services différents à la même adresse de boucle locale. Doctor ne configure pas de transfert de port. Si le lanceur Python de Windows manque, n’utilise `python` que s’il pointe vers une installation Python 3.9 ou plus récente.

La ligne de commande s’affiche en anglais par défaut. Ajoute `--lang fr` avant ou après une commande pour la passer en français. Idem pour le rapport HTML hors ligne : `python3 -m local_ai_doctor report --input examples/demo.result.json --lang fr`. Pour ouvrir la fenêtre des sources directement en français, utilise `python3 -m local_ai_doctor.gui --lang fr` (ou `py -3` sous Windows).

### Enregistrer et comparer des rapports

```powershell
py -3 -m local_ai_doctor check --config config.windows.local.json --json > windows.local.json
py -3 -m local_ai_doctor compare --windows windows.local.json --wsl wsl.local.json --lang fr
py -3 -m local_ai_doctor report --input windows.local.json --lang fr | Out-File -Encoding utf8 windows.local.html
```

Sous WSL, enregistre l’autre rapport avec `> wsl.local.json`, puis copie-le dans un dossier Windows ordinaire : Doctor refuse `\\wsl$` et les autres chemins réseau. `compare` et `report` n’utilisent jamais le réseau.

| Code de sortie | Signification |
| --- | --- |
| `0` | `check` : l’API liste le modèle attendu ; la génération n’est pas testée. Autres commandes : terminées. |
| `1` | `check` seulement : le modèle attendu n’est pas confirmé. |
| `2` | Arguments, fichier ou configuration non valides, ou échec de la commande. |

`compare` renvoie `0` dès que les deux rapports sont lus, même si les deux contrôles ont échoué : lis son `status`.

## Tests, confidentialité et état du projet

- Depuis les sources, lance `python3 -m unittest discover -s tests -v` ou utilise `py -3` sous Windows. La démo est fictive. Le test masqué de construction du portable, l’ouverture visible sur un PC Windows et l’ouverture indépendante sur un PC Windows sans Python sont des vérifications distinctes. Le contrôle d’une API réelle est encore un autre test. Voir la [checklist de test](TESTER_CHECKLIST.md).
- Aucun compte, télémétrie, balayage réseau ni point d’accès distant n’est nécessaire. Un contrôle contacte uniquement l’adresse de boucle locale choisie ; la recherche de lanceurs reste locale. Le chemin d’un favori est stocké sur ton appareil seulement si tu l’enregistres explicitement. Tu peux le retirer depuis la fenêtre. Relis les rapports avant de les partager : ils peuvent contenir des empreintes stables, qui ne sont pas des identifiants anonymes.
- Pour refaire le build, voir [le script Windows](tools/build_windows.py) et [les empreintes des dépendances verrouillées](tools/requirements-windows-build.txt). Sur Windows x64 avec la distribution officielle CPython 3.13.4 x64 vérifiée et son Tk : `py -3 tools/build_windows.py --output-dir ..\local-ai-doctor-build`. Ajoute `--wheelhouse CHEMIN` si tu as déjà les roues exactes du verrou et souhaites un build hors ligne.

Le [journal des versions](CHANGELOG.md) (en anglais) liste les changements. Pour signaler une vulnérabilité, suis la [politique de sécurité](SECURITY.md#français).

## Licence

Local AI Doctor est sous [licence MIT](LICENSE). La version portable Windows conserve les [notices des dépendances](THIRD_PARTY_NOTICES.md) séparément.

Pour la procédure de signature des prochaines versions Windows, consulte le [guide Authenticode](WINDOWS_SIGNING.md) (en anglais). Cette préversion reste non signée.
