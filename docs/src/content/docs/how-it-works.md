---
title: How it works
description: Which assets ZabbixCI synchronizes, what happens during a push and a pull, and how the repository is organized.
---

ZabbixCI compares two states: the assets in Zabbix, and the files in a Git branch.
`push` makes Git match Zabbix, `pull` makes Zabbix match Git. The side you
synchronize *from* always wins, changes are never merged between Zabbix and Git.

## Supported assets

Templates are synchronized by default. Every other type is enabled with its own option.

| Asset | Option | Default | Directory in Git |
| --- | --- | --- | --- |
| [Templates](../assets/templates/) | `sync_templates` | Enabled | `templates` |
| [Icons](../assets/images/) | `sync_icons` | Disabled | `images/icons` |
| [Backgrounds](../assets/images/) | `sync_backgrounds` | Disabled | `images/backgrounds` |
| [Icon maps](../assets/images/#icon-maps) | `sync_icon_maps` | Disabled | `icon-maps` |
| [Scripts](../assets/scripts/) | `sync_scripts` | Disabled | `scripts` |
| [Global macros](../assets/global-macros/) | `sync_global_macros` | Disabled | `global-macros` |

Hosts, users, media types, maps and other configuration are not synchronized.

## Push: Zabbix to Git

1. Fetch the remote and check out the `push_branch`. If that branch does not exist
   yet, it is created from the `pull_branch`.
2. Remove all files in scope from the cache, and export the assets from Zabbix in
   their place.
3. Compare the result with the last commit. Files that are not written again no
   longer exist in Zabbix, so they are deleted from Git.
4. Set the [vendor and version](../assets/templates/#vendor-and-version) of
   changed templates, when enabled.
5. Commit all changes and push them to the `push_branch`.

If nothing changed, there is no commit. The commit message is
`Committed Zabbix state from <host>`, unless you set `git_commit_message`.

## Pull: Git to Zabbix

1. Fetch the remote and check out the latest commit of the `pull_branch`.
2. Export the current state of Zabbix over the files in the cache, and compare it with
   the commit.
3. Save the current assets in Zabbix to a [rollback branch](../guides/deletion-and-rollback/#rollback-branches), if there are
   differences.
4. Import new and changed assets into Zabbix.
5. Delete assets from Zabbix that are not in Git, see [deletion](../guides/deletion-and-rollback/).

Imports that fail are tried a second time, because an asset can depend on another one
that is imported later. If the second attempt fails, the error is logged and ZabbixCI
continues with the next asset. The run then ends with a
[non-zero exit code](../reference/cli/#exit-codes).

## Scope

Assets outside the scope are ignored in both directions. They are not exported,
not imported and not deleted, not in Zabbix and not in Git. An asset is in scope when:

- its type is enabled, for example with `sync_scripts`
- its file is inside the [directory](#repository-structure) of that type
- it passes the [whitelist and blacklist](../guides/filtering/)
- for templates: it is in the `root_template_group`, or in a group below it

This allows you to keep other files in the same repository, such as a readme or
pipeline configuration.

:::caution
The scope is part of your configuration. If you make it larger, for example by
removing a blacklist, the next `pull` can delete assets that were ignored before.
Run a `push` first, or use a dry run.
:::

## Repository structure

Every asset has its own file:

```text
├── templates/                 follows your template groups
│   ├── Applications/
│   │   └── Apache Kafka by JMX.yaml
│   └── Operating systems/
│       └── Linux by Zabbix agent.yaml
├── images/
│   ├── icons/
│   │   └── Cloud_(24).png
│   ├── backgrounds/
│   ├── source-icons/          input for generate-icons
│   └── source-backgrounds/    input for generate-backgrounds
├── icon-maps/
│   └── Cloud_Naming.yaml
├── scripts/                   follows the menu path of the script
│   └── Ping.yaml
├── global-macros/
│   └── SNMP_COMMUNITY.yaml
└── README.md                  other files are left alone
```

You can change the directory of each type with the [path options](../reference/configuration/#repository-paths). The
directories should not overlap, because a `.yaml` file is read as the type of the directory it is in.

### Template paths

The path of a template comes from its template group, without the
`root_template_group`. With the default root group `Templates`:

| Template group | File |
| --- | --- |
| `Templates/Operating systems` | `templates/Operating systems/<name>.yaml` |
| `Templates/Network/Cisco` | `templates/Network/Cisco/<name>.yaml` |
| `Templates` | `templates/<name>.yaml` |

If a template is in more than one group, the group with the most levels is used. The file
name is the technical name of the template, not its visible name.

The path is only used to keep the repository organized. On import, Zabbix uses the names
and groups inside the file. You can move a template file to another directory by hand,
but the next `push` moves it back.

## Dry run

`--dry-run` or `-n` runs all steps, but does not commit, push, import or delete
anything. Combine it with `-v` to see what would change, or `-vv` to see the
differences line by line:

```bash
zabbixci pull --config config.yaml --dry-run -vv
```

## The cache

The cache is a local clone of your repository, stored in `cache_path` (`./cache` by
default). ZabbixCI manages this directory and discards changes that are not committed, so do
not use it as your own working copy.

Keep these things in mind:

- **It belongs to one remote.** Run `zabbixci clearcache` after you change `remote`.
- **It is updated on every run.** Commits that others added to the branch are fetched first.
- **Rollback branches can exist only here.** `clearcache` removes them too, unless they
  were [pushed](../guides/deletion-and-rollback/#keep-rollback-branches-on-the-remote).

### Unpushed commits

The cache can contain a commit that is not on the remote, for example when the connection was lost
during a `push`. What happens next depends on the action:

- **Pull** discards the commit, because the remote is leading.
- **Push** merges the commit with new changes on the remote. If both changed the same lines, it stops
  with a merge conflict, see [resolve a merge conflict](../troubleshooting/#resolve-a-merge-conflict).
