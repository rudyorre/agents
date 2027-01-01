---
name: deploy-rudbase
description: >-
  Publish a local devbox service to a *.rudbase.com subdomain over Cloudflare
  Tunnel with optional Google Sign-In via Cloudflare Access, or bootstrap the
  one-time Namecheap-to-Cloudflare DNS and tunnel setup. Use when the user asks
  to deploy or expose a local port on rudbase.com, put an app at
  <name>.rudbase.com behind Google auth, list/remove rudbase.com routes, or
  bootstrap rudbase.com hosting.
---

# Deploy to `*.rudbase.com`

Expose any local HTTP service on `https://<sub>.rudbase.com` with zero manual
DNS clicking, defaulting to Google Sign-In via Cloudflare Access.

## References & Helper

- [One-time Namecheap + Cloudflare bootstrap guide](references/bootstrap.md)
- [Cloudflare Tunnel, DNS & Access CLI](scripts/rudbase_deploy.py)

## Locating `scripts/rudbase_deploy.py`

Use `SKILL_DIR` (parent directory of this `SKILL.md`), or fall back to
`~/agents/skills/deploy-rudbase/scripts/rudbase_deploy.py`.

## Workflow

### 1. Check readiness first

Run `doctor` before any deploy:

```bash
python3 "$SKILL_DIR/scripts/rudbase_deploy.py" doctor
```

- If `rudbase.com` is still on Namecheap BasicDNS, `CF_API_TOKEN` is missing in
  `~/.config/cf-deploy/env`, the Google IdP isn't enabled, or the tunnel isn't
  running yet, walk the user through the missing steps in
  [references/bootstrap.md](references/bootstrap.md) — never guess credentials
  or bypass access controls. When prompting for `CF_API_TOKEN` via a secret
  input card, wait until the user confirms the token is created and copied so
  the prompt doesn't time out during multi-step dashboard setup.
- Once `CF_API_TOKEN` is saved (`chmod 600 ~/.config/cf-deploy/env`), create
  and start the persistent remotely-managed tunnel service once:

```bash
python3 "$SKILL_DIR/scripts/rudbase_deploy.py" bootstrap-tunnel
```

### 2. Deploy a local service

Default auth is **Google Sign-In** (fail-closed). Only pass `--auth public`
when the user explicitly wants an unauthenticated public site.

```bash
python3 "$SKILL_DIR/scripts/rudbase_deploy.py" deploy <sub-or-fqdn> \
  --port <local-port> \
  --auth google \
  --email <allowed-email>
```

What `deploy` does via Cloudflare API v4 (idempotent, zero tunnel restart):
1. Refuses bare apex `rudbase.com` and non-tunnel DNS records (e.g., GitHub
   Pages `A`/`CNAME`) so existing sites are never overwritten.
2. Upserts `<sub>.rudbase.com -> http://127.0.0.1:<port>` into the
   remotely-managed tunnel ingress config.
3. Upserts a proxied `CNAME` `<sub>.rudbase.com -> <tunnel-id>.cfargotunnel.com`.
4. With `--auth google`, creates/updates a Cloudflare Access Self-Hosted App
   using the account's Google IdP + an Allow policy for `--email`, and prints
   `TEAM_DOMAIN` and `AUD`.

Warn the user not to browse to a brand-new `<sub>.rudbase.com` URL before
`deploy` completes — visiting early caches `NXDOMAIN` for Cloudflare's `1800s`
SOA TTL (especially painful on managed browsers with locked DNS settings).

### 3. Wire app-level JWT verification (recommended for private apps)

If the app itself supports Cloudflare Access JWT verification (e.g.,
`glowink`), configure its env with the printed `TEAM_DOMAIN` and `AUD`, bind
the app to `127.0.0.1:<port>` (removing any Tailnet-only no-auth flag), and
restart its systemd user unit.

### 4. Sync the `rudbase.com` switchboard manifest

After `deploy` or `undeploy`, update `sites.json` in `rudyorre/rudbase` (on a
branch + PR) so the switchboard directory reflects live DNS & Access state
while preserving curated descriptions and non-`rudbase.com` entries:

```bash
python3 "$SKILL_DIR/scripts/rudbase_deploy.py" sync-manifest \
  --manifest ~/rudbase/sites.json \
  --host <sub> --name "<App Name>" --desc "<One-line description>"
```

Pass `--hide-private` if the user wants newly discovered Access-gated routes
marked `"hidden": true`.

### 5. Inspect or remove routes

```bash
python3 "$SKILL_DIR/scripts/rudbase_deploy.py" list
python3 "$SKILL_DIR/scripts/rudbase_deploy.py" undeploy <sub-or-fqdn>
```

Confirm with the user before running `undeploy`.

### Naming tip (Google Safe Browsing)

Avoid naming new Access-gated subdomains `vault.*` / `login.*` if you want to
avoid Google Safe Browsing false-positive phishing warnings on brand-new
login-redirecting subdomains (prefer app names like `glowink.rudbase.com`, or
verify `rudbase.com` in Google Search Console to clear false positives).

## Verify

- Confirm `deploy` printed `url`, `tunnel_id`, and (for `--auth google`)
  `team_domain` and `aud`.
- Probe externally:
  - Google-gated: `curl -sI https://<sub>.rudbase.com` returns `302` redirect
    to `https://<team>.cloudflareaccess.com/...` (never `200` unauthenticated).
  - Public: `curl -sI https://<sub>.rudbase.com` returns `200` (or expected
    app status).
