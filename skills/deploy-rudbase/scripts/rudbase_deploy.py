#!/usr/bin/env python3
"""Manage *.rudbase.com deployments over Cloudflare Tunnel + DNS + Access.

Pure Python 3 stdlib (zero external dependencies). Reads credentials from
~/.config/cf-deploy/env (chmod 600) or environment variables:
  CF_API_TOKEN      Scoped Cloudflare API token (required for API operations)
  CF_ZONE_NAME      Root DNS zone (default: rudbase.com)
  CF_TUNNEL_NAME    Remotely-managed tunnel name (default: devbox)
  CF_DEFAULT_EMAIL  Default allowed Google email for --auth google
  CF_ACCOUNT_ID     Optional override (auto-discovered from zone)
  CF_ZONE_ID        Optional override (auto-discovered from zone)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

CF_API_BASE = "https://api.cloudflare.com/client/v4"
DEFAULT_CONFIG_DIR = Path.home() / ".config" / "cf-deploy"
DEFAULT_ENV_FILE = DEFAULT_CONFIG_DIR / "env"
DEFAULT_TUNNEL_ENV_FILE = DEFAULT_CONFIG_DIR / "tunnel.env"
SYSTEMD_USER_DIR = Path.home() / ".config" / "systemd" / "user"
TUNNEL_SERVICE_NAME = "cloudflared-rudbase.service"
SUBDOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class DeployError(RuntimeError):
    """User-facing operational error."""


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def resolve_settings(env_file: Path, overrides: dict[str, str | None] | None = None) -> dict[str, str]:
    file_vals = load_env_file(env_file)
    merged: dict[str, str] = {}
    for key in (
        "CF_API_TOKEN",
        "CF_ZONE_NAME",
        "CF_TUNNEL_NAME",
        "CF_DEFAULT_EMAIL",
        "CF_ACCOUNT_ID",
        "CF_ZONE_ID",
    ):
        val = os.environ.get(key) or file_vals.get(key) or ""
        if overrides and overrides.get(key):
            val = overrides[key] or val
        merged[key] = val.strip()
    if not merged["CF_ZONE_NAME"]:
        merged["CF_ZONE_NAME"] = "rudbase.com"
    if not merged["CF_TUNNEL_NAME"]:
        merged["CF_TUNNEL_NAME"] = "devbox"
    return merged


def normalize_hostname(target: str, zone: str) -> str:
    """Normalize 'vault' or 'vault.rudbase.com' -> 'vault.rudbase.com'.

    Refuses the bare zone apex so GitHub Pages / root site records are never clobbered.
    """
    clean_zone = zone.strip().lower().rstrip(".")
    raw = target.strip().lower().rstrip(".")
    raw = re.sub(r"^https?://", "", raw)
    raw = raw.split("/", 1)[0]
    if not raw:
        raise DeployError("subdomain cannot be empty")
    if raw == clean_zone:
        raise DeployError(
            f"refusing to deploy to bare apex {clean_zone!r} (reserved for root/GitHub Pages); "
            f"pass a subdomain like 'vault' or 'vault.{clean_zone}'"
        )
    if raw.endswith("." + clean_zone):
        sub = raw[: -(len(clean_zone) + 1)]
    elif "." in raw:
        raise DeployError(f"hostname {raw!r} is outside zone {clean_zone!r}")
    else:
        sub = raw
    if not sub or any(not SUBDOMAIN_LABEL_RE.match(lbl) for lbl in sub.split(".")):
        raise DeployError(f"invalid subdomain label {sub!r} (use lowercase letters, digits, hyphens)")
    return f"{sub}.{clean_zone}"


def merge_ingress(ingress: list[dict[str, Any]], hostname: str, service: str) -> list[dict[str, Any]]:
    """Upsert hostname -> service before the required catch-all 404 rule."""
    updated: list[dict[str, Any]] = []
    replaced = False
    catch_all: dict[str, Any] | None = None
    for rule in ingress:
        if "hostname" not in rule or not rule.get("hostname"):
            catch_all = rule
            continue
        if str(rule.get("hostname", "")).lower() == hostname.lower():
            updated.append({"hostname": hostname, "service": service})
            replaced = True
        else:
            updated.append(rule)
    if not replaced:
        updated.append({"hostname": hostname, "service": service})
    updated.append(catch_all or {"service": "http_status:404"})
    return updated


def remove_ingress(ingress: list[dict[str, Any]], hostname: str) -> tuple[list[dict[str, Any]], bool]:
    """Remove hostname from ingress rules while preserving the trailing catch-all."""
    updated: list[dict[str, Any]] = []
    removed = False
    catch_all: dict[str, Any] | None = None
    for rule in ingress:
        if "hostname" not in rule or not rule.get("hostname"):
            catch_all = rule
            continue
        if str(rule.get("hostname", "")).lower() == hostname.lower():
            removed = True
            continue
        updated.append(rule)
    updated.append(catch_all or {"service": "http_status:404"})
    return updated, removed


class CloudflareClient:
    """Thin stdlib client for Cloudflare API v4."""

    def __init__(self, token: str, base_url: str = CF_API_BASE) -> None:
        if not token:
            raise DeployError(
                f"CF_API_TOKEN is missing; configure {DEFAULT_ENV_FILE} (see references/bootstrap.md)"
            )
        self.token = token
        self.base_url = base_url.rstrip("/")

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "User-Agent": "rudbase-deploy/1.0",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            detail = err_body
            try:
                parsed = json.loads(err_body)
                errs = parsed.get("errors") or []
                if errs:
                    detail = "; ".join(f"{e.get('code')}: {e.get('message')}" for e in errs)
            except Exception:
                pass
            raise DeployError(f"Cloudflare API {method} {path} failed (HTTP {exc.code}): {detail}") from exc
        except urllib.error.URLError as exc:
            raise DeployError(f"Cloudflare API {method} {path} network error: {exc.reason}") from exc

        parsed = json.loads(body) if body else {}
        if not parsed.get("success", False):
            errs = parsed.get("errors") or []
            detail = "; ".join(f"{e.get('code')}: {e.get('message')}" for e in errs) or body
            raise DeployError(f"Cloudflare API {method} {path} returned error: {detail}")
        return parsed.get("result")

    def resolve_zone_and_account(
        self, zone_name: str, account_id: str = "", zone_id: str = ""
    ) -> tuple[str, str, str]:
        """Returns (account_id, zone_id, zone_status)."""
        zones = self.request("GET", "/zones", params={"name": zone_name})
        if not zones:
            raise DeployError(
                f"zone {zone_name!r} not found in Cloudflare account — add it in dash.cloudflare.com first"
            )
        z = zones[0]
        resolved_zone_id = zone_id or z["id"]
        resolved_account_id = account_id or z.get("account", {}).get("id", "")
        if not resolved_account_id:
            raise DeployError("could not determine CF_ACCOUNT_ID from zone; set CF_ACCOUNT_ID explicitly")
        return resolved_account_id, resolved_zone_id, str(z.get("status", "unknown"))

    def find_tunnel(self, account_id: str, tunnel_name: str) -> dict[str, Any] | None:
        tunnels = self.request(
            "GET",
            f"/accounts/{account_id}/cfd_tunnel",
            params={"name": tunnel_name, "is_deleted": "false"},
        )
        for t in tunnels or []:
            if t.get("name") == tunnel_name and not t.get("deleted_at"):
                return t
        return None

    def ensure_tunnel(self, account_id: str, tunnel_name: str) -> tuple[dict[str, Any], bool]:
        existing = self.find_tunnel(account_id, tunnel_name)
        if existing:
            return existing, False
        created = self.request(
            "POST",
            f"/accounts/{account_id}/cfd_tunnel",
            payload={"name": tunnel_name, "config_src": "cloudflare"},
        )
        return created, True

    def get_tunnel_token(self, account_id: str, tunnel_id: str) -> str:
        token = self.request("GET", f"/accounts/{account_id}/cfd_tunnel/{tunnel_id}/token")
        if not isinstance(token, str) or not token:
            raise DeployError("unexpected empty tunnel token from Cloudflare API")
        return token

    def get_ingress(self, account_id: str, tunnel_id: str) -> list[dict[str, Any]]:
        res = self.request("GET", f"/accounts/{account_id}/cfd_tunnel/{tunnel_id}/configurations")
        cfg = (res or {}).get("config") or {}
        return list(cfg.get("ingress") or [])

    def put_ingress(self, account_id: str, tunnel_id: str, ingress: list[dict[str, Any]]) -> Any:
        return self.request(
            "PUT",
            f"/accounts/{account_id}/cfd_tunnel/{tunnel_id}/configurations",
            payload={"config": {"ingress": ingress}},
        )

    def upsert_tunnel_cname(
        self, zone_id: str, hostname: str, tunnel_id: str, force: bool = False
    ) -> tuple[str, str]:
        target = f"{tunnel_id}.cfargotunnel.com"
        existing = self.request("GET", f"/zones/{zone_id}/dns_records", params={"name": hostname}) or []
        for rec in existing:
            rtype = rec.get("type", "")
            content = str(rec.get("content", "")).rstrip(".")
            if rtype == "CNAME" and content == target and rec.get("proxied") is True:
                return rec["id"], "unchanged"
            is_cf_tunnel = rtype == "CNAME" and content.endswith(".cfargotunnel.com")
            if not is_cf_tunnel and not force:
                raise DeployError(
                    f"existing DNS record for {hostname} is {rtype} -> {content!r} (not a Cloudflare Tunnel). "
                    f"Refusing to overwrite (e.g. GitHub Pages) without --force."
                )
            updated = self.request(
                "PUT",
                f"/zones/{zone_id}/dns_records/{rec['id']}",
                payload={"type": "CNAME", "name": hostname, "content": target, "proxied": True, "ttl": 1},
            )
            return updated["id"], "updated"

        created = self.request(
            "POST",
            f"/zones/{zone_id}/dns_records",
            payload={"type": "CNAME", "name": hostname, "content": target, "proxied": True, "ttl": 1},
        )
        return created["id"], "created"

    def delete_tunnel_cname(self, zone_id: str, hostname: str) -> bool:
        existing = self.request("GET", f"/zones/{zone_id}/dns_records", params={"name": hostname}) or []
        deleted = False
        for rec in existing:
            content = str(rec.get("content", "")).rstrip(".")
            if rec.get("type") == "CNAME" and content.endswith(".cfargotunnel.com"):
                self.request("DELETE", f"/zones/{zone_id}/dns_records/{rec['id']}")
                deleted = True
        return deleted

    def list_zone_records(self, zone_id: str) -> list[dict[str, Any]]:
        return list(self.request("GET", f"/zones/{zone_id}/dns_records", params={"per_page": "500"}) or [])

    def get_access_team_domain(self, account_id: str) -> str:
        org = self.request("GET", f"/accounts/{account_id}/access/organizations") or {}
        return str(org.get("auth_domain", ""))

    def find_google_idp(self, account_id: str) -> dict[str, Any] | None:
        idps = self.request("GET", f"/accounts/{account_id}/access/identity_providers") or []
        for idp in idps:
            if idp.get("type") == "google":
                return idp
        return None

    def list_access_apps(self, account_id: str) -> list[dict[str, Any]]:
        return list(self.request("GET", f"/accounts/{account_id}/access/apps") or [])

    def upsert_google_access_app(
        self,
        account_id: str,
        hostname: str,
        allowed_emails: list[str],
        session_duration: str = "168h",
    ) -> dict[str, str]:
        if not allowed_emails:
            raise DeployError("--email (or CF_DEFAULT_EMAIL) is required for --auth google")
        idp = self.find_google_idp(account_id)
        if not idp:
            raise DeployError(
                "Google Identity Provider is not configured in Cloudflare Zero Trust yet. "
                "Add Google under https://one.dash.cloudflare.com -> Settings -> Authentication -> Login methods."
            )
        team_domain = self.get_access_team_domain(account_id)

        app_payload = {
            "name": hostname,
            "domain": hostname,
            "type": "self_hosted",
            "session_duration": session_duration,
            "allowed_idps": [idp["id"]],
            "auto_redirect_to_identity": True,
        }
        existing_app = next(
            (a for a in self.list_access_apps(account_id) if str(a.get("domain", "")).lower() == hostname.lower()),
            None,
        )
        if existing_app:
            app = self.request("PUT", f"/accounts/{account_id}/access/apps/{existing_app['id']}", payload=app_payload)
            action = "updated"
        else:
            app = self.request("POST", f"/accounts/{account_id}/access/apps", payload=app_payload)
            action = "created"

        app_id = app["id"]
        policy_name = "Allow owner Google email"
        policy_payload = {
            "name": policy_name,
            "decision": "allow",
            "precedence": 1,
            "include": [{"email": {"email": e}} for e in allowed_emails],
        }
        policies = self.request("GET", f"/accounts/{account_id}/access/apps/{app_id}/policies") or []
        existing_pol = next((p for p in policies if p.get("name") == policy_name), None)
        if existing_pol:
            self.request(
                "PUT",
                f"/accounts/{account_id}/access/apps/{app_id}/policies/{existing_pol['id']}",
                payload=policy_payload,
            )
        else:
            self.request("POST", f"/accounts/{account_id}/access/apps/{app_id}/policies", payload=policy_payload)

        return {
            "action": action,
            "app_id": app_id,
            "aud": str(app.get("aud", "")),
            "team_domain": team_domain,
            "idp_id": str(idp["id"]),
        }

    def delete_access_app(self, account_id: str, hostname: str) -> bool:
        for app in self.list_access_apps(account_id):
            if str(app.get("domain", "")).lower() == hostname.lower():
                self.request("DELETE", f"/accounts/{account_id}/access/apps/{app['id']}")
                return True
        return False


def lookup_nameservers(zone: str) -> list[str]:
    if shutil.which("dig"):
        proc = subprocess.run(["dig", "+short", "NS", zone], capture_output=True, text=True, timeout=10)
        if proc.returncode == 0:
            return sorted(line.strip().rstrip(".").lower() for line in proc.stdout.splitlines() if line.strip())
    if shutil.which("host"):
        proc = subprocess.run(["host", "-t", "NS", zone], capture_output=True, text=True, timeout=10)
        if proc.returncode == 0:
            found = []
            for line in proc.stdout.splitlines():
                if "name server" in line:
                    found.append(line.rsplit(" ", 1)[-1].strip().rstrip(".").lower())
            return sorted(found)
    return []


def check_systemd_unit(unit: str) -> str:
    if not shutil.which("systemctl"):
        return "unavailable"
    proc = subprocess.run(["systemctl", "--user", "is-active", unit], capture_output=True, text=True, timeout=5)
    return (proc.stdout or proc.stderr or "unknown").strip()


def write_secret_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, content.encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def cmd_doctor(settings: dict[str, str], env_file: Path, client_factory=CloudflareClient) -> dict[str, Any]:
    zone = settings["CF_ZONE_NAME"]
    tunnel_name = settings["CF_TUNNEL_NAME"]
    ns = lookup_nameservers(zone)
    on_cloudflare_ns = bool(ns) and all(n.endswith(".ns.cloudflare.com") for n in ns)
    cloudflared_path = shutil.which("cloudflared") or ""
    unit_state = check_systemd_unit(TUNNEL_SERVICE_NAME)

    report: dict[str, Any] = {
        "zone": zone,
        "nameservers": ns,
        "dns_on_cloudflare": on_cloudflare_ns,
        "cloudflared": cloudflared_path or None,
        "tunnel_service": unit_state,
        "env_file": str(env_file),
        "has_api_token": bool(settings["CF_API_TOKEN"]),
        "default_email": settings["CF_DEFAULT_EMAIL"] or None,
        "cloudflare": None,
        "ready": False,
        "next_steps": [],
    }

    if not cloudflared_path:
        report["next_steps"].append("Install cloudflared into ~/.local/bin/cloudflared.")
    if not on_cloudflare_ns:
        report["next_steps"].append(
            f"Add {zone} to Cloudflare Free DNS (keep GitHub Pages records DNS-only) "
            f"and switch Namecheap nameservers to Cloudflare's NS (currently: {', '.join(ns) or 'unknown'})."
        )
    if not settings["CF_API_TOKEN"]:
        report["next_steps"].append(f"Create a scoped Cloudflare API token and save CF_API_TOKEN in {env_file} (chmod 600).")
        return report

    cf = client_factory(settings["CF_API_TOKEN"])
    account_id, zone_id, zone_status = cf.resolve_zone_and_account(
        zone, settings["CF_ACCOUNT_ID"], settings["CF_ZONE_ID"]
    )
    tunnel = cf.find_tunnel(account_id, tunnel_name)
    team_domain = ""
    google_idp = None
    access_error = None
    try:
        team_domain = cf.get_access_team_domain(account_id)
        google_idp = cf.find_google_idp(account_id)
    except DeployError as exc:
        access_error = str(exc)

    report["cloudflare"] = {
        "account_id": account_id,
        "zone_id": zone_id,
        "zone_status": zone_status,
        "tunnel_name": tunnel_name,
        "tunnel_id": tunnel["id"] if tunnel else None,
        "tunnel_status": tunnel.get("status") if tunnel else None,
        "access_team_domain": team_domain or None,
        "google_idp_configured": bool(google_idp),
        "access_error": access_error,
    }

    if zone_status != "active":
        report["next_steps"].append(f"Wait for Cloudflare zone {zone} status to become 'active' (currently {zone_status!r}).")
    if not tunnel or unit_state != "active":
        report["next_steps"].append("Run `rudbase_deploy.py bootstrap-tunnel` to create/start the persistent tunnel service.")
    if access_error:
        report["next_steps"].append(
            f"Complete Zero Trust Free onboarding at https://one.dash.cloudflare.com and verify Access token permissions ({access_error})."
        )
    elif not google_idp:
        report["next_steps"].append(
            "Add Google as a Login Method in https://one.dash.cloudflare.com -> Settings -> Authentication -> Login methods."
        )

    report["ready"] = (
        bool(cloudflared_path)
        and on_cloudflare_ns
        and zone_status == "active"
        and bool(tunnel)
        and unit_state == "active"
        and bool(google_idp)
    )
    return report


def cmd_bootstrap_tunnel(
    settings: dict[str, str],
    tunnel_env_file: Path = DEFAULT_TUNNEL_ENV_FILE,
    service_dir: Path = SYSTEMD_USER_DIR,
    client_factory=CloudflareClient,
    install_service: bool = True,
) -> dict[str, Any]:
    cloudflared_path = shutil.which("cloudflared")
    if not cloudflared_path:
        raise DeployError("cloudflared binary not found in PATH")

    cf = client_factory(settings["CF_API_TOKEN"])
    account_id, _zone_id, _status = cf.resolve_zone_and_account(
        settings["CF_ZONE_NAME"], settings["CF_ACCOUNT_ID"], settings["CF_ZONE_ID"]
    )
    tunnel, created = cf.ensure_tunnel(account_id, settings["CF_TUNNEL_NAME"])
    tunnel_id = tunnel["id"]
    token = cf.get_tunnel_token(account_id, tunnel_id)

    # Ensure a valid catch-all ingress rule exists for brand-new tunnels.
    ingress = cf.get_ingress(account_id, tunnel_id)
    if not ingress:
        cf.put_ingress(account_id, tunnel_id, [{"service": "http_status:404"}])

    write_secret_file(tunnel_env_file, f"TUNNEL_TOKEN={token}\n")

    service_path = service_dir / TUNNEL_SERVICE_NAME
    unit_text = f"""[Unit]
Description=Cloudflare Tunnel ({settings['CF_TUNNEL_NAME']}) for *.{settings['CF_ZONE_NAME']}
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
EnvironmentFile={tunnel_env_file}
ExecStart={cloudflared_path} tunnel --no-autoupdate run
Restart=on-failure
RestartSec=5s
NoNewPrivileges=yes

[Install]
WantedBy=default.target
"""
    service_dir.mkdir(parents=True, exist_ok=True)
    service_path.write_text(unit_text, encoding="utf-8")

    service_status = "written"
    if install_service and shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", TUNNEL_SERVICE_NAME], check=True)
        service_status = check_systemd_unit(TUNNEL_SERVICE_NAME)

    return {
        "tunnel_name": settings["CF_TUNNEL_NAME"],
        "tunnel_id": tunnel_id,
        "created": created,
        "tunnel_env_file": str(tunnel_env_file),
        "service_file": str(service_path),
        "service_status": service_status,
    }


def cmd_deploy(
    settings: dict[str, str],
    subdomain: str,
    port: int,
    host: str = "127.0.0.1",
    scheme: str = "http",
    auth: str = "google",
    emails: list[str] | None = None,
    force: bool = False,
    dry_run: bool = False,
    client_factory=CloudflareClient,
) -> dict[str, Any]:
    if not (1 <= port <= 65535):
        raise DeployError(f"invalid port {port}")
    zone = settings["CF_ZONE_NAME"]
    hostname = normalize_hostname(subdomain, zone)
    service_url = f"{scheme}://{host}:{port}"

    allowed_emails = [e.strip() for e in (emails or []) if e.strip()]
    if auth == "google" and not allowed_emails and settings["CF_DEFAULT_EMAIL"]:
        allowed_emails = [e.strip() for e in settings["CF_DEFAULT_EMAIL"].split(",") if e.strip()]
    if auth == "google" and not allowed_emails:
        raise DeployError("pass --email <addr> or set CF_DEFAULT_EMAIL for --auth google")

    if dry_run:
        return {
            "dry_run": True,
            "hostname": hostname,
            "url": f"https://{hostname}",
            "service": service_url,
            "auth": auth,
            "allowed_emails": allowed_emails if auth == "google" else [],
            "tunnel_name": settings["CF_TUNNEL_NAME"],
        }

    cf = client_factory(settings["CF_API_TOKEN"])
    account_id, zone_id, _status = cf.resolve_zone_and_account(
        zone, settings["CF_ACCOUNT_ID"], settings["CF_ZONE_ID"]
    )
    tunnel = cf.find_tunnel(account_id, settings["CF_TUNNEL_NAME"])
    if not tunnel:
        raise DeployError(
            f"tunnel {settings['CF_TUNNEL_NAME']!r} does not exist yet; run `bootstrap-tunnel` first"
        )
    tunnel_id = tunnel["id"]

    # 1. Fail-safe: configure Access BEFORE exposing DNS/ingress when --auth google.
    access_info: dict[str, str] | None = None
    if auth == "google":
        access_info = cf.upsert_google_access_app(account_id, hostname, allowed_emails)
    else:
        cf.delete_access_app(account_id, hostname)

    # 2. Update remotely-managed tunnel ingress.
    current_ingress = cf.get_ingress(account_id, tunnel_id)
    new_ingress = merge_ingress(current_ingress, hostname, service_url)
    cf.put_ingress(account_id, tunnel_id, new_ingress)

    # 3. Upsert proxied CNAME pointing to tunnel.
    record_id, dns_action = cf.upsert_tunnel_cname(zone_id, hostname, tunnel_id, force=force)

    out: dict[str, Any] = {
        "hostname": hostname,
        "url": f"https://{hostname}",
        "service": service_url,
        "tunnel_id": tunnel_id,
        "dns_record_id": record_id,
        "dns_action": dns_action,
        "auth": auth,
    }
    if access_info:
        out["access"] = access_info
        out["allowed_emails"] = allowed_emails
    return out


def cmd_list(settings: dict[str, str], client_factory=CloudflareClient) -> dict[str, Any]:
    cf = client_factory(settings["CF_API_TOKEN"])
    account_id, _zone_id, _status = cf.resolve_zone_and_account(
        settings["CF_ZONE_NAME"], settings["CF_ACCOUNT_ID"], settings["CF_ZONE_ID"]
    )
    tunnel = cf.find_tunnel(account_id, settings["CF_TUNNEL_NAME"])
    if not tunnel:
        return {"tunnel_name": settings["CF_TUNNEL_NAME"], "tunnel_id": None, "routes": []}
    tunnel_id = tunnel["id"]
    ingress = cf.get_ingress(account_id, tunnel_id)
    apps = {str(a.get("domain", "")).lower(): a for a in cf.list_access_apps(account_id)}
    routes = []
    for rule in ingress:
        host = rule.get("hostname")
        if not host:
            continue
        app = apps.get(str(host).lower())
        routes.append(
            {
                "hostname": host,
                "url": f"https://{host}",
                "service": rule.get("service"),
                "auth": "cloudflare-access" if app else "public",
                "aud": app.get("aud") if app else None,
            }
        )
    return {
        "tunnel_name": settings["CF_TUNNEL_NAME"],
        "tunnel_id": tunnel_id,
        "status": tunnel.get("status"),
        "routes": routes,
    }


def cmd_undeploy(
    settings: dict[str, str],
    subdomain: str,
    dry_run: bool = False,
    client_factory=CloudflareClient,
) -> dict[str, Any]:
    zone = settings["CF_ZONE_NAME"]
    hostname = normalize_hostname(subdomain, zone)
    if dry_run:
        return {"dry_run": True, "hostname": hostname, "action": "undeploy"}

    cf = client_factory(settings["CF_API_TOKEN"])
    account_id, zone_id, _status = cf.resolve_zone_and_account(
        zone, settings["CF_ACCOUNT_ID"], settings["CF_ZONE_ID"]
    )
    tunnel = cf.find_tunnel(account_id, settings["CF_TUNNEL_NAME"])
    ingress_removed = False
    if tunnel:
        tunnel_id = tunnel["id"]
        ingress = cf.get_ingress(account_id, tunnel_id)
        updated, ingress_removed = remove_ingress(ingress, hostname)
        if ingress_removed:
            cf.put_ingress(account_id, tunnel_id, updated)

    dns_deleted = cf.delete_tunnel_cname(zone_id, hostname)
    access_deleted = cf.delete_access_app(account_id, hostname)
    return {
        "hostname": hostname,
        "ingress_removed": ingress_removed,
        "dns_deleted": dns_deleted,
        "access_deleted": access_deleted,
    }


def infer_provider(record_type: str, content: str) -> str:
    val = content.strip().rstrip(".").lower()
    if record_type == "CNAME" and val.endswith(".cfargotunnel.com"):
        return "devbox"
    if "vercel-dns" in val or val in ("76.76.21.21", "216.198.79.1", "64.29.17.1"):
        return "vercel"
    if val.endswith(".github.io") or val.startswith("185.199."):
        return "gh-pages"
    return "dns"


def _url_hostname(url: str) -> str:
    try:
        return (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def merge_manifest(
    existing: dict[str, Any],
    zone: str,
    dns_records: list[dict[str, Any]],
    access_domains: set[str],
    hide_private: bool = False,
    prune: bool = True,
    host_override: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Merge live *.<zone> DNS records & Access state into a rudbase sites.json manifest."""
    clean_zone = zone.strip().lower().rstrip(".")
    suffix = "." + clean_zone

    live_by_host: dict[str, dict[str, Any]] = {}
    for rec in dns_records:
        rtype = str(rec.get("type", "")).upper()
        if rtype not in ("A", "AAAA", "CNAME"):
            continue
        name = str(rec.get("name", "")).strip().lower().rstrip(".")
        if not name.endswith(suffix) or name == clean_zone:
            continue
        sub = name[: -len(suffix)]
        if not sub or sub == "www" or any(lbl.startswith("_") for lbl in sub.split(".")):
            continue
        provider = infer_provider(rtype, str(rec.get("content", "")))
        # Prefer CNAME / specific provider over generic dns if multiple records exist for one host.
        if name not in live_by_host or live_by_host[name]["provider"] == "dns":
            live_by_host[name] = {
                "hostname": name,
                "sub": sub,
                "provider": provider,
                "private": name in access_domains,
            }

    override_host = ""
    if host_override and host_override.get("hostname"):
        override_host = normalize_hostname(str(host_override["hostname"]), clean_zone)

    summary: dict[str, list[str]] = {"added": [], "updated": [], "removed": []}
    seen_hosts: set[str] = set()
    merged_sites: list[dict[str, Any]] = []

    for entry in existing.get("sites") or []:
        if not isinstance(entry, dict):
            continue
        item = dict(entry)
        host = _url_hostname(str(item.get("url", "")))
        if not host.endswith(suffix):
            merged_sites.append(item)
            continue

        live = live_by_host.get(host)
        if not live:
            if item.get("fixedStatus") == "standby" or not prune:
                merged_sites.append(item)
            else:
                summary["removed"].append(host)
            continue

        seen_hosts.add(host)
        changed = False
        if item.get("fixedStatus") == "standby":
            item.pop("fixedStatus", None)
            item.pop("fixedNote", None)
            changed = True
        if item.get("provider") != live["provider"]:
            item["provider"] = live["provider"]
            changed = True
        if live["private"]:
            if not item.get("private"):
                item["private"] = True
                changed = True
        elif "private" in item:
            item.pop("private", None)
            changed = True

        if host == override_host and host_override:
            for field in ("name", "desc", "repo"):
                if host_override.get(field) is not None:
                    item[field] = host_override[field]
                    changed = True

        if changed:
            summary["updated"].append(host)
        merged_sites.append(item)

    for host in sorted(live_by_host):
        if host in seen_hosts:
            continue
        live = live_by_host[host]
        new_item: dict[str, Any] = {
            "name": live["sub"].replace("-", " ").title(),
            "url": f"https://{host}",
            "desc": "",
            "provider": live["provider"],
        }
        if live["private"]:
            new_item["private"] = True
            if hide_private:
                new_item["hidden"] = True
        if host == override_host and host_override:
            for field in ("name", "desc", "repo"):
                if host_override.get(field) is not None:
                    new_item[field] = host_override[field]
        merged_sites.append(new_item)
        summary["added"].append(host)

    result = dict(existing)
    result.setdefault("operator", {"url": "https://rudyorre.com", "domain": "rudyorre.com"})
    result["sites"] = merged_sites
    return result, summary


def cmd_sync_manifest(
    settings: dict[str, str],
    manifest_path: Path,
    hide_private: bool = False,
    prune: bool = True,
    dry_run: bool = False,
    host_override: dict[str, Any] | None = None,
    client_factory=CloudflareClient,
) -> dict[str, Any]:
    if manifest_path.is_file():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        existing = {"operator": {"url": "https://rudyorre.com", "domain": "rudyorre.com"}, "sites": []}

    cf = client_factory(settings["CF_API_TOKEN"])
    zone = settings["CF_ZONE_NAME"]
    account_id, zone_id, _status = cf.resolve_zone_and_account(
        zone, settings["CF_ACCOUNT_ID"], settings["CF_ZONE_ID"]
    )
    records = cf.list_zone_records(zone_id)
    access_domains = {
        str(a.get("domain", "")).strip().lower()
        for a in cf.list_access_apps(account_id)
        if a.get("domain")
    }
    merged, summary = merge_manifest(
        existing,
        zone=zone,
        dns_records=records,
        access_domains=access_domains,
        hide_private=hide_private,
        prune=prune,
        host_override=host_override,
    )
    if not dry_run:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    return {
        "manifest": str(manifest_path),
        "dry_run": dry_run,
        "site_count": len(merged["sites"]),
        **summary,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deploy local services to *.rudbase.com via Cloudflare Tunnel + Access.")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE, help="Path to cf-deploy env file")
    parser.add_argument("--zone", help="Override root DNS zone (default: CF_ZONE_NAME or rudbase.com)")
    parser.add_argument("--tunnel", help="Override tunnel name (default: CF_TUNNEL_NAME or devbox)")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Check DNS, cloudflared, API token, tunnel, and Google IdP readiness")
    sub.add_parser("bootstrap-tunnel", help="Create remotely-managed tunnel and start systemd user service")
    sub.add_parser("list", help="List active tunnel routes and Access status")

    p_dep = sub.add_parser("deploy", help="Expose a local port at <sub>.rudbase.com")
    p_dep.add_argument("subdomain", help="Subdomain label (e.g. vault) or FQDN (vault.rudbase.com)")
    p_dep.add_argument("--port", type=int, required=True, help="Local port to route traffic to")
    p_dep.add_argument("--host", default="127.0.0.1", help="Local target host (default: 127.0.0.1)")
    p_dep.add_argument("--scheme", choices=["http", "https"], default="http", help="Local target scheme")
    p_dep.add_argument("--auth", choices=["google", "public"], default="google", help="Auth gate (default: google)")
    p_dep.add_argument("--email", action="append", default=[], help="Allowed Google email (repeatable)")
    p_dep.add_argument("--force", action="store_true", help="Overwrite non-tunnel DNS record if one exists")
    p_dep.add_argument("--dry-run", action="store_true", help="Print planned changes without calling Cloudflare API")

    p_undep = sub.add_parser("undeploy", help="Remove a tunnel route, CNAME, and Access app")
    p_undep.add_argument("subdomain", help="Subdomain label or FQDN to remove")
    p_undep.add_argument("--dry-run", action="store_true", help="Preview without deleting")

    p_sync = sub.add_parser("sync-manifest", help="Sync live *.rudbase.com DNS & Access routes into rudbase/sites.json")
    p_sync.add_argument(
        "--manifest",
        type=Path,
        default=Path.home() / "rudbase" / "sites.json",
        help="Path to rudbase sites.json (default: ~/rudbase/sites.json)",
    )
    p_sync.add_argument("--hide-private", action="store_true", help="Mark newly discovered Access-gated sites hidden: true")
    p_sync.add_argument("--no-prune", action="store_true", help="Keep *.rudbase.com entries whose DNS record was deleted")
    p_sync.add_argument("--host", help="Optional subdomain to apply --name/--desc/--repo metadata to")
    p_sync.add_argument("--name", help="Display name for --host")
    p_sync.add_argument("--desc", help="Short description for --host")
    p_sync.add_argument("--repo", help="GitHub repo URL for --host")
    p_sync.add_argument("--dry-run", action="store_true", help="Preview changes without writing manifest")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = resolve_settings(
        args.env_file,
        {"CF_ZONE_NAME": args.zone, "CF_TUNNEL_NAME": args.tunnel},
    )

    try:
        if args.command == "doctor":
            result = cmd_doctor(settings, args.env_file)
        elif args.command == "bootstrap-tunnel":
            result = cmd_bootstrap_tunnel(settings)
        elif args.command == "list":
            result = cmd_list(settings)
        elif args.command == "deploy":
            result = cmd_deploy(
                settings,
                subdomain=args.subdomain,
                port=args.port,
                host=args.host,
                scheme=args.scheme,
                auth=args.auth,
                emails=args.email,
                force=args.force,
                dry_run=args.dry_run,
            )
        elif args.command == "undeploy":
            result = cmd_undeploy(settings, subdomain=args.subdomain, dry_run=args.dry_run)
        elif args.command == "sync-manifest":
            override = None
            if args.host:
                override = {"hostname": args.host, "name": args.name, "desc": args.desc, "repo": args.repo}
            result = cmd_sync_manifest(
                settings,
                manifest_path=args.manifest,
                hide_private=args.hide_private,
                prune=not args.no_prune,
                dry_run=args.dry_run,
                host_override=override,
            )
        else:
            parser.error(f"unknown command {args.command}")
            return 2
    except DeployError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
