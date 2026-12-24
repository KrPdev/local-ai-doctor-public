# Security policy

[Français](#français)

## Report a vulnerability

Please do not open a public issue for a vulnerability. On the repository page, open the **Security** tab and choose **Report a vulnerability** to send a private report through GitHub.

Include the Doctor version, Windows or WSL, the steps to reproduce with synthetic data, and what you observed. Leave out real addresses, model IDs, file paths, credentials and raw logs.

This is a prerelease. Reproduce the problem with the latest prerelease if you can. No response time is guaranteed.

## What matters most

Reports are especially useful if Doctor can be made to:

- contact anything other than the chosen loopback address, or follow a redirect;
- send credentials or a generation request;
- start a program without an explicit click, or start a different file from the one shown;
- expose an address, a model ID or a file path in a report;
- present a model as able to generate text. A check only shows that the API lists the model.

The Windows executable is unsigned. A SmartScreen warning on its own is not a vulnerability; a ZIP whose SHA-256 does not match `SHA256SUMS.txt` on the release page is worth reporting.

## Français

N’ouvre pas de ticket public pour une vulnérabilité. Sur la page du dépôt, ouvre l’onglet **Security**, puis **Report a vulnerability** pour envoyer un signalement privé par GitHub.

Indique la version de Doctor, Windows ou WSL, les étapes avec des données fictives et ce que tu as observé. N’envoie ni adresse réelle, ni identifiant de modèle, ni chemin, ni secret, ni journal brut. Reproduis si possible le problème avec la dernière préversion. Aucun délai de réponse n’est garanti.
