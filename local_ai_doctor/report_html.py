"""Generate an offline, self-contained view of the public diagnostics schema."""

from html import escape


# English is the second value in each pair. The report never supplies UI text.
_COMMON = {
    "title": ("Diagnostic local", "Local diagnosis"),
    "compare": ("Comparaison Windows / WSL", "Windows / WSL comparison"),
    "label_status": ("État", "Status"),
    "label_mode": ("Mode", "Mode"),
    "label_context": ("Contexte", "Context"),
    "label_duration": ("Durée", "Duration"),
    "label_http": ("Code HTTP", "HTTP status"),
    "check_evidence": ("Ce que le contrôle a vérifié", "What the check verified"),
    "http_evidence": ("Réponse HTTP", "HTTP response"),
    "api_evidence": ("Liste des modèles", "Model list"),
    "context_note": (
        "Windows ou WSL est le contexte déclaré lors du contrôle, pas une détection automatique.",
        "Windows or WSL is the context declared for that check, not an automatic detection.",
    ),
    "wsl_isolation": (
        "Si l’API doit tourner seulement sous Windows, un échec depuis WSL ne suffit pas à conclure que le service Windows est en panne.",
        "If the API is meant to run only on Windows, a failed WSL check is not evidence that the Windows service is down.",
    ),
    "configured_heading": ("Configuration comparée", "Compared configuration"),
    "configured_endpoint": ("Adresse effective configurée", "Effective configured address"),
    "configured_model": ("Modèle attendu (configuration)", "Expected model (configuration)"),
    "observed_heading": ("Résultats des contrôles enregistrés", "Saved check results"),
    "observed_model": ("Modèle attendu dans la liste", "Expected model in the list"),
    "address_caveat": (
        "Comparer les adresses utilisées ne permet pas d’identifier les services.",
        "Comparing the addresses used does not identify the services.",
    ),
    "checked": ("Contrôle local", "Local check"),
    "demo": ("Simulation hors ligne", "Offline simulation"),
    "demo_note": ("Données fictives. Aucun service n’a été interrogé.", "Synthetic data. No service was contacted."),
    "report_note": (
        "Le contrôle ne teste ni le chargement du modèle, ni une génération, ni la connexion depuis l’éditeur.",
        "The check does not test model loading, generation, or the editor’s connection.",
    ),
    "compare_note": ("Comparaison de deux instantanés. Aucune requête réseau n’a été envoyée pour ce rapport.", "Comparison of two snapshots. No network request was made for this report."),
    "next": ("Que faire ensuite ?", "What to do next"),
    "left": ("Instantané A", "Snapshot A"),
    "right": ("Instantané B", "Snapshot B"),
    "unknown": ("Non renseigné", "Not reported"),
    "label_reachability": ("Réponses HTTP observées", "HTTP responses observed"),
    "demo_next": ("Pour obtenir un résultat réel, lance un contrôle dans le contexte où ton outil de code tourne.", "For a real result, run one check in the context where your coding tool runs."),
}

_STATUS = {
    "ok": (
        "Modèle attendu listé", "Check passed: expected model listed", "good",
        "Si l’éditeur ne répond toujours pas, compare dans ses réglages le fournisseur, l’adresse de l’API et l’identifiant du modèle avec ceux du contrôle réussi.",
        "If the editor still fails, compare its provider, API address, and model ID with the settings used for this successful check.",
    ),
    "unreachable": (
        "Aucune réponse au contrôle", "No response to the check", "bad",
        "Ouvre les réglages du service que tu voulais vérifier. Compare son état, son adresse de boucle locale et son port avec ton fichier de configuration. Puis relance un seul contrôle depuis le terminal où le service doit être joignable.",
        "Open the settings of the service you meant to check. Compare its status, loopback address, and port with your config file. Then run one check from the terminal where the service should be reachable.",
    ),
    "not_api": (
        "Liste des modèles non vérifiée", "Model list not verified", "warn",
        "Vérifie dans la documentation du service que l’adresse configurée mène bien à sa liste de modèles compatible. Ne conclus pas encore que le modèle attendu est absent.",
        "Check the service documentation to confirm that the configured address leads to its compatible model-list endpoint. Do not conclude that the expected model is missing yet.",
    ),
    "model_missing": (
        "Modèle non trouvé", "Model not found", "warn",
        "Compare l’identifiant exact dans ton fichier de configuration avec ceux que le service déclare, y compris le préfixe et les majuscules. Vérifie le bon service avant de modifier le nom.",
        "Compare the exact ID in your config file with the IDs listed by the service, including its prefix and letter case. Verify the service before changing the ID.",
    ),
    "invalid_config": (
        "Configuration non valide", "Invalid configuration", "bad",
        "Ouvre ta copie locale du fichier JSON. Renseigne le contexte Windows ou WSL, l’adresse de boucle locale et l’identifiant exact du modèle. Aucun contrôle HTTP n’a été lancé.",
        "Open your local JSON config. Fill in the Windows or WSL context, the loopback address, and the exact model ID. No HTTP check was sent.",
    ),
    "unknown": (
        "Données insuffisantes", "Insufficient data", "neutral",
        "Génère un nouveau rapport avec la commande de diagnostic et vérifie que le fichier est complet.",
        "Create a fresh report with the diagnostics command and check that the file is complete.",
    ),
}

_COMPARE_SUMMARY = {
    "invalid_report": ("Instantanés non valides", "Invalid snapshots", "bad"),
    "context_mismatch": ("Contextes non comparables", "Contexts cannot be compared", "warn"),
    "invalid_config": ("Configuration non valide", "Invalid configuration", "bad"),
    "unreachable_both": ("Aucune réponse confirmée par les contrôles", "Neither check confirmed a response", "bad"),
    "unreachable_one": ("Un contrôle n’a pas confirmé de réponse", "One check did not confirm a response", "warn"),
    "api_not_confirmed": ("Réponse API non confirmée", "API response not verified", "warn"),
    "model_expectation_required": ("Modèle attendu non renseigné", "Expected model not specified", "warn"),
    "model_mismatch": ("Modèles attendus différents", "Expected models differ", "warn"),
    "model_missing": ("Modèle attendu absent", "Expected model not found", "warn"),
    "reachable_both": ("Modèle attendu listé dans les deux rapports", "Expected model listed in both reports", "good"),
    "unknown": ("Résultat non concluant", "Inconclusive result", "neutral"),
}

_RELATION = {
    "same": ("Identique", "Same"),
    "different": ("Différent", "Different"),
    "unknown": ("Indéterminé", "Unknown"),
}

_REACHABILITY = {
    "both": ("2 sur 2", "2 of 2"),
    "one": ("1 sur 2", "1 of 2"),
    "neither": ("0 sur 2", "0 of 2"),
    "unknown": ("Indéterminé", "Unknown"),
}

_MODEL_IN_LIST = {
    "ok": ("Listé", "Listed"),
    "model_missing": ("Absent de la liste", "Not in the list"),
    "unknown": ("Non vérifié", "Not verified"),
}

_HTTP_EVIDENCE = {
    "confirmed": ("Confirmée", "Confirmed"),
    "partial": ("Aucun code HTTP confirmé", "No HTTP status confirmed"),
    "no_response": ("Non confirmée", "Not confirmed"),
    "not_run": ("Contrôle non lancé", "No check sent"),
    "unknown": ("Non vérifiée", "Not verified"),
}

_API_EVIDENCE = {
    "valid": ("Validée", "Verified"),
    "unknown": ("Non vérifiée", "Not verified"),
}

_CONTEXT_RECHECK = {
    "windows": (
        "Commence dans PowerShell sous Windows. Compare l’adresse et le port figurant dans le fichier Windows avec les réglages du service, puis relance uniquement le contrôle Windows.",
        "Start in Windows PowerShell. Compare the address and port in the Windows config with the service’s settings, then rerun the Windows check only.",
    ),
    "wsl": (
        "Commence dans la distribution WSL que tu voulais vérifier. Relance le contrôle WSL seulement si l’API doit être joignable depuis ce terminal.",
        "Start in the WSL distribution you meant to check. Rerun the WSL check only if the API should be reachable from that terminal.",
    ),
}
_HTTP_EXPLANATION = {
    401: (
        "Authentification requise", "Authentication required",
        "Le service demande une authentification. Ce contrôle n’envoie pas d’identifiants. Vérifie que le point de contrôle prévu est accessible localement sans authentification.",
        "The service requires authentication. This check does not send credentials. Check that the intended local health endpoint can be read without authentication.",
    ),
    403: (
        "Accès au point de contrôle refusé", "Endpoint access denied",
        "Le service a répondu, mais a refusé la lecture. Vérifie les réglages d’accès du point de contrôle prévu.",
        "The service responded but denied the read. Review the intended endpoint’s access settings.",
    ),
    404: (
        "Route de liste introuvable", "Model-list route not found",
        "Le service a répondu, mais pas à cette route. Compare le chemin configuré avec celui documenté par le service.",
        "The service responded, but not on this route. Compare the configured path with the service documentation.",
    ),
    429: (
        "Requêtes limitées", "Requests limited",
        "Le service limite les requêtes. Attends un peu, puis relance un seul contrôle.",
        "The service is limiting requests. Wait a little, then run one new check.",
    ),
}
_REDIRECT_EXPLANATION = (
    "Adresse redirigée", "Address redirected",
    "L’adresse redirige et Doctor ne suit pas la redirection. Indique directement l’adresse locale de l’API.",
    "The address redirects and Doctor does not follow it. Enter the local API address directly.",
)
_SERVER_ERROR_EXPLANATION = (
    "Erreur signalée par le service", "Error reported by the service",
    "Le service signale une erreur, par exemple pendant le chargement d’un modèle. Vérifie son état, puis relance un seul contrôle.",
    "The service reported an error, for example while a model is loading. Check its status, then run one new check.",
)

_CONTEXT = {
    "windows": ("Windows", "Windows"),
    "wsl": ("WSL", "WSL"),
}

_COMPARE_ACTIONS = {
    "use_named_live_reports": (
        "Utilise deux résultats de contrôles réels avec leur contexte renseigné.",
        "Use two live check reports with their contexts specified.",
    ),
    "use_distinct_contexts": (
        "Compare un instantané de Windows et un instantané de WSL.",
        "Compare one Windows snapshot and one WSL snapshot.",
    ),
    "review_configuration": (
        "Revois le contexte et le point de contrôle configurés dans le rapport concerné.",
        "Review the configured context and endpoint in the affected report.",
    ),
    "check_configured_service": (
        "Vérifie que le service attendu tourne dans chaque contexte et que son port correspond à la configuration.",
        "Check whether the expected service is running in each context and uses the configured port.",
    ),
    "recheck_unreachable_context": (
        "Refais un contrôle uniquement dans le contexte où le service n’a pas répondu.",
        "Run one new check only in the context where the service did not respond.",
    ),
    "review_endpoint_api": (
        "Compare le point de contrôle configuré avec celui documenté par le service.",
        "Compare the configured health endpoint with the service documentation.",
    ),
    "configure_expected_model": (
        "Indique le modèle attendu dans les réglages des deux contrôles.",
        "Specify the expected model in the settings for both checks.",
    ),
    "align_expected_models": (
        "Si tu veux comparer le même modèle, indique-le dans les deux réglages.",
        "If you want to compare the same model, select it in both settings.",
    ),
    "verify_model_registration": (
        "Vérifie que le modèle attendu figure parmi ceux déclarés par le service concerné.",
        "Check that the affected service lists the expected model.",
    ),
    "review_configured_endpoints": (
        "Compare les adresses locales et les ports configurés dans Windows et WSL.",
        "Compare the local addresses and ports configured in Windows and WSL.",
    ),
    "test_clients_separately": (
        "Si le problème persiste, teste séparément les outils de code dans chaque contexte.",
        "If the issue persists, check the coding tools in each context separately.",
    ),
    "matching_addresses_not_same_service": (
        "La même adresse de boucle locale dans Windows et WSL ne prouve pas qu’il s’agit du même service.",
        "A matching loopback address in Windows and WSL does not prove that the service is the same.",
    ),
}

_STYLE = """
*{box-sizing:border-box}
html{color-scheme:light}
body{margin:0;background:#f2f5f8;color:#182538;font:1rem/1.55 system-ui,sans-serif}
main{width:min(100% - 2rem,46rem);margin:clamp(1rem,5vw,4rem) auto}
header,section{background:#fff;border:1px solid #d6dde4;border-radius:.9rem;
  padding:clamp(1rem,3vw,1.65rem);margin:0 0 .85rem}
h1,h2,p,dl{margin:0}
h1{font-size:clamp(1.7rem,5vw,2.4rem);line-height:1.15;letter-spacing:-.03em}
h2{font-size:1.12rem}
p{margin-top:.55rem}
.eyebrow{margin:0 0 .3rem;color:#374b65;font-size:.81rem;font-weight:700;letter-spacing:.045em}
.badge{display:inline-block;margin-top:.85rem;padding:.23rem .65rem;border:1px solid currentColor;
  border-radius:1rem;font-weight:650}
.good{background:#e8f7ed;color:#145333}
.warn{background:#fdf1d9;color:#693f04}
.bad{background:#fdebee;color:#842039}
.neutral{background:#edf1f7;color:#364f70}
.hint{color:#40536a}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,8rem),1fr));
  gap:.65rem;margin-top:.75rem}
.field{background:#f2f5f8;border-radius:.55rem;padding:.5rem .68rem}
dt{color:#374b65;font-size:.83rem} dd{font-weight:640;margin:0}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));gap:.8rem;margin-top:.75rem}
.card{border:1px solid #d6dde4;border-radius:.65rem;padding:.7rem}
.card h3{margin:0;font-size:1rem}
ul,ol{padding-left:1.3rem;margin:.5rem 0 0} li+li{margin-top:.3rem}
.next-step{border-left:.25rem solid #285f70}
.next-step li:first-child{font-weight:620}
@media print{body{background:#fff} main{width:100%;margin:0} header,section{break-inside:avoid}}
"""


def _text(table, key, language, fallback="unknown"):
    key = _known(key, table, fallback)
    return table[key][language]


def _known(value, allowed, fallback="unknown"):
    return value if type(value) is str and value in allowed else fallback


def _integer(value, low, high):
    return str(value) if type(value) is int and low <= value <= high else None


def _e(value):
    return escape(value, quote=True)


def _badge(text, tone):
    return f'<span class="badge {_e(tone)}">{_e(text)}</span>'


def _fields(entries):
    return "<dl>" + "".join(
        f'<div class="field"><dt>{_e(title)}</dt><dd>{_e(value)}</dd></div>'
        for title, value in entries
    ) + "</dl>"


def _next_section(title, actions, note=None):
    if len(actions) == 1:
        body = f'<p>{_e(actions[0])}</p>'
    else:
        body = "<ol>" + "".join(f"<li>{_e(action)}</li>" for action in actions) + "</ol>"
    if note:
        body += f'<p class="hint">{_e(note)}</p>'
    return (
        f'<section class="next-step" aria-labelledby="next-step-title">'
        f'<h2 id="next-step-title">{_e(title)}</h2>{body}</section>'
    )


def _consistent_status(status, http_code):
    if status in {"ok", "model_missing", "unreachable"} and http_code is not None and (
        status == "unreachable" or not 200 <= http_code < 300
    ):
        return "not_api"
    return status


def _stage_observations(status, http_code, language):
    api = "valid" if status in {"ok", "model_missing"} else "unknown"
    if status in {"ok", "model_missing"} or (status == "not_api" and http_code is not None):
        http = "confirmed"
    elif status == "not_api":
        http = "partial"
    elif status == "unreachable":
        http = "no_response"
    elif status == "invalid_config":
        http = "not_run"
    else:
        http = "unknown"
    return _text(_HTTP_EVIDENCE, http, language), _text(_API_EVIDENCE, api, language)


def _public_single(report, language):
    def get(key):
        return _text(_COMMON, key, language)

    mode = _known(report.get("mode"), ("demo", "check"), None)
    status = _known(report.get("status"), (*_STATUS, "healthy"))
    duration = _integer(report.get("duration_ms"), 0, 600_000)
    code = _integer(report.get("http_status"), 100, 599)
    http_code = int(code) if code is not None else None
    is_demo = mode == "demo"
    context = _known(report.get("context"), _CONTEXT, None)
    version = report.get("result_version")
    is_check = mode == "check" and type(version) is int and version == 1
    if is_demo:
        key = "unknown"
    elif is_check and status == "invalid_config" and report.get("network_used") is False:
        key = "invalid_config"
    elif is_check and context is not None and report.get("network_used") is True:
        key = _consistent_status(_known(status, _STATUS), http_code)
    else:
        key = "unknown"

    fr, en, tone, action_fr, action_en = _STATUS[key]
    if key == "not_api":
        explanation = _HTTP_EXPLANATION.get(http_code)
        if http_code is not None and 300 <= http_code < 400:
            explanation = _REDIRECT_EXPLANATION
        elif http_code is not None and 500 <= http_code < 600:
            explanation = _SERVER_ERROR_EXPLANATION
        if explanation is not None:
            fr, en, action_fr, action_en = explanation
        elif http_code is not None and 200 <= http_code < 300:
            action_fr = "Le service a envoyé un code HTTP, mais la lecture ou la validation de la liste n’a pas abouti. Vérifie la route et refais un contrôle."
            action_en = "The service returned an HTTP status, but reading or validating the list did not finish. Verify the path and run one new check."

    # A missing transport observation is not an HTTP error or a zero-duration result.
    http, api = _stage_observations(key, http_code, language)
    fields = _fields((
        (get("http_evidence"), http),
        (get("api_evidence"), api),
        (get("observed_model"), _text(_MODEL_IN_LIST, key, language)),
        (get("label_mode"), get("demo") if is_demo else get("checked") if mode == "check" else get("unknown")),
        (get("label_context"), _CONTEXT[context][language] if context is not None else get("unknown")),
        (get("label_http"), code or get("unknown")),
        (get("label_duration"), f"{duration} ms" if duration is not None else get("unknown")),
    ))
    title = get("title")
    note = get("demo_note") if is_demo else get("report_note")
    badge = _badge(get("demo"), "neutral") if is_demo else _badge((fr, en)[language], tone)
    head = (f'<header><p class="eyebrow">Local AI Doctor</p><h1>{_e(title)}</h1>'
            f'{badge}<p class="hint">{_e(note)}</p></header>')
    action = get("demo_next") if is_demo else (action_fr, action_en)[language]
    isolation_note = get("wsl_isolation") if key == "unreachable" and context == "wsl" else None
    details = (
        f'<section aria-labelledby="evidence-title"><h2 id="evidence-title">{_e(get("check_evidence"))}</h2>{fields}'
        + (f'<p class="hint">{_e(get("context_note"))}</p>' if is_check and context is not None else "")
        + "</section>"
    )
    return title, head + _next_section(get("next"), [action], isolation_note) + details


def _public_compare(report, language):
    def get(key):
        return _text(_COMMON, key, language)

    title = get("compare")
    summary_key = _known(report.get("status"), _COMPARE_SUMMARY)
    rows = []
    contexts = []
    statuses = []
    confirmed = 0
    unverified = 0
    for side in ("left", "right"):
        entry = report.get(side)
        entry = entry if type(entry) is dict else {}
        context = _known(entry.get("context"), _CONTEXT, None)
        status_key = _known(entry.get("status"), _STATUS)
        code = _integer(entry.get("http_status"), 100, 599)
        http_code = int(code) if code is not None else None
        status_key = _consistent_status(status_key, http_code)
        contexts.append(context)
        statuses.append(status_key)
        status_text = _STATUS[status_key][language]
        if status_key == "unknown":
            status_text = ("Rapport manquant ou non valide", "Missing or invalid report")[language]
        if status_key in {"ok", "model_missing"} or (status_key == "not_api" and http_code is not None):
            confirmed += 1
        elif status_key == "not_api":
            unverified += 1
        http, api = _stage_observations(status_key, http_code, language)
        rows.append(f'<div class="card"><h3>{_e(get(side))}</h3>' + _fields((
            (get("label_context"), _CONTEXT[context][language] if context is not None else get("unknown")),
            (get("label_status"), status_text),
            (get("http_evidence"), http),
            (get("label_http"), code or get("unknown")),
            (get("api_evidence"), api),
            (get("observed_model"), _text(_MODEL_IN_LIST, status_key, language)),
        )) + "</div>")

    # The supplied summary is not itself proof: an absent side may not become
    # a success badge, and an HTTP response may not mean the list was verified.
    forced_actions = []
    if "unknown" in statuses or summary_key == "invalid_report":
        summary_key = "invalid_report"
        forced_actions = ["use_named_live_reports"]
    elif set(contexts) != {"windows", "wsl"} or summary_key == "context_mismatch":
        summary_key = "context_mismatch"
        forced_actions = ["use_distinct_contexts"]
    elif "invalid_config" in statuses or summary_key == "invalid_config":
        summary_key = "invalid_config"
        forced_actions = ["review_configuration"]

    has_pair = not forced_actions
    endpoint_relation = report.get("endpoint_relation") if has_pair else None
    model_relation = report.get("model_relation") if has_pair else None
    reached = confirmed if has_pair else 0
    reachability = ("neither", "one", "both")[reached] if has_pair else "unknown"
    if summary_key == "reachable_both" and (
        statuses != ["ok", "ok"] or _known(model_relation, _RELATION) != "same"
    ):
        summary_key = "api_not_confirmed" if "not_api" in statuses else "unknown"
        forced_actions = ["review_endpoint_api"] if "not_api" in statuses else ["use_named_live_reports"]

    summary = _COMPARE_SUMMARY[summary_key]
    if has_pair and unverified:
        coverage = (
            f"Confirmées : {reached} · Non vérifiées : {unverified}",
            f"{reached} confirmed · {unverified} unverified",
        )[language]
    else:
        coverage = _text(_REACHABILITY, reachability, language)
    findings = _fields(((get("label_reachability"), coverage),))
    configured = _fields((
        (get("configured_endpoint"), _text(_RELATION, endpoint_relation, language)),
        (get("configured_model"), _text(_RELATION, model_relation, language)),
    ))
    raw_actions = report.get("actions")
    actions = forced_actions
    if not actions and type(raw_actions) is list:
        for item in raw_actions[:32]:
            key = _known(item, _COMPARE_ACTIONS, None)
            if key is not None and key not in actions:
                actions.append(key)
    if not actions:
        actions = ["test_clients_separately"]
    first = (
        next((context for context, status in zip(contexts, statuses) if status == "unreachable"), None)
        if has_pair and statuses.count("unreachable") == 1 and reached == 1 else None
    )
    recommendations = [_COMPARE_ACTIONS[key][language] for key in actions if key != "recheck_unreachable_context"]
    if first is not None:
        recommendations.insert(0, _CONTEXT_RECHECK[first][language])
    if not recommendations:
        recommendations = [_COMPARE_ACTIONS["recheck_unreachable_context"][language]]
    note = get("wsl_isolation") if first == "wsl" or (has_pair and reached == 0) else None
    head = (f'<header><p class="eyebrow">Local AI Doctor</p><h1>{_e(title)}</h1>'
            f'{_badge(summary[language], summary[2])}<p class="hint">{_e(get("compare_note"))}</p></header>')
    return title, (
        head + _next_section(get("next"), recommendations, note)
        + f'<section aria-labelledby="observed-title"><h2 id="observed-title">{_e(get("observed_heading"))}</h2>'
        f'{findings}<div class="cols">' + "".join(rows) + '</div></section>'
        f'<section aria-labelledby="configured-title"><h2 id="configured-title">{_e(get("configured_heading"))}</h2>'
        f'{configured}<p class="hint">{_e(get("address_caveat"))}</p></section>'
    )


def render_report(report: dict) -> str:
    """Render a public diagnostic snapshot. No I/O and no arbitrary input text.

    By default the report is French. Pass language="en" in the input mapping
    to select English. Unknown fields and enum values are never displayed.
    """
    report = report if type(report) is dict else {}
    language = 1 if _known(report.get("language"), ("en", "fr")) == "en" else 0
    is_comparison = _known(report.get("mode"), ("compare",)) == "compare" or (
        type(report.get("left")) is dict and type(report.get("right")) is dict
    )
    title, content = (_public_compare if is_comparison else _public_single)(report, language)
    lang = ("fr", "en")[language]
    return (
        f'<!doctype html>\n<html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
        f'<title>{_e(title)} · Local AI Doctor</title><style>{_STYLE}</style></head>'
        f'<body><main>{content}</main></body></html>\n'
    )
