# Contribuer à Local AI Doctor

Le projet répond à une seule question : un point d’accès local explicitement déclaré liste-t-il le modèle attendu depuis le terminal où le contrôle est lancé ? Les changements les plus utiles améliorent la clarté d’un diagnostic, corrigent un cas reproductible ou ajoutent un test synthétique.

## Préparer une modification

1. Pars d’une copie propre. Reproduis le problème avec [la liste de vérification](TESTER_CHECKLIST.md) ou avec un faux service dans un test.
2. Isole le plus petit changement utile. Indique ce qui échoue, ce qui serait attendu et quelles plateformes tu as réellement vérifiées.
3. Depuis la racine, lance `python3 -m unittest discover -s tests -v` avec Python 3.9 ou ultérieur. Sous Windows, utilise `py -3` (ou `python` si c’est le nom de ton installation Python 3) à la place de `python3`. La suite par défaut est prévue pour ne nécessiter ni compte, ni modèle, ni service externe. N’active pas de contrôle réel sur un poste ou un service qui n’est pas à toi.
4. Si le comportement ou l’usage change, adapte les tests et les exemples fictifs. Laisse les autres fichiers intacts.

## Limites du projet

- Contrôles déclenchés par l’utilisateur, en lecture seule. Pas de démarrage automatique, de balayage réseau, de découverte automatique, de tunnel, d’accès distant, de compte ou de télémétrie. Sous Windows, seul le bouton dédié peut demander l’ouverture d’un fichier local que l’utilisateur a choisi explicitement. Les tests simulent cet appel à Windows ; ils n’ouvrent aucun lanceur.
- Un seul point d’accès HTTP sur la boucle locale déclaré par contrôle. Pas de redirection suivie, de requête de génération ni de clé API.
- Les exemples, tests et captures d’écran doivent être fictifs ou expurgés. Ne mets dans une contribution ni configuration réelle, ni adresse privée, ni identifiant réel de modèle, ni nom de machine ou d’utilisateur, ni chemin personnel, ni secret, ni journal brut. Ne joins pas non plus les empreintes des réglages.
- Un résultat simulé ne prouve pas que le serveur répond sur une autre machine, ni que l’appli cliente utilise le modèle attendu. Signale les essais qui restent à faire.

Cette copie est destinée à la revue. Local AI Doctor est sous [licence MIT](LICENSE). La décision de publier revient au mainteneur. Aucune démarche de candidature n’est engagée depuis le dépôt.

## English summary

Keep changes focused and reproducible with synthetic data. Run the default offline tests with Python 3.9+ from the source directory. Report the exact behavior you observed and which environments you did or did not test. Do not include real configuration, private identifiers, paths, credentials, raw logs or configuration fingerprints. See the [second-PC checklist](TESTER_CHECKLIST.md). Local AI Doctor is licensed under the [MIT License](LICENSE). Publication is a separate maintainer decision.
