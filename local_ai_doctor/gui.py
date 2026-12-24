"""An optional native UI for one local model-list check; no GUI is imported at startup."""

from dataclasses import dataclass, field, replace
import ntpath
import queue
import sys
import threading
from types import SimpleNamespace
from typing import Optional

from . import __version__
from .__main__ import InvalidInput, SafeParser, _load_check_config
from .cli_text import TEXT as CLI_TEXT, language_from_argv
from .gui_language import load_gui_language, save_gui_language
from .launcher import LauncherError, SUPPORTED_EXTENSIONS, start_launcher, validate_launcher_path, windows_launch_available
from .launcher_discovery import (
    FolderSearchResult, SUPPORTED_DISCOVERY_ENGINES, SUPPORTED_FOLDER_DISCOVERY_ENGINES,
    find_launchers, find_launchers_in_folder,
)
from .launcher_favorites import FavoriteError, get_favorite, remove_favorite, set_favorite, validate_favorite
from .presets import PRESETS
from .probe import _local_target, _safe_model_id, fetch_model_catalog, inspect_endpoint, tidy_endpoint
from .system_context import execution_context


# Above the two seconds Windows can take to report a refused connection.
WINDOW_TIMEOUT = 3.0

CONTEXT_NAMES = {"windows": "Windows", "wsl": "WSL", "linux": "Linux", "macos": "macOS"}
LANGUAGES = {"en": "English", "fr": "Français"}

STRINGS = {
    "fr": {
        "heading": "Diagnostic local", "language": "Langue", "other_context": "Autre",
        "context": "Exécution : {name}",
        "context_note": "Choisir un profil ne change pas le système qui exécute le contrôle.",
        "manual": "Saisie manuelle", "file": "Profil JSON", "choose": "Choisir un fichier…",
        "chosen": "Fichier sélectionné", "not_chosen": "Aucun fichier sélectionné",
        "engine": "Moteur (facultatif)", "custom": "Autre / saisie libre",
        "help": "Choisis un exemple d’adresse ou copie celle des réglages de ton moteur. Doctor ne détecte pas quel moteur tourne.",
        "url": "Adresse de base de l’API (modifiable, avec /v1)",
        "model": "Identifiant exact du modèle (à choisir ou saisir)", "diagnose": "Diagnostiquer",
        "model_filter": "Filtrer les suggestions (facultatif)",
        "load_models": "Voir les modèles",
        "catalog_idle": "Saisis l’identifiant ou lis la liste. Aucun modèle n’est lancé.",
        "catalog_loading": "Lecture de la liste des modèles…",
        "catalog_loaded": "Choisis l’identifiant exact dans le menu. Le filtre ne change pas le modèle à vérifier.",
        "catalog_partial": "Cette liste est partielle.",
        "catalog_empty": "L’API locale répond, mais ne liste aucun modèle. Ce n’est pas une erreur de connexion.",
        "catalog_no_match": "Aucune suggestion pour ce filtre. Efface le filtre pour revoir la liste.",
        "catalog_no_match_partial": "Pas dans la partie affichée de la liste. Saisis l’identifiant exact : « Diagnostiquer » vérifie toute la liste reçue.",
        "copy": "Copier le résultat", "copied": "Résultat copié, sans adresse ni nom de modèle.",
        "copy_failed": "Copie impossible.",
        "similar_model": "Identifiant proche dans la liste : {name}. Si c’est le modèle voulu, saisis ce nom exact.",
        "no_file": "Choisis d’abord un fichier de profil JSON.",
        "invalid_profile": "Ce fichier n’est pas un profil Doctor lisible. Pars de l’un des exemples fournis avec Doctor.",
        "failed_portable": "Le diagnostic n’a pas pu être terminé. Relance Doctor, puis refais le contrôle.",
        "catalog_invalid": "Indique une adresse HTTP locale avec port et /v1.",
        "catalog_failed": "Liste indisponible. Tu peux saisir l’identifiant.",
        "results": "Résultat", "http": "Réponse HTTP", "listed": "Liste des modèles",
        "match": "Modèle attendu dans la liste", "next": "Que faire ensuite ?",
        "commands": "Lancer Doctor depuis l’autre terminal",
        "report_command": "Rapport HTML (hors ligne)",
        "tk_unavailable": "Interface indisponible : Tkinter ou un affichage graphique manque.",
        "cli": "Le diagnostic reste accessible en ligne de commande :",
        "no_test": "Non vérifié", "no_response": "Non reçue", "received": "Reçue", "unknown_http": "Non confirmée",
        "missing_api": "Liste non confirmée", "confirmed": "Confirmée",
        "found": "Modèle attendu listé", "not_found": "Absent de la liste",
        "idle": "Renseigne l’adresse et le modèle, ou choisis un profil local, puis clique sur « Diagnostiquer ».",
        "checking": "Contrôle en cours…",
        "ok": "La liste contient le modèle attendu. Aucune génération n’a été testée.",
        "model_missing": "Vérifie l’identifiant exact dans la configuration de ton serveur.",
        "unreachable": "Aucune connexion confirmée. Vérifie l’adresse et le port dans ce terminal, puis réessaie.",
        "connect_refused": "Connexion refusée à cette adresse. Vérifie le port ; si le moteur est arrêté, démarre-le puis réessaie.",
        "connect_timeout": "La connexion n’a pas abouti à temps. Vérifie l’adresse et le port, puis réessaie.",
        "connect_failed": "Connexion locale impossible. Vérifie l’adresse et le port dans ce terminal.",
        "http_timeout": "La connexion a été acceptée, mais aucune réponse HTTP exploitable n’est arrivée à temps. Vérifie le service puis réessaie.",
        "http_interrupted": "La connexion a été acceptée, puis interrompue avant qu’une réponse HTTP soit confirmée. Vérifie le service puis réessaie.",
        "invalid_http_response": "Doctor n’a pas pu lire une réponse HTTP valide. Vérifie que cette adresse correspond bien à l’API du moteur.",
        "redirect_not_followed": "L’adresse redirige. Saisis directement l’adresse locale de l’API.",
        "rate_limited": "L’API limite les requêtes. Attends un peu avant de réessayer.",
        "server_error": "L’API signale une erreur. Consulte l’état de ton moteur avant de réessayer.",
        "unexpected_http_status": "Le service a répondu, mais n’a pas fourni la liste attendue. Vérifie l’adresse de l’API.",
        "unsupported_content_encoding": "Doctor ne prend pas en charge l’encodage renvoyé. Vérifie les réglages de l’API.",
        "response_too_large": "La réponse dépasse la limite de Doctor. La liste n’a pas été vérifiée.",
        "model_catalog_shape": "L’API répond, mais ne renvoie pas une liste de modèles au format attendu.",
        "model_catalog_incomplete": "Certaines entrées ne peuvent pas être lues. Doctor ne peut pas conclure que le modèle est absent.",
        "unreachable_wsl": "Un service qui tourne uniquement sous Windows peut ne pas être joignable depuis WSL.",
        "not_api": "Vérifie que cette adresse locale est la base de l’API de modèles, avec le chemin /v1.",
        "auth_required": "L’API demande une authentification. Doctor n’envoie aucun identifiant.",
        "forbidden": "Le service refuse l’accès. Aucun identifiant n’a été envoyé.",
        "wrong_route": "La liste des modèles est introuvable. Vérifie le chemin de base de l’API.",
        "partial": "La réponse HTTP n’était pas complète ; la liste et le modèle ne sont pas confirmés.",
        "invalid_config": "Indique une adresse HTTP de boucle locale avec port et /v1, et l’identifiant exact du modèle.",
        "invalid_address": "Adresse non valide. Utilise http://127.0.0.1:PORT/v1 avec le port de ton moteur, sans /models.",
        "invalid_model": "Saisis l’identifiant exact du modèle : 128 caractères au plus, sans espace ni barre oblique inverse.",
        "invalid_timeout": "La valeur timeout_ms du profil doit être un nombre entier de 100 à 5000.",
        "context_mismatch": "Le profil déclaré ne correspond pas à ce terminal. Lance Doctor depuis le bon système ou saisis l’adresse ici.",
        "failed": "Le diagnostic n’a pas pu être terminé. Tu peux refaire le contrôle en ligne de commande.",
    },
    "en": {
        "heading": "Local diagnostic", "language": "Language", "other_context": "Other",
        "context": "Running in: {name}",
        "context_note": "Choosing a profile does not change the system running the check.",
        "manual": "Manual input", "file": "JSON profile", "choose": "Choose a file…",
        "chosen": "File selected", "not_chosen": "No file selected",
        "engine": "Engine (optional)", "custom": "Other / custom",
        "help": "Choose an example address or copy it from your engine’s settings. Doctor does not detect which engine is running.",
        "url": "API base URL (editable, including /v1)",
        "model": "Exact model ID (select or enter it)", "diagnose": "Diagnose",
        "model_filter": "Filter suggestions (optional)",
        "load_models": "Show models",
        "catalog_idle": "Enter the ID or read the list. No model is started.",
        "catalog_loading": "Reading the model list…",
        "catalog_loaded": "Select the exact ID from the menu. The filter does not change the model being checked.",
        "catalog_partial": "This list is partial.",
        "catalog_empty": "The local API responded but lists no models. This is not a connection error.",
        "catalog_no_match": "No suggestions match. Clear the filter to see the list again.",
        "catalog_no_match_partial": "Not in the displayed part of the list. Enter the exact ID: Diagnose checks the whole list received.",
        "copy": "Copy result", "copied": "Result copied, without address or model name.",
        "copy_failed": "Could not copy.",
        "similar_model": "Similar ID in the list: {name}. If that is the model you want, enter this exact name.",
        "no_file": "Choose a JSON profile file first.",
        "invalid_profile": "This file is not a readable Doctor profile. Start from one of the examples provided with Doctor.",
        "failed_portable": "The check did not finish. Restart Doctor, then check again.",
        "catalog_invalid": "Enter a local HTTP address with a port and /v1.",
        "catalog_failed": "Model list unavailable. You can enter the ID yourself.",
        "results": "Result", "http": "HTTP response", "listed": "Model list",
        "match": "Expected model in the list", "next": "What to do next",
        "commands": "Launch Doctor from the other terminal",
        "report_command": "HTML report (offline)",
        "tk_unavailable": "The interface is unavailable because Tkinter or a graphical display is missing.",
        "cli": "The diagnostic is still available from the command line:",
        "no_test": "Not checked", "no_response": "Not received", "received": "Received", "unknown_http": "Not confirmed",
        "missing_api": "List not confirmed", "confirmed": "Confirmed",
        "found": "Expected model listed", "not_found": "Not listed",
        "idle": "Enter a base URL and model, or choose a local profile, then select Diagnose.",
        "checking": "Checking…",
        "ok": "The model list includes the expected model. No generation was tested.",
        "model_missing": "Check the exact model ID in your server configuration.",
        "unreachable": "No connection was confirmed. Check the address and port from this terminal, then try again.",
        "connect_refused": "Connection refused at this address. Check the port; if the engine is stopped, start it and try again.",
        "connect_timeout": "The connection did not complete in time. Check the address and port, then try again.",
        "connect_failed": "The local connection failed. Check the address and port from this terminal.",
        "http_timeout": "The connection was accepted, but no usable HTTP response arrived in time. Check the service and try again.",
        "http_interrupted": "The connection was accepted, then interrupted before an HTTP response could be confirmed. Check the service and try again.",
        "invalid_http_response": "Doctor could not read a valid HTTP response. Check that the address belongs to your engine’s API.",
        "redirect_not_followed": "The address redirects. Enter the local API address directly.",
        "rate_limited": "The API is limiting requests. Wait a little before trying again.",
        "server_error": "The API reported an error. Check the engine’s status before trying again.",
        "unexpected_http_status": "The service responded but did not provide the expected list. Check the API address.",
        "unsupported_content_encoding": "Doctor does not support the encoding returned by the API. Check the API settings.",
        "response_too_large": "The response exceeds Doctor’s limit. The list was not verified.",
        "model_catalog_shape": "The API responded but did not return a model list in the expected format.",
        "model_catalog_incomplete": "Some entries could not be read. Doctor cannot tell whether the model is absent.",
        "unreachable_wsl": "A service running only in Windows may not be reachable from WSL.",
        "not_api": "Check that this local address is the base of the model API, with the /v1 path.",
        "auth_required": "The API requests authentication. Doctor sends no credentials.",
        "forbidden": "The service denies access. No credentials were sent.",
        "wrong_route": "The model list was not found. Check the API base path.",
        "partial": "The HTTP response was incomplete; neither the model list nor the model was confirmed.",
        "invalid_config": "Enter an HTTP loopback address with explicit port and /v1, and the exact model ID.",
        "invalid_address": "Invalid address. Use http://127.0.0.1:PORT/v1 with your engine’s port, without /models.",
        "invalid_model": "Enter the exact model ID: at most 128 characters, without spaces or backslashes.",
        "invalid_timeout": "The profile’s timeout_ms value must be a whole number from 100 to 5000.",
        "context_mismatch": "This profile is labelled for a different terminal. Launch Doctor on that system, or enter the address manually here.",
        "failed": "The check did not finish. You can run it again from the command line.",
    },
}

_TRANSPORT_STATUSES = {"ok", "model_missing", "not_api", "unreachable", "invalid_config"}
_SAFE_HTTP_HINTS = {401: "auth_required", 403: "forbidden", 404: "wrong_route", 429: "rate_limited"}
_CONNECT_HINTS = {"connect_refused", "connect_timeout", "connect_failed"}
_INPUT_HINTS = {"invalid_address", "invalid_model", "invalid_timeout", "no_file", "invalid_profile"}
_API_HINTS = {
    "http_timeout": "http_timeout",
    "http_interrupted": "http_interrupted",
    "invalid_http_response": "invalid_http_response",
    "redirect_not_followed": "redirect_not_followed",
    "auth_required": "auth_required",
    "forbidden": "forbidden",
    "wrong_route": "wrong_route",
    "rate_limited": "rate_limited",
    "server_error": "server_error",
    "unexpected_http_status": "unexpected_http_status",
    "unsupported_content_encoding": "unsupported_content_encoding",
    "response_too_large": "response_too_large",
    "response_incomplete": "partial",
    "response_timeout": "partial",
    "response_interrupted": "partial",
    "model_catalog_shape": "model_catalog_shape",
    "model_catalog_incomplete": "model_catalog_incomplete",
}


def _safe_probe_reason(status, reason):
    if type(reason) is not str:
        return None
    if (
        (status == "unreachable" and reason in _CONNECT_HINTS) or (status == "not_api" and reason in _API_HINTS)
        or (status == "invalid_config" and reason in _INPUT_HINTS)
        or (status == "model_missing" and reason == "model_catalog_empty")
    ):
        return reason
    return None


def _safe_http_status(value):
    return value if type(value) is int and 100 <= value <= 599 else None


def _probe_hint(status, http_status, reason):
    reason = _safe_probe_reason(status, reason)
    if status in ("unreachable", "invalid_config"):
        return reason
    if status == "model_missing" and reason is not None:
        return "catalog_empty"
    if status != "not_api":
        return None
    code = _safe_http_status(http_status)
    if code in _SAFE_HTTP_HINTS:
        return _SAFE_HTTP_HINTS[code]
    if code is not None and 500 <= code <= 599:
        return "server_error"
    if code is not None and 300 <= code <= 399:
        return "redirect_not_followed"
    return _API_HINTS.get(reason)


@dataclass(frozen=True)
class SubmittedInput:
    mode: str
    config_path: Optional[str] = None
    endpoint: str = ""
    expected_model: str = ""


@dataclass(frozen=True)
class Diagnosis:
    status: str
    http_status: Optional[int] = None
    hint: Optional[str] = None
    reason: Optional[str] = None
    # Shown in the window only: never copied, logged or saved.
    similar_model: Optional[str] = field(default=None, repr=False, compare=False)


def run_diagnostic(submission, context, *, load_profile=_load_check_config, probe=inspect_endpoint):
    """Validate the one explicit input using existing core helpers, then retain only safe enums."""
    try:
        if submission.mode == "file":
            if not submission.config_path:
                return Diagnosis("invalid_config", reason="no_file")
            profile, endpoint, expected_model, timeout = load_profile(submission.config_path)
            if profile != context:
                return Diagnosis("context_mismatch")
        elif submission.mode == "manual":
            endpoint, expected_model = tidy_endpoint(submission.endpoint), submission.expected_model
            timeout = WINDOW_TIMEOUT
        else:
            return Diagnosis("invalid_config")

        result = probe(endpoint, expected_model, timeout=timeout)
        status = result.get("status")
        if type(status) is not str or status not in _TRANSPORT_STATUSES:
            return Diagnosis("failed")
        http_status = _safe_http_status(result.get("http_status"))
        reason = _safe_probe_reason(status, result.get("reason"))
        hint = _probe_hint(status, http_status, reason)
        similar = result.get("similar_model") if status == "model_missing" else None
        # Deliberately discard the endpoint, the listed models and all free text.
        return Diagnosis(status, http_status, hint, reason, similar if _safe_model_id(similar) else None)
    except InvalidInput as error:
        reason = _safe_probe_reason("invalid_config", error.reason)
        return Diagnosis("invalid_config", reason=reason or "invalid_profile")
    except Exception:
        return Diagnosis("failed")


def _unreachable_hint(context, lang, reason=None):
    t = STRINGS[lang]
    reason = _safe_probe_reason("unreachable", reason)
    hint = t[reason or "unreachable"]
    if context == "wsl":
        hint += " " + t["unreachable_wsl"]
    return hint


def result_text(result, context, lang):
    t = STRINGS[lang]
    if result.http_status is not None:
        http = f"HTTP {result.http_status}"
    elif result.status in ("ok", "model_missing"):
        http = t["received"]
    elif result.status == "not_api":
        http = t["unknown_http"]
    elif result.status == "unreachable":
        http = t["no_response"]
    else:
        http = t["no_test"]

    model_list = t["no_test"]
    model = t["no_test"]
    if result.status in ("ok", "model_missing"):
        model_list = t["confirmed"]
        model = t["found" if result.status == "ok" else "not_found"]
    elif result.status == "not_api":
        model_list = t["missing_api"]

    if result.status == "unreachable":
        hint = _unreachable_hint(context, lang, result.reason)
    else:
        key = _probe_hint(result.status, result.http_status, result.reason) or result.hint or result.status
        if key == "failed" and getattr(sys, "frozen", False):
            key = "failed_portable"
        hint = t.get(key, t["failed"])
    if result.similar_model:
        hint += " " + t["similar_model"].format(name=result.similar_model)
    return http, model_list, model, hint


class DiagnosticJob:
    """Single worker; GUI code alone starts jobs and consumes completions."""

    def __init__(self, handler=run_diagnostic, thread_factory=threading.Thread):
        self._handler = handler
        self._thread_factory = thread_factory
        self._finished = queue.Queue(maxsize=1)
        self.busy = False

    def start(self, submission, context):
        if self.busy:
            return False
        self.busy = True

        def work():
            try:
                result = self._handler(submission, context)
            except Exception:
                result = Diagnosis("failed")
            self._finished.put(result)

        try:
            self._thread_factory(target=work, daemon=True).start()
        except (RuntimeError, OSError):
            self._finished.put(Diagnosis("failed"))
        return True

    def take(self):
        try:
            result = self._finished.get_nowait()
        except queue.Empty:
            return None
        self.busy = False
        return result


LAUNCHER_STRINGS = {
    "fr": {
        "heading": "Démarrage manuel (facultatif)",
        "find": "Trouver un lanceur", "use_found": "Utiliser ce lanceur",
        "find_manual": "Pas d’emplacement standard pour ce moteur. Choisis son dossier ou son lanceur.",
        "find_folder": "Chercher dans un dossier…", "cancel_folder": "Annuler la recherche",
        "folder_hint": "Choisis le dossier d’installation du moteur. Seuls quelques noms de lanceurs connus sont recherchés.",
        "folder_partial": "Recherche partielle : certains emplacements n’ont pas été vérifiés.",
        "folder_cancelled": "Recherche annulée. Aucun lanceur n’a été sélectionné.",
        "folder_invalid": "Ce dossier n’est pas un dossier local utilisable. Essaie un autre dossier ou choisis le lanceur.",
        "folder_empty": "Aucun lanceur connu trouvé dans ce dossier. Tu peux choisir le fichier toi-même.",
        "view_favorite": "Voir le favori", "save_favorite": "Enregistrer comme favori",
        "replace_favorite": "Remplacer le favori", "remove_favorite": "Retirer le favori",
        "start_favorite": "Démarrer le favori",
        "favorite_idle": "Tu peux garder un lanceur par moteur sur ce PC. Aucun démarrage automatique.",
        "favorite_empty": "Aucun favori pour ce moteur.",
        "favorite_found": "Favori de {engine} : {file}.",
        "favorite_saved": "Favori de {engine} enregistré sur ce PC.",
        "favorite_removed": "Favori retiré. Le fichier du moteur n’a pas été modifié.",
        "favorite_stale": "Le fichier du favori a changé ou n’est plus disponible, par exemple après une mise à jour du moteur. Vérifie-le et enregistre à nouveau un lanceur de confiance. {path}",
        "favorite_failed": "Impossible d’accéder au favori sur ce PC.",
        "favorite_confirm": "Demander le démarrage de {engine} avec ce fichier ?\n\n{path}\n\nNe poursuis que si tu reconnais ce lanceur.",
        "favorite_replace_confirm": "Remplacer le favori de {engine} par ce fichier ?\n\n{path}",
        "finding": "Recherche dans les emplacements connus…",
        "location": "Emplacement sur ce PC : {path}",
        "found": "Choisis un lanceur trouvé, puis clique sur « Utiliser ce lanceur ».",
        "not_found": "Aucun lanceur trouvé aux emplacements connus. Tu peux choisir le fichier toi-même.",
        "find_failed": "Recherche impossible. Tu peux choisir le fichier toi-même.",
        "choose": "Choisir un lanceur local…", "start": "Démarrer {engine}",
        "start_plain": "Démarrer le moteur",
        "scope": "Choisis un moteur nommé pour associer un lanceur à cette session.",
        "port_scope": "Moteur conservé. Pour utiliser son lanceur, garde http://127.0.0.1:PORT/v1 et renseigne son port.",
        "trust": "Choisis uniquement le lanceur local de confiance fourni avec ton moteur. Doctor ne le démarre jamais tout seul.",
        "unavailable": "Démarre le moteur toi-même dans son environnement, puis refais le contrôle. Le bouton de démarrage est réservé à Windows.",
        "idle": "Choisis le lanceur du moteur pour cette session seulement.",
        "ready": "Lanceur choisi. Refais un contrôle ; la demande de démarrage n’est proposée qu’en cas de connexion refusée.",
        "unreachable": "Connexion locale refusée. Vérifie le port ; ce résultat ne prouve pas que le moteur est arrêté.",
        "unreachable_ready": "Connexion locale refusée. Vérifie le port ; si tu sais que le moteur est arrêté, tu peux demander son démarrage.",
        "invalid": "Ce fichier ne peut pas être utilisé. Choisis un lanceur de confiance sur ce PC.",
        "script_name": "Doctor n’ouvre pas un .bat ou .cmd dont le chemin contient des accents, des parenthèses ou des symboles. Ouvre-le toi-même ou déplace son dossier.",
        "nonlocal_drive": "Doctor n’ouvre un lanceur que depuis un disque interne de ce PC. Ouvre ce fichier toi-même.",
        "reparse_point": "Ce chemin passe par un lien ou un fichier en ligne, que Doctor n’ouvre pas. Choisis le vrai fichier local.",
        "already_requested": "Démarrage déjà demandé. Le moteur charge peut-être encore : refais un contrôle plus tard, ou ouvre son lanceur toi-même.",
        "favorite_not_saved": "Ce lanceur n’a pas pu être enregistré. Aucun favori n’a été modifié.",
        "requested": "Demande de démarrage envoyée. Quand le moteur est prêt, relance toi-même un contrôle.",
        "failed": "Demande de démarrage impossible. Ouvre le lanceur toi-même ou choisis-en un autre.",
    },
    "en": {
        "heading": "Manual start (optional)",
        "find": "Find a launcher", "use_found": "Use this launcher",
        "find_manual": "No standard location for this engine. Choose its folder or launcher yourself.",
        "find_folder": "Search in a folder…", "cancel_folder": "Cancel search",
        "folder_hint": "Choose the engine’s installation folder. Only a few known launcher names are checked.",
        "folder_partial": "Partial search: some locations could not be checked.",
        "folder_cancelled": "Search cancelled. No launcher was selected.",
        "folder_invalid": "This folder is not a usable local folder. Try another folder or choose the launcher itself.",
        "folder_empty": "No known launcher found in this folder. You can choose the file yourself.",
        "view_favorite": "View favorite", "save_favorite": "Save as favorite",
        "replace_favorite": "Replace favorite", "remove_favorite": "Remove favorite",
        "start_favorite": "Start favorite",
        "favorite_idle": "You can keep one launcher per engine on this computer. Nothing starts automatically.",
        "favorite_empty": "No favorite for this engine.",
        "favorite_found": "{engine} favorite: {file}.",
        "favorite_saved": "{engine} favorite saved on this computer.",
        "favorite_removed": "Favorite removed. The engine’s file was not changed.",
        "favorite_stale": "The favorite file changed or is no longer available, for example after an engine update. Review it and save a trusted launcher again. {path}",
        "favorite_failed": "Doctor could not access the favorite on this computer.",
        "favorite_confirm": "Request startup of {engine} with this file?\n\n{path}\n\nOnly continue if you recognize this launcher.",
        "favorite_replace_confirm": "Replace the {engine} favorite with this file?\n\n{path}",
        "finding": "Checking known locations…",
        "location": "Location on this PC: {path}",
        "found": "Select a launcher from the list, then select “Use this launcher”.",
        "not_found": "No launcher found at the known locations. You can choose the file yourself.",
        "find_failed": "Could not check known locations. You can choose the file yourself.",
        "choose": "Choose a local launcher…", "start": "Start {engine}",
        "start_plain": "Start engine",
        "scope": "Choose a named engine to attach a launcher for this session.",
        "port_scope": "Engine kept. To use its launcher, keep http://127.0.0.1:PORT/v1 and enter its port.",
        "trust": "Choose only the trusted local launcher provided with your engine. Doctor never runs it automatically.",
        "unavailable": "Start the engine yourself in its own environment, then check it again. The Start button is Windows-only.",
        "idle": "Choose the engine’s launcher for this session only.",
        "ready": "Launcher selected. Run a check again; Start is offered only after a refused connection.",
        "unreachable": "Local connection refused. Check the port; this does not prove that the engine is stopped.",
        "unreachable_ready": "Local connection refused. Check the port; if you know the engine is stopped, you can request a start.",
        "invalid": "Doctor cannot use that file. Choose a trusted launcher on this PC.",
        "script_name": "Doctor does not open a .bat or .cmd whose path contains accents, parentheses or symbols. Open it yourself or move its folder.",
        "nonlocal_drive": "Doctor opens a launcher only from an internal drive of this PC. Open this file yourself.",
        "reparse_point": "This path goes through a link or an online-only file, which Doctor does not open. Choose the actual local file.",
        "already_requested": "Start already requested. The engine may still be loading: check again later, or open its launcher yourself.",
        "favorite_not_saved": "This launcher could not be saved. No favorite was changed.",
        "requested": "Start requested. When the engine is ready, run the check again yourself.",
        "failed": "Could not request a start. Open the launcher yourself or choose another one.",
    },
}


LAUNCH_COMMANDS = {
    "windows": "py -3 -m local_ai_doctor.gui",
    "wsl": "python3 -m local_ai_doctor.gui",
}


def _load_catalog(endpoint, _context):
    return fetch_model_catalog(tidy_endpoint(endpoint), timeout=WINDOW_TIMEOUT)


@dataclass(frozen=True)
class FolderLauncherSearch:
    engine: str
    folder: str
    cancel: threading.Event


def _find_local_launchers(request, _context):
    if isinstance(request, FolderLauncherSearch):
        return find_launchers_in_folder(request.engine, request.folder, cancel=request.cancel.is_set)
    return find_launchers(request)


class DoctorWindow:
    def __init__(self, root, ui, context, lang, job=None, catalog_job=None, find_launcher_job=None,
                 language_saver=None, host=None):
        tk, ttk, dialogs = ui
        self.root, self.dialogs, self.context, self.lang = root, dialogs, context, lang
        self.t = t = STRINGS[lang]
        self._localized_widgets = []
        self._command_fields = {}
        self._save_language = save_gui_language if language_saver is None else language_saver
        self.job = DiagnosticJob() if job is None else job
        self.catalog_job = DiagnosticJob(handler=_load_catalog) if catalog_job is None else catalog_job
        self.find_launcher_job = (
            DiagnosticJob(handler=_find_local_launchers) if find_launcher_job is None else find_launcher_job
        )
        self._discovery_pending = self._discovery_feedback = None
        self._discovery_cancel = None
        self._discovery_paths = ()
        self._discovery_partial = False
        self._favorite = self._favorite_feedback = None
        self._stale_path = ""
        self._favorite_removable = self._favorite_confirming = False
        self.show_result = None
        self._catalog_revision = 0
        self._loading_revision = None
        self._model_ids = ()
        self._catalog_partial = False
        self._custom_endpoint = ""
        self._launcher_supported = context == "windows" and windows_launch_available()
        self._diagnosis_revision = None
        self._launcher_engine = None
        self._launcher_scope = self._launcher_pending = self._launcher_path = None
        self._launcher_feedback = None
        self._launcher_unreachable = self._launcher_attempted = False
        self.launcher_t = LAUNCHER_STRINGS[lang]
        self.discovery_state = tk.StringVar(root, "")
        self.discovery_detail = tk.StringVar(root, "")
        self.favorite_state = tk.StringVar(root, "")
        self.launcher_state = tk.StringVar(root, "")
        self.path = None
        self.mode = tk.StringVar(root, "manual")
        self._last_mode = self.mode.get()
        self.preset = tk.StringVar(root, t["custom"])
        self.endpoint = tk.StringVar(root, "")
        self.model = tk.StringVar(root, "")
        self.model_filter = tk.StringVar(root, "")
        self._last_model = ""
        self._catalog_message = "catalog_idle"
        self._catalog_failure = None
        self.catalog_state = tk.StringVar(root, t["catalog_idle"])
        self.file_state = tk.StringVar(root, t["not_chosen"])
        self._shown_diagnosis = Diagnosis("idle")
        self.outputs = [tk.StringVar(root, value) for value in result_text(self._shown_diagnosis, context, lang)]

        root.title("Local AI Doctor " + __version__)
        root.minsize(580, 475)
        frame = ttk.Frame(root if host is None else host, padding=18)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        header = ttk.Frame(frame)
        header.grid(row=0, sticky="ew")
        self._caption(ttk.Label, header, "heading", font=("TkDefaultFont", 17, "bold")).pack(side="left")
        self.language_choice = tk.StringVar(root, LANGUAGES[lang])
        self.language_box = ttk.Combobox(
            header, textvariable=self.language_choice, values=tuple(LANGUAGES.values()), state="readonly", width=11,
        )
        self.language_box.pack(side="right")
        self._caption(ttk.Label, header, "language").pack(side="right", padx=(8, 6))
        self.language_box.bind("<<ComboboxSelected>>", self._language_changed)
        self._caption(ttk.Label, frame, "context", context_name=True).grid(row=1, sticky="w")
        self._caption(ttk.Label, frame, "context_note", wraplength=540).grid(row=2, sticky="w", pady=(1, 10))

        modes = ttk.Frame(frame)
        modes.grid(row=3, sticky="w")
        self.modes = []
        for mode in ("manual", "file"):
            button = self._caption(ttk.Radiobutton, modes, mode, value=mode, variable=self.mode, command=self._update_mode)
            button.pack(side="left", padx=(0, 12))
            self.modes.append(button)

        form = ttk.Frame(frame)
        form.grid(row=4, sticky="ew", pady=(6, 8))
        form.columnconfigure(0, weight=1)
        picker_row = ttk.Frame(form)
        picker_row.grid(row=0, columnspan=2, sticky="w", pady=(0, 2))
        self._caption(ttk.Label, picker_row, "engine").pack(side="left", padx=(0, 8))
        self.preset_box = ttk.Combobox(
            picker_row, state="readonly", textvariable=self.preset,
            values=(t["custom"], *(name for name, _, _ in PRESETS)),
        )
        self.preset_box.pack(side="left")
        self.preset_box.bind("<<ComboboxSelected>>", self._apply_preset)
        self._caption(ttk.Label, form, "help", wraplength=535).grid(row=1, columnspan=2, sticky="w", pady=(0, 5))
        self._caption(ttk.Label, form, "url").grid(row=2, sticky="w")
        self.address_entry = ttk.Entry(form, textvariable=self.endpoint)
        self.address_entry.grid(row=3, sticky="ew", pady=(0, 6), columnspan=2)
        self._caption(ttk.Label, form, "model_filter").grid(row=4, sticky="w")
        self.model_filter_entry = ttk.Entry(form, textvariable=self.model_filter, state="disabled")
        self.model_filter_entry.grid(row=5, column=0, sticky="ew", padx=(0, 8), pady=(0, 4))
        self.load_models_button = self._caption(ttk.Button, form, "load_models", command=self._load_models)
        self.load_models_button.grid(row=5, column=1, sticky="w")
        self._caption(ttk.Label, form, "model").grid(row=6, sticky="w")
        self.model_entry = ttk.Combobox(form, textvariable=self.model, values=())
        self.model_entry.grid(row=7, columnspan=2, sticky="ew")
        ttk.Label(form, textvariable=self.catalog_state, wraplength=535).grid(
            row=8, columnspan=2, sticky="w", pady=(1, 6),
        )
        self.file_button = self._caption(ttk.Button, form, "choose", command=self._choose_file)
        self.file_button.grid(row=9, column=0, sticky="w")
        ttk.Label(form, textvariable=self.file_state).grid(row=9, column=1, sticky="w", padx=8)

        self.diagnose_button = self._caption(ttk.Button, frame, "diagnose", command=self._start)
        self.diagnose_button.grid(row=5, sticky="w", pady=(0, 10))

        findings = self.findings = self._caption(ttk.LabelFrame, frame, "results", padding=8)
        findings.grid(row=6, sticky="ew")
        findings.columnconfigure(1, weight=1)
        for row, key in enumerate(("http", "listed", "match")):
            self._caption(ttk.Label, findings, key, colon=True).grid(row=row, column=0, sticky="nw", padx=(0, 8))
            ttk.Label(findings, textvariable=self.outputs[row], wraplength=260).grid(row=row, column=1, sticky="w")
        self._caption(ttk.Label, findings, "next").grid(row=3, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(findings, textvariable=self.outputs[3], wraplength=510).grid(row=4, columnspan=2, sticky="w")
        self.copy_button = self._caption(ttk.Button, findings, "copy", command=self._copy_result, state="disabled")
        self.copy_button.grid(row=5, column=0, sticky="w", pady=(6, 0))
        self.copy_state = tk.StringVar(root, "")
        ttk.Label(findings, textvariable=self.copy_state).grid(row=5, column=1, sticky="w", padx=(8, 0), pady=(6, 0))

        launcher_panel = self._caption(ttk.LabelFrame, frame, "heading", launcher_text=True, padding=8)
        launcher_panel.grid(row=7, sticky="ew", pady=(8, 0))
        launcher_panel.columnconfigure(1, weight=1)
        if self._launcher_supported:
            self._caption(ttk.Label, launcher_panel, "trust", launcher_text=True, wraplength=510).grid(
                row=0, columnspan=3, sticky="w", pady=(0, 4))
        self.find_launcher_button = self._caption(
            ttk.Button, launcher_panel, "find", launcher_text=True, command=self._find_launchers)
        self.folder_launcher_button = self._caption(
            ttk.Button, launcher_panel, "find_folder", launcher_text=True, command=self._find_launchers_in_folder)
        self.cancel_folder_button = self._caption(
            ttk.Button, launcher_panel, "cancel_folder", launcher_text=True, command=self._cancel_launcher_search)
        self.choose_launcher_button = self._caption(
            ttk.Button, launcher_panel, "choose", launcher_text=True, command=self._choose_launcher)
        self.found_launcher_box = ttk.Combobox(launcher_panel, state="readonly", values=())
        self.found_launcher_box.bind("<<ComboboxSelected>>", self._found_launcher_selected)
        self.use_found_launcher_button = self._caption(
            ttk.Button, launcher_panel, "use_found", launcher_text=True, command=self._use_found_launcher)
        # Tab follows creation order: Start comes after the launchers that were found.
        self.launch_engine_button = self._caption(
            ttk.Button, launcher_panel, "start_plain", launcher_text=True, command=self._launch_engine)
        if self._launcher_supported:
            self.find_launcher_button.grid(row=1, column=0, sticky="w", padx=(0, 8))
            self.folder_launcher_button.grid(row=1, column=1, sticky="w", padx=(0, 8))
            self.choose_launcher_button.grid(row=1, column=2, sticky="w")
            self.launch_engine_button.grid(row=5, column=2, sticky="w", pady=(4, 0))
            self.discovery_label = ttk.Label(launcher_panel, textvariable=self.discovery_state, wraplength=510)
            self.discovery_detail_label = ttk.Label(launcher_panel, textvariable=self.discovery_detail, wraplength=510)
        ttk.Label(launcher_panel, textvariable=self.launcher_state, wraplength=350).grid(
            row=5, columnspan=2, sticky="w", pady=(4, 0))

        favorite_row = ttk.Frame(launcher_panel)
        if self._launcher_supported:
            favorite_row.grid(row=6, columnspan=3, sticky="w", pady=(6, 0))
            ttk.Label(launcher_panel, textvariable=self.favorite_state, wraplength=510).grid(
                row=7, columnspan=3, sticky="w", pady=(4, 0))
        self.review_favorite_button = self._caption(
            ttk.Button, favorite_row, "view_favorite", launcher_text=True, command=self._review_favorite)
        self.save_favorite_button = self._caption(
            ttk.Button, favorite_row, "save_favorite", launcher_text=True, command=self._save_favorite)
        self.remove_favorite_button = self._caption(
            ttk.Button, favorite_row, "remove_favorite", launcher_text=True, command=self._remove_favorite)
        self.start_favorite_button = self._caption(
            ttk.Button, favorite_row, "start_favorite", launcher_text=True, command=self._start_favorite)
        if self._launcher_supported:
            for button in (self.review_favorite_button, self.save_favorite_button,
                           self.remove_favorite_button, self.start_favorite_button):
                button.pack(side="left", padx=(0, 6))

        if not getattr(sys, "frozen", False):
            self._show_commands(ttk, frame)

        self.endpoint.trace_add("write", self._endpoint_changed)
        self.model.trace_add("write", self._model_changed)
        self.model_filter.trace_add("write", self._filter_models)
        self._bind_shortcuts()
        self._update_mode()
        self.preset_box.focus_set()

    def _show_commands(self, ttk, frame):
        """Source commands need Python, so the portable app leaves them out."""
        self._caption(ttk.Label, frame, "commands").grid(row=8, sticky="w", pady=(8, 2))
        commands = ttk.Frame(frame)
        commands.grid(row=9, sticky="ew")
        commands.columnconfigure(1, weight=1)
        for row, key in enumerate(("windows", "wsl", "report")):
            if key == "report":
                label = self._caption(ttk.Label, commands, "report_command")
            else:
                label = ttk.Label(commands, text=CONTEXT_NAMES[key])
            label.grid(row=row, column=0, sticky="w", padx=(0, 8))
            field = self._command_fields[key] = ttk.Entry(commands)
            field.grid(row=row, column=1, sticky="ew", pady=1)
        self._format_commands()

    def _caption(self, constructor, parent, key, *, launcher_text=False, colon=False, context_name=False, **options):
        translation = (key, launcher_text, colon, context_name)
        widget = constructor(parent, text=self._caption_text(*translation), **options)
        self._localized_widgets.append((widget, translation))
        return widget

    def _caption_text(self, key, launcher_text, colon, context_name):
        text = (self.launcher_t if launcher_text else self.t)[key]
        if context_name:
            text = text.format(name=CONTEXT_NAMES.get(self.context, self.t["other_context"]))
        if colon:
            text += " :" if self.lang == "fr" else ":"
        return text

    def _format_commands(self):
        for key, field in self._command_fields.items():
            command = LAUNCH_COMMANDS.get(key)
            if command is None:
                python = "py -3" if self.context == "windows" else "python3"
                command = f"{python} -m local_ai_doctor report --input diagnostic.json"
            field.configure(state="normal")
            field.delete(0, "end")
            field.insert(0, f"{command} --lang {self.lang}")
            field.configure(state="readonly")

    def _language_changed(self, _event=None):
        language = next((key for key, label in LANGUAGES.items() if label == self.language_choice.get()), None)
        if language is None or language == self.lang:
            return
        custom = self.preset.get() == self.t["custom"]
        self.lang = language
        self.t, self.launcher_t = STRINGS[language], LAUNCHER_STRINGS[language]
        for widget, translation in self._localized_widgets:
            widget.configure(text=self._caption_text(*translation))
        self.preset_box.configure(values=(self.t["custom"], *(name for name, _, _ in PRESETS)))
        if custom:
            # Relabel the same selection; no preset application or endpoint write.
            self.preset.set(self.t["custom"])
        self.file_state.set(self.t["chosen" if self.path else "not_chosen"])
        self._status(self._shown_diagnosis)
        self._render_catalog_status()
        self._update_launcher(reconcile=False)
        self._format_commands()
        self._save_language(language)

    def _busy(self):
        return self.job.busy or self.catalog_job.busy or self.find_launcher_job.busy

    def _named_launcher_engine(self):
        if not self._launcher_supported or self.mode.get() != "manual":
            return None
        name = self.preset.get()
        return name if any(name == engine for engine, _, _ in PRESETS) else None

    def _launcher_target(self):
        name = self._named_launcher_engine()
        if name is None:
            return None
        endpoint = tidy_endpoint(self.endpoint.get().strip())
        # The launcher is narrower than the standalone diagnostic: only the
        # named preset's literal loopback host/path, with an editable port.
        if endpoint.startswith("http://127.0.0.1:") and _local_target(endpoint) is not None:
            return name, endpoint
        return None

    def _sync_launcher_scope(self, *, address_edited=False):
        engine = self._named_launcher_engine()
        target = self._launcher_target()
        engine_changed = self._launcher_engine != engine
        if engine_changed or self._launcher_scope != target or address_edited:
            self._launcher_engine, self._launcher_scope = engine, target
            if self._discovery_cancel is not None:
                self._discovery_cancel.set()
            self._discovery_pending = self._discovery_feedback = None
            self._clear_launcher_suggestions()
            self._launcher_pending = self._launcher_feedback = None
            self._launcher_unreachable = self._launcher_attempted = False
            if engine_changed:
                self._favorite = self._favorite_feedback = None
                self._favorite_removable = False
                self._launcher_path = None
        return target

    def _begin_launcher_check(self):
        self._launcher_pending = self._sync_launcher_scope()
        self._launcher_unreachable = False

    def _finish_launcher_check(self, status, reason, http_status):
        pending = self._launcher_pending
        self._launcher_pending = None
        current = pending is not None and pending == self._sync_launcher_scope()
        # A newer explicit observation supersedes the older launch feedback,
        # but does not let a double click start the same launcher again.
        if current and status in ("ok", "model_missing", "not_api", "unreachable"):
            if self._launcher_feedback in ("requested", "failed"):
                self._launcher_feedback = None
            if status != "unreachable":
                self._launcher_attempted = False  # The engine answered, so a later refusal is a new situation.
        # Do not offer Start after timeouts, an HTTP reply (including errors),
        # post-connect failures or incomplete/unknown transport evidence.
        self._launcher_unreachable = (
            current and status == "unreachable" and reason == "connect_refused" and http_status is None
        )
        if self._launcher_unreachable:
            # This visibility is a consequence of the user's explicit refused check.
            self._read_favorite(pending[0])

    def _launcher_ready(self, target):
        return (target is not None and not self._busy() and not self._favorite_confirming
                and self._launcher_unreachable and not self._launcher_attempted)

    def _launcher_can_start(self, target):
        return self._launcher_path is not None and self._launcher_ready(target)

    def _update_launcher(self, *, reconcile=True):
        target = self._sync_launcher_scope() if reconcile else self._launcher_scope
        self.choose_launcher_button.configure(state="normal" if target and not self._busy() else "disabled")
        self.launch_engine_button.configure(
            text=self.launcher_t["start"].format(engine=target[0]) if target else self.launcher_t["start_plain"],
            state="normal" if self._launcher_can_start(target) else "disabled",
        )
        if not self._launcher_supported:
            hint = "unavailable"
        elif not target:
            hint = "port_scope" if self._launcher_engine else "scope"
        elif self._launcher_feedback:
            hint = self._launcher_feedback
        elif self._launcher_unreachable and self._launcher_attempted:
            hint = "already_requested"
        elif self._launcher_unreachable:
            hint = "unreachable_ready" if self._launcher_path else "unreachable"
        else:
            hint = "ready" if self._launcher_path else "idle"
        self.launcher_state.set(self.launcher_t[hint])
        self._update_discovery(target)
        self._update_favorite(target)

    def _clear_launcher_suggestions(self):
        self._discovery_paths = ()
        self._discovery_partial = False
        self.found_launcher_box.set("")
        self.found_launcher_box.configure(values=())

    def _can_find_launcher(self, target):
        return target is not None and target[0] in SUPPORTED_DISCOVERY_ENGINES and not self._busy()

    def _can_find_in_folder(self, target):
        return target is not None and target[0] in SUPPORTED_FOLDER_DISCOVERY_ENGINES and not self._busy()

    def _current_launcher_index(self):
        index = self.found_launcher_box.current()
        return index if type(index) is int and 0 <= index < len(self._discovery_paths) else None

    def _update_discovery(self, target):
        find_allowed = self._can_find_launcher(target)
        can_use = target is not None and not self._busy()
        self.find_launcher_button.configure(state="normal" if find_allowed else "disabled")
        self.folder_launcher_button.configure(state="normal" if self._can_find_in_folder(target) else "disabled")
        self.found_launcher_box.configure(state="readonly" if can_use and self._discovery_paths else "disabled")
        index = self._current_launcher_index() if can_use else None
        self.use_found_launcher_button.configure(state="normal" if index is not None else "disabled")
        if not self._launcher_supported:
            return

        hint = self._discovery_feedback
        if not hint and target and target[0] not in SUPPORTED_DISCOVERY_ENGINES:
            hint = "find_manual"
        text = self.launcher_t[hint] if hint else ""
        if self._discovery_partial:
            text += " " + self.launcher_t["folder_partial"]
        self.discovery_state.set(text)
        if self._discovery_pending is not None and self._discovery_cancel is not None:
            self.cancel_folder_button.configure(state="disabled" if self._discovery_cancel.is_set() else "normal")
            self.cancel_folder_button.grid(row=2, column=2, sticky="e", pady=(4, 0))
            self.discovery_label.grid(row=2, columnspan=2, sticky="w", pady=(4, 0))
        else:
            self.cancel_folder_button.grid_remove()
            if hint:
                self.discovery_label.grid(row=2, columnspan=3, sticky="w", pady=(4, 0))
            else:
                self.discovery_label.grid_remove()
        if self._discovery_paths:
            self.found_launcher_box.grid(row=3, columnspan=2, sticky="ew", padx=(0, 8), pady=(4, 0))
            self.use_found_launcher_button.grid(row=3, column=2, sticky="w", pady=(4, 0))
        else:
            self.found_launcher_box.grid_remove()
            self.use_found_launcher_button.grid_remove()
        # The chosen row alone exposes its path locally so two equivalent filenames
        # can be distinguished before binding. Never copy it to a report or log.
        if index is not None:
            self.discovery_detail.set(self.launcher_t["location"].format(path=self._discovery_paths[index]))
            self.discovery_detail_label.grid(row=4, columnspan=3, sticky="w", pady=(4, 0))
        else:
            self.discovery_detail.set("")
            self.discovery_detail_label.grid_remove()

    def _find_launchers(self):
        target = self._sync_launcher_scope()
        if not self._can_find_launcher(target):
            return
        if self.find_launcher_job.start(target[0], self.context):
            self._clear_launcher_suggestions()
            self._discovery_pending = target
            self._discovery_feedback = "finding"
            self._update_mode()
            self.root.after(70, self._poll_launchers)

    def _find_launchers_in_folder(self):
        target = self._sync_launcher_scope()
        if not self._can_find_in_folder(target):
            return
        folder = self.dialogs.askdirectory(
            parent=self.root, title=self.launcher_t["folder_hint"], mustexist=True)
        if not folder or self._busy() or target != self._sync_launcher_scope():
            return
        cancel = threading.Event()
        if self.find_launcher_job.start(FolderLauncherSearch(target[0], folder, cancel), self.context):
            self._clear_launcher_suggestions()
            self._discovery_pending = target
            self._discovery_cancel = cancel
            self._discovery_feedback = "finding"
            self._update_mode()
            self.root.after(70, self._poll_launchers)

    def _cancel_launcher_search(self):
        if self._discovery_cancel is not None and self._discovery_pending is not None:
            self._discovery_cancel.set()
            self._clear_launcher_suggestions()
            self._discovery_feedback = "folder_cancelled"
            self._update_launcher()

    def _show_launcher_candidates(self, paths, empty_message):
        self._discovery_paths = paths
        self._discovery_feedback = "found" if paths else empty_message
        # The list shows filenames; only the selected entry has a local path preview.
        self.found_launcher_box.configure(values=tuple(
            f"{index}. {ntpath.basename(path)}" for index, path in enumerate(paths, 1)
        ))

    def _poll_launchers(self):
        result = self.find_launcher_job.take()
        if result is None:
            self.root.after(70, self._poll_launchers)
            return
        pending, cancel = self._discovery_pending, self._discovery_cancel
        self._discovery_pending = self._discovery_cancel = None
        if pending is not None and pending == self._sync_launcher_scope():
            if cancel is not None:
                if cancel.is_set() or (isinstance(result, FolderSearchResult) and result.status == "cancelled"):
                    self._discovery_feedback = "folder_cancelled"
                elif isinstance(result, FolderSearchResult) and result.status in ("ok", "partial"):
                    self._discovery_partial = result.status == "partial"
                    self._show_launcher_candidates(result.paths, "script_name" if result.refused else "folder_empty")
                else:
                    self._discovery_feedback = (
                        "folder_invalid" if isinstance(result, FolderSearchResult)
                        and result.status == "invalid_folder" else "find_failed")
            elif isinstance(result, tuple) and all(type(path) is str for path in result):
                self._show_launcher_candidates(result, "not_found")
            else:
                self._discovery_feedback = "find_failed"
        self._update_mode()

    def _found_launcher_selected(self, _event=None):
        self._update_launcher()  # Selection itself neither binds nor executes the file.

    def _use_found_launcher(self):
        target = self._sync_launcher_scope()
        index = self._current_launcher_index()
        if target is not None and not self._busy() and index is not None:
            self._bind_launcher(self._discovery_paths[index])

    def _choose_launcher(self):
        target = self._sync_launcher_scope()
        if target is None or self._busy():
            return
        patterns = tuple("*" + extension for extension in sorted(SUPPORTED_EXTENSIONS))
        path = self.dialogs.askopenfilename(
            parent=self.root, title=self.launcher_t["choose"],
            filetypes=((self.launcher_t["heading"], patterns),),
        )
        # The modal picker can process events. It may never bind a subsequently changed target.
        if not path or self._busy() or target != self._sync_launcher_scope():
            return
        self._bind_launcher(path)

    def _bind_launcher(self, path):
        # Findings can change between lookup and use. Validate again before binding.
        try:
            chosen = validate_launcher_path(path)
        except LauncherError as error:
            self._launcher_path = None
            specific = error.code in ("script_name", "nonlocal_drive", "reparse_point")
            self._launcher_feedback = error.code if specific else "invalid"
        else:
            if chosen != self._launcher_path:
                self._launcher_attempted = False
                self._launcher_feedback = None
            self._launcher_path = chosen
        self._update_launcher()

    def _favorite_can_act(self, target):
        return target is not None and not self._busy() and not self._favorite_confirming

    def _update_favorite(self, target):
        active = self._favorite_can_act(target)
        self.review_favorite_button.configure(state="normal" if active else "disabled")
        self.save_favorite_button.configure(
            text=self.launcher_t["replace_favorite" if self._favorite is not None else "save_favorite"],
            state="normal" if active and self._launcher_path else "disabled")
        self.remove_favorite_button.configure(state="normal" if active and self._favorite_removable else "disabled")
        self.start_favorite_button.configure(
            state="normal" if self._favorite is not None and self._launcher_ready(target) else "disabled")
        if target is None:
            self.favorite_state.set("")
            return
        hint = self._favorite_feedback or ("favorite_found" if self._favorite is not None else "favorite_idle")
        self.favorite_state.set(self.launcher_t[hint].format(
            engine=target[0], file=ntpath.basename(self._favorite.path) if self._favorite else "",
            path=self._stale_path).rstrip())

    def _favorite_error(self, error):
        if error.code in ("stale", "invalid"):
            self._favorite_feedback = "favorite_stale"
            self._stale_path = getattr(error, "path", "")
            self._favorite_removable = True
        else:
            self._favorite_feedback = "favorite_failed"
            self._favorite_removable = False

    def _read_favorite(self, engine):
        try:
            favorite = get_favorite(engine)
            if favorite is not None and (
                getattr(favorite, "engine", None) != engine or type(getattr(favorite, "path", None)) is not str
            ):
                raise FavoriteError("invalid")
            self._favorite = favorite
        except FavoriteError as error:
            self._favorite = None
            self._favorite_error(error)
        else:
            self._favorite_removable = self._favorite is not None
            self._favorite_feedback = "favorite_found" if self._favorite else "favorite_empty"

    def _review_favorite(self):
        target = self._sync_launcher_scope()
        if self._favorite_can_act(target):
            self._read_favorite(target[0])
            self._update_launcher()

    def _confirm_favorite(self, hint, engine, path):
        self._favorite_confirming = True
        self._update_launcher()
        try:
            return self.dialogs.askyesno(
                self.launcher_t["start_favorite"] if hint == "favorite_confirm" else self.launcher_t["replace_favorite"],
                self.launcher_t[hint].format(engine=engine, path=path), parent=self.root) is True
        finally:
            self._favorite_confirming = False
            self._update_launcher()

    def _save_favorite(self):
        target = self._sync_launcher_scope()
        path = self._launcher_path
        if not self._favorite_can_act(target) or path is None:
            return
        self._read_favorite(target[0])
        if self._favorite_feedback == "favorite_failed":
            self._update_launcher()
            return
        if self._favorite_removable and (self._favorite is None or self._favorite.path != path):
            if not self._confirm_favorite("favorite_replace_confirm", target[0], path):
                return
        if target != self._sync_launcher_scope() or path != self._launcher_path or not self._favorite_can_act(target):
            return
        existing = self._favorite_removable
        try:
            favorite = set_favorite(target[0], path)
            if getattr(favorite, "engine", None) != target[0] or type(getattr(favorite, "path", None)) is not str:
                raise FavoriteError("invalid")
            self._favorite = favorite
        except FavoriteError as error:
            if error.code == "invalid":
                # The chosen file was refused before writing: any earlier favorite is untouched.
                self._favorite_feedback = "favorite_not_saved"
                self._favorite_removable = existing
            else:
                self._favorite = None
                self._favorite_error(error)
        else:
            self._favorite_removable = True
            self._favorite_feedback = "favorite_saved"
        self._update_launcher()

    def _remove_favorite(self):
        target = self._sync_launcher_scope()
        if not self._favorite_can_act(target) or not self._favorite_removable:
            return
        try:
            remove_favorite(target[0])
        except FavoriteError as error:
            self._favorite_error(error)
        else:
            self._favorite = None
            self._favorite_removable = False
            self._favorite_feedback = "favorite_removed"
        self._update_launcher()

    def _start_favorite(self):
        target = self._sync_launcher_scope()
        favorite = self._favorite
        if favorite is None or not self._launcher_ready(target) or favorite.engine != target[0]:
            return
        try:
            path = validate_favorite(favorite)
            if not self._confirm_favorite("favorite_confirm", target[0], path):
                return
            if (target != self._sync_launcher_scope() or favorite != self._favorite
                    or not self._launcher_ready(target)):
                return
            if validate_favorite(favorite) != path:
                raise FavoriteError("stale")
        except FavoriteError as error:
            self._favorite = None
            self._favorite_error(error)
            self._update_launcher()
            return
        self._request_launcher_start(path)

    def _launch_engine(self):
        target = self._sync_launcher_scope()
        if not self._launcher_can_start(target):
            return
        self._request_launcher_start(self._launcher_path)

    def _request_launcher_start(self, path):
        self._launcher_attempted = True
        self._launcher_unreachable = False
        self._update_launcher()
        try:
            start_launcher(path)
        except LauncherError:
            self._launcher_feedback = "failed"
        else:
            self._launcher_feedback = "requested"
        # This is only an OS request, never evidence of a running engine. No recheck.
        self._update_launcher()

    def _apply_preset(self, _event=None):
        """Apply a named suggestion or restore the independently entered address."""
        if self._busy() or self.mode.get() != "manual":
            return
        selected = self.preset.get()
        url = next((base for name, base, _ in PRESETS if name == selected), self._custom_endpoint)
        self.endpoint.set(url)  # Tcl traces all writes, even a switch between equal defaults.

    def _endpoint_changed(self, *_):
        self._invalidate_catalog()
        if self.mode.get() != "manual":
            return
        # Do not drop the user's selected engine while they edit its port.
        # The independent Other address is only set in that mode.
        if self.preset.get() == self.t["custom"]:
            self._custom_endpoint = self.endpoint.get()
        self._sync_launcher_scope(address_edited=True)
        if not self.job.busy:
            self._status(Diagnosis("idle"))
        self._update_launcher()

    def _model_changed(self, *_):
        value = self.model.get().strip()
        if value == self._last_model:
            return
        self._last_model = value
        if not self.job.busy and self.mode.get() == "manual":
            self._status(Diagnosis("idle"))

    def _invalidate_catalog(self, message="catalog_idle"):
        # Invalidate even at the same address (e.g. PolyStrata to Strata) or during a request.
        self._catalog_revision += 1
        self._model_ids = ()
        self._catalog_partial = False
        self.model_filter.set("")
        self.model_filter_entry.configure(state="disabled")
        self.model_entry.configure(values=())
        self._show_catalog_message(message)

    def _show_catalog_message(self, message):
        self._catalog_message, self._catalog_failure = message, None
        self._render_catalog_status()

    def _render_catalog_status(self):
        if self._catalog_failure is not None:
            result, status = self._catalog_failure
            text = self._catalog_failure_text(result, status)
        else:
            text = self.t[self._catalog_message]
            if self._catalog_partial:
                text += " " + self.t["catalog_partial"]
        self.catalog_state.set(text)

    def _filter_models(self, *_):
        if not self._model_ids:
            return
        query = self.model_filter.get().strip().casefold()
        matches = tuple(model for model in self._model_ids if query in model.casefold())
        self.model_entry.configure(values=matches)
        missing = "catalog_no_match_partial" if self._catalog_partial else "catalog_no_match"
        self._show_catalog_message("catalog_loaded" if matches else missing)

    def _load_models(self):
        if self._busy() or self.mode.get() != "manual":
            return
        if self.catalog_job.start(self.endpoint.get().strip(), self.context):
            self._begin_launcher_check()
            self._invalidate_catalog("catalog_loading")
            self._status(Diagnosis("idle"))
            self._loading_revision = self._catalog_revision
            self._update_mode()
            self.root.after(70, self._poll_catalog)

    def _poll_catalog(self):
        result = self.catalog_job.take()
        if result is None:
            self.root.after(70, self._poll_catalog)
            return
        if self._loading_revision == self._catalog_revision and self.mode.get() == "manual":
            status = result.get("status") if isinstance(result, dict) else None
            reason = result.get("reason") if isinstance(result, dict) else None
            http_status = result.get("http_status") if isinstance(result, dict) else None
            self._finish_launcher_check(status, reason, http_status)
            if status == "ok":
                self._model_ids = result.get("model_ids", ())
                self._catalog_partial = result.get("reason") in (
                    "model_catalog_incomplete", "model_catalog_truncated",
                )
                if self._model_ids:
                    self._filter_models()
                else:
                    self._show_catalog_message("catalog_empty")
            else:
                status = status if type(status) is str and status in _TRANSPORT_STATUSES else None
                safe_fields = {"http_status": _safe_http_status(http_status),
                               "reason": _safe_probe_reason(status, reason)}
                self._catalog_failure = safe_fields, status
                self._render_catalog_status()
        self._loading_revision = None
        self._update_mode()

    def _catalog_failure_text(self, result, status):
        reply = result if isinstance(result, dict) else {}
        code = _safe_http_status(reply.get("http_status"))
        reason = _safe_probe_reason(status, reply.get("reason"))
        if status == "unreachable":
            return _unreachable_hint(self.context, self.lang, reason)
        key = _probe_hint(status, code, reason)
        key = key or ("catalog_invalid" if status == "invalid_config" else "catalog_failed")
        prefix = f"HTTP {code}. " if code is not None else ""
        return prefix + self.t[key]

    def _bind_shortcuts(self):
        self.root.bind("<Control-o>", self._choose_shortcut)
        # Return diagnoses only on the explicit Diagnose control. In particular
        # it may not submit a previously chosen file from another widget.
        self.diagnose_button.bind("<Return>", self._start_shortcut)

    def _update_mode(self):
        mode = self.mode.get()
        if mode != self._last_mode:
            self._last_mode = mode
            self._invalidate_catalog()
            self._status(Diagnosis("idle"))
        manual = mode == "manual"
        active = not self._busy()
        for button in self.modes:
            button.configure(state="normal" if active else "disabled")
        self.preset_box.configure(state="readonly" if active and manual else "disabled")
        for entry in (self.address_entry, self.model_entry):
            entry.configure(state="normal" if active and manual else "disabled")
        self.load_models_button.configure(state="normal" if active and manual else "disabled")
        self.model_filter_entry.configure(state="normal" if active and manual and self._model_ids else "disabled")
        self.file_button.configure(state="normal" if active and not manual else "disabled")
        self.diagnose_button.configure(state="normal" if active else "disabled")
        self._update_launcher()

    def _choose_shortcut(self, _event):
        self._choose_file()
        return "break"

    def _choose_file(self):
        if self._busy():
            return
        selected = self.dialogs.askopenfilename(
            parent=self.root, title=self.t["choose"], filetypes=[("JSON", "*.json")],
        )
        if selected:
            if self.mode.get() != "file":
                self.mode.set("file")
                self._update_mode()
            # The same file may have been edited since the last check.
            self._invalidate_catalog()
            self._status(Diagnosis("idle"))
            self.path = selected
            self.file_state.set(self.t["chosen"])

    def _start_shortcut(self, _event):
        self._start()
        return "break"

    def _copy_result(self):
        """Copy fixed texts only: no address, port, path or model name."""
        http, listed, model, hint = result_text(
            replace(self._shown_diagnosis, similar_model=None), self.context, self.lang)
        colon = " : " if self.lang == "fr" else ": "
        lines = [f"Local AI Doctor {__version__} ({CONTEXT_NAMES.get(self.context, self.t['other_context'])})"]
        lines += [self.t[key] + colon + value for key, value in (("http", http), ("listed", listed), ("match", model))]
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join((*lines, hint)))
        except Exception:  # Tk reports a clipboard held by another program as TclError.
            self.copy_state.set(self.t["copy_failed"])
        else:
            self.copy_state.set(self.t["copied"])

    def _status(self, diagnosis):
        self._shown_diagnosis = diagnosis
        self.copy_state.set("")
        self.copy_button.configure(state="disabled" if diagnosis.status in ("idle", "checking") else "normal")
        for variable, value in zip(self.outputs, result_text(diagnosis, self.context, self.lang)):
            variable.set(value)

    def _start(self):
        if self._busy():
            return
        if self.mode.get() == "file":
            job_input = SubmittedInput("file", config_path=self.path)
        else:
            job_input = SubmittedInput("manual", endpoint=self.endpoint.get().strip(),
                                       expected_model=self.model.get().strip())
        if self.job.start(job_input, self.context):
            self._diagnosis_revision = self._catalog_revision
            self._begin_launcher_check()
            self._status(Diagnosis("checking"))
            self._update_mode()
            self.root.after(70, self._poll)

    def _poll(self):
        result = self.job.take()
        if result is None:
            self.root.after(70, self._poll)
        else:
            if self._diagnosis_revision == self._catalog_revision:
                self._finish_launcher_check(result.status, result.reason, result.http_status)
                self._status(result)
            else:
                self._launcher_pending = None
                self._launcher_unreachable = False
                self._status(Diagnosis("idle"))
            self._diagnosis_revision = None
            self._update_mode()
            if self.show_result is not None:
                self.show_result()


def open_window(root, ui, context, lang, **options):
    """Show the window in a scrolling area, so a small or scaled screen still reaches every control."""
    tk, ttk, _ = ui
    area = tk.Canvas(root, highlightthickness=0, background=ttk.Style(root).lookup("TFrame", "background"))
    bar = ttk.Scrollbar(root, orient="vertical", command=area.yview)
    area.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    area.pack(side="left", fill="both", expand=True)
    content = ttk.Frame(area)
    item = area.create_window(0, 0, anchor="nw", window=content)
    window = DoctorWindow(root, ui, context, lang, host=content, **options)

    def fits():
        return area.yview() == (0.0, 1.0)

    def resize(_event=None):
        area.configure(scrollregion=(0, 0, content.winfo_reqwidth(), content.winfo_reqheight()))

    turned = 0
    notch = 1 if sys.platform == "darwin" else 120

    def wheel(event):
        # Touchpads send many small steps: add them up to whole notches.
        nonlocal turned
        if not fits():
            turned += event.delta
            notches = int(turned / notch)
            turned -= notches * notch
            if notches:
                area.yview_scroll(-notches, "units")
        # On a closed list, "break" also prevents the wheel from silently changing its value.
        return "break"

    def show(widget):
        # The view moves in 40-pixel steps: half a step keeps the whole control visible.
        top = widget.winfo_rooty() - content.winfo_rooty() - 20
        bottom, shown = top + widget.winfo_height() + 40, area.canvasy(0)
        if top < shown:
            area.yview_moveto(top / content.winfo_reqheight())
        elif bottom > shown + area.winfo_height():
            area.yview_moveto((bottom - area.winfo_height()) / content.winfo_reqheight())

    def reveal(event):
        """Follow keyboard focus to a control outside the visible part."""
        if not fits() and str(event.widget).startswith(str(content) + "."):
            show(event.widget)

    def show_result():
        root.update_idletasks()
        if not fits():
            show(window.findings)

    window.show_result = show_result
    content.bind("<Configure>", resize)
    area.bind("<Configure>", lambda event: area.itemconfigure(item, width=event.width))
    root.bind("<MouseWheel>", wheel)
    for box in (window.language_box, window.preset_box, window.model_entry, window.found_launcher_box):
        box.bind("<MouseWheel>", wheel)
    root.bind("<FocusIn>", reveal)
    root.update_idletasks()
    # Leave room for the title bar and the taskbar.
    area.configure(width=content.winfo_reqwidth(), yscrollincrement=40,
                   height=min(content.winfo_reqheight(), root.winfo_screenheight() - 90))
    resize()
    root.update_idletasks()
    left = max(0, (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2)
    top = max(0, (root.winfo_screenheight() - root.winfo_reqheight() - 90) // 2)
    root.geometry(f"+{left}+{top}")
    return window


def _load_tk():
    import tkinter
    from tkinter import filedialog, messagebox, ttk
    return tkinter, ttk, SimpleNamespace(
        askopenfilename=filedialog.askopenfilename,
        askdirectory=filedialog.askdirectory,
        askyesno=messagebox.askyesno,
    )


def _fallback(lang, context):
    t = STRINGS[lang]
    local_python = "py -3" if context == "windows" else "python3"
    print(t["tk_unavailable"], file=sys.stderr)
    print(t["cli"], file=sys.stderr)
    language_option = " --lang fr" if lang == "fr" else ""
    print(f"{local_python} -m local_ai_doctor check --config config.local.json --json{language_option}", file=sys.stderr)
    return 2


def main(argv=None, *, ui_provider=_load_tk, context_provider=execution_context, window_factory=open_window):
    argv = list(sys.argv[1:] if argv is None else argv)
    presentation = language_from_argv(argv)
    parser = SafeParser(prog="python -m local_ai_doctor.gui", language=presentation, allow_abbrev=False)
    parser.add_argument("--version", action="version", version="Local AI Doctor " + __version__,
                        help=CLI_TEXT[presentation]["version"])
    parser.add_argument("--lang", choices=tuple(LANGUAGES), help=CLI_TEXT[presentation]["language"])
    args = parser.parse_args(argv)
    lang = args.lang or load_gui_language()
    context = context_provider()
    try:
        ui = ui_provider()
    except ImportError:
        return _fallback(lang, context)
    root = None
    try:
        root = ui[0].Tk()
        window_factory(root, ui, context, lang)
    except ui[0].TclError:
        if root is not None:
            try:
                root.destroy()
            except ui[0].TclError:
                pass
        return _fallback(lang, context)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
