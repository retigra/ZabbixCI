---
title: From development to production
description: Use branches to test templates on one Zabbix server before they reach another.
---

With separate branches you can develop templates on a test server and review them before they
reach production. In this setup:

- The development server pushes to the `develop` branch.
- You review the changes and merge them to `main`.
- The production server pulls from `main`.

## Set up the branches

Create a configuration file for each server:

```yaml title="development.yaml"
zabbix_url: https://zabbix-dev.example.com
remote: git@github.com:your-org/zabbix-config.git
pull_branch: main
push_branch: develop
cache_path: ./cache-development
```

```yaml title="production.yaml"
zabbix_url: https://zabbix.example.com
remote: git@github.com:your-org/zabbix-config.git
pull_branch: main
cache_path: ./cache-production
```

Use a different `cache_path` for each server if you run them on the same machine.

If the `push_branch` does not exist yet, it is created from the `pull_branch`. The `pull_branch` has
to exist, so for a new repository you first push to `main`:

```bash
zabbixci push --config production.yaml --push-branch main
```

## Daily work

1. Change and test a template on the development server.
2. Export it to the `develop` branch:

   ```bash
   zabbixci push --config development.yaml -v
   ```

3. Open a pull request from `develop` to `main` and review the diff.
4. After merging, check the result and import it into production:

   ```bash
   zabbixci pull --config production.yaml -v --dry-run
   zabbixci pull --config production.yaml -v
   ```

You can automate steps 2 and 4, see [CI/CD pipelines](../ci-cd/).

:::caution
Changes that are made directly in production are overwritten by the next `pull`. If this happens
often, use a [blacklist](../filtering/) for these assets, or push them to a separate branch
and merge that.
:::

## Update the development server

To make development equal to production again, pull `main` into it:

```bash
zabbixci pull --config development.yaml -v
```

This removes templates that only exist on the development server. They are kept in the
[rollback branch](../deletion-and-rollback/#rollback-branches).

## Different Zabbix versions

Templates only synchronize between servers with the same major and minor version. If you upgrade
development first, production skips the new templates until it is upgraded as well. See
[Zabbix versions](../../assets/templates/#zabbix-versions).

## Video

[Automate and Centralize Zabbix Templates with ZabbixCI](https://youtu.be/FSdetMaVXP0) by
[@mcbrineellis](https://github.com/mcbrineellis) shows this setup with two Zabbix servers and GitLab.
