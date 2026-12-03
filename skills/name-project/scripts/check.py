#!/usr/bin/env python3
"""Deterministic project-naming collision checker (Python 3 stdlib only).

Checks project name candidates and optional CLI aliases in priority order:
  1. GitHub namespace & overtakeability (GraphQL with `gh`/token, tokenless REST fallback)
  2. CLI binary & Homebrew collisions ($PATH, shell builtins, POSIX/coreutils, Brew, dev CLIs)
  3. Contextual package registries (crates.io, Go modules, PyPI, npm, Homebrew)
  4. Opt-in domain availability (direct IANA/Identity Digital RDAP + TCP:43 WHOIS fallback)

Usage:
  check.py [--json] [--owner LOGIN] [--surface cli|web|lib|skill|hybrid]
           [--aliases a,b] [--registries crates,go,pypi,npm,brew]
           [--domains com,dev,sh,io,app] [--no-github] [--no-brew]
           [--no-cache] [--wait-rate-limit] [--stdin] [--deep]
           <cand[:alias1,alias2] ...>
  check.py deep [options] <finalist[:alias1,alias2] ...>
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import gzip
import hashlib
import html.parser
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1"
USER_AGENT = "name-project-check/0.1 (https://github.com/rudyorre/agents)"
STALE_DAYS = 730
BREW_CACHE_TTL_SEC = 86400
REMOTE_CACHE_TTL_SEC = 900
WHOIS_TIMEOUT_SEC = 3.0
HTTP_TIMEOUT_SEC = 12.0

VALID_SURFACES = ("cli", "web", "lib", "skill", "hybrid")
VALID_REGISTRIES = ("crates", "go", "pypi", "npm", "brew")

# GitHub top-level paths that return HTTP 200/302 on HEAD even though no user/org owns them.
GITHUB_RESERVED_ROUTES = frozenset({
    "about", "account", "apps", "blog", "business", "careers", "codespaces",
    "collections", "contact", "copilot", "customer-stories", "customers",
    "dashboard", "education", "enterprise", "events", "explore", "features",
    "fluidicon.png", "gist", "git-guides", "github-copilot", "import",
    "issues", "join", "login", "logout", "marketplace", "mobile", "new",
    "nonprofit", "notifications", "open-source", "organizations", "orgs",
    "password_reset", "pricing", "pulls", "readme", "resources", "search",
    "security", "sessions", "settings", "shop", "signin", "signup",
    "site", "solutions", "sponsors", "stars", "status", "team", "teams",
    "topics", "tos", "trending", "users", "watching", "why-github",
})

# Union of POSIX special/regular builtins + bash (compgen -b/-k) + common zsh builtins.
SHELL_BUILTINS = frozenset({
    "!", ".", ":", "[", "[[", "]]", "alias", "autoload", "bg", "bind", "bindkey",
    "break", "builtin", "bye", "caller", "cap", "case", "cd", "chdir", "clone",
    "command", "comparguments", "compcall", "compctl", "compdef", "compdescribe",
    "compfiles", "compgen", "compgroups", "complete", "compopt", "compquote",
    "comptags", "comptry", "compvalues", "continue", "coproc", "declare",
    "dirs", "disable", "disown", "do", "done", "echo", "echotc", "echoti",
    "elif", "else", "emulate", "enable", "end", "esac", "eval", "exec", "exit",
    "export", "false", "fc", "fg", "fi", "float", "for", "foreach", "function",
    "functions", "getcap", "getln", "getopts", "hash", "help", "history", "if",
    "in", "integer", "jobs", "kill", "let", "limit", "local", "log", "logout",
    "mapfile", "noglob", "popd", "print", "printf", "pushd", "pushln", "pwd",
    "r", "read", "readarray", "readonly", "rehash", "repeat", "return", "sched",
    "select", "set", "setcap", "setopt", "shift", "shopt", "source", "stat",
    "suspend", "test", "then", "time", "times", "trap", "true", "ttyctl",
    "type", "typeset", "ulimit", "umask", "unalias", "unfunction", "unhash",
    "unlimit", "unset", "unsetopt", "until", "vared", "wait", "whence",
    "where", "which", "while", "zcompile", "zformat", "zftp", "zle",
    "zmodload", "zparseopts", "zprof", "zpty", "zregexparse", "zsocket",
    "zstyle", "ztcp", "{", "}",
})

# Cross-OS POSIX.1 + GNU/BSD coreutils + standard Linux/macOS base commands.
POSIX_AND_COREUTILS = frozenset({
    "ar", "arch", "arp", "as", "at", "awk", "base32", "base64", "basename",
    "bc", "bison", "bzip2", "caffeinate", "cal", "cat", "chflags", "chgrp",
    "chmod", "chown", "chroot", "cksum", "clear", "cmp", "col", "colrm",
    "column", "comm", "compress", "cp", "cpio", "crontab", "csplit", "ctags",
    "cu", "cut", "dash", "date", "dd", "defaults", "df", "diff", "diff3",
    "dig", "dir", "dircolors", "dirname", "diskutil", "dmesg", "dnf", "dns-sd",
    "domainname", "dpkg", "du", "ed", "egrep", "env", "eqn", "ex", "expand",
    "expr", "factor", "false", "fgrep", "file", "find", "fmt", "fold",
    "free", "fsck", "ftp", "fuser", "gawk", "gdb", "gencat", "getconf",
    "getent", "getopt", "groups", "gunzip", "gzip", "halt", "hd", "hdiutil",
    "head", "hexdump", "host", "hostname", "iconv", "id", "ifconfig", "info",
    "install", "ionice", "ip", "ipcrm", "ipcs", "join", "journalctl", "kill",
    "killall", "last", "launchctl", "ld", "ldd", "less", "lex", "link", "ln",
    "locale", "localedef", "locate", "logger", "login", "logname", "look",
    "lp", "lpr", "ls", "lsblk", "lscpu", "lsof", "lzma", "m4", "mail", "mailx",
    "make", "man", "md5", "md5sum", "mdfind", "mdls", "mesg", "mkdir",
    "mkfifo", "mknod", "mktemp", "more", "mount", "mt", "mtr", "mv", "nc",
    "netstat", "networksetup", "newgrp", "nice", "nl", "nm", "nohup", "nproc",
    "nslookup", "numfmt", "objdump", "od", "open", "osascript", "pacman",
    "passwd", "paste", "patch", "pathchk", "pax", "pbcopy", "pbpaste",
    "pgrep", "pic", "ping", "pkgutil", "pkill", "plutil", "pmset", "pr",
    "printenv", "printf", "ps", "ptx", "pwd", "ranlib", "readelf", "readlink",
    "realpath", "reboot", "renice", "reset", "rev", "rm", "rmdir", "route",
    "rpm", "rsync", "say", "scp", "screencapture", "script", "scutil", "sdiff",
    "sed", "seq", "sftp", "sh", "sha1sum", "sha256sum", "sha512sum", "shasum",
    "shred", "shuf", "shutdown", "sips", "size", "sleep", "sort", "split",
    "ss", "ssh", "stat", "strace", "strings", "strip", "stty", "su", "sudo",
    "sum", "sw_vers", "sync", "systemctl", "tac", "tail", "tar", "tee",
    "telnet", "test", "tic", "time", "timeout", "top", "touch", "tput", "tr",
    "traceroute", "true", "truncate", "tsort", "tty", "ulimit", "umount",
    "uname", "uncompress", "unexpand", "uniq", "unlink", "unzip", "uptime",
    "users", "uucp", "uudecode", "uuencode", "vi", "vmstat", "w", "wall",
    "watch", "wc", "who", "whoami", "whois", "write", "xargs", "xcode-select",
    "xcodebuild", "xgettext", "xxd", "xz", "yacc", "yes", "zcat", "zdiff",
    "zgrep", "zip", "zsh",
})

# Popular dev CLIs whose binary names differ from Homebrew formula names or sit outside Brew.
KNOWN_DEV_CLIS = frozenset({
    "ack", "ag", "agy", "air", "ansible", "aria2c", "asdf", "atuin", "aws",
    "az", "bat", "bison", "black", "btm", "btop", "bun", "bunx", "caddy",
    "cargo", "cc", "chezmoi", "clang", "claude", "cmake", "code", "codex",
    "conda", "convert", "ctags", "curl", "curlie", "cursor", "delta", "deno",
    "direnv", "docker", "dog", "doggo", "duf", "dust", "emacs", "esbuild",
    "exa", "eza", "fd", "fdfind", "ffmpeg", "ffprobe", "fly", "flyctl", "fx",
    "fzf", "gcc", "gcloud", "gh", "git", "glab", "glow", "go", "gofmt",
    "gopls", "gpg", "gradle", "gron", "gum", "helm", "hg", "htop", "http",
    "https", "hub", "hugo", "hx", "hyperfine", "ipython", "jj", "jq", "just",
    "k3s", "k9s", "kind", "kubectl", "kubectx", "kubens", "lazygit", "llm",
    "lsd", "lua", "luajit", "magick", "mamba", "mise", "mkcert", "mongosh",
    "mosh", "mypy", "mysql", "nano", "neofetch", "nginx", "ngrok", "ninja",
    "nix", "node", "npm", "npx", "nu", "nvim", "ollama", "openssl", "packer",
    "pandoc", "pdm", "perl", "pgcli", "php", "pip", "pip3", "pipenv", "pipx",
    "pkg-config", "pnpm", "podman", "poetry", "procs", "psql", "pulumi",
    "pyenv", "pytest", "python", "python3", "rbenv", "redis-cli", "rg",
    "ripgrep", "rtx", "ruby", "ruff", "rustc", "rustup", "scc", "screen",
    "sd", "shellcheck", "sk", "socat", "sops", "sqlite3", "starship", "stow",
    "svn", "tailscale", "task", "tcc", "tealdeer", "terraform", "tldr",
    "tmux", "tofu", "tokei", "trivy", "ty", "uv", "uvx", "vagrant", "vault",
    "vercel", "vhs", "vim", "watchexec", "webpack", "wget", "wrangler", "xh",
    "yarn", "yazi", "yq", "z", "zellij", "zig", "zoxide",
})

# Direct authoritative RDAP endpoints (avoids rdap.org's broken .io/.sh responses & shared limits).
DIRECT_RDAP_SERVERS: dict[str, str] = {
    "com": "https://rdap.verisign.com/com/v1/domain/",
    "net": "https://rdap.verisign.com/net/v1/domain/",
    "org": "https://rdap.publicinterestregistry.org/rdap/domain/",
    "dev": "https://pubapi.registry.google/rdap/domain/",
    "app": "https://pubapi.registry.google/rdap/domain/",
    "xyz": "https://rdap.centralnic.com/xyz/domain/",
    # Identity Digital gTLDs + verified non-bootstrap ccTLDs (strictly restricted to these):
    "ai": "https://rdap.identitydigital.services/rdap/domain/",
    "io": "https://rdap.identitydigital.services/rdap/domain/",
    "sh": "https://rdap.identitydigital.services/rdap/domain/",
    "me": "https://rdap.identitydigital.services/rdap/domain/",
    "tools": "https://rdap.identitydigital.services/rdap/domain/",
}

DIRECT_WHOIS_SERVERS: dict[str, str] = {
    "co": "whois.registry.co",
    "io": "whois.nic.io",
    "sh": "whois.nic.sh",
    "me": "whois.nic.me",
}


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


def get_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "name-project"


def _read_cache(cache_dir: Path, key: str, ttl_sec: int, no_cache: bool) -> Any | None:
    if no_cache:
        return None
    path = cache_dir / f"{key}.json"
    try:
        st = path.stat()
        if (time.time() - st.st_mtime) > ttl_sec:
            return None
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _write_cache(cache_dir: Path, key: str, value: Any) -> None:
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cache_dir / f"{key}.{os.getpid()}.tmp"
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(value, fh)
        os.replace(tmp, cache_dir / f"{key}.json")
    except OSError:
        pass


def _cache_key(prefix: str, *parts: Any) -> str:
    raw = json.dumps(parts, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"{prefix}_{hashlib.sha256(raw).hexdigest()[:24]}"


def http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: float = HTTP_TIMEOUT_SEC,
    retries: int = 1,
    follow_redirects: bool = True,
) -> tuple[int, dict[str, str], bytes, str]:
    """Perform an HTTP request returning (status, lowercased_headers, body, final_url)."""
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)

    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            opener = urllib.request.urlopen if follow_redirects else _NO_REDIRECT_OPENER.open
            with opener(req, timeout=timeout) as resp:  # type: ignore[arg-type]
                body = resp.read()
                if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                    body = gzip.decompress(body)
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return int(resp.status), hdrs, body, resp.geturl()
        except urllib.error.HTTPError as exc:
            body = exc.read() if exc.fp else b""
            hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
            if hdrs.get("content-encoding", "").lower() == "gzip" and body:
                try:
                    body = gzip.decompress(body)
                except OSError:
                    pass
            code = int(exc.code)
            if code in (429, 502, 503, 504) and attempt < retries:
                time.sleep(0.4 * (attempt + 1))
                continue
            return code, hdrs, body, exc.geturl() or url
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(0.35 * (attempt + 1))
                continue
            raise exc
    raise last_exc or RuntimeError("HTTP request failed")


def resolve_github_token() -> str | None:
    for env_key in ("GH_TOKEN", "GITHUB_TOKEN"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val
    gh_bin = shutil.which("gh")
    if not gh_bin:
        return None
    try:
        out = subprocess.check_output(
            [gh_bin, "auth", "token"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
        return out or None
    except (OSError, subprocess.SubprocessError):
        return None


def resolve_default_owner(token: str | None) -> str | None:
    if token:
        try:
            payload = json.dumps({"query": "query { viewer { login } }"}).encode("utf-8")
            st, _, body, _ = http_request(
                "https://api.github.com/graphql",
                method="POST",
                data=payload,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                timeout=8.0,
            )
            if st == 200:
                data = json.loads(body.decode("utf-8"))
                login = ((data.get("data") or {}).get("viewer") or {}).get("login")
                if login:
                    return str(login)
        except Exception:
            pass
    git_bin = shutil.which("git")
    if git_bin:
        try:
            out = subprocess.check_output(
                [git_bin, "config", "github.user"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2,
            ).strip()
            if out:
                return out
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def parse_iso_days_ago(iso_ts: str | None, now: dt.datetime | None = None) -> int | None:
    if not iso_ts:
        return None
    try:
        ref = now or dt.datetime.now(dt.timezone.utc)
        cleaned = iso_ts.replace("Z", "+00:00")
        parsed = dt.datetime.fromisoformat(cleaned)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return max(0, (ref - parsed).days)
    except ValueError:
        return None


def compute_github_tier(
    *,
    owned_by_user: bool,
    owner_handle: dict[str, Any],
    exact_matches: list[dict[str, Any]],
    truncated: bool,
    error: str | None,
    now: dt.datetime | None = None,
) -> tuple[str, int, bool]:
    """Apply deterministic GitHub overtakeability tier rules.

    Returns (tier, max_stars_nonfork, all_stale_nonfork).
    """
    nonfork = [m for m in exact_matches if not m.get("fork") and not m.get("owned_by_user")]
    max_stars = max((int(m.get("stars") or 0) for m in nonfork), default=0)
    stale_flags = []
    for m in nonfork:
        days = parse_iso_days_ago(m.get("pushed_at"), now=now)
        stale_flags.append(days is not None and days > STALE_DAYS)
    all_stale = bool(nonfork) and all(stale_flags)

    if owned_by_user:
        return "OWNED", max_stars, all_stale
    if error:
        return "UNVERIFIED", max_stars, all_stale
    if max_stars > 500:
        return "RED", max_stars, all_stale

    has_active_mid = any(
        int(m.get("stars") or 0) > 10 and not (
            (d := parse_iso_days_ago(m.get("pushed_at"), now=now)) is not None and d > STALE_DAYS
        )
        for m in nonfork
    )
    is_org_handle = owner_handle.get("taken") and owner_handle.get("type") == "Organization"
    if max_stars > 50 or has_active_mid or is_org_handle or truncated:
        return "YELLOW", max_stars, all_stale

    return "GREEN", max_stars, all_stale


def _gql_post(token: str, query: str, timeout: float = 20.0) -> dict[str, Any]:
    payload = json.dumps({"query": query}).encode("utf-8")
    st, _, body, _ = http_request(
        "https://api.github.com/graphql",
        method="POST",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        timeout=timeout,
        retries=1,
    )
    if st != 200:
        raise RuntimeError(f"GitHub GraphQL HTTP {st}: {body[:200].decode('utf-8', 'replace')}")
    data = json.loads(body.decode("utf-8"))
    if data.get("errors") and not data.get("data"):
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors'][:2]}")
    return data


def _sanitize_gql_str(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"')


def fetch_own_repos_graphql(
    token: str,
    owner: str | None,
    cache_dir: Path,
    no_cache: bool,
) -> tuple[str | None, dict[str, dict[str, Any]]]:
    """Fetch all repos owned by `owner` (public + private if viewer) via paginated GraphQL."""
    ck = _cache_key("gh_own_repos", owner or "__viewer__")
    cached = _read_cache(cache_dir, ck, REMOTE_CACHE_TTL_SEC, no_cache)
    if cached is not None:
        return cached["owner"], cached["repos"]

    # Probe viewer login first to decide whether to use `viewer` (sees private repos) or `repositoryOwner`.
    viewer_login: str | None = None
    try:
        v_res = _gql_post(token, "query { viewer { login } }", timeout=8.0)
        viewer_login = ((v_res.get("data") or {}).get("viewer") or {}).get("login")
    except Exception:
        viewer_login = None

    effective_owner = owner or viewer_login
    if not effective_owner:
        return None, {}

    use_viewer = viewer_login is not None and effective_owner.lower() == viewer_login.lower()
    repos: dict[str, dict[str, Any]] = {}
    cursor: str | None = None

    while True:
        after_clause = f', after: "{_sanitize_gql_str(cursor)}"' if cursor else ""
        if use_viewer:
            q = (
                "query { viewer { repositories(first: 100, ownerAffiliations: OWNER"
                f"{after_clause}) {{ pageInfo {{ hasNextPage endCursor }} "
                "nodes { name isPrivate isArchived stargazerCount } } } }"
            )
            res = _gql_post(token, q, timeout=12.0)
            conn = ((res.get("data") or {}).get("viewer") or {}).get("repositories") or {}
        else:
            q = (
                f'query {{ repositoryOwner(login: "{_sanitize_gql_str(effective_owner)}") {{ '
                f"repositories(first: 100, ownerAffiliations: OWNER{after_clause}) {{ "
                "pageInfo { hasNextPage endCursor } "
                "nodes { name isPrivate isArchived stargazerCount } } } }"
            )
            res = _gql_post(token, q, timeout=12.0)
            conn = ((res.get("data") or {}).get("repositoryOwner") or {}).get("repositories") or {}

        for node in conn.get("nodes") or []:
            if node and node.get("name"):
                repos[node["name"].lower()] = {
                    "name": node["name"],
                    "is_private": bool(node.get("isPrivate")),
                    "archived": bool(node.get("isArchived")),
                    "stars": int(node.get("stargazerCount") or 0),
                }
        pi = conn.get("pageInfo") or {}
        if not pi.get("hasNextPage") or not pi.get("endCursor"):
            break
        cursor = str(pi["endCursor"])

    _write_cache(cache_dir, ck, {"owner": effective_owner, "repos": repos})
    return effective_owner, repos


def _normalize_gql_repo(node: dict[str, Any], owner_login: str | None) -> dict[str, Any]:
    full_name = str(node.get("nameWithOwner") or "")
    repo_owner = full_name.split("/", 1)[0] if "/" in full_name else ""
    owned = bool(owner_login and repo_owner.lower() == owner_login.lower())
    lang_obj = node.get("primaryLanguage") or {}
    owner_obj = node.get("owner") or {}
    return {
        "full_name": full_name,
        "name": str(node.get("name") or ""),
        "stars": int(node.get("stargazerCount") or 0),
        "fork": bool(node.get("isFork")),
        "archived": bool(node.get("isArchived")),
        "is_private": bool(node.get("isPrivate")),
        "pushed_at": node.get("pushedAt"),
        "language": lang_obj.get("name") if isinstance(lang_obj, dict) else None,
        "description": node.get("description"),
        "owner_type": owner_obj.get("__typename") if isinstance(owner_obj, dict) else None,
        "owned_by_user": owned,
    }


def _build_gql_batch_query(cands: list[str], first_n: int) -> str:
    parts = []
    for idx, c in enumerate(cands):
        sc = _sanitize_gql_str(c)
        parts.append(
            f'  s{idx}: search(query: "{sc} in:name", type: REPOSITORY, first: {first_n}) {{\n'
            "    repositoryCount\n"
            "    nodes { ... on Repository { nameWithOwner name stargazerCount isFork isArchived isPrivate pushedAt } }\n"
            "  }\n"
            f'  u{idx}: repositoryOwner(login: "{sc}") {{ login __typename }}'
        )
    return "query {\n" + "\n".join(parts) + "\n}"


def _run_gql_batch_with_split(token: str, cands: list[str], first_n: int) -> dict[str, dict[str, Any]]:
    """Run a GraphQL search batch, auto-splitting on 502/504 backend timeouts."""
    if not cands:
        return {}
    try:
        res = _gql_post(token, _build_gql_batch_query(cands, first_n), timeout=20.0)
        data = res.get("data") or {}
        out: dict[str, dict[str, Any]] = {}
        for idx, c in enumerate(cands):
            s = data.get(f"s{idx}") or {}
            u = data.get(f"u{idx}")
            out[c] = {
                "total_search_hits": int(s.get("repositoryCount") or 0),
                "nodes": [n for n in (s.get("nodes") or []) if n],
                "owner_node": u,
            }
        return out
    except RuntimeError as exc:
        msg = str(exc)
        if len(cands) > 1 and ("HTTP 502" in msg or "HTTP 504" in msg or "timed out" in msg.lower()):
            mid = len(cands) // 2
            merged = _run_gql_batch_with_split(token, cands[:mid], first_n)
            merged.update(_run_gql_batch_with_split(token, cands[mid:], first_n))
            return merged
        raise


def _check_github_deep_gql(
    token: str,
    cand: str,
    owner_login: str | None,
    own_repos: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    sc = _sanitize_gql_str(cand)
    fields = (
        "nameWithOwner name stargazerCount isFork isArchived isPrivate pushedAt "
        "description primaryLanguage { name } owner { login __typename }"
    )
    q = (
        "query {\n"
        f'  bm: search(query: "{sc} in:name", type: REPOSITORY, first: 50) {{ repositoryCount nodes {{ ... on Repository {{ {fields} }} }} }}\n'
        f'  st: search(query: "{sc} in:name sort:stars-desc", type: REPOSITORY, first: 50) {{ repositoryCount nodes {{ ... on Repository {{ {fields} }} }} }}\n'
        f'  fk: search(query: "{sc} in:name fork:true", type: REPOSITORY, first: 25) {{ repositoryCount nodes {{ ... on Repository {{ {fields} }} }} }}\n'
        f'  u: repositoryOwner(login: "{sc}") {{ login __typename }}\n'
        "}"
    )
    try:
        res = _gql_post(token, q, timeout=22.0)
        data = res.get("data") or {}
    except RuntimeError as exc:
        # Fallback if combined query times out: run passes individually.
        if "HTTP 502" in str(exc) or "HTTP 504" in str(exc):
            data = {}
            for alias, qs, fn in (
                ("bm", f"{sc} in:name", 50),
                ("st", f"{sc} in:name sort:stars-desc", 50),
                ("fk", f"{sc} in:name fork:true", 25),
            ):
                pq = f'query {{ {alias}: search(query: "{qs}", type: REPOSITORY, first: {fn}) {{ repositoryCount nodes {{ ... on Repository {{ {fields} }} }} }} }}'
                data.update((_gql_post(token, pq, timeout=20.0).get("data") or {}))
            uq = f'query {{ u: repositoryOwner(login: "{sc}") {{ login __typename }} }}'
            data.update((_gql_post(token, uq, timeout=10.0).get("data") or {}))
        else:
            raise

    bm = data.get("bm") or {}
    st = data.get("st") or {}
    fk = data.get("fk") or {}
    u = data.get("u")

    st_nodes = [n for n in (st.get("nodes") or []) if n]
    page_min_stars: int | None = None
    if len(st_nodes) >= 50:
        page_min_stars = int(st_nodes[-1].get("stargazerCount") or 0)

    dedup: dict[str, dict[str, Any]] = {}
    for group in (bm.get("nodes") or [], st_nodes, fk.get("nodes") or []):
        for node in group:
            if not node or not node.get("name"):
                continue
            if node["name"].lower() != cand.lower():
                continue
            norm = _normalize_gql_repo(node, owner_login)
            dedup[norm["full_name"].lower()] = norm

    total_hits = int(bm.get("repositoryCount") or 0)
    nonfork_hits = [m for m in dedup.values() if not m["fork"]]

    # Truncation retry when >100 hits & 0 exact non-fork hits & stars floor > 10.
    if not nonfork_hits and total_hits > 100 and page_min_stars and page_min_stars > 10:
        rq = (
            f'query {{ retry: search(query: "{sc} in:name stars:10..{page_min_stars} sort:stars-desc", '
            f'type: REPOSITORY, first: 25) {{ nodes {{ ... on Repository {{ {fields} }} }} }} }}'
        )
        try:
            r_data = (_gql_post(token, rq, timeout=15.0).get("data") or {}).get("retry") or {}
            for node in r_data.get("nodes") or []:
                if node and node.get("name", "").lower() == cand.lower():
                    norm = _normalize_gql_repo(node, owner_login)
                    dedup[norm["full_name"].lower()] = norm
        except Exception:
            pass

    exact_sorted = sorted(
        dedup.values(),
        key=lambda m: (bool(m["fork"]), -int(m["stars"])),
    )
    own_entry = own_repos.get(cand.lower())
    owned_by_user = own_entry is not None
    owned_is_private = bool(own_entry.get("is_private")) if own_entry else False
    owner_handle = {
        "login": u.get("login") if u else None,
        "type": u.get("__typename") if u else None,
        "taken": u is not None,
    }
    truncated = total_hits > 100 and len([m for m in exact_sorted if not m["fork"]]) == 0
    tier, max_stars, all_stale = compute_github_tier(
        owned_by_user=owned_by_user,
        owner_handle=owner_handle,
        exact_matches=exact_sorted,
        truncated=truncated,
        error=None,
    )
    return {
        "tier": tier,
        "owned_by_user": owned_by_user,
        "owned_is_private": owned_is_private,
        "owner_handle": owner_handle,
        "total_search_hits": total_hits,
        "exact_count": len([m for m in exact_sorted if not m["fork"]]),
        "exact_fork_count": len([m for m in exact_sorted if m["fork"]]),
        "max_stars": max_stars,
        "all_stale": all_stale,
        "page_min_stars": page_min_stars,
        "truncated": truncated,
        "exact_matches": exact_sorted[:10],
        "forks_checked": True,
        "error": None,
    }


def _head_github_path(path: str) -> tuple[bool, str | None, str | None]:
    """Check github.com/<path> without API quota, catching rename redirects.

    Returns (exists_exact, redirect_target, error).
    """
    url = f"https://github.com/{urllib.parse.quote(path, safe='/')}"
    try:
        st, hdrs, _, _ = http_request(url, method="HEAD", timeout=8.0, retries=1, follow_redirects=False)
        if st == 200:
            return True, None, None
        if st in (301, 302, 307, 308):
            loc = hdrs.get("location", "")
            parsed = urllib.parse.urlparse(loc)
            target_path = parsed.path.lstrip("/")
            if target_path.lower().startswith("login"):
                return False, loc, None
            if target_path.lower() != path.lower():
                return False, loc, None
            return True, loc, None
        if st == 404:
            return False, None, None
        return False, None, f"HEAD status {st}"
    except Exception as exc:
        return False, None, str(exc)


def _rest_search_github(q: str, per_page: int = 100) -> tuple[int, list[dict[str, Any]], dict[str, int], str | None]:
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": q, "per_page": per_page}
    )
    st, hdrs, body, _ = http_request(
        url,
        headers={"Accept": "application/vnd.github+json"},
        timeout=12.0,
        retries=0,
    )
    rl = {
        "remaining": int(hdrs.get("x-ratelimit-remaining", "0") or 0),
        "reset": int(hdrs.get("x-ratelimit-reset", "0") or 0),
    }
    if st == 200:
        data = json.loads(body.decode("utf-8"))
        return int(data.get("total_count") or 0), list(data.get("items") or []), rl, None
    if st in (403, 429):
        return 0, [], rl, f"rate_limited (reset={rl['reset']})"
    return 0, [], rl, f"HTTP {st}"


def _normalize_rest_repo(item: dict[str, Any], owner_login: str | None) -> dict[str, Any]:
    full_name = str(item.get("full_name") or "")
    repo_owner = full_name.split("/", 1)[0] if "/" in full_name else ""
    owner_obj = item.get("owner") or {}
    return {
        "full_name": full_name,
        "name": str(item.get("name") or ""),
        "stars": int(item.get("stargazers_count") or 0),
        "fork": bool(item.get("fork")),
        "archived": bool(item.get("archived")),
        "is_private": bool(item.get("private")),
        "pushed_at": item.get("pushed_at"),
        "language": item.get("language"),
        "description": item.get("description"),
        "owner_type": owner_obj.get("type") if isinstance(owner_obj, dict) else None,
        "owned_by_user": bool(owner_login and repo_owner.lower() == owner_login.lower()),
    }


def check_github_candidates(
    candidates: list[str],
    *,
    mode: str,
    owner: str | None,
    token: str | None,
    wait_rate_limit: bool,
    cache_dir: Path,
    no_cache: bool,
) -> tuple[str | None, str, dict[str, dict[str, Any]]]:
    """Check GitHub namespace/overtakeability for all candidates.

    Returns (resolved_owner, auth_mode, {cand: github_result}).
    """
    results: dict[str, dict[str, Any]] = {}
    uncached: list[str] = []

    for c in candidates:
        ck = _cache_key("gh_cand", mode, owner or "", c.lower(), bool(token))
        cached = _read_cache(cache_dir, ck, REMOTE_CACHE_TTL_SEC, no_cache)
        if cached is not None:
            results[c] = cached
        else:
            uncached.append(c)

    if not uncached:
        return owner, ("graphql" if token else "unauthenticated"), results

    if token:
        resolved_owner, own_repos = fetch_own_repos_graphql(token, owner, cache_dir, no_cache)
        if mode == "deep":
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(3, len(uncached))) as ex:
                futs = {
                    ex.submit(_check_github_deep_gql, token, c, resolved_owner, own_repos): c
                    for c in uncached
                }
                for fut in concurrent.futures.as_completed(futs):
                    c = futs[fut]
                    try:
                        res = fut.result()
                    except Exception as exc:
                        res = {
                            "tier": "UNVERIFIED",
                            "owned_by_user": c.lower() in own_repos,
                            "owned_is_private": bool((own_repos.get(c.lower()) or {}).get("is_private")),
                            "owner_handle": {"login": None, "type": None, "taken": False},
                            "total_search_hits": 0,
                            "exact_count": 0,
                            "exact_fork_count": 0,
                            "max_stars": 0,
                            "all_stale": False,
                            "page_min_stars": None,
                            "truncated": False,
                            "exact_matches": [],
                            "forks_checked": False,
                            "error": str(exc),
                        }
                    results[c] = res
                    if not res.get("error"):
                        _write_cache(cache_dir, _cache_key("gh_cand", mode, owner or "", c.lower(), True), res)
        else:
            batches = [uncached[i : i + 5] for i in range(0, len(uncached), 5)]
            batch_map: dict[str, dict[str, Any]] = {}
            batch_errors: dict[str, str] = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(5, len(batches))) as ex:
                futs = {ex.submit(_run_gql_batch_with_split, token, b, 25): b for b in batches}
                for fut in concurrent.futures.as_completed(futs):
                    b = futs[fut]
                    try:
                        batch_map.update(fut.result())
                    except Exception as exc:
                        for c in b:
                            batch_errors[c] = str(exc)

            for c in uncached:
                if c in batch_errors:
                    own_entry = own_repos.get(c.lower())
                    results[c] = {
                        "tier": "OWNED" if own_entry else "UNVERIFIED",
                        "owned_by_user": own_entry is not None,
                        "owned_is_private": bool(own_entry.get("is_private")) if own_entry else False,
                        "owner_handle": {"login": None, "type": None, "taken": False},
                        "total_search_hits": 0,
                        "exact_count": 0,
                        "max_stars": 0,
                        "all_stale": False,
                        "page_min_stars": None,
                        "truncated": False,
                        "exact_matches": [],
                        "forks_checked": False,
                        "error": batch_errors[c],
                    }
                    continue

                raw = batch_map[c]
                nodes = raw["nodes"]
                u = raw["owner_node"]
                total_hits = raw["total_search_hits"]
                exact = sorted(
                    [
                        _normalize_gql_repo(n, resolved_owner)
                        for n in nodes
                        if n.get("name", "").lower() == c.lower()
                    ],
                    key=lambda m: -int(m["stars"]),
                )
                own_entry = own_repos.get(c.lower())
                owned_by_user = own_entry is not None
                owned_is_private = bool(own_entry.get("is_private")) if own_entry else False
                owner_handle = {
                    "login": u.get("login") if u else None,
                    "type": u.get("__typename") if u else None,
                    "taken": u is not None,
                }
                truncated = total_hits > 100 and len([m for m in exact if not m["fork"]]) == 0
                tier, max_stars, all_stale = compute_github_tier(
                    owned_by_user=owned_by_user,
                    owner_handle=owner_handle,
                    exact_matches=exact,
                    truncated=truncated,
                    error=None,
                )
                res = {
                    "tier": tier,
                    "owned_by_user": owned_by_user,
                    "owned_is_private": owned_is_private,
                    "owner_handle": owner_handle,
                    "total_search_hits": total_hits,
                    "exact_count": len(exact),
                    "max_stars": max_stars,
                    "all_stale": all_stale,
                    "page_min_stars": None,
                    "truncated": truncated,
                    "exact_matches": exact[:3],
                    "forks_checked": False,
                    "error": None,
                }
                results[c] = res
                _write_cache(cache_dir, _cache_key("gh_cand", mode, owner or "", c.lower(), True), res)

        return resolved_owner, "graphql", results

    # Unauthenticated / tokenless fallback
    resolved_owner = owner
    handle_info: dict[str, dict[str, Any]] = {}
    own_hits: dict[str, tuple[bool, str | None]] = {}

    def _probe_head(c: str) -> tuple[str, dict[str, Any], tuple[bool, str | None]]:
        if c.lower() in GITHUB_RESERVED_ROUTES:
            h_taken, h_type = True, "Reserved"
        else:
            taken, redir, _ = _head_github_path(c)
            h_taken = taken or bool(redir and not redir.lower().endswith("/login"))
            h_type = "Unknown" if h_taken else None
            # In deep mode, resolve User vs Organization cleanly via core API.
            if mode == "deep" and h_taken:
                try:
                    st, _, b, _ = http_request(
                        f"https://api.github.com/users/{urllib.parse.quote(c)}",
                        headers={"Accept": "application/vnd.github+json"},
                        timeout=6.0,
                        retries=0,
                    )
                    if st == 200:
                        h_type = json.loads(b.decode("utf-8")).get("type") or "Unknown"
                except Exception:
                    pass
        own_pair = _head_github_path(f"{resolved_owner}/{c}")[:2] if resolved_owner else (False, None)
        return c, {"login": c if h_taken else None, "type": h_type, "taken": h_taken}, own_pair

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(uncached))) as ex:
        for c, h_obj, o_pair in ex.map(_probe_head, uncached):
            handle_info[c] = h_obj
            own_hits[c] = o_pair

    # REST Search: OR batches of 5 (Best Match), unmasking 0-hit members when total_count > 100.
    search_data: dict[str, dict[str, Any]] = {}

    def _query_with_wait(q_str: str, per_page: int = 100) -> tuple[int, list[dict[str, Any]], str | None]:
        total, items, rl, err = _rest_search_github(q_str, per_page=per_page)
        if err and err.startswith("rate_limited") and wait_rate_limit:
            sleep_s = max(1, rl["reset"] - int(time.time()) + 1)
            if sleep_s <= 65:
                time.sleep(sleep_s)
                total, items, _, err = _rest_search_github(q_str, per_page=per_page)
        return total, items, err

    if mode == "deep":
        for c in uncached:
            total, bm_items, err = _query_with_wait(f"{c} in:name", per_page=50)
            st_items: list[dict[str, Any]] = []
            fk_items: list[dict[str, Any]] = []
            page_min_stars: int | None = None
            if not err:
                _, st_items, _ = _query_with_wait(f"{c} in:name sort:stars-desc", per_page=50)
                if len(st_items) >= 50:
                    page_min_stars = int(st_items[-1].get("stargazers_count") or 0)
                _, fk_items, _ = _query_with_wait(f"{c} in:name fork:true", per_page=25)
            dedup: dict[str, dict[str, Any]] = {}
            for it in bm_items + st_items + fk_items:
                if (it.get("name") or "").lower() == c.lower():
                    norm = _normalize_rest_repo(it, resolved_owner)
                    dedup[norm["full_name"].lower()] = norm
            exact_sorted = sorted(dedup.values(), key=lambda m: (bool(m["fork"]), -int(m["stars"])))
            search_data[c] = {
                "total": total,
                "exact": exact_sorted,
                "page_min_stars": page_min_stars,
                "forks_checked": not err,
                "error": err,
            }
    else:
        for i in range(0, len(uncached), 5):
            batch = uncached[i : i + 5]
            q_expr = " OR ".join(f"{c} in:name" for c in batch)
            total, items, err = _query_with_wait(q_expr, per_page=100)
            if err:
                for c in batch:
                    search_data[c] = {"total": 0, "exact": [], "page_min_stars": None, "forks_checked": False, "error": err}
                continue
            by_cand: dict[str, list[dict[str, Any]]] = {c: [] for c in batch}
            any_hit: dict[str, bool] = {c: False for c in batch}
            for it in items:
                rname = (it.get("name") or "").lower()
                for c in batch:
                    if c.lower() in rname:
                        any_hit[c] = True
                    if rname == c.lower():
                        by_cand[c].append(_normalize_rest_repo(it, resolved_owner))

            # Unmask any member with 0 exact hits when total_count > 100 (prevent OR masking).
            for c in batch:
                if total > 100 and not by_cand[c]:
                    c_total, c_items, c_err = _query_with_wait(f"{c} in:name", per_page=100)
                    if c_err:
                        search_data[c] = {"total": 0, "exact": [], "page_min_stars": None, "forks_checked": False, "error": c_err}
                    else:
                        exact_c = sorted(
                            [_normalize_rest_repo(x, resolved_owner) for x in c_items if (x.get("name") or "").lower() == c.lower()],
                            key=lambda m: -int(m["stars"]),
                        )
                        search_data[c] = {"total": c_total, "exact": exact_c, "page_min_stars": None, "forks_checked": False, "error": None}
                else:
                    exact_c = sorted(by_cand[c], key=lambda m: -int(m["stars"]))
                    search_data[c] = {"total": total if len(batch) == 1 else len(exact_c), "exact": exact_c, "page_min_stars": None, "forks_checked": False, "error": None}

    for c in uncached:
        sd = search_data[c]
        owned, redir = own_hits[c]
        h_obj = handle_info[c]
        exact = sd["exact"]
        total_hits = int(sd["total"])
        truncated = total_hits > 100 and len([m for m in exact if not m["fork"]]) == 0
        tier, max_stars, all_stale = compute_github_tier(
            owned_by_user=owned,
            owner_handle=h_obj,
            exact_matches=exact,
            truncated=truncated,
            error=sd["error"],
        )
        res = {
            "tier": tier,
            "owned_by_user": owned,
            "owned_is_private": False,
            "owned_redirect_target": redir,
            "owner_handle": h_obj,
            "total_search_hits": total_hits,
            "exact_count": len([m for m in exact if not m["fork"]]),
            "max_stars": max_stars,
            "all_stale": all_stale,
            "page_min_stars": sd["page_min_stars"],
            "truncated": truncated,
            "exact_matches": exact[: (10 if mode == "deep" else 3)],
            "forks_checked": sd["forks_checked"],
            "error": sd["error"],
        }
        if mode == "deep":
            res["exact_fork_count"] = len([m for m in exact if m["fork"]])
        results[c] = res
        if not sd["error"]:
            _write_cache(cache_dir, _cache_key("gh_cand", mode, owner or "", c.lower(), False), res)

    return resolved_owner, "unauthenticated", results


def load_brew_index(cache_dir: Path, no_cache: bool) -> dict[str, list[dict[str, str]]]:
    """Load Homebrew formula/cask bulk index (cached 24h in $XDG_CACHE_HOME/name-project)."""
    ck = "brew_bulk_index_v1"
    cached = _read_cache(cache_dir, ck, BREW_CACHE_TTL_SEC, no_cache)
    if cached is not None:
        return cached

    index: dict[str, list[dict[str, str]]] = {}

    def _add(key: str, source: str, target: str, desc: str) -> None:
        if not key:
            return
        index.setdefault(key.lower(), []).append({"source": source, "target": target, "desc": desc[:100]})

    def _fetch_brew(kind: str) -> list[dict[str, Any]]:
        st, _, body, _ = http_request(
            f"https://formulae.brew.sh/api/{kind}.json",
            headers={"Accept-Encoding": "gzip"},
            timeout=15.0,
            retries=1,
        )
        if st != 200:
            raise RuntimeError(f"brew {kind}.json HTTP {st}")
        return json.loads(body.decode("utf-8"))

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_form = ex.submit(_fetch_brew, "formula")
        f_cask = ex.submit(_fetch_brew, "cask")
        formulas = f_form.result()
        casks = f_cask.result()

    for f in formulas:
        fname = f.get("name") or ""
        desc = f.get("desc") or ""
        _add(fname, "brew_formula", fname, desc)
        for al in f.get("aliases") or []:
            _add(al, "brew_alias", f"{al} -> {fname}", desc)
        for old in f.get("oldnames") or []:
            _add(old, "brew_oldname", f"{old} -> {fname}", desc)

    for c in casks:
        tok = c.get("token") or ""
        desc = c.get("desc") or ""
        _add(tok, "brew_cask", tok, desc)
        for old in c.get("old_tokens") or []:
            _add(old, "brew_old_cask", f"{old} -> {tok}", desc)

    _write_cache(cache_dir, ck, index)
    return index


def scan_local_path() -> set[str]:
    bins: set[str] = set()
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if not d or not os.path.isdir(d):
            continue
        try:
            with os.scandir(d) as it:
                for entry in it:
                    try:
                        if (entry.is_file() or entry.is_symlink()) and os.access(entry.path, os.X_OK):
                            bins.add(entry.name)
                    except OSError:
                        continue
        except OSError:
            continue
    return bins


def check_cli_token(
    token: str,
    path_bins: set[str],
    brew_index: dict[str, list[dict[str, str]]] | None,
) -> dict[str, Any]:
    """Check one binary/alias token against 4 deterministic CLI/Homebrew layers."""
    low = token.lower()
    hits: list[dict[str, str]] = []
    severity = "CLEAN"

    # Layer 1: Local $PATH
    path_matches = [b for b in path_bins if b == token or b.lower() == low]
    if path_matches:
        resolved = shutil.which(token) or path_matches[0]
        hits.append({"source": "path", "detail": str(resolved)})
        severity = "HARD"

    # Layer 2: Shell builtins & reserved words (POSIX/bash/zsh)
    if low in SHELL_BUILTINS:
        hits.append({"source": "shell_builtin", "detail": f"POSIX/bash/zsh builtin '{low}'"})
        severity = "HARD"

    # Layer 3: Cross-OS POSIX / GNU / BSD / macOS coreutils
    if low in POSIX_AND_COREUTILS:
        hits.append({"source": "posix_coreutil", "detail": f"standard POSIX/OS utility '{low}'"})
        severity = "HARD"

    # Layer 4a: Homebrew formulae, aliases, oldnames & casks
    if brew_index is not None:
        for b_hit in brew_index.get(low, []):
            detail = b_hit["target"]
            if b_hit.get("desc"):
                detail = f"{detail}: {b_hit['desc']}"
            hits.append({"source": b_hit["source"], "detail": detail})
            if severity == "CLEAN":
                severity = "ECOSYSTEM"

    # Layer 4b: Curated unaliased / popular dev CLIs
    if low in KNOWN_DEV_CLIS:
        hits.append({"source": "dev_cli", "detail": f"popular dev CLI '{low}'"})
        if severity == "CLEAN":
            severity = "ECOSYSTEM"

    siblings = sum(1 for b in path_bins if b.lower().startswith(low) and b.lower() != low)
    return {
        "token": token,
        "severity": severity,
        "hits": hits,
        "prefix_siblings_count": siblings,
    }


def _go_escape_path(mod: str) -> str:
    return "".join(f"!{ch.lower()}" if "A" <= ch <= "Z" else ch for ch in mod)


class _PkgGoDevParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in_title = False
        self._curr_title: list[str] = []
        self.results: list[dict[str, str]] = []
        self._pending_href: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "a" and attr_map.get("data-gtmc") == "search result" and attr_map.get("href"):
            self._pending_href = attr_map["href"].lstrip("/")
        if attr_map.get("data-test-id") == "snippet-title":
            self._in_title = True
            self._curr_title = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._curr_title.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._in_title and tag in ("a", "h2", "div", "span"):
            self._in_title = False
            title = "".join(self._curr_title).strip()
            if title or self._pending_href:
                self.results.append({"title": title, "path": self._pending_href or ""})
            self._pending_href = None


def check_registry(
    reg: str,
    name: str,
    *,
    mode: str,
    owner: str | None,
    brew_index: dict[str, list[dict[str, str]]] | None,
    cache_dir: Path,
    no_cache: bool,
) -> dict[str, Any]:
    """Check one package registry for `name`."""
    ck = _cache_key("reg", reg, mode, owner or "", name.lower())
    cached = _read_cache(cache_dir, ck, REMOTE_CACHE_TTL_SEC, no_cache)
    if cached is not None:
        return cached

    res: dict[str, Any] = {"status": "unknown", "detail": None, "url": None}
    try:
        if reg == "pypi":
            norm = re.sub(r"[-_.]+", "-", name).lower()
            url = f"https://pypi.org/project/{norm}/"
            res["url"] = url
            if mode == "deep":
                st, _, body, _ = http_request(f"https://pypi.org/pypi/{norm}/json", timeout=10.0)
                if st == 200:
                    info = (json.loads(body.decode("utf-8"))).get("info") or {}
                    res["status"] = "taken"
                    res["detail"] = f"v{info.get('version', '?')}: {(info.get('summary') or '')[:80]}".strip(": ")
                elif st == 404:
                    res["status"] = "available"
                else:
                    res["status"] = "error"
                    res["detail"] = f"HTTP {st}"
            else:
                st, _, _, _ = http_request(
                    f"https://pypi.org/simple/{norm}/",
                    method="HEAD",
                    headers={"Accept": "application/vnd.pypi.simple.v1+json"},
                    timeout=8.0,
                )
                res["status"] = "taken" if st == 200 else ("available" if st == 404 else "error")
                if res["status"] == "error":
                    res["detail"] = f"HTTP {st}"

        elif reg == "npm":
            low = name.lower()
            enc = urllib.parse.quote(low, safe="@")
            res["url"] = f"https://www.npmjs.com/package/{low}"
            if mode == "deep":
                st, _, body, _ = http_request(
                    f"https://registry.npmjs.org/{enc}",
                    headers={"Accept": "application/json"},
                    timeout=10.0,
                )
                if st == 200:
                    d = json.loads(body.decode("utf-8"))
                    latest = (d.get("dist-tags") or {}).get("latest", "?")
                    desc = (d.get("description") or "")[:80]
                    if latest == "0.0.1-security":
                        desc = f"npm security-holding package ({desc})"
                    res["status"] = "taken"
                    res["detail"] = f"v{latest}: {desc}".strip(": ")
                elif st == 404:
                    res["status"] = "available"
                else:
                    res["status"] = "error"
                    res["detail"] = f"HTTP {st}"
            else:
                st, _, _, _ = http_request(f"https://registry.npmjs.org/{enc}", method="HEAD", timeout=8.0)
                res["status"] = "taken" if st == 200 else ("available" if st == 404 else "error")
                if res["status"] == "error":
                    res["detail"] = f"HTTP {st}"

        elif reg == "crates":
            low = name.lower()
            res["url"] = f"https://crates.io/crates/{low}"
            st, _, body, _ = http_request(
                f"https://crates.io/api/v1/crates/{urllib.parse.quote(low)}",
                timeout=10.0,
            )
            if st == 200:
                cr = (json.loads(body.decode("utf-8"))).get("crate") or {}
                cid = cr.get("id", low)
                dl = cr.get("downloads", 0)
                ver = cr.get("max_version", "?")
                desc = (cr.get("description") or "").replace("\n", " ")[:60]
                res["status"] = "taken"
                res["detail"] = f"{cid} v{ver} ({dl} dl): {desc}".strip(": ")
            elif st == 404:
                res["status"] = "available"
            else:
                res["status"] = "error"
                res["detail"] = f"HTTP {st}"

        elif reg == "go":
            low = name.lower()
            res["url"] = f"https://pkg.go.dev/search?q={urllib.parse.quote(low)}"
            exact_pkgs: list[str] = []
            st, _, body, _ = http_request(res["url"], timeout=10.0)
            if st == 200:
                parser = _PkgGoDevParser()
                parser.feed(body.decode("utf-8", "replace"))
                for item in parser.results:
                    p = item["path"]
                    tail = p.rstrip("/").split("/")[-1].lower()
                    # Strip major-version suffix like /v2
                    if re.fullmatch(r"v\d+", tail) and "/" in p:
                        tail = p.rstrip("/").rsplit("/", 2)[-2].lower()
                    if tail == low or item["title"].lower() == low:
                        exact_pkgs.append(p)
            else:
                res["status"] = "error"
                res["detail"] = f"pkg.go.dev HTTP {st}"

            proxy_tag: str | None = None
            if owner:
                mod_esc = _go_escape_path(f"github.com/{owner}/{name}")
                p_st, _, p_body, _ = http_request(f"https://proxy.golang.org/{mod_esc}/@latest", timeout=8.0)
                if p_st == 200:
                    proxy_tag = json.loads(p_body.decode("utf-8")).get("Version")

            if res["status"] != "error":
                if exact_pkgs or proxy_tag:
                    res["status"] = "taken"
                    parts = []
                    if proxy_tag:
                        parts.append(f"proxy:{owner}/{name}@{proxy_tag}")
                    if exact_pkgs:
                        parts.append(f"pkg.go.dev: {', '.join(exact_pkgs[:3])}")
                    res["detail"] = "; ".join(parts)
                else:
                    res["status"] = "available"
                    res["detail"] = "no exact pkg.go.dev suffix match"

        elif reg == "brew":
            low = name.lower()
            res["url"] = f"https://formulae.brew.sh/formula/{low}"
            if brew_index is not None:
                hits = brew_index.get(low, [])
                if hits:
                    res["status"] = "taken"
                    res["detail"] = f"{hits[0]['source']}: {hits[0]['target']}"
                else:
                    res["status"] = "available"
            else:
                st_f, _, _, _ = http_request(f"https://formulae.brew.sh/api/formula/{urllib.parse.quote(low)}.json", timeout=8.0)
                if st_f == 200:
                    res["status"] = "taken"
                    res["detail"] = f"brew_formula: {low}"
                else:
                    st_c, _, _, _ = http_request(f"https://formulae.brew.sh/api/cask/{urllib.parse.quote(low)}.json", timeout=8.0)
                    if st_c == 200:
                        res["status"] = "taken"
                        res["detail"] = f"brew_cask: {low}"
                        res["url"] = f"https://formulae.brew.sh/cask/{low}"
                    elif st_f == 404 and st_c == 404:
                        res["status"] = "available"
                    else:
                        res["status"] = "error"
                        res["detail"] = f"HTTP {st_f}/{st_c}"

    except Exception as exc:
        res["status"] = "error"
        res["detail"] = str(exc)

    if res["status"] in ("taken", "available"):
        _write_cache(cache_dir, ck, res)
    return res


def _load_iana_rdap_map(cache_dir: Path, no_cache: bool) -> dict[str, str]:
    ck = "iana_rdap_dns_v1"
    cached = _read_cache(cache_dir, ck, BREW_CACHE_TTL_SEC, no_cache)
    if cached is not None:
        return cached
    mapping: dict[str, str] = {}
    try:
        st, _, body, _ = http_request("https://data.iana.org/rdap/dns.json", timeout=10.0)
        if st == 200:
            data = json.loads(body.decode("utf-8"))
            for tlds, urls in data.get("services") or []:
                if not urls:
                    continue
                base = urls[0].rstrip("/") + "/domain/"
                for tld in tlds:
                    mapping[tld.lower()] = base
            _write_cache(cache_dir, ck, mapping)
    except Exception:
        pass
    return mapping


def _whois_query(server: str, query: str) -> str:
    with socket.create_connection((server, 43), timeout=WHOIS_TIMEOUT_SEC) as sock:
        sock.settimeout(WHOIS_TIMEOUT_SEC)
        sock.sendall((query + "\r\n").encode("utf-8"))
        chunks: list[bytes] = []
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", "replace")


def check_domain(
    name: str,
    tld: str,
    *,
    iana_rdap: dict[str, str],
    cache_dir: Path,
    no_cache: bool,
) -> dict[str, Any]:
    """Check `<name>.<tld>` using direct RDAP first and TCP:43 WHOIS fallback."""
    clean_tld = tld.lstrip(".").lower()
    domain = f"{name.lower()}.{clean_tld}"
    ck = _cache_key("dom", domain)
    cached = _read_cache(cache_dir, ck, REMOTE_CACHE_TTL_SEC, no_cache)
    if cached is not None:
        return cached

    res: dict[str, Any] = {"domain": domain, "status": "unknown", "method": None, "detail": None}
    rdap_base = DIRECT_RDAP_SERVERS.get(clean_tld) or iana_rdap.get(clean_tld)

    if rdap_base:
        url = f"{rdap_base}{urllib.parse.quote(domain)}"
        res["method"] = "rdap"
        try:
            st, _, _, _ = http_request(
                url,
                headers={"Accept": "application/rdap+json, application/json"},
                timeout=8.0,
                retries=1,
            )
            if st == 200:
                res["status"] = "taken"
            elif st == 404:
                res["status"] = "available"
            else:
                res["status"] = "unknown"
                res["detail"] = f"RDAP HTTP {st}"
            if res["status"] in ("taken", "available"):
                _write_cache(cache_dir, ck, res)
                return res
        except Exception as exc:
            res["detail"] = f"RDAP error: {exc}"

    # TCP:43 WHOIS fallback for ccTLDs without RDAP (e.g. .co) or RDAP failure.
    whois_host = DIRECT_WHOIS_SERVERS.get(clean_tld)
    if not whois_host:
        try:
            iana_resp = _whois_query("whois.iana.org", clean_tld)
            for line in iana_resp.splitlines():
                if line.lower().startswith(("whois:", "refer:")):
                    whois_host = line.split(":", 1)[1].strip()
                    break
        except Exception:
            whois_host = None

    if whois_host:
        res["method"] = "whois"
        try:
            w_text = _whois_query(whois_host, domain)
            low = w_text.lower()
            if any(
                marker in low
                for marker in ("domain not found", "no match for", "not found", "no entries found", "status: free")
            ):
                res["status"] = "available"
            elif "domain name:" in low or "registry domain id:" in low:
                res["status"] = "taken"
            else:
                res["status"] = "unknown"
                res["detail"] = "unrecognized WHOIS response"
            if res["status"] in ("taken", "available"):
                _write_cache(cache_dir, ck, res)
        except Exception as exc:
            res["status"] = "unknown"
            res["detail"] = f"WHOIS {whois_host} unavailable: {exc}"
    elif not res["detail"]:
        res["detail"] = f"no RDAP/WHOIS endpoint for .{clean_tld}"

    return res


def evaluate_candidate_overall(
    *,
    surface: str,
    github: dict[str, Any],
    cli_name: dict[str, Any],
    cli_aliases: list[dict[str, Any]],
) -> tuple[str, list[str], list[str]]:
    """Compute overall_tier, disqualified_reasons, and warnings."""
    disq: list[str] = []
    warns: list[str] = []

    if github["tier"] == "OWNED":
        disq.append("owned_repo")
    elif github["tier"] == "RED":
        disq.append("github_red_collision")

    if surface in ("cli", "hybrid"):
        name_sev = cli_name["severity"]
        alias_sevs = [a["severity"] for a in cli_aliases]
        has_non_hard_alias = any(s != "HARD" for s in alias_sevs)

        if surface == "hybrid" and cli_aliases:
            if not has_non_hard_alias:
                disq.append("cli_alias_hard_collision")
            elif name_sev == "HARD":
                warns.append("repo_cli_hard_collision_alias_clean")
            elif all(s == "ECOSYSTEM" for s in alias_sevs):
                warns.append("cli_alias_ecosystem_collision")
        else:
            if name_sev == "HARD":
                if cli_aliases and has_non_hard_alias:
                    warns.append("repo_cli_hard_collision_alias_clean")
                else:
                    disq.append("cli_hard_collision")
            elif name_sev == "ECOSYSTEM":
                warns.append("cli_ecosystem_collision")

        if any(s == "HARD" for s in alias_sevs) and has_non_hard_alias:
            warns.append("some_aliases_hard_collision")

    if github.get("owner_handle", {}).get("taken") and github["owner_handle"].get("type") == "Organization":
        warns.append("org_handle_taken")
    if github.get("truncated"):
        warns.append("github_short_name_truncated")

    if "owned_repo" in disq:
        return "OWNED", disq, warns
    if disq:
        return "RED", disq, warns
    if github["tier"] == "UNVERIFIED":
        return "UNVERIFIED", disq, warns
    if github["tier"] == "YELLOW":
        return "YELLOW", disq, warns
    if surface in ("cli", "hybrid") and (
        "cli_ecosystem_collision" in warns
        or "cli_alias_ecosystem_collision" in warns
        or "repo_cli_hard_collision_alias_clean" in warns
    ):
        return "YELLOW", disq, warns
    return "GREEN", disq, warns


def run_checks(
    entries: list[tuple[str, list[str]]],
    *,
    mode: str = "batch",
    owner: str | None = None,
    surface: str = "cli",
    registries: list[str] | None = None,
    domains: list[str] | None = None,
    no_github: bool = False,
    no_brew: bool = False,
    no_cache: bool = False,
    wait_rate_limit: bool = False,
) -> dict[str, Any]:
    """Pure library entry point returning schema v1 report dict."""
    t0 = time.monotonic()
    cache_dir = get_cache_dir()
    regs = [r for r in (registries or []) if r in VALID_REGISTRIES]
    doms = [d.lstrip(".").lower() for d in (domains or []) if d.strip()]
    need_brew = (not no_brew) or ("brew" in regs)

    token = None if no_github else resolve_github_token()
    effective_owner = owner or (None if no_github else resolve_default_owner(token))
    path_bins = scan_local_path()

    brew_index: dict[str, list[dict[str, str]]] | None = None
    brew_err: str | None = None
    if need_brew:
        try:
            brew_index = load_brew_index(cache_dir, no_cache)
        except Exception as exc:
            brew_err = str(exc)

    names = [name for name, _ in entries]
    if no_github:
        auth_mode = "disabled"
        gh_map = {
            n: {
                "tier": "UNVERIFIED",
                "owned_by_user": False,
                "owned_is_private": False,
                "owner_handle": {"login": None, "type": None, "taken": False},
                "total_search_hits": 0,
                "exact_count": 0,
                "max_stars": 0,
                "all_stale": False,
                "page_min_stars": None,
                "truncated": False,
                "exact_matches": [],
                "forks_checked": False,
                "error": "disabled via --no-github",
            }
            for n in names
        }
    else:
        effective_owner, auth_mode, gh_map = check_github_candidates(
            names,
            mode=mode,
            owner=effective_owner,
            token=token,
            wait_rate_limit=wait_rate_limit,
            cache_dir=cache_dir,
            no_cache=no_cache,
        )

    # Registries (respecting crates.io <=2 concurrency)
    reg_results: dict[str, dict[str, Any]] = {n: {} for n in names}
    non_crates_regs = [r for r in regs if r != "crates"]
    if non_crates_regs:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            futs = {
                ex.submit(
                    check_registry,
                    r,
                    n,
                    mode=mode,
                    owner=effective_owner,
                    brew_index=brew_index,
                    cache_dir=cache_dir,
                    no_cache=no_cache,
                ): (n, r)
                for n in names
                for r in non_crates_regs
            }
            for fut in concurrent.futures.as_completed(futs):
                n, r = futs[fut]
                reg_results[n][r] = fut.result()

    if "crates" in regs:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            futs = {
                ex.submit(
                    check_registry,
                    "crates",
                    n,
                    mode=mode,
                    owner=effective_owner,
                    brew_index=brew_index,
                    cache_dir=cache_dir,
                    no_cache=no_cache,
                ): n
                for n in names
            }
            for fut in concurrent.futures.as_completed(futs):
                n = futs[fut]
                reg_results[n]["crates"] = fut.result()

    # Domains (opt-in only)
    dom_results: dict[str, dict[str, Any]] = {n: {} for n in names}
    if doms:
        need_iana = any(d not in DIRECT_RDAP_SERVERS for d in doms)
        iana_map = _load_iana_rdap_map(cache_dir, no_cache) if need_iana else {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            futs = {
                ex.submit(check_domain, n, d, iana_rdap=iana_map, cache_dir=cache_dir, no_cache=no_cache): (n, d)
                for n in names
                for d in doms
            }
            for fut in concurrent.futures.as_completed(futs):
                n, d = futs[fut]
                dom_results[n][d] = fut.result()

    results_out: list[dict[str, Any]] = []
    for name, aliases in entries:
        cli_name = check_cli_token(name, path_bins, brew_index)
        cli_aliases = [check_cli_token(al, path_bins, brew_index) for al in aliases]
        gh = gh_map[name]
        overall, disq, warns = evaluate_candidate_overall(
            surface=surface,
            github=gh,
            cli_name=cli_name,
            cli_aliases=cli_aliases,
        )
        if brew_err:
            warns.append(f"brew_index_unavailable: {brew_err}")

        results_out.append({
            "name": name,
            "overall_tier": overall,
            "disqualified_reasons": disq,
            "warnings": warns,
            "github": gh,
            "cli": {
                "name": cli_name,
                "aliases": cli_aliases,
            },
            "registries": reg_results[name],
            "domains": dom_results[name],
        })

    return {
        "schema_version": SCHEMA_VERSION,
        "mode": mode,
        "surface": surface,
        "owner": effective_owner,
        "auth_mode": auth_mode,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "cache_dir": str(cache_dir),
        "results": results_out,
    }


def _format_cli_cell(cli_obj: dict[str, Any]) -> str:
    n_tok = cli_obj["name"]
    parts = [f"{n_tok['token']}:{n_tok['severity']}"]
    for a in cli_obj["aliases"]:
        parts.append(f"{a['token']}:{a['severity']}")
    return ", ".join(parts)


def format_human_report(report: dict[str, Any]) -> str:
    lines: list[str] = [
        f"owner={report['owner'] or '-'}  mode={report['mode']}  surface={report['surface']}  "
        f"auth={report['auth_mode']}  elapsed={report['elapsed_ms']}ms",
        "",
    ]
    rows: list[list[str]] = [["NAME", "TIER", "GH (MAX★/EXACT)", "HANDLE", "CLI / BREW", "EXTRA"]]
    for item in report["results"]:
        gh = item["github"]
        if gh["tier"] == "OWNED":
            gh_str = "OWNED(priv)" if gh.get("owned_is_private") else "OWNED"
        elif gh["tier"] == "UNVERIFIED":
            gh_str = "UNVERIFIED"
        else:
            gh_str = f"{gh['tier']} ({gh['max_stars']}★/{gh['exact_count']})"
            if gh.get("truncated"):
                gh_str += "!"

        oh = gh.get("owner_handle") or {}
        h_str = f"{oh.get('type') or 'taken'}" if oh.get("taken") else "free"
        extra_bits: list[str] = []
        for reg, rinfo in item["registries"].items():
            extra_bits.append(f"{reg}:{rinfo['status']}")
        for dom, dinfo in item["domains"].items():
            extra_bits.append(f".{dom}:{dinfo['status']}")
        if item["disqualified_reasons"]:
            extra_bits.append("DISQ=" + ",".join(item["disqualified_reasons"]))
        elif item["warnings"]:
            extra_bits.append("WARN=" + ",".join(item["warnings"]))

        rows.append([
            item["name"],
            item["overall_tier"],
            gh_str,
            h_str,
            _format_cli_cell(item["cli"]),
            "; ".join(extra_bits) or "-",
        ])

    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for ri, r in enumerate(rows):
        lines.append("  ".join(r[i].ljust(widths[i]) for i in range(len(r))))
        if ri == 0:
            lines.append("  ".join("-" * w for w in widths))

    if report["mode"] == "deep":
        for item in report["results"]:
            lines.append("")
            lines.append(f"=== {item['name']} [{item['overall_tier']}] ===")
            gh = item["github"]
            lines.append(
                f"GitHub: tier={gh['tier']} owned={gh['owned_by_user']} "
                f"handle={gh['owner_handle']} total_hits={gh['total_search_hits']} "
                f"all_stale={gh.get('all_stale')} page_min_stars={gh.get('page_min_stars')}"
            )
            for m in gh["exact_matches"]:
                flags = []
                if m.get("fork"):
                    flags.append("fork")
                if m.get("archived"):
                    flags.append("archived")
                if m.get("is_private"):
                    flags.append("private")
                f_str = f" [{' '.join(flags)}]" if flags else ""
                pushed = (m.get("pushed_at") or "")[:10]
                desc = (m.get("description") or "")[:70]
                lines.append(
                    f"  - {m['full_name']} ({m['stars']}★, {pushed}, {m.get('language') or '-'}){f_str}: {desc}"
                )
            for tok in [item["cli"]["name"]] + item["cli"]["aliases"]:
                hit_s = ", ".join(f"{h['source']}({h['detail']})" for h in tok["hits"]) or "clean"
                lines.append(f"CLI '{tok['token']}': {tok['severity']} (siblings={tok['prefix_siblings_count']}) -> {hit_s}")
            for reg, rinfo in item["registries"].items():
                lines.append(f"Registry {reg}: {rinfo['status']} ({rinfo.get('detail') or '-'}) {rinfo.get('url') or ''}")
            for dom, dinfo in item["domains"].items():
                lines.append(f"Domain .{dom}: {dinfo['status']} via {dinfo.get('method') or '-'} ({dinfo.get('detail') or '-'})")

    return "\n".join(lines)


def parse_candidate_spec(raw: str, shared_aliases: list[str]) -> tuple[str, list[str]]:
    if ":" in raw:
        name, al_str = raw.split(":", 1)
        local_aliases = [a.strip() for a in al_str.split(",") if a.strip()]
    else:
        name, local_aliases = raw.strip(), []
    merged: list[str] = []
    seen = {name.lower()}
    for a in local_aliases + shared_aliases:
        if a and a.lower() not in seen:
            merged.append(a)
            seen.add(a.lower())
    return name.strip(), merged


def parse_stdin_entries(shared_aliases: list[str]) -> list[tuple[str, list[str]]]:
    entries: list[tuple[str, list[str]]] = []
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("{"):
            obj = json.loads(line)
            name = str(obj["name"]).strip()
            al_list = list(obj.get("aliases") or ([] if not obj.get("alias") else [obj["alias"]]))
            _, merged = parse_candidate_spec(name, [str(a).strip() for a in al_list] + shared_aliases)
            entries.append((name, merged))
        else:
            parts = line.split()
            name, merged = parse_candidate_spec(parts[0], parts[1:] + shared_aliases)
            entries.append((name, merged))
    return entries


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check.py",
        description="Check GitHub, CLI/Homebrew, registry, and opt-in domain collisions for project names.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output (schema v1)")
    parser.add_argument("--deep", action="store_true", help="Run deep-dive mode (also triggered by leading 'deep')")
    parser.add_argument("--owner", help="GitHub owner login to check for existing repos (default: auto-detect)")
    parser.add_argument(
        "--surface",
        choices=VALID_SURFACES,
        default="cli",
        help="Deliverable surface controlling CLI collision disqualification (default: cli)",
    )
    parser.add_argument("--aliases", default="", help="Comma-separated CLI aliases to check alongside candidate(s)")
    parser.add_argument(
        "--registries",
        default="",
        help=f"Comma-separated extra registries ({','.join(VALID_REGISTRIES)})",
    )
    parser.add_argument("--domains", default="", help="Opt-in comma-separated TLDs (e.g. com,dev,sh,io,app)")
    parser.add_argument("--no-github", action="store_true", help="Skip GitHub API checks")
    parser.add_argument("--no-brew", action="store_true", help="Skip default Homebrew formula/cask index checks")
    parser.add_argument("--no-cache", action="store_true", help="Bypass disk cache under $XDG_CACHE_HOME/name-project")
    parser.add_argument("--wait-rate-limit", action="store_true", help="Wait for unauthenticated GitHub reset if hit")
    parser.add_argument("--stdin", action="store_true", help="Read candidates (JSONL or whitespace lines) from stdin")
    parser.add_argument("candidates", nargs="*", help="Candidates (optionally 'deep' first, or name[:alias1,alias2])")
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    pre_deep = False
    if raw_argv and raw_argv[0] == "deep":
        pre_deep = True
        raw_argv = raw_argv[1:]

    parser = build_arg_parser()
    args = parser.parse_intermixed_args(raw_argv)

    raw_cands = list(args.candidates)
    mode = "deep" if (pre_deep or args.deep) else "batch"
    if raw_cands and raw_cands[0] == "deep" and mode != "deep":
        mode = "deep"
        raw_cands = raw_cands[1:]

    shared_aliases = [a.strip() for a in args.aliases.split(",") if a.strip()]
    entries: list[tuple[str, list[str]]] = []
    for raw in raw_cands:
        if raw.strip():
            entries.append(parse_candidate_spec(raw, shared_aliases))
    if args.stdin:
        entries.extend(parse_stdin_entries(shared_aliases))

    if not entries:
        parser.print_usage(sys.stderr)
        print("error: provide at least one candidate or --stdin", file=sys.stderr)
        return 2

    regs = [r.strip().lower() for r in args.registries.split(",") if r.strip()]
    bad_regs = [r for r in regs if r not in VALID_REGISTRIES]
    if bad_regs:
        print(f"error: unsupported registries: {', '.join(bad_regs)}", file=sys.stderr)
        return 2

    doms = [d.strip().lstrip(".").lower() for d in args.domains.split(",") if d.strip()]
    report = run_checks(
        entries,
        mode=mode,
        owner=args.owner,
        surface=args.surface,
        registries=regs,
        domains=doms,
        no_github=args.no_github,
        no_brew=args.no_brew,
        no_cache=args.no_cache,
        wait_rate_limit=args.wait_rate_limit,
    )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_human_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
