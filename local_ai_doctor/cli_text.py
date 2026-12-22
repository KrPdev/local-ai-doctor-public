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
            "response_timeout": "The local service responded over HTTP, but the deadline expired before the response was complete.",
            "response_interrupted": "The local service responded over HTTP, but reading was interrupted.",
            "model_catalog_shape": "The local service responds, but does not provide the expected model-list format (data[].id).",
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
            "response_timeout": "Le service local a répondu en HTTP, mais le délai a expiré avant une réponse complète.",
            "response_interrupted": "Le service local a répondu en HTTP, mais la lecture a été interrompue.",
            "model_catalog_shape": "Le service local répond, mais ne fournit pas de liste au format attendu (data[].id).",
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
