from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import bridge_domains as BD
from bridge_admin import BridgeError


class BridgeDomainTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="bridge-domain-test-")
        self.root = Path(self.temp.name).resolve()
        self.env = patch.dict(os.environ, {
            "BRIDGE_CLOUDFLARE_FILE": str(self.root / "credentials.json"),
            "BRIDGE_DOMAINS_FILE": str(self.root / "domains.json"),
            "BRIDGE_PRODUCTION_ENV": str(self.root / "bridge.env"),
            "BRIDGE_DOMAIN_AUTO": "true", "BRIDGE_ORIGIN_IP": "192.0.2.10",
            "BRIDGE_CLOUDFLARE_TOKEN": "", "BRIDGE_CLOUDFLARE_ACCOUNT_ID": ""})
        self.env.start()
        self.keys = patch.object(BD.C, "key", side_effect=lambda key: os.environ.get(key, ""))
        self.keys.start()
        self.zone = {"id": "zone-test", "name": "creator.example", "status": "active", "name_servers": ["a.ns.example", "b.ns.example"]}

    def tearDown(self):
        self.keys.stop(); self.env.stop()
        assert self.root.is_relative_to(Path(tempfile.gettempdir()).resolve()) and self.root.name.startswith("bridge-domain-test-")
        self.temp.cleanup()

    def test_domains_reject_urls_ports_ips_and_the_primary_business_domain(self):
        for value in ["https://creator.example", "creator.example/path", "creator.example:443", "192.0.2.10", "../creator.example", "a..example", "holeacquisition.com", "dashboard.holeacquisition.com"]:
            with self.subTest(value=value), self.assertRaises(BridgeError): BD.hostname(value)
        self.assertEqual("creator.example", BD.hostname("CREATOR.EXAMPLE."))

    def test_disabled_automation_makes_no_provider_request(self):
        os.environ["BRIDGE_DOMAIN_AUTO"] = "false"
        with patch.object(BD, "_cf") as provider, self.assertRaises(BridgeError):
            BD.connect_domain({"hostname": "creator.example"})
        provider.assert_not_called()

    def test_token_is_verified_stored_privately_and_never_returned(self):
        token = "synthetic-token-for-offline-tests"
        with patch.object(BD, "_cf", return_value={"status": "active"}) as provider:
            result = BD.save_connection(token, "a" * 32)
        self.assertTrue(result["configured"])
        self.assertNotIn(token, json.dumps(result))
        self.assertEqual(token, json.loads((self.root / "credentials.json").read_text())["token"])
        self.assertEqual("/user/tokens/verify", provider.call_args.args[1])

    def test_invalid_token_does_not_replace_an_existing_connection(self):
        BD._write(self.root / "credentials.json", {"token": "old-synthetic-token", "account_id": ""})
        with patch.object(BD, "_cf", return_value={"status": "disabled"}), self.assertRaises(BridgeError):
            BD.save_connection("new-synthetic-token")
        self.assertEqual("old-synthetic-token", json.loads((self.root / "credentials.json").read_text())["token"])

    def test_provider_error_messages_cannot_echo_tokens(self):
        token = "synthetic-secret-never-echoed"
        body = json.dumps({"errors": [{"code": 10000, "message": token}]}).encode()
        error = urllib.error.HTTPError("https://api.cloudflare.com", 403, "Forbidden", {}, io.BytesIO(body))
        with patch.object(BD.urllib.request, "urlopen", side_effect=error), self.assertRaises(BridgeError) as raised:
            BD._cf("GET", "/zones", credentials={"token": token})
        self.assertNotIn(token, str(raised.exception))

    def test_account_tokens_are_identified_before_any_provider_request(self):
        with patch.object(BD, "_cf") as provider, self.assertRaises(BridgeError) as raised:
            BD.save_connection("cfat_synthetic-account-token", "a" * 32)
        self.assertIn("account API token", str(raised.exception))
        self.assertIn("My Profile", str(raised.exception))
        provider.assert_not_called()
        self.assertFalse((self.root / "credentials.json").exists())

    def test_ids_keys_commands_and_multiple_tokens_are_rejected_without_echoing(self):
        for value in ["a" * 32, "cfk_synthetic-global-key", "Bearer synthetic-token", '"cfut_synthetic-token"',
                      "synthetic-token-one\nsynthetic-token-two", "curl https://example.invalid synthetic-token"]:
            with self.subTest(value=value), patch.object(BD, "_cf") as provider, self.assertRaises(BridgeError) as raised:
                BD.save_connection(value)
            provider.assert_not_called()
            self.assertNotIn(value, str(raised.exception))

    def test_new_user_tokens_are_accepted_without_losing_their_prefix(self):
        token = "cfut_synthetic-user-token"
        with patch.object(BD, "_cf", return_value={"status": "active"}) as provider:
            result = BD.save_connection(token, "a" * 32)
        self.assertTrue(result["configured"])
        self.assertEqual(token, provider.call_args.kwargs["credentials"]["token"])
        self.assertNotIn(token, json.dumps(result))

    def test_verification_error_1000_does_not_claim_dns_permissions_are_missing(self):
        token = "cfut_synthetic-invalid-token"
        error = urllib.error.HTTPError("https://api.cloudflare.com", 400, "Bad Request", {},
            io.BytesIO(json.dumps({"errors": [{"code": 1000, "message": token}]}).encode()))
        with patch.object(BD.urllib.request, "urlopen", side_effect=error), self.assertRaises(BridgeError) as raised:
            BD.save_connection(token)
        message = str(raised.exception)
        self.assertIn("during verification", message)
        self.assertIn("code 1000", message)
        self.assertIn("before domain or DNS permissions are checked", message)
        self.assertNotIn(token, message)
        self.assertFalse((self.root / "credentials.json").exists())

    def test_http_200_provider_failure_keeps_code_and_preserves_saved_credentials(self):
        BD._write(self.root / "credentials.json", {"token": "old-synthetic-token", "account_id": ""})
        response = io.BytesIO(json.dumps({"success": False, "errors": [{"code": 1000, "message": "sensitive-provider-data"}]}).encode())
        with patch.object(BD.urllib.request, "urlopen", return_value=response), self.assertRaises(BridgeError) as raised:
            BD.save_connection("new-synthetic-token")
        self.assertIn("code 1000", str(raised.exception))
        self.assertNotIn("sensitive-provider-data", str(raised.exception))
        self.assertEqual("old-synthetic-token", json.loads((self.root / "credentials.json").read_text())["token"])

    def test_dns_settings_and_turnstile_failures_identify_the_relevant_scope(self):
        for path, permission in [("/zones/zone/dns_records", "DNS > Edit"),
                                 ("/zones/zone/settings/ssl", "Zone Settings > Edit"),
                                 ("/accounts/account/challenges/widgets", "Turnstile > Edit")]:
            with self.subTest(path=path):
                message = str(BD._cloudflare_error(path, 403, {"errors": [{"code": 10000, "message": "private-data"}]}))
                self.assertIn(permission, message)
                self.assertIn("HTTP 403; code 10000", message)
                self.assertNotIn("private-data", message)

    def test_malformed_provider_error_body_is_safe(self):
        for body in [None, [], {"errors": None}, {"errors": "private-data"}, {"errors": [{"code": "private-data"}]}]:
            with self.subTest(body=body):
                self.assertNotIn("private-data", str(BD._cloudflare_error("/user/tokens/verify", 403, body)))

    def test_existing_parent_zone_is_used_for_a_subdomain(self):
        def provider(method, path, *args, **kwargs):
            return [self.zone] if "name=creator.example" in path else []
        with patch.object(BD, "_cf", side_effect=provider) as api:
            self.assertEqual(self.zone, BD._find_zone("links.creator.example"))
        self.assertTrue(all(call.args[0] == "GET" for call in api.call_args_list))

    def test_new_zone_creation_requires_an_account_id(self):
        with patch.object(BD, "_cf", return_value=[]), self.assertRaises(BridgeError):
            BD._find_zone("creator.example")

    def test_dns_conflicts_require_explicit_replacement(self):
        records = [{"id": "old", "name": "creator.example", "type": "A", "content": "198.51.100.2"}]
        with patch.object(BD, "_cf", return_value=records) as api, self.assertRaises(BridgeError) as raised:
            BD._dns(self.zone, "creator.example", False)
        self.assertEqual(409, raised.exception.status)
        self.assertEqual(1, api.call_count)

    def test_replacement_preserves_email_records_and_removes_stale_ipv6(self):
        records = [
            {"id": "web", "name": "creator.example", "type": "A", "content": "198.51.100.2"},
            {"id": "v6", "name": "creator.example", "type": "AAAA", "content": "2001:db8::2"},
            {"id": "mail", "name": "creator.example", "type": "MX", "content": "mail.example"}]
        with patch.object(BD, "_cf", side_effect=lambda method, path, *args: records if method == "GET" else {}) as api:
            BD._dns(self.zone, "creator.example", True)
        calls = api.call_args_list
        self.assertTrue(any(c.args[0] == "DELETE" and c.args[1].endswith("/v6") for c in calls))
        self.assertFalse(any(c.args[1].endswith("/mail") for c in calls))
        update = next(c for c in calls if c.args[0] == "PUT")
        self.assertEqual({"type": "A", "name": "creator.example", "content": "192.0.2.10", "ttl": 1, "proxied": True}, update.args[2])

    def test_pending_nameservers_are_not_reported_as_live(self):
        zone = dict(self.zone, status="pending")
        with patch.object(BD, "_find_zone", return_value=zone), patch.object(BD, "_dns"), patch.object(BD, "_install_caddy"), patch.object(BD, "_tls_ready", return_value=False), patch.object(BD, "_ensure_widget", return_value=False):
            result = BD.connect_domain({"hostname": "creator.example"})
        self.assertEqual("nameservers", result["status"])
        self.assertEqual(zone["name_servers"], result["nameservers"])
        self.assertFalse(result["turnstile_ready"])

    def test_partial_server_failure_is_visible_and_retryable(self):
        with patch.object(BD, "_find_zone", return_value=self.zone), patch.object(BD, "_dns"), patch.object(BD, "_install_caddy", side_effect=RuntimeError("failure")), patch.object(BD, "_ensure_widget", return_value=False):
            result = BD.connect_domain({"hostname": "creator.example"})
        self.assertTrue(result["dns_configured"])
        self.assertFalse(result["server_configured"])
        self.assertTrue(result["error"])

    def test_domain_check_detects_a_changed_origin_record(self):
        BD._write(self.root / "domains.json", {"domains": {"creator.example": {"hostname": "creator.example", "zone_id": "zone-test", "server_configured": True}}})
        def provider(method, path, *args):
            return [{"type": "A", "content": "198.51.100.2", "proxied": True}] if "dns_records" in path else self.zone
        with patch.object(BD, "_cf", side_effect=provider), patch.object(BD, "_tls_ready", return_value=True):
            result = BD.check_domain("creator.example")
        self.assertFalse(result["dns_configured"])
        self.assertNotEqual("ready", result["status"])

    def test_turnstile_setup_preserves_other_private_environment_values(self):
        env = self.root / "bridge.env"
        env.write_text("# Keep this\nBRIDGE_SESSION_SECRET=synthetic-signing-value\nTURNSTILE_SITE_KEY=old-synthetic-key\n")
        with patch.object(BD.subprocess, "run", return_value=type("Result", (), {"returncode": 0})()):
            BD._save_turnstile_keys("synthetic-site-key", "synthetic-secret-key")
        self.assertIn("BRIDGE_SESSION_SECRET=synthetic-signing-value", env.read_text())
        self.assertIn("# Keep this", env.read_text())
        self.assertEqual(1, env.read_text().count("TURNSTILE_SITE_KEY="))

    def test_public_cloudflare_ip_api_supplies_both_families(self):
        response = io.BytesIO(json.dumps({"success": True, "result": {
            "ipv4_cidrs": ["203.0.113.0/24"], "ipv6_cidrs": ["2001:db8::/32"]}}).encode())
        with patch.object(BD.urllib.request, "urlopen", return_value=response) as provider:
            self.assertEqual(["203.0.113.0/24", "2001:db8::/32"], BD._cloudflare_ranges())
        request = provider.call_args.args[0]
        self.assertEqual("https://api.cloudflare.com/client/v4/ips", request.full_url)
        self.assertIsNone(request.get_header("Authorization"))

    def test_invalid_cloudflare_ranges_fail_closed(self):
        for result in [None, {}, {"ipv4_cidrs": [], "ipv6_cidrs": []},
                       {"ipv4_cidrs": ["0.0.0.0/0"], "ipv6_cidrs": ["2001:db8::/32"]},
                       {"ipv4_cidrs": [123], "ipv6_cidrs": ["2001:db8::/32"]},
                       {"ipv4_cidrs": ["203.0.113.1"], "ipv6_cidrs": ["2001:db8::/32"]},
                       {"ipv4_cidrs": ["2001:db8::/32"], "ipv6_cidrs": ["2001:db8::/32"]},
                       {"ipv4_cidrs": ["private-provider-data"], "ipv6_cidrs": ["2001:db8::/32"]}]:
            response = io.BytesIO(json.dumps({"success": True, "result": result}).encode())
            with self.subTest(result=result), patch.object(BD.urllib.request, "urlopen", return_value=response), self.assertRaises(BridgeError) as raised:
                BD._cloudflare_ranges()
            self.assertNotIn("private-provider-data", str(raised.exception))

    def test_caddy_install_preserves_existing_sites_and_explicitly_uses_caddyfile_adapter(self):
        main = self.root / "Caddyfile"
        main.write_text('existing.example { respond "existing" }\n')
        directory = self.root / "caddy-sites"
        with patch.dict(os.environ, {"BRIDGE_CADDY_FILE": str(main), "BRIDGE_CADDY_DIR": str(directory)}), \
             patch.object(BD, "_cloudflare_ranges", return_value=["203.0.113.0/24", "2001:db8::/32"]), \
             patch.object(BD.subprocess, "run", return_value=type("Result", (), {"returncode": 0})()) as run:
            BD._install_caddy("creator.example")
        self.assertIn('existing.example { respond "existing" }', main.read_text())
        self.assertIn("import " + str(directory), main.read_text())
        block = (directory / "creator.example.caddy").read_text()
        self.assertIn("remote_ip 203.0.113.0/24 2001:db8::/32", block)
        self.assertIn("/api/media*", block)
        self.assertEqual(["caddy", "validate", "--config", str(main), "--adapter", "caddyfile"], run.call_args_list[0].args[0])
        self.assertEqual(["systemctl", "reload", "caddy"], run.call_args_list[1].args[0])

    def test_caddy_failure_rolls_back_the_main_file_and_existing_domain_block(self):
        main = self.root / "Caddyfile"
        original = 'existing.example { respond "existing" }\n'
        main.write_text(original)
        directory = self.root / "caddy-sites"
        directory.mkdir()
        target = directory / "creator.example.caddy"
        target.write_text("previous domain config")
        with patch.dict(os.environ, {"BRIDGE_CADDY_FILE": str(main), "BRIDGE_CADDY_DIR": str(directory)}), \
             patch.object(BD, "_cloudflare_ranges", return_value=["203.0.113.0/24"]), \
             patch.object(BD.subprocess, "run", return_value=type("Result", (), {"returncode": 1})()) as run, self.assertRaises(BridgeError):
            BD._install_caddy("creator.example")
        self.assertEqual(original, main.read_text())
        self.assertEqual("previous domain config", target.read_text())
        self.assertEqual(1, run.call_count)

    def test_server_setup_errors_explain_the_failed_step(self):
        with patch.object(BD, "_find_zone", return_value=self.zone), patch.object(BD, "_dns"), \
             patch.object(BD, "_install_caddy", side_effect=BridgeError("Current IP ranges unavailable")), \
             patch.object(BD, "_ensure_widget", return_value=True):
            result = BD.connect_domain({"hostname": "creator.example"})
        self.assertIn("IP ranges unavailable", result["error"])
        self.assertFalse(result["server_configured"])

    def test_ready_domain_clears_an_old_recoverable_error(self):
        BD._write(self.root / "domains.json", {"domains": {"creator.example": {
            "hostname": "creator.example", "zone_id": "zone-test", "server_configured": True, "error": "Old error"}}})
        def provider(method, path, *args):
            return [{"type": "A", "content": "192.0.2.10", "proxied": True}] if "dns_records" in path else self.zone
        with patch.object(BD, "_cf", side_effect=provider), patch.object(BD, "_tls_ready", return_value=True):
            result = BD.check_domain("creator.example")
        self.assertEqual("ready", result["status"])
        self.assertEqual("", result["error"])


if __name__ == "__main__":
    unittest.main()
