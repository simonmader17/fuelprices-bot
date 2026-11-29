# Fuelprices ntfy Notifier

This is the notifier in [my Fuelprices application stack](https://github.com/simonmader17/fuelprices-svelte?tab=readme-ov-file#description).

Right after each collection (at :01 and :31) it checks the [API](https://github.com/simonmader17/fuelprices-api) and sends a push notification via [ntfy](https://ntfy.sh) when a gas station's price changed and beats its previous weekly or monthly low or high. The message shows the new price, the change in cent and the previous record; a price that only matches the previous record is not reported again. Monthly records are sent with high priority.

To receive the notifications, install the ntfy app (Android/iOS/web) and subscribe to the topic configured in `NTFY_TOPIC`, or use the "Preisalarme abonnieren" button on the [web UI](https://github.com/simonmader17/fuelprices-svelte). The full stack below runs its own ntfy server where anyone can subscribe but only the notifier can publish. If you use the public `ntfy.sh` instead, anyone who knows the topic name can read and publish to it, so pick a long, hard-to-guess name.

## Configuration

| Variable | Required | Default | Description |
|---|---|---|---|
| `API_URL` | yes | – | URL of the [API](https://github.com/simonmader17/fuelprices-api); `http://fuelprices-api:30011` in the full stack |
| `NTFY_URL` | yes | – | ntfy server URL, e.g. `https://ntfy.sh`; `http://ntfy` (internal Docker network) in the full stack |
| `NTFY_TOPIC` | yes | – | ntfy topic to publish to |
| `NTFY_TOKEN` | no | – | Access token with write access to the topic (required with the stack's own ntfy server) |
| `WEB_URL` | no | – | URL of the [web UI](https://github.com/simonmader17/fuelprices-svelte), opened when a notification is tapped |
| `RUN_ONCE` | no | – | Set to `1` to check each station's latest price against the one before it once and exit (for testing; `--once` works too) |

## Docker

GitHub Actions builds the image on every push to `main` and publishes it to `ghcr.io/simonmader17/fuelprices-bot` (tags `latest` and `sha-<commit>`). To build it locally: `docker build -t ghcr.io/simonmader17/fuelprices-bot .`

Update a running stack with `docker compose pull && docker compose up -d`.

### `compose.yaml`

Standalone, publishing to the public ntfy.sh:

```yaml
name: fuelprices-bot

services:
  fuelprices-bot:
    image: ghcr.io/simonmader17/fuelprices-bot:latest
    container_name: fuelprices-bot
    user: ${PUID}:${PGID}
    restart: always
    environment:
      API_URL: http://<api-host>:30011
      NTFY_URL: https://ntfy.sh
      NTFY_TOPIC: <your-secret-topic>
```

### Fuelprices Application Stack

This is my complete Fuelprices application stack, consisting of [Collector](https://github.com/simonmader17/fuelprices-collector) + [API](https://github.com/simonmader17/fuelprices-api) + [Web UI](https://github.com/simonmader17/fuelprices-svelte) + [ntfy Notifier](https://github.com/simonmader17/fuelprices-bot) + a bundled Postgres and a self-hosted [ntfy](https://ntfy.sh) server.

`compose.yaml`:

```yaml
name: fuelprices

services:
  db:
    image: postgres:15
    container_name: fuelprices-postgres
    user: ${PUID}:${PGID}
    restart: always
    environment:
      POSTGRES_DB: fuelprices
      POSTGRES_USER: ${DATABASE_USERNAME}
      POSTGRES_PASSWORD: ${DATABASE_PASSWORD}
      PGDATA: /var/lib/postgresql/data
    volumes:
      - ./data/postgres:/var/lib/postgresql/data
    networks:
      - internal

  fuelprices-collector:
    image: ghcr.io/simonmader17/fuelprices-collector:latest
    container_name: fuelprices-collector
    user: ${PUID}:${PGID}
    restart: always
    depends_on:
      - db
    environment:
      TZ: Europe/Vienna
      DATABASE_URL: db:5432
      DATABASE_USERNAME: ${DATABASE_USERNAME}
      DATABASE_PASSWORD: ${DATABASE_PASSWORD}
    networks:
      - internal

  # The web UI and notifier reach the API via API_URL (http://fuelprices-api:30011)
  fuelprices-api:
    image: ghcr.io/simonmader17/fuelprices-api:latest
    container_name: fuelprices-api
    user: ${PUID}:${PGID}
    restart: always
    depends_on:
      - db
    environment:
      DATABASE_URL: db:5432
      DATABASE_USERNAME: ${DATABASE_USERNAME}
      DATABASE_PASSWORD: ${DATABASE_PASSWORD}
    ports:
      - 30011:30011
    networks:
      - internal

  fuelprices-svelte:
    image: ghcr.io/simonmader17/fuelprices-svelte:latest
    container_name: fuelprices-svelte
    user: ${PUID}:${PGID}
    restart: always
    depends_on:
      - fuelprices-api
    environment:
      API_URL: http://fuelprices-api:30011
      # Used by the "Preisalarme abonnieren" button; it is hidden if either is empty
      PUBLIC_NTFY_URL: ${NTFY_PUBLIC_URL}
      PUBLIC_NTFY_TOPIC: ${NTFY_TOPIC}
    ports:
      - 30012:30012
    networks:
      - internal

  fuelprices-bot:
    image: ghcr.io/simonmader17/fuelprices-bot:latest
    container_name: fuelprices-bot
    user: ${PUID}:${PGID}
    restart: always
    depends_on:
      - fuelprices-api
      - ntfy
    environment:
      API_URL: http://fuelprices-api:30011
      NTFY_URL: http://ntfy
      NTFY_TOPIC: ${NTFY_TOPIC}
      NTFY_TOKEN: ${NTFY_TOKEN}
      # Opened when a notification is tapped
      WEB_URL: ${WEB_URL}
    networks:
      - internal

  ntfy:
    image: binwiederhier/ntfy:v2.11.0
    command: serve
    container_name: fuelprices-ntfy
    user: ${PUID}:${PGID}
    restart: always
    environment:
      TZ: Europe/Vienna
      NTFY_BASE_URL: ${NTFY_PUBLIC_URL}
      NTFY_CACHE_FILE: /var/lib/ntfy/cache.db
      NTFY_AUTH_FILE: /var/lib/ntfy/auth.db
      # Anyone may subscribe, only users/tokens with write access may publish
      NTFY_AUTH_DEFAULT_ACCESS: read-only
      NTFY_BEHIND_PROXY: "true"
    ports:
      - 30013:80
    volumes:
      - ./data/ntfy:/var/lib/ntfy
    networks:
      - internal

networks:
  internal:
```

`.env` next to it:

```sh
# Postgres credentials, shared by db, collector and API
DATABASE_USERNAME=fuelprices
DATABASE_PASSWORD=change-me

# uid/gid all containers run as; must own ./data (on the server: id -u simon / id -g simon)
PUID=1000
PGID=1000

# Public URL of the ntfy server (what browsers and phones use, e.g. behind a reverse proxy to port 30013)
NTFY_PUBLIC_URL=https://ntfy.example.com
# Topic the notifier publishes to and the web UI's subscribe button links to
NTFY_TOPIC=fuelprices
# Access token with write access to NTFY_TOPIC; create it after the first start (see fuelprices-bot/README.md)
NTFY_TOKEN=
# Public URL of the web UI, opened when a notification is tapped (optional)
WEB_URL=https://fuelprices.example.com
```

Create the data folders before the first start, owned by the user the containers run as (otherwise Docker creates them owned by root and Postgres/ntfy can't write to them):

```sh
mkdir -p data/postgres data/ntfy
```

Then create the notifier's token as described in [ntfy token setup](#ntfy-token-setup).

### ntfy token setup

The stack's ntfy server allows everyone to read but nobody to publish by default (`NTFY_AUTH_DEFAULT_ACCESS=read-only`). After the first `docker compose up -d`, create a user with write access to the topic and a token for the notifier:

```sh
docker compose exec ntfy ntfy user add fuelprices                  # prompts for a password
docker compose exec ntfy ntfy access fuelprices <NTFY_TOPIC> rw
docker compose exec ntfy ntfy token add fuelprices                 # prints tk_...
```

Put the `tk_...` value into `.env` as `NTFY_TOKEN` and recreate the notifier:

```sh
docker compose up -d fuelprices-bot
```

Until then the notifier logs `Could not send notification: 403 ...` but keeps running.

`NTFY_PUBLIC_URL` must be the address that browsers and phones use to reach the ntfy server, typically a reverse proxy (with HTTPS) in front of port 30013. It is used as ntfy's `base-url` and for the web UI's subscribe button.
