---
title: Containers
description: Run ZabbixCI with Docker or another container runtime.
---

The container image is published on the
[GitHub Container Registry](https://github.com/retigra/ZabbixCI/pkgs/container/zabbixci) for
`amd64` and `arm64`. It includes ImageMagick for generating images.

| Tag | Contents |
| --- | --- |
| `latest` | The latest stable release |
| `0.4` | The latest release of version 0.4 |
| `0.4.0` | One specific release |

Use a version tag for automated jobs, so you decide when to update.

## With environment variables

```bash
docker run --rm \
  -e ZABBIX_URL=https://zabbix.example.com \
  -e ZABBIX_TOKEN \
  -e REMOTE=https://github.com/your-org/zabbix-config.git \
  -e GIT_USERNAME=your_username \
  -e GIT_PASSWORD \
  ghcr.io/retigra/zabbixci:0.4 push -v
```

`-e ZABBIX_TOKEN` without a value takes it from your shell, so the secret is not visible in the
command. The image starts `zabbixci`, so you only add the action and its arguments.

## With a configuration file

```bash
docker run --rm \
  -v "$(pwd)/config.yaml:/config.yaml:ro" \
  ghcr.io/retigra/zabbixci:0.4 pull --config /config.yaml -v
```

:::caution
Values in the configuration file override environment variables, also when they are empty. If you
use both, remove options such as `zabbix_token: ""` from the file.
:::

## With SSH keys

Mount your key and a `known_hosts` file, and refer to the paths inside the container:

```bash
ssh-keyscan github.com > known_hosts

docker run --rm \
  -v "$HOME/.ssh/id_ed25519:/ssh/id_ed25519:ro" \
  -v "$HOME/.ssh/id_ed25519.pub:/ssh/id_ed25519.pub:ro" \
  -v "$(pwd)/known_hosts:/root/.ssh/known_hosts:ro" \
  -e GIT_PRIVKEY=/ssh/id_ed25519 \
  -e GIT_PUBKEY=/ssh/id_ed25519.pub \
  -e REMOTE=git@github.com:your-org/zabbix-config.git \
  -e ZABBIX_URL=https://zabbix.example.com \
  -e ZABBIX_TOKEN \
  ghcr.io/retigra/zabbixci:0.4 push -v
```

## Docker Compose

```yaml title="compose.yaml"
services:
  zabbixci:
    image: ghcr.io/retigra/zabbixci:0.4
    command: ["push", "-v"]
    environment:
      ZABBIX_URL: https://zabbix.example.com
      ZABBIX_TOKEN: ${ZABBIX_TOKEN}
      REMOTE: https://github.com/your-org/zabbix-config.git
      GIT_USERNAME: your_username
      GIT_PASSWORD: ${GIT_PASSWORD}
```

ZabbixCI stops when it is done, so start it when you need it:

```bash
docker compose run --rm zabbixci
docker compose run --rm zabbixci pull -v --dry-run
```

## The cache

In the container, the cache is stored in `/cache`. You do not need a volume for it. Without one, every
container starts with a fresh clone of the repository. This takes a little longer, but there are never
leftovers of a previous run.

Without a volume, rollback branches are lost when the container stops. Set
`PUSH_ROLLBACK_BRANCH=true` to [keep them on the remote](../deletion-and-rollback/#rollback-branches).
