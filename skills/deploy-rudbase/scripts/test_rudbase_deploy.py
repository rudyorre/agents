#!/usr/bin/env python3
"""Offline unit tests for scripts/rudbase_deploy.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import rudbase_deploy as rd


class FakeCloudflare:
    def __init__(self, token: str) -> None:
        self.token = token
        self.tunnels = {"devbox": {"id": "tun-123", "name": "devbox", "status": "healthy"}}
        self.ingress = [{"service": "http_status:404"}]
        self.dns: dict[str, dict] = {
            "protopeek.rudbase.com": {
                "id": "rec-gh",
                "type": "CNAME",
                "name": "protopeek.rudbase.com",
                "content": "rudyorre.github.io",
                "proxied": False,
            }
        }
        self.apps: dict[str, dict] = {}
        self.policies: dict[str, list[dict]] = {}
        self.google_idp = {"id": "idp-google-1", "type": "google"}
        self.call_order: list[str] = []

    def resolve_zone_and_account(self, zone_name: str, account_id: str = "", zone_id: str = ""):
        return ("acc-1", "zone-1", "active")

    def find_tunnel(self, account_id: str, tunnel_name: str):
        return self.tunnels.get(tunnel_name)

    def ensure_tunnel(self, account_id: str, tunnel_name: str):
        if tunnel_name in self.tunnels:
            return self.tunnels[tunnel_name], False
        t = {"id": "tun-new", "name": tunnel_name, "status": "inactive"}
        self.tunnels[tunnel_name] = t
        return t, True

    def get_tunnel_token(self, account_id: str, tunnel_id: str) -> str:
        return "secret-tunnel-token"

    def get_ingress(self, account_id: str, tunnel_id: str):
        return list(self.ingress)

    def put_ingress(self, account_id: str, tunnel_id: str, ingress):
        self.call_order.append("put_ingress")
        self.ingress = list(ingress)
        return {"config": {"ingress": self.ingress}}

    def upsert_tunnel_cname(self, zone_id: str, hostname: str, tunnel_id: str, force: bool = False):
        self.call_order.append("upsert_dns")
        target = f"{tunnel_id}.cfargotunnel.com"
        rec = self.dns.get(hostname)
        if rec:
            if not rec["content"].endswith(".cfargotunnel.com") and not force:
                raise rd.DeployError(f"existing DNS record for {hostname} is not a Cloudflare Tunnel")
            rec["content"] = target
            rec["proxied"] = True
            return rec["id"], "updated"
        self.dns[hostname] = {"id": f"rec-{hostname}", "type": "CNAME", "name": hostname, "content": target, "proxied": True}
        return self.dns[hostname]["id"], "created"

    def delete_tunnel_cname(self, zone_id: str, hostname: str) -> bool:
        rec = self.dns.get(hostname)
        if rec and rec["content"].endswith(".cfargotunnel.com"):
            del self.dns[hostname]
            return True
        return False

    def get_access_team_domain(self, account_id: str) -> str:
        return "rudbase.cloudflareaccess.com"

    def find_google_idp(self, account_id: str):
        return self.google_idp

    def list_access_apps(self, account_id: str):
        return list(self.apps.values())

    def upsert_google_access_app(self, account_id: str, hostname: str, allowed_emails: list[str], session_duration: str = "168h"):
        self.call_order.append("upsert_access")
        if not self.google_idp:
            raise rd.DeployError("Google Identity Provider is not configured")
        app = {"id": f"app-{hostname}", "domain": hostname, "aud": "aud-xyz-999"}
        self.apps[hostname] = app
        self.policies[hostname] = [{"email": {"email": e}} for e in allowed_emails]
        return {"action": "created", "app_id": app["id"], "aud": app["aud"], "team_domain": "rudbase.cloudflareaccess.com", "idp_id": self.google_idp["id"]}

    def delete_access_app(self, account_id: str, hostname: str) -> bool:
        return self.apps.pop(hostname, None) is not None

    def list_zone_records(self, zone_id: str):
        return list(self.dns.values())


class RudbaseDeployTests(unittest.TestCase):
    def test_normalize_hostname_accepts_subdomains_and_blocks_apex(self) -> None:
        self.assertEqual(rd.normalize_hostname("vault", "rudbase.com"), "vault.rudbase.com")
        self.assertEqual(rd.normalize_hostname("https://Vault.rudbase.com/", "rudbase.com"), "vault.rudbase.com")
        with self.assertRaises(rd.DeployError):
            rd.normalize_hostname("rudbase.com", "rudbase.com")
        with self.assertRaises(rd.DeployError):
            rd.normalize_hostname("evil.example.com", "rudbase.com")
        with self.assertRaises(rd.DeployError):
            rd.normalize_hostname("bad_name", "rudbase.com")

    def test_merge_and_remove_ingress_preserves_catchall(self) -> None:
        base = [{"hostname": "a.rudbase.com", "service": "http://127.0.0.1:8081"}, {"service": "http_status:404"}]
        merged = rd.merge_ingress(base, "vault.rudbase.com", "http://127.0.0.1:8087")
        self.assertEqual(
            merged,
            [
                {"hostname": "a.rudbase.com", "service": "http://127.0.0.1:8081"},
                {"hostname": "vault.rudbase.com", "service": "http://127.0.0.1:8087"},
                {"service": "http_status:404"},
            ],
        )
        updated = rd.merge_ingress(merged, "vault.rudbase.com", "http://127.0.0.1:9000")
        self.assertEqual(len(updated), 3)
        self.assertEqual(updated[1]["service"], "http://127.0.0.1:9000")

        after, removed = rd.remove_ingress(updated, "vault.rudbase.com")
        self.assertTrue(removed)
        self.assertEqual(len(after), 2)
        self.assertEqual(after[-1], {"service": "http_status:404"})

    def test_deploy_google_creates_access_before_ingress_and_dns(self) -> None:
        fake = FakeCloudflare("tok")
        settings = {
            "CF_API_TOKEN": "tok",
            "CF_ZONE_NAME": "rudbase.com",
            "CF_TUNNEL_NAME": "devbox",
            "CF_DEFAULT_EMAIL": "owner@example.com",
            "CF_ACCOUNT_ID": "",
            "CF_ZONE_ID": "",
        }
        res = rd.cmd_deploy(settings, "vault", port=8087, auth="google", client_factory=lambda _: fake)
        self.assertEqual(res["url"], "https://vault.rudbase.com")
        self.assertEqual(res["access"]["aud"], "aud-xyz-999")
        self.assertEqual(fake.call_order, ["upsert_access", "put_ingress", "upsert_dns"])

        listed = rd.cmd_list(settings, client_factory=lambda _: fake)
        self.assertEqual(len(listed["routes"]), 1)
        self.assertEqual(listed["routes"][0]["auth"], "cloudflare-access")

        removed = rd.cmd_undeploy(settings, "vault", client_factory=lambda _: fake)
        self.assertTrue(removed["ingress_removed"])
        self.assertTrue(removed["dns_deleted"])
        self.assertTrue(removed["access_deleted"])

    def test_deploy_refuses_to_overwrite_github_pages_cname_without_force(self) -> None:
        fake = FakeCloudflare("tok")
        settings = {
            "CF_API_TOKEN": "tok",
            "CF_ZONE_NAME": "rudbase.com",
            "CF_TUNNEL_NAME": "devbox",
            "CF_DEFAULT_EMAIL": "owner@example.com",
            "CF_ACCOUNT_ID": "",
            "CF_ZONE_ID": "",
        }
        with self.assertRaises(rd.DeployError):
            rd.cmd_deploy(settings, "protopeek", port=8088, auth="public", client_factory=lambda _: fake)

    def test_bootstrap_tunnel_writes_chmod_600_secret_and_unit(self) -> None:
        fake = FakeCloudflare("tok")
        settings = {
            "CF_API_TOKEN": "tok",
            "CF_ZONE_NAME": "rudbase.com",
            "CF_TUNNEL_NAME": "devbox",
            "CF_DEFAULT_EMAIL": "",
            "CF_ACCOUNT_ID": "",
            "CF_ZONE_ID": "",
        }
        with tempfile.TemporaryDirectory() as td:
            t_env = Path(td) / "tunnel.env"
            s_dir = Path(td) / "systemd"
            with mock.patch("shutil.which", return_value="/usr/local/bin/cloudflared"):
                out = rd.cmd_bootstrap_tunnel(
                    settings,
                    tunnel_env_file=t_env,
                    service_dir=s_dir,
                    client_factory=lambda _: fake,
                    install_service=False,
                )
            self.assertEqual(out["tunnel_id"], "tun-123")
            self.assertEqual(t_env.stat().st_mode & 0o777, 0o600)
            self.assertIn("TUNNEL_TOKEN=secret-tunnel-token", t_env.read_text(encoding="utf-8"))
            unit = (s_dir / rd.TUNNEL_SERVICE_NAME).read_text(encoding="utf-8")
            self.assertIn(f"EnvironmentFile={t_env}", unit)
            self.assertNotIn("secret-tunnel-token", unit)

    def test_sync_manifest_merges_dns_preserves_curated_and_prunes_stale(self) -> None:
        fake = FakeCloudflare("tok")
        fake.dns.update(
            {
                "rudbase.com": {"id": "a1", "type": "A", "name": "rudbase.com", "content": "185.199.108.153"},
                "www.rudbase.com": {"id": "w1", "type": "CNAME", "name": "www.rudbase.com", "content": "rudyorre.github.io"},
                "_vercel.rudbase.com": {"id": "v1", "type": "CNAME", "name": "_vercel.rudbase.com", "content": "vc.vercel.com"},
                "vault.rudbase.com": {
                    "id": "t1",
                    "type": "CNAME",
                    "name": "vault.rudbase.com",
                    "content": "tun-123.cfargotunnel.com",
                },
                "viz.rudbase.com": {
                    "id": "z1",
                    "type": "CNAME",
                    "name": "viz.rudbase.com",
                    "content": "abc.vercel-dns-017.com",
                },
            }
        )
        fake.apps["vault.rudbase.com"] = {"id": "app-vault", "domain": "vault.rudbase.com", "aud": "aud-1"}
        settings = {
            "CF_API_TOKEN": "tok",
            "CF_ZONE_NAME": "rudbase.com",
            "CF_TUNNEL_NAME": "devbox",
            "CF_DEFAULT_EMAIL": "owner@example.com",
            "CF_ACCOUNT_ID": "",
            "CF_ZONE_ID": "",
        }
        initial = {
            "operator": {"url": "https://rudyorre.com", "domain": "rudyorre.com"},
            "sites": [
                {
                    "name": "ProtoPeek",
                    "url": "https://protopeek.rudbase.com",
                    "desc": "Custom desc",
                    "repo": "https://github.com/rudyorre/protopeek",
                    "provider": "vercel",
                },
                {
                    "name": "TensorFaux",
                    "url": "https://rudyorre.github.io/TensorFaux/",
                    "desc": "External trunk",
                    "provider": "gh-pages",
                },
                {
                    "name": "Data Visualizer",
                    "url": "https://viz.rudbase.com",
                    "desc": "Was standby",
                    "fixedStatus": "standby",
                    "fixedNote": "in dev",
                    "provider": "vercel",
                },
                {
                    "name": "API Playground",
                    "url": "https://play.rudbase.com",
                    "desc": "Still standby",
                    "fixedStatus": "standby",
                    "fixedNote": "in dev",
                    "provider": "vercel",
                },
                {
                    "name": "Stale App",
                    "url": "https://old.rudbase.com",
                    "desc": "Removed DNS",
                    "provider": "devbox",
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            mpath = Path(td) / "sites.json"
            mpath.write_text(rd.json.dumps(initial), encoding="utf-8")
            res = rd.cmd_sync_manifest(
                settings,
                manifest_path=mpath,
                host_override={"hostname": "vault", "name": "Offsidian", "desc": "Obsidian web editor"},
                client_factory=lambda _: fake,
            )
            self.assertEqual(res["added"], ["vault.rudbase.com"])
            self.assertEqual(res["removed"], ["old.rudbase.com"])
            self.assertIn("viz.rudbase.com", res["updated"])
            written = rd.json.loads(mpath.read_text(encoding="utf-8"))
            by_url = {s["url"]: s for s in written["sites"]}
            self.assertIn("https://rudyorre.github.io/TensorFaux/", by_url)
            self.assertIn("https://play.rudbase.com", by_url)
            self.assertNotIn("https://old.rudbase.com", by_url)
            self.assertNotIn("fixedStatus", by_url["https://viz.rudbase.com"])
            self.assertEqual(by_url["https://protopeek.rudbase.com"]["desc"], "Custom desc")
            self.assertEqual(by_url["https://vault.rudbase.com"]["name"], "Offsidian")
            self.assertEqual(by_url["https://vault.rudbase.com"]["provider"], "devbox")
            self.assertTrue(by_url["https://vault.rudbase.com"]["private"])

    def test_sync_manifest_does_not_inject_removed_operator_key(self) -> None:
        fake = FakeCloudflare("tok")
        settings = {
            "CF_API_TOKEN": "tok",
            "CF_ZONE_NAME": "rudbase.com",
            "CF_TUNNEL_NAME": "devbox",
            "CF_DEFAULT_EMAIL": "owner@example.com",
            "CF_ACCOUNT_ID": "",
            "CF_ZONE_ID": "",
        }
        with tempfile.TemporaryDirectory() as td:
            mpath = Path(td) / "sites.json"
            mpath.write_text(rd.json.dumps({"sites": []}), encoding="utf-8")
            rd.cmd_sync_manifest(settings, manifest_path=mpath, client_factory=lambda _: fake)
            written = rd.json.loads(mpath.read_text(encoding="utf-8"))
            self.assertNotIn("operator", written)


if __name__ == "__main__":
    unittest.main()
