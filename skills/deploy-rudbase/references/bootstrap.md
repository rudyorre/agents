# One-Time Bootstrap: `rudbase.com` on Cloudflare Free DNS + Tunnel + Access

Do this **once** (~5 minutes). After this, you never need Namecheap's UI or
Cloudflare's dashboard again to add or remove `*.rudbase.com` subdomains.

---

## Step 1 — Move `rudbase.com` DNS from Namecheap to Cloudflare Free

1. Sign in to https://dash.cloudflare.com -> **Add a domain** -> `rudbase.com`
   -> select the **Free** plan.
2. Review the auto-imported DNS records:
   - Keep the apex `rudbase.com` GitHub Pages `A` records
     (`185.199.108.153`–`185.199.111.153`) and any existing GitHub Pages
     `CNAME` subdomains (`*.github.io`) set to **DNS only (gray cloud)** so
     GitHub Pages TLS keeps working untouched.
3. Copy the two Cloudflare nameservers (e.g. `*.ns.cloudflare.com`).
4. In Namecheap -> **Domain List** -> `rudbase.com` -> **Manage** ->
   **Nameservers** -> switch **Namecheap BasicDNS** to **Custom DNS** and paste
   both Cloudflare nameservers -> save.
5. Wait a few minutes until `dig +short NS rudbase.com` returns Cloudflare's
   nameservers and Cloudflare shows the zone as **Active**.

---

## Step 2 — Enable Google Sign-In in Cloudflare Zero Trust (Free tier, <= 50 users)

1. Open https://one.dash.cloudflare.com -> complete initial Zero Trust Free
   plan onboarding (pick a team name like `rudbase`, giving team domain
   `<team>.cloudflareaccess.com`; $0/mo, no charge for <= 50 users).
2. Go to **Settings -> Authentication -> Login methods -> Add new -> Google**.
   - Cloudflare's built-in **Google** OAuth setup prompts for a Google Cloud
     OAuth Client ID & Secret (follow the short inline guide shown right next
     to the form: authorized redirect URI is
     `https://<team>.cloudflareaccess.com/cdn-cgi/access/callback`).
   - Save and click **Test** to confirm Google Sign-In succeeds.

*(Only needs to be configured once across your whole account — every future
`*.rudbase.com` app reuses this single Google IdP automatically.)*

---

## Step 3 — Create one scoped Cloudflare API Token

1. Open https://dash.cloudflare.com/profile/api-tokens -> **Create Token** ->
   **Create Custom Token**.
2. Name it `devbox-rudbase-deploy` and grant these exact minimum permissions:
   - **Account** -> **Cloudflare Tunnel** -> **Edit**
   - **Account** -> **Access: Apps and Policies** -> **Edit**
   - **Account** -> **Access: Organizations, Identity Providers, and Groups** -> **Read**
   - **Zone** -> **Zone** -> **Read**
   - **Zone** -> **DNS** -> **Edit**
3. Under **Zone Resources**, scope to: **Include -> Specific zone -> `rudbase.com`**.
4. Create token and save it locally with `0600` permissions (never commit it):

```bash
mkdir -p ~/.config/cf-deploy
umask 077
cat > ~/.config/cf-deploy/env <<'EOF'
CF_API_TOKEN=<paste-token-here>
CF_ZONE_NAME=rudbase.com
CF_TUNNEL_NAME=devbox
CF_DEFAULT_EMAIL=you@gmail.com
EOF
chmod 600 ~/.config/cf-deploy/env
```

`CF_ACCOUNT_ID` and `CF_ZONE_ID` are discovered automatically from
`CF_ZONE_NAME` via the Cloudflare API (you can set them explicitly in `env` to
override).

---

## Step 4 — Create & start the persistent `cloudflared` tunnel service

Run:

```bash
python3 "$SKILL_DIR/scripts/rudbase_deploy.py" doctor
python3 "$SKILL_DIR/scripts/rudbase_deploy.py" bootstrap-tunnel
```

`bootstrap-tunnel` idempotently creates the remotely-managed Cloudflare Tunnel
(`devbox`), stores its connector token in `~/.config/cf-deploy/tunnel.env`
(`chmod 600`, read via `TUNNEL_TOKEN` env var so it never appears in `ps`), and
installs/starts `~/.config/systemd/user/cloudflared-rudbase.service`.

After Step 4 succeeds, any future app deploy is one command:

```bash
python3 "$SKILL_DIR/scripts/rudbase_deploy.py" deploy vault --port 8087 --auth google
```
