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

from zabbixci import PushResult, ZabbixCI
from zabbixci.cache.cache import Cache
from zabbixci.settings import ApplicationSettings


async def push(url: str, token: str, branch: str) -> PushResult:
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
        return await zabbixci.push()
    finally:
        await zabbixci._zabbix.zapi.logout()


result = asyncio.run(push("https://zabbix.example.com", "your_zabbix_api_token", "main"))

if result:
    print(f"Added: {result.added}, modified: {result.modified}, deleted: {result.deleted}")
```

The settings have the same names as the [options](../reference/configuration/), in capitals. `Cache` is shared by the whole
process, so synchronize servers one after another.

### Results

`push()` and `pull()` return what they changed. A result counts as `True` if there were changes, or if there would be
changes in a dry run.

| Result | Attributes |
| --- | --- |
| `PushResult` | `added`, `modified` and `deleted`: paths of files in the repository |
| `PullResult` | `templates`, `images`, `icon_maps`, `scripts` and `global_macros`: an `AssetResult` for each type |
| `AssetResult` | `imported`, `deleted` and `failed`: UUIDs of templates, names of other assets |

Errors in a single asset are logged and not raised. The assets that could not be imported or deleted are in `failed`, and do not count
as changes:

```python
result = await zabbixci.pull()

for name, asset in result.assets.items():
    if asset.failed:
        print(f"Failed {name}: {asset.failed}")
```

### Middleware

Middleware runs code around a `push` or `pull`, without changing ZabbixCI itself. The command line uses it to
[report runs to Zabbix](../guides/monitoring/). A middleware receives the action and a function that continues the run:

```python
from zabbixci.middleware import NextCall, TrapperMiddleware, apply_middleware
from zabbixci.results import RunResult


class PrintMiddleware:
    async def __call__(self, action: str, call_next: NextCall) -> RunResult:
        result = await call_next()
        print(f"{action}: {result.stats()}")
        return result


result = await apply_middleware(
    "pull", zabbixci.pull, [TrapperMiddleware(settings), PrintMiddleware()]
)
```

Return the result of `call_next()` and do not hide its exceptions. The first middleware in the list is the outermost one.
