"""Replace Rafiq's site block(s) in the SHARED Caddyfile, writing IN PLACE (same file,
same inode) so the bind-mounted file inside shared_caddy updates.

    cp ~/proxy/Caddyfile ~/proxy/Caddyfile.backup-$(date +%F-%H%M)
    python3 scripts/update_shared_caddy.py ~/proxy/Caddyfile                 # rafiq.afrivance.ai only
    python3 scripts/update_shared_caddy.py ~/proxy/Caddyfile --with-staging  # + staging.rafiq.afrivance.ai
    docker exec shared_caddy caddy validate --config /etc/caddy/Caddyfile
    docker exec shared_caddy caddy reload --config /etc/caddy/Caddyfile

Only Rafiq's blocks change; every other site in the file is left exactly as it was.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOCKS = {
    "rafiq.afrivance.ai": "shared-caddy-rafiq.caddy",
    "staging.rafiq.afrivance.ai": "shared-caddy-rafiq-staging.caddy",
}


def put_block(text: str, host: str, filename: str) -> tuple[str, bool]:
    block = (ROOT / "deploy" / filename).read_text()
    block = block[block.index(f"{host} {{"):].rstrip() + "\n"
    m = re.search(rf"^{re.escape(host)} \{{\n.*?^\}}\n?", text, re.S | re.M)
    if m:
        return text[:m.start()] + block + text[m.end():], True
    return text.rstrip() + "\n\n" + block, False


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    target = Path(args[0]).expanduser()
    hosts = ["rafiq.afrivance.ai"] + (["staging.rafiq.afrivance.ai"] if "--with-staging" in sys.argv else [])
    text = target.read_text()
    for host in hosts:
        text, replaced = put_block(text, host, BLOCKS[host])
        print(f"{'Updated' if replaced else 'Added'} the {host} block.")
    with open(target, "r+") as f:      # same inode: truncate and rewrite
        f.seek(0)
        f.write(text)
        f.truncate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
