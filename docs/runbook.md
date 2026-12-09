# Runbook: Commute Helper on the OCI server

The app runs on the OCI server it shares with the owner's other apps, behind the shared,
standalone Caddy edge stack (its own `caddy` Compose project, defined in the scramble-challenge
repo's `edge/`). It is one container with no database and no volume. Its only state on the server
is `/srv/commute-helper/.env` (the API keys and the pinned image digest) and `bad-images`.
Everything the server runs is in [`deploy/`](../deploy). The deploy mechanism is the same as
Puzzle Trainer's.

## What runs where

| Piece | Where | What it does |
|---|---|---|
| `publish` job in `.github/workflows/ci.yml` | GitHub-hosted runner | On `main`, pushes `ghcr.io/tdshaw2000/commute-helper:main` and `:sha-<commit>` (amd64 and arm64) |
| `deploy` job in `.github/workflows/ci.yml` | GitHub-hosted runner | After `publish`, on `main`: SSHes to the server with a key restricted to one forced command. Never checks out the repo or holds any other credential |
| `~/apps/commute-helper/deploy-launcher.sh` | server, the forced command | git-updates `~/apps/commute-helper/repo` to `origin/main`, then runs that checkout's `deploy/run_deploy.sh` |
| `deploy/run_deploy.sh` | server, from the checkout | Installs the checkout's `deploy/` files into `/srv/commute-helper`, then runs `pull_deploy.py` once |
| `pull_deploy.py` | server, run by `run_deploy.sh` | Pulls `:main`; if its digest is new, pins it in `.env` as `COMMUTE_IMAGE`, restarts `web`, keeps it if it turns healthy within 2 minutes, otherwise rolls back and remembers the bad digest |
| `web` service (`compose.yaml`) | server, container | The app on port 8000 of the edge Caddy stack's Docker network, alias `commute-helper`. No host port. Reads its keys from `/srv/commute-helper/.env` |
| Site block in scramble-challenge's `edge/Caddyfile` (copy: [`deploy/caddy/commute-helper.caddy`](../deploy/caddy/commute-helper.caddy)) | server, the edge Caddy stack | `commute.tds-hub.duckdns.org` to `commute-helper:8000`, basic auth on everything except `/healthz`, JSON access log for fail2ban |
| `caddy-auth` fail2ban jail (scramble-challenge's `edge/fail2ban/`) | server, host fail2ban | Bans an IP from ports 80/443 for 1 hour after 5 failed logins in 10 minutes |

## One-time setup

Steps 1, 5 and 6 (part) are done on GitHub in your browser; the rest on the server as the
`ubuntu` user (`ssh -i ~/.ssh/oci.key ubuntu@<server-ip>`, the same way you reach it for the other
apps). Nothing here stops or changes the other apps until step 8, and step 8 only recreates
their Caddy for a few seconds.

1. **Merge the PR** that adds `deploy/` and this runbook. The `publish` job then pushes
   `ghcr.io/tdshaw2000/commute-helper:main`. The `deploy` job that follows will fail, because
   the server isn't set up yet and a new package starts private. That is expected.

2. **Check the tools.** Both were set up for the other apps, so this should just pass.
   `docker compose version` must be v2.17 or later, `python3 --version` 3.10 or later, and
   `groups` must include `docker`.

3. **Set up the deploy checkout, the launcher and the install directory:**

   ```sh
   mkdir -p ~/apps/commute-helper
   git clone --depth 1 https://github.com/tdshaw2000/commute-helper \
       ~/apps/commute-helper/repo
   cp ~/apps/commute-helper/repo/deploy/deploy-launcher.sh ~/apps/commute-helper/
   chmod +x ~/apps/commute-helper/deploy-launcher.sh
   sudo install -d -o "$USER" -g "$USER" -m 755 /srv/commute-helper
   ```

   The launcher lives beside `repo/`, not inside it: a `git reset --hard` would otherwise
   rewrite the very script that is running it.

4. **Put the API keys on the server.** Only you can read this file; it is never committed and
   GitHub never sees it:

   ```sh
   install -m 600 /dev/null /srv/commute-helper/.env
   vi /srv/commute-helper/.env
   ```

   with these lines (the RTT value is your **refresh** token from the RTT API portal, not the
   token ID shown beside it):

   ```
   RTT_REFRESH_TOKEN=...
   TFL_APP_KEY=
   TUBE_LINES=hammersmith-city,circle,metropolitan,central,jubilee
   RTT_API_VERSION=...
   ```

   `TFL_APP_KEY` is optional: left blank, the app calls TfL anonymously, which is plenty for one
   call a minute (a free key comes from api-portal.tfl.gov.uk). For `RTT_API_VERSION`, use the `api_version` that `/api/info` reports (step 10 shows how).
   `pull_deploy.py` adds a `COMMUTE_IMAGE=` line itself; leave it alone.

5. **Make a deploy key for GitHub Actions** (a dedicated key, not a personal one), restricted
   server-side to running nothing but the launcher:

   ```sh
   ssh-keygen -t ed25519 -f ~/commute-deploy-key -C "commute-helper deploy" -N ""
   mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys
   RESTRICTION="command=\"$HOME/apps/commute-helper/deploy-launcher.sh\",no-agent-forwarding,no-X11-forwarding,no-port-forwarding,no-pty"
   echo "$RESTRICTION $(cat ~/commute-deploy-key.pub)" >> ~/.ssh/authorized_keys
   chmod 600 ~/.ssh/authorized_keys
   cat ~/commute-deploy-key
   ```

   Then add two secrets to the GitHub repo (Settings, Secrets and variables, Actions, New
   repository secret), and delete the key files with
   `rm ~/commute-deploy-key ~/commute-deploy-key.pub`:

   - `DEPLOY_HOST`: the server's IP or hostname (the same value the other repos use).
   - `DEPLOY_SSH_KEY`: the whole private key printed by `cat ~/commute-deploy-key`, including
     the `BEGIN` and `END` lines.

6. **Make the image public**, so the server needs no credentials. On GitHub open your profile's
   *Packages*, then *commute-helper*, then *Package settings*, then **Change visibility**, and
   pick **Public**. Check from the server:

   ```sh
   docker pull ghcr.io/tdshaw2000/commute-helper:main
   ```

7. **Deploy.** In the repo's Actions tab, open the failed run and choose *Re-run failed jobs*.
   The `deploy` job should print `pull deploy: deployed`. If it fails its health check there is
   nothing to roll back to, so the unhealthy container is left running:
   `cd /srv/commute-helper && docker compose logs web` says why (for example a missing
   `RTT_REFRESH_TOKEN`).

8. **Route the hostname and add the password.** `commute.tds-hub.duckdns.org` already resolves
   to the server through DuckDNS's wildcard under `tds-hub`. Merge the scramble-challenge PR
   that adds the commute site block, the `COMMUTE_*` settings and the fail2ban files. That stack
   has no CI/CD (see its `edge/README.md`), so on the server, from an up-to-date checkout of
   that repo's `edge/` directory:

   ```sh
   cp compose.yaml Caddyfile ~/apps/caddy/
   sudo install -d -m 755 /var/log/caddy
   ```

   **Take care with the password hash: if Caddy can't read it, Caddy stops and every site on the
   server goes down.** So nothing is pasted by hand: these steps write the `.env` lines
   themselves, refuse to write a bad hash, and check the new config before Caddy restarts.
   Caddy may be down, so the hash is made with a one-off container.

   First the questions (run this block on its own, since it waits for your typing):

   ```sh
   read -rp 'User name: ' AUTH_USER
   read -rsp 'New password: ' PW; echo
   read -rsp 'Same again: ' PW2; echo
   [ "$PW" = "$PW2" ] && echo 'match' || echo 'NO MATCH: run this block again'
   unset PW2
   ```

   Then, once it said `match`:

   ```sh
   cd ~/apps/caddy
   HASH=$(docker compose run --rm --no-deps -T --entrypoint caddy caddy hash-password --plaintext "$PW"); unset PW
   if [[ $HASH =~ ^\$2a\$14\$[./A-Za-z0-9]{53}$ ]]; then
     cp .env .env.bak
     sed -i '/^COMMUTE_/d' .env                        # drop any earlier attempt
     printf "COMMUTE_SITE_ADDRESS=commute.tds-hub.duckdns.org\nCOMMUTE_BASIC_AUTH_USER=%s\nCOMMUTE_BASIC_AUTH_HASH='%s'\n" "$AUTH_USER" "$HASH" >> .env
     echo 'written'
   else
     echo 'BAD HASH: .env not changed'
   fi
   unset HASH AUTH_USER
   ```

   The hash sits in **single quotes** because it contains `$` signs that Docker Compose would
   otherwise try to expand. Before restarting anything, check the new settings in a throwaway
   container (no ports, no downtime):

   ```sh
   docker compose run --rm --no-deps -T caddy caddy validate --config /etc/caddy/Caddyfile
   ```

   It must end with `Valid configuration`. If it doesn't, put the old file back with
   `cp .env.bak .env` and don't restart. Otherwise:

   ```sh
   docker compose up -d       # recreates Caddy: a few seconds of downtime for all the apps
   docker compose ps --format '{{.Name}} {{.Status}}'   # Up, not Restarting
   curl -sI https://commute.tds-hub.duckdns.org/ | head -1          # HTTP/2 401
   curl -s https://commute.tds-hub.duckdns.org/healthz              # {"status":"ok",...}
   ```

   If Caddy shows `Restarting`, every site is down: `cp .env.bak .env && docker compose up -d`.

   Later changes to only the `Caddyfile` need no recreate: copy it, validate, then
   `docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile`.

9. **Ban repeated failed logins.** From the same `edge/` checkout:

   ```sh
   sudo cp fail2ban/filter.d/caddy-auth.conf /etc/fail2ban/filter.d/
   sudo cp fail2ban/jail.d/caddy-auth.local /etc/fail2ban/jail.d/
   sudo fail2ban-client reload
   sudo fail2ban-client status caddy-auth
   ```

   The jail bans on the `DOCKER-USER` chain, because traffic to Docker's published ports never
   passes the host's `INPUT` chain.

10. **Check against the real APIs and record fixtures.** Open
    `https://commute.tds-hub.duckdns.org/`, sign in, and check the trains and the Tube panel.
    `/healthz` should show a recent `rtt` and `tfl` time. To read the RTT API version and record
    fresh responses (they stay on the server until you copy them into `tests/fixtures/`):

    ```sh
    set -a; . /srv/commute-helper/.env; set +a
    ACCESS=$(curl -s -H "Authorization: Bearer $RTT_REFRESH_TOKEN" https://data.rtt.io/api/get_access_token | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
    curl -s -H "Authorization: Bearer $ACCESS" https://data.rtt.io/api/info | python3 -m json.tool | grep api_version
    curl -s -H "Authorization: Bearer $ACCESS" "https://data.rtt.io/gb-nr/location?code=AYS&filterTo=MYB&timeWindow=120" > ~/rtt-recorded-ays.json
    curl -s "https://api.tfl.gov.uk/Line/Mode/tube/Status${TFL_APP_KEY:+?app_key=$TFL_APP_KEY}" > ~/tfl-recorded.json
    unset ACCESS RTT_REFRESH_TOKEN TFL_APP_KEY
    ```

    Put the reported version in `RTT_API_VERSION` in `/srv/commute-helper/.env`, then
    `cd /srv/commute-helper && docker compose up -d --wait web`.

11. **Check the ban works**, from a device on another network (a phone on mobile data): get the
    password wrong 5 times, then confirm the site no longer answers from there. On the server:

    ```sh
    sudo fail2ban-client status caddy-auth                  # lists the banned IP
    sudo fail2ban-client set caddy-auth unbanip <that IP>
    ```

12. **Uptime check** (optional). Add a free external check (healthchecks.io, UptimeRobot or
    similar) on `https://commute.tds-hub.duckdns.org/healthz`, which needs no password and
    holds no commute data.

## Everyday operations

- **Deploys are automatic.** A merge to `main` publishes the image, then the `deploy` job SSHes
  out and the server runs it. The `deploy` job's logs in Actions say what happened; on the
  server, `grep COMMUTE_IMAGE /srv/commute-helper/.env` shows the digest now pinned.
- **Deploy now, without waiting for a push:** `~/apps/commute-helper/deploy-launcher.sh`, the
  same thing the deploy key triggers.
- **Logs:** `cd /srv/commute-helper && docker compose logs web --tail 50`. Keys and tokens are
  never logged.
- **Change a key or the default Tube lines** (what a device with no choice of its own shows;
  each device picks its own with the Lines button): edit `/srv/commute-helper/.env`, then
  `cd /srv/commute-helper && docker compose up -d --wait web`.
- **Change the password:** run the password part of step 8 again (the two command blocks, the
  validate, then `up -d` and the checks). It replaces all the `COMMUTE_` lines; never edit the
  hash in `~/apps/caddy/.env` by hand.
- **Locked out by the ban:** `sudo fail2ban-client set caddy-auth unbanip <your IP>`.
- **When a PR changes `deploy/`:** nothing manual, with one exception. `run_deploy.sh` copies
  every file under `/srv/commute-helper` (leaving `.env` and `bad-images` alone) on every
  deploy. The exception is `deploy-launcher.sh` itself, which lives outside the checkout by
  design, so a change to it is never picked up automatically. Repeat its install step by hand:
  `cp ~/apps/commute-helper/repo/deploy/deploy-launcher.sh ~/apps/commute-helper/ && chmod +x ~/apps/commute-helper/deploy-launcher.sh`.

## Rolling back by hand

`pull_deploy.py` rolls back an image that doesn't turn healthy and writes its digest to
`bad-images` so it isn't tried again. A later run that meets a listed digest fails with a message
saying so, rather than reporting success. If the failure was only transient (the edge network
missing during first setup, a slow start), clear it: delete that digest's line from
`/srv/commute-helper/bad-images`, then run `~/apps/commute-helper/deploy-launcher.sh` (or re-run
the failed `deploy` job). To go back to an older image yourself, put its digest in
`/srv/commute-helper/.env` as
`COMMUTE_IMAGE=ghcr.io/tdshaw2000/commute-helper@sha256:...` (the `sha-<commit>` tags in GHCR
show which commit each came from) and run `cd /srv/commute-helper && docker compose up -d --wait web`.
The next push to `main` deploys the newest image again.

## Taking it off the server

Remove the commute site block and the three `COMMUTE_*` lines from the edge stack, copy, validate
and reload Caddy; delete the jail and filter files and `sudo fail2ban-client reload`; then
`cd /srv/commute-helper && docker compose down`.
