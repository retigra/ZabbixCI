---
title: Development
description: Contribute to ZabbixCI, or use it from your own Python code.
---

## Contributing

Please create an [issue](https://github.com/retigra/ZabbixCI/issues) before you start on a pull request, so we can agree on
the approach. New features are based on the `develop` branch, only fixes for the current release are based on `main`.
Commit messages follow the [Gitmoji](https://gitmoji.dev/) convention, or start with a type such as `feat:` or `fix:`.

The project uses [uv](https://docs.astral.sh/uv/). Set it up and check your changes with:

```bash
uv sync
uv run ruff check
uv run ruff format
uv run ty check
uv run pytest -m "not integration"
```

If you add or change an option, also update `docs/config.yaml` and this wiki.

### Integration tests

These tests need a real Zabbix server. The seed script changes its contents, so only use a disposable one:

```bash
ZABBIX_VERSION=7.4 docker compose -f docker/test/docker-compose.yml up -d --wait
uv run python docker/test/seed.py > .env.test
set -a && . ./.env.test && set +a

uv run pytest -m integration
docker compose -f docker/test/docker-compose.yml down -v
```

Unset `ZABBIX_USER` and `ZABBIX_PASSWORD` first, if you have them in your environment.

### This wiki

The pages are Markdown files in `docs/src/content/docs`, built with [Astro Starlight](https://starlight.astro.build). Preview
your changes with [pnpm](https://pnpm.io/installation):

```bash
cd docs
pnpm install
pnpm dev
```

## Python API

You can also run ZabbixCI from your own code, for example to synchronize multiple servers. The classes are not a stable
interface, so pin the version you use.

```python
import asyncio

from zabbixci import ZabbixCI
from zabbixci.cache.cache import Cache
from zabbixci.settings import ApplicationSettings


async def push(url: str, token: str, branch: str) -> bool:
    settings = ApplicationSettings()
    settings.ZABBIX_URL = url
    settings.ZABBIX_TOKEN = token
    settings.REMOTE = "git@github.com:your-org/zabbix-config.git"
    settings.PUSH_BRANCH = branch
    settings.CACHE_PATH = f"./cache-{branch}"

    # Sets the directory that ZabbixCI is allowed to write to
    Cache(settings.CACHE_PATH)

    zabbixci = ZabbixCI(settings)
    zabbixci.create_git()
    await zabbixci.create_zabbix()

    try:
        # True if there were changes
        return await zabbixci.push()
    finally:
        await zabbixci._zabbix.zapi.logout()


asyncio.run(push("https://zabbix.example.com", "your_zabbix_api_token", "main"))
```

The settings have the same names as the [options](../reference/configuration/), in capitals. `Cache` is shared by the whole
process, so synchronize servers one after another. Errors in a single asset are logged and not raised.
