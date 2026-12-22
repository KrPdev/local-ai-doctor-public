from html.parser import HTMLParser
import unittest

from local_ai_doctor.report_html import render_report


class InspectHtml(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class ReportHtmlTest(unittest.TestCase):
    def test_single_diagnosis_shows_safe_fields_and_next_action(self):
        rendered = render_report({
            "result_version": 1,
            "mode": "check",
            "context": "wsl",
            "status": "model_missing",
            "network_used": True,
            "duration_ms": 29,
            "http_status": 200,
            "detail": "PLEASE DO NOT RENDER",
        })
        self.assertIn('lang="fr"', rendered)
        self.assertIn("Modèle non trouvé", rendered)
        self.assertIn("Que faire ensuite ?", rendered)
        self.assertIn("29 ms", rendered)
        self.assertIn("<dd>200</dd>", rendered)
        self.assertIn("<dd>WSL</dd>", rendered)
        self.assertNotIn("PLEASE DO NOT RENDER", rendered)

    def test_demo_can_be_rendered_in_english(self):
        rendered = render_report({"mode": "demo", "status": "healthy", "language": "en"})
        self.assertIn('lang="en"', rendered)
        self.assertIn("Offline simulation", rendered)
        self.assertIn("No service was contacted", rendered)

    def test_comparison_uses_public_enums_and_caveat(self):
        rendered = render_report({
            "compare_version": 1,
            "mode": "compare",
            "status": "reachable_both",
            "reachability": "both",
            "endpoint_relation": "same",
            "model_relation": "same",
            "left": {"context": "windows", "status": "ok", "model": "secret-handle"},
            "right": {"context": "wsl", "status": "ok"},
            "actions": ["matching_addresses_not_same_service", "private-action-name"],
        })
        self.assertIn("Modèle attendu listé dans les deux rapports", rendered)
        self.assertIn("<dt>Adresse effective configurée</dt><dd>Identique</dd>", rendered)
        self.assertIn("<dt>Modèle attendu (configuration)</dt><dd>Identique</dd>", rendered)
        self.assertIn("<dt>Réponses HTTP observées</dt><dd>2 sur 2</dd>", rendered)
        self.assertIn("<dt>Modèle attendu dans la liste</dt><dd>Listé</dd>", rendered)
        self.assertIn("<dd>Windows</dd>", rendered)
        self.assertIn("<dd>WSL</dd>", rendered)
        self.assertIn("ne prouve pas qu’il s’agit du même service", rendered)
        self.assertNotIn("secret-handle", rendered)
        self.assertNotIn("private-action-name", rendered)

    def test_missing_compare_snapshot_cannot_produce_a_success_badge(self):
        rendered = render_report({
            "mode": "compare",
            "status": "reachable_both",
            "reachability": "both",
            "endpoint_relation": "same",
            "model_relation": "same",
            "left": {"context": "windows", "status": "ok"},
        })
        self.assertIn("Instantanés non valides", rendered)
        self.assertIn("Rapport manquant ou non valide", rendered)
        self.assertIn("<dt>Réponses HTTP observées</dt><dd>Indéterminé</dd>", rendered)
        self.assertNotIn('class="badge good"', rendered)

    def test_http_success_header_does_not_make_an_incomplete_list_healthy(self):
        rendered = render_report({
            "result_version": 1, "mode": "check", "context": "windows",
            "network_used": True, "status": "not_api", "http_status": 200,
            "detail": "RAW DETAIL MUST NOT APPEAR",
        })
        self.assertIn("<dd>200</dd>", rendered)
        self.assertIn("Liste des modèles non vérifiée", rendered)
        self.assertIn("la lecture ou la validation de la liste n’a pas abouti", rendered)
        self.assertIn("<dt>Modèle attendu dans la liste</dt><dd>Non vérifié</dd>", rendered)
        self.assertNotIn("RAW DETAIL", rendered)
        self.assertNotIn('class="badge good"', rendered)

    def test_two_http_responses_do_not_prove_both_apis_healthy(self):
        rendered = render_report({
            "mode": "compare", "language": "en", "status": "api_not_confirmed",
            "reachability": "both", "endpoint_relation": "same", "model_relation": "same",
            "left": {"context": "windows", "status": "not_api", "http_status": 200},
            "right": {"context": "wsl", "status": "ok"},
        })
        self.assertIn("<dt>HTTP responses observed</dt><dd>2 of 2</dd>", rendered)
        self.assertIn("API response not verified", rendered)
        self.assertIn("<dt>Expected model in the list</dt><dd>Not verified</dd>", rendered)
        self.assertNotIn('class="badge good"', rendered)

    def test_partial_response_without_status_is_not_counted_as_confirmed(self):
        rendered = render_report({
            "mode": "compare", "language": "en", "status": "api_not_confirmed",
            "reachability": "both", "endpoint_relation": "same", "model_relation": "same",
            "left": {"context": "windows", "status": "not_api"},
            "right": {"context": "wsl", "status": "ok"},
        })
        self.assertIn("<dt>HTTP responses observed</dt><dd>1 confirmed · 1 unverified</dd>", rendered)
        self.assertNotIn("<dt>HTTP responses observed</dt><dd>2 of 2</dd>", rendered)
        self.assertNotIn('class="badge good"', rendered)

    def test_first_action_precedes_evidence_and_names_affected_context(self):
        rendered = render_report({
            "mode": "compare", "status": "unreachable_one",
            "left": {"context": "windows", "status": "ok"},
            "right": {"context": "wsl", "status": "unreachable"},
            "actions": ["recheck_unreachable_context"],
        })
        self.assertLess(rendered.index("Que faire ensuite ?"), rendered.index("Résultats des contrôles enregistrés"))
        self.assertIn("Commence dans la distribution WSL", rendered)
        self.assertIn("un échec depuis WSL ne suffit pas", rendered)
        self.assertIn("<dt>Réponses HTTP observées</dt><dd>1 sur 2</dd>", rendered)

    def test_first_tester_can_tell_which_single_stage_passed(self):
        report = {"result_version": 1, "mode": "check", "context": "windows", "network_used": True}
        for status, code, http, api, model in (
            ("ok", 200, "Confirmée", "Validée", "Listé"),
            ("model_missing", 200, "Confirmée", "Validée", "Absent de la liste"),
            ("not_api", 200, "Confirmée", "Non vérifiée", "Non vérifié"),
            ("not_api", None, "Aucun code HTTP confirmé", "Non vérifiée", "Non vérifié"),
            ("unreachable", None, "Non confirmée", "Non vérifiée", "Non vérifié"),
        ):
            with self.subTest(status=status, code=code):
                rendered = render_report({**report, "status": status, "http_status": code})
                self.assertLess(rendered.index("Que faire ensuite ?"), rendered.index("Ce que le contrôle a vérifié"))
                self.assertIn(f"<dt>Réponse HTTP</dt><dd>{http}</dd>", rendered)
                self.assertIn(f"<dt>Liste des modèles</dt><dd>{api}</dd>", rendered)
                self.assertIn(f"<dt>Modèle attendu dans la liste</dt><dd>{model}</dd>", rendered)

    def test_known_http_failures_have_safe_distinct_guidance(self):
        labels = {401: "Authentification requise",
                  403: "Accès au point de contrôle refusé",
                  404: "Route de liste introuvable"}
        for http_code, label in labels.items():
            with self.subTest(http_code=http_code):
                rendered = render_report({
                    "result_version": 1, "mode": "check", "context": "windows",
                    "network_used": True, "status": "not_api", "http_status": http_code,
                })
                self.assertIn(label, rendered)
                self.assertIn(f"<dd>{http_code}</dd>", rendered)

    def test_missing_single_snapshot_cannot_produce_a_success_badge(self):
        rendered = render_report({"mode": "check", "status": "ok", "context": "wsl"})
        self.assertIn("Données insuffisantes", rendered)
        self.assertNotIn('class="badge good"', rendered)

    def test_untrusted_fields_do_not_become_markup_or_diagnostics(self):
        poison = '<img src="https://unused.invalid/never" onerror="reflect-test">'
        rendered = render_report({
            "language": poison, "status": poison, "context": poison,
            "duration_ms": True, "http_status": 42, "detail": poison, "body": poison,
            "expected_model": "local-secret-model", "endpoint": "secret-local-endpoint",
            "available_models": ["local-secret-model"], "key": "secret-token",
        })
        self.assertNotIn(poison, rendered)
        self.assertNotIn("reflect-test", rendered)
        self.assertNotIn("secret-", rendered)
        self.assertNotIn("True ms", rendered)
        self.assertNotIn("<dd>42</dd>", rendered)
        self.assertIn("Données insuffisantes", rendered)

    def test_html_triggers_no_fetching_refresh_or_script(self):
        inspector = InspectHtml()
        inspector.feed(render_report({"status": "ok"}))
        for tag, attrs in inspector.tags:
            self.assertNotIn(tag, {"script", "iframe", "link", "form", "img"})
            self.assertNotEqual(attrs.get("http-equiv", "").lower(), "refresh")
            self.assertFalse(any(key.startswith("on") for key in attrs))
            self.assertFalse(set(attrs) & {"src", "href", "srcset"})


if __name__ == "__main__":
    unittest.main()
