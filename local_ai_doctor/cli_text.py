"""Fixed presentation strings for the bilingual command-line interface."""

LANGUAGES = ("en", "fr")
DEFAULT_LANGUAGE = "en"

TEXT = {
    "en": {
        "description": "Read-only local AI diagnostics.",
        "help": "show this help and exit",
        "version": "show the version and exit",
        "commands": "commands",
        "arguments": "Invalid arguments. See --help for usage.",
        "language": "language (default: English)",
        "check": "check a configured local API",
        "demo": "show a synthetic offline example",
        "compare": "compare two saved reports without network access",
        "report": "convert a JSON report to HTML offline",
        "json": "JSON output",
        "invalid_report": "Invalid or unreadable report.",
        "check_failed": "The check could not be completed.",
        "swapped": "The two files look swapped: pass the Windows report to --windows and the WSL report to --wsl.",
        "similar_model": "The API lists a similar ID: {name}. If that is the model you want, copy this exact ID into your configuration.",
        "exit_codes": (
            "exit codes:\n"
            "  0  finished; for check, the expected model is listed\n"
            "  1  check only: the expected model was not confirmed\n"
            "  2  invalid arguments, file or configuration, or failure\n"
            "compare returns 0 once both reports are read, whatever they show."
        ),
        "comparison": "Offline comparison",
        "unknown_context": "not specified",
        "demo_detail": "Synthetic example only; no request was made.",
        "demo_text": "Synthetic demo: no network access.",
        "http_unknown": "No valid HTTP status could be confirmed. The model list was not verified.",
        "statuses": {
            "ok": "The local API responds and lists the expected model. No generation was tested.",
            "unreachable": "The local HTTP check could not connect.",
            "not_api": "An HTTP response was received, but it does not match the expected API.",
            "model_missing": "The API responds, but does not list the expected model.",
            "invalid_config": "Invalid or unreadable configuration. No HTTP check was sent.",
        },
        "http": {
            401: "The local service requires authentication. No credentials were sent.",
            403: "The local service denied access. No credentials were sent.",
            404: "The local service responds, but the model-list route was not found.",
        },
        "reasons": {
            "connect_refused": "The connection was refused at this address. Check the port; this does not prove that the engine is stopped.",
            "connect_timeout": "The local connection did not complete before the deadline. Check the address and port.",
            "connect_failed": "The local connection could not be made. Check the address and port from this terminal.",
            "http_timeout": "The connection was accepted, but nothing usable arrived in time. No valid HTTP status could be confirmed. Check that this port belongs to your engine.",
            "http_interrupted": "The connection was accepted, then closed. No valid HTTP status could be confirmed. Check that this port belongs to your engine.",
            "rate_limited": "The local service is limiting requests. Wait a little before trying again.",
            "server_error": "The local service reported an error, for example while a model is loading. Check the engine’s status.",
            "redirect_not_followed": "The address redirects and Doctor does not follow it. Use the local API address directly.",
            "unexpected_http_status": "The local service answered with an unexpected HTTP status instead of the model list.",
            "unsupported_content_encoding": "The local service sent an encoded response that Doctor does not read.",
            "response_too_large": "The response exceeds Doctor’s limit. The model list was not verified.",
            "response_incomplete": "The local service announced more data than it sent. The model list was not verified.",
            "context_mismatch": "This configuration is labelled for the other system. Run Doctor there, or correct the context field. No HTTP check was sent.",
            "invalid_address": "Invalid address. Use http://127.0.0.1:PORT/v1 with your engine’s port, without /models. No HTTP check was sent.",
            "invalid_model": "Unsupported model ID: at most 128 characters, without spaces or backslashes. No HTTP check was sent.",
            "invalid_timeout": "Invalid timeout_ms: use a whole number from 100 to 5000. No HTTP check was sent.",
            "response_timeout": "The local service responded over HTTP, but the deadline expired before the response was complete.",
            "response_interrupted": "The local service responded over HTTP, but reading was interrupted.",
            "model_catalog_shape": "The local service responds, but does not provide the expected model-list format (data[].id).",
            "model_catalog_empty": "The API responds but lists no models. Add or load a model in your engine, then check again.",
            "model_catalog_incomplete": "The list contains unrecognized entries; the model’s absence cannot be confirmed.",
        },
    },
    "fr": {
        "description": "Diagnostic local en lecture seule.",
        "help": "afficher cette aide et quitter",
        "version": "afficher la version et quitter",
        "commands": "commandes",
        "arguments": "Arguments non valides. Consulte l’aide avec --help.",
        "language": "langue (anglais par défaut)",
        "check": "contrôler une API locale configurée",
        "demo": "afficher un exemple fictif hors ligne",
        "compare": "comparer deux rapports existants, sans réseau",
        "report": "convertir un rapport JSON en HTML hors ligne",
        "json": "sortie JSON",
        "invalid_report": "Rapport non valide ou illisible.",
        "check_failed": "Le contrôle n’a pas pu être terminé.",
        "swapped": "Les deux fichiers semblent inversés : donne le rapport Windows à --windows et le rapport WSL à --wsl.",
        "similar_model": "L’API liste un identifiant proche : {name}. Si c’est bien le modèle voulu, copie cet identifiant exact dans ta configuration.",
        "exit_codes": (
            "codes de sortie :\n"
            "  0  terminé ; pour check, le modèle attendu est listé\n"
            "  1  check uniquement : le modèle attendu n’est pas confirmé\n"
            "  2  arguments, fichier ou configuration non valides, ou échec\n"
            "compare renvoie 0 dès que les deux rapports sont lus, quel que soit leur contenu."
        ),
        "comparison": "Comparaison hors ligne",
        "unknown_context": "non renseigné",
        "demo_detail": "Exemple fictif uniquement ; aucune requête n’a été envoyée.",
        "demo_text": "Démonstration fictive : aucun accès réseau.",
        "http_unknown": "Aucun code HTTP valide n’a pu être confirmé. La liste des modèles n’a pas été vérifiée.",
        "statuses": {
            "ok": "L'API locale répond et liste le modèle demandé. Aucune génération n'a été testée.",
            "unreachable": "Le contrôle HTTP local n'a pas abouti.",
            "not_api": "Une réponse a été reçue, mais elle ne correspond pas à l'API attendue.",
            "model_missing": "L'API répond, mais ne liste pas le modèle demandé.",
            "invalid_config": "Configuration non valide ou illisible. Aucun contrôle HTTP n'a été effectué.",
        },
        "http": {
            401: "Le service local exige une authentification. Aucun identifiant n’a été envoyé.",
            403: "Le service local refuse l’accès. Aucun identifiant n’a été envoyé.",
            404: "Le service local répond, mais la route de la liste des modèles est introuvable.",
        },
        "reasons": {
            "connect_refused": "La connexion a été refusée à cette adresse. Vérifie le port ; cela ne prouve pas que le moteur est arrêté.",
            "connect_timeout": "La connexion locale n’a pas abouti dans le délai. Vérifie l’adresse et le port.",
            "connect_failed": "Connexion locale impossible. Vérifie l’adresse et le port dans ce terminal.",
            "http_timeout": "La connexion a été acceptée, mais rien d’exploitable n’est arrivé à temps. Aucun code HTTP valide n’a pu être confirmé. Vérifie que ce port est bien celui de ton moteur.",
            "http_interrupted": "La connexion a été acceptée, puis fermée. Aucun code HTTP valide n’a pu être confirmé. Vérifie que ce port est bien celui de ton moteur.",
            "rate_limited": "Le service local limite les requêtes. Attends un peu avant de réessayer.",
            "server_error": "Le service local signale une erreur, par exemple pendant le chargement d’un modèle. Vérifie l’état du moteur.",
            "redirect_not_followed": "L’adresse redirige et Doctor ne suit pas la redirection. Utilise directement l’adresse locale de l’API.",
            "unexpected_http_status": "Le service local a répondu avec un code HTTP inattendu au lieu de la liste des modèles.",
            "unsupported_content_encoding": "Le service local a envoyé une réponse encodée que Doctor ne lit pas.",
            "response_too_large": "La réponse dépasse la limite de Doctor. La liste des modèles n’a pas été vérifiée.",
            "response_incomplete": "Le service local a annoncé plus de données qu’il n’en a envoyé. La liste n’a pas été vérifiée.",
            "context_mismatch": "Cette configuration est déclarée pour l’autre système. Lance Doctor depuis ce système, ou corrige le champ context. Aucun contrôle HTTP n’a été effectué.",
            "invalid_address": "Adresse non valide. Utilise http://127.0.0.1:PORT/v1 avec le port de ton moteur, sans /models. Aucun contrôle HTTP n’a été effectué.",
            "invalid_model": "Identifiant de modèle non pris en charge : 128 caractères au plus, sans espace ni barre oblique inverse. Aucun contrôle HTTP n’a été effectué.",
            "invalid_timeout": "Valeur timeout_ms non valide : indique un nombre entier de 100 à 5000. Aucun contrôle HTTP n’a été effectué.",
            "response_timeout": "Le service local a répondu en HTTP, mais le délai a expiré avant une réponse complète.",
            "response_interrupted": "Le service local a répondu en HTTP, mais la lecture a été interrompue.",
            "model_catalog_shape": "Le service local répond, mais ne fournit pas de liste au format attendu (data[].id).",
            "model_catalog_empty": "L’API répond, mais ne liste aucun modèle. Ajoute ou charge un modèle dans ton moteur, puis refais le contrôle.",
            "model_catalog_incomplete": "La liste contient des entrées non reconnues ; impossible de confirmer l’absence du modèle.",
        },
    },
}

FR_COMPARE_ACTIONS = {
    "use_named_live_reports": "Utilise deux rapports de contrôle enregistrés, un par environnement indiqué.",
    "use_distinct_contexts": "Lance le contrôle séparément sous Windows et sous WSL, en nommant correctement chaque environnement.",
    "review_configuration": "Vérifie la configuration locale non valide avant de comparer les contrôles.",
    "check_configured_service": "Vérifie si le service explicitement configuré est joignable dans chaque environnement.",
    "recheck_unreachable_context": "Relance le contrôle depuis l’environnement qui n’a pas obtenu de réponse.",
    "review_endpoint_api": "Vérifie que l’adresse configurée dessert l’API de liste de modèles attendue.",
    "configure_expected_model": "Indique le même modèle attendu dans les deux configurations avant de les comparer.",
    "align_expected_models": "Les configurations attendent des modèles différents : choisis un modèle commun pour comparer.",
    "verify_model_registration": "Vérifie que le service qui répond liste le modèle configuré dans l’environnement concerné.",
    "review_configured_endpoints": "Les adresses configurées diffèrent : vérifie si elles doivent viser le même service.",
    "matching_addresses_not_same_service": "Des adresses identiques ne prouvent pas que les deux environnements atteignent le même service.",
    "test_clients_separately": "Si un client ne fonctionne pas, vérifie ses réglages séparément : ces contrôles ne testent pas ce client.",
}


def language_from_argv(argv):
    """Select fixed help/error text before argparse reads or displays input."""
    language = DEFAULT_LANGUAGE
    for index, value in enumerate(argv):
        if value == "--":
            break
        if value == "--lang" and index + 1 < len(argv):
            candidate = argv[index + 1]
        elif value.startswith("--lang="):
            candidate = value.partition("=")[2]
        else:
            continue
        if candidate in LANGUAGES:
            language = candidate
    return language
