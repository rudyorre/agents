# One-Time Bootstrap: `rudbase.com` on Cloudflare Free DNS + Tunnel + Access

Do this **once** (~5 minutes). After this, you never need Namecheap's UI or
Cloudflare's dashboard again to add or remove `*.rudbase.com` subdomains.

---

## Step 1 — Move `rudbase.com` DNS from Namecheap to Cloudflare Free

1. Sign in to https://dash.cloudflare.com -> **Add a domain** -> `rudbase.com`
   -> select the **Free** plan.
2. **Copy every existing DNS record before changing nameservers:**
   - Open Namecheap -> `rudbase.com` -> **Manage -> Advanced DNS** first, because
     Cloudflare's automatic scanner misses custom subdomains (Vercel, GitHub
     Pages, `_vercel` TXT records).
   - Add every missing `A`, `CNAME`, `TXT`, and `MX` record in Cloudflare.
   - Keep **all** external hosts — apex GitHub Pages `A` records
     (`185.199.108.153`–`185.199.111.153`), `*.github.io` CNAMEs, and Vercel
     CNAMEs (`*.vercel-dns*.com`) — set to **DNS only (gray cloud)** so their
     own edge TLS/DDoS and Let's Encrypt renewals work cleanly. (Only new
     `devbox` Cloudflare Tunnel records get orange-cloud proxied.)
3. Copy the two Cloudflare nameservers (e.g. `*.ns.cloudflare.com`).
4. In Namecheap -> **Domain List** -> `rudbase.com` -> **Manage** ->
   **Nameservers** -> switch **Namecheap BasicDNS** to **Custom DNS** and paste
   both Cloudflare nameservers -> save.
5. Wait a few minutes until `dig +short NS rudbase.com` returns Cloudflare's
   nameservers and Cloudflare shows the zone as **Active**.

---

## Step 2 — Enable Google Sign-In in Cloudflare Zero Trust (Free tier, <= 50 users)

1. Open https://one.dash.cloudflare.com -> complete initial Zero Trust Free
   plan onboarding ($0/mo, hard-capped at 50 users). Under **Settings -> Team
   domain**, rename the random team domain to something clean (e.g.
   `rudbase.cloudflareaccess.com`) **before** setting up Google OAuth.
2. Go to **Integrations -> Identity providers -> Add new identity provider ->
   Google** (signing into Cloudflare itself with Google does **not** configure
   the Zero Trust Google IdP; pick plain **Google** for personal `@gmail.com`
   accounts, not **Google Workspace**).
   - Create a Web Application OAuth Client ID in Google Cloud Console with
     authorized redirect URI
     `https://<team>.cloudflareaccess.com/cdn-cgi/access/callback` (add your
     email under Test users if the consent screen is in Testing mode).
   - Paste Client ID + Secret into Cloudflare, click **Save** and **Test**.

*(Only needs to be configured once across your whole account — every future
`*.rudbase.com` app reuses this single Google IdP automatically.)*

---

## Step 3 — Create one scoped Cloudflare API Token

1. Open https://dash.cloudflare.com/profile/api-tokens -> **Create Token** ->
   **Create Custom Token**.
2. Name it `devbox-rudbase-deploy` and grant these exact minimum permissions
   (in Cloudflare's UI where Read and Write are separate checkboxes, check both
   Read and Write for Edit permissions, and delete any unused User policy card):
   - **Account** -> **Cloudflare Tunnel** -> **Read & Write**
   - **Account** -> **Access: Apps and Policies** -> **Read & Write**
   - **Account** -> **Access: Organizations, Identity Providers, and Groups** -> **Read**
   - **Zone** -> **Zone** -> **Read**
   - **Zone** -> **DNS** -> **Read & Write**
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
