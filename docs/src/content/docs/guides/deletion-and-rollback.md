---
title: Deletion and rollback
description: When ZabbixCI deletes assets, how templates in use are protected, and how to use rollback branches.
---

Deletions are synchronized like any other change:

- During a `push`, files of assets that no longer exist in Zabbix are deleted from Git.
- During a `pull`, assets that are not in Git are deleted from Zabbix.

Only assets in [scope](../../how-it-works/#scope) are deleted. A template that moved to
another path or was renamed is recognized by its UUID, so it is updated and not deleted.
This also applies if the template is in Git, but skipped or failed to import.

## Templates that are in use

Deleting a template from Zabbix also removes the items, triggers, graphs and discovery
rules it provided to hosts, **including their history**. For this reason, `pull` checks how
a template is used before it deletes it. By default, a template is skipped with a warning
when it is:

- **Linked to hosts**, directly or through other templates. If template A is linked to
  template B, and B is linked to a host, then A is in use.
- **Linked to a template outside the scope**, directly or through other templates. ZabbixCI
  cannot see how such a template is used, so it cannot tell if deletion is safe.

```text wrap
[WARNING]: Template Windows by Zabbix agent is used by 1 hosts, directly or through linked templates, and LINKED_TEMPLATE_DELETION is disabled, deletion skipped
```

A skipped template stays in Zabbix and does not make the run fail. It is reported again
on every `pull`, and the next `push` adds it back to Git. To finish the removal, unlink
the template from its hosts and run `pull` again.

A dry run applies the same checks, so it shows which templates would be skipped.

## Allow deletion

Two options turn off these checks. Each of them controls one check:

| Option | When enabled |
| --- | --- |
| `linked_template_deletion` | Templates that are used by hosts are deleted |
| `out_of_scope_linked_template_deletion` | Links to templates outside the scope are ignored |

Both are disabled by default. A template is only deleted if none of the active checks
stops it:

| Template is used by | Both disabled | Only `linked_…` | Only `out_of_scope_…` | Both enabled |
| --- | --- | --- | --- | --- |
| Nothing, or only unused templates | Deleted | Deleted | Deleted | Deleted |
| Hosts | Skipped | Deleted | Skipped | Deleted |
| A template outside the scope | Skipped | Skipped | Deleted | Deleted |
| Both of these | Skipped | Skipped | Skipped | Deleted |

:::danger
The history of the removed items is gone after deletion. A
[rollback branch](#rollback-branches) brings back the template, but not the history and not the
links between the template and your hosts.
:::

With only `out_of_scope_linked_template_deletion` enabled, hosts that use the template
through a template outside the scope are not counted. The template can then be deleted
while those hosts still use it.

### What is outside the scope?

For this check, a template is outside the scope when it is not in the
`root_template_group` or a group below it, or when it is not on the
`template_whitelist`. Templates that are excluded by a blacklist or by a whitelist with
`regex_matching` are still visible to the check, so their hosts are counted.

## Changes inside a template

The checks above are about complete templates. When you import a *changed* template,
Zabbix removes the items, triggers, graphs, discovery rules, web scenarios, dashboards,
value maps and template links that are no longer in the file. This also removes the history
of those items. Review the diff before you merge.

## Other assets

Images, icon maps, scripts and global macros are deleted without a usage check. Zabbix
itself can refuse a deletion, for example of an icon that is still used by an icon map.

## Refused deletions

When Zabbix refuses to delete an asset, ZabbixCI logs an error and continues with the other
assets. The asset stays in Zabbix, and the run ends with
[exit code](../../reference/cli/#exit-codes) `1`. The next `pull` tries again, so remove
whatever still uses the asset first.

## Rollback branches

:::note
A rollback branch helps to undo a `pull`. It is not a backup: it only contains the assets that ZabbixCI synchronizes, not
your hosts, history or other data. Keep making regular backups of your Zabbix database.
:::

Before a `pull` changes anything in Zabbix, ZabbixCI commits the current state of all
assets in scope to a new branch. The name contains the pull branch and the time:

```text wrap
rollback/main/20261222_141949_992739
```

A rollback branch is only created when there is something to synchronize, and never
during a dry run. To turn this off, set `create_rollback_branch` to `false`.

### Keep rollback branches on the remote

By default, the branch only exists in the local [cache](../../how-it-works/#the-cache). It
is lost when you clear the cache or when a container without persistent storage stops.

Set `push_rollback_branch` to `true` to push it to your Git remote. We recommend this for
containers and pipelines:

```bash
zabbixci pull --config config.yaml --push-rollback-branch
```

ZabbixCI does not remove old rollback branches, so clean them up from time to time.

### Restore a rollback branch

1. If the branch only exists in the cache, push it to the remote first:

   ```bash
   git -C cache push origin rollback/main/20261222_141949_992739
   ```

2. Check what would be restored:

   ```bash
   zabbixci pull --config config.yaml --dry-run -v \
     --pull-branch rollback/main/20261222_141949_992739
   ```

3. Run the same command without `--dry-run`.

4. Fix your main branch as well, for example with `git revert`. Otherwise the next `pull`
   from that branch applies the same changes again.

This is a normal `pull`, so it also deletes assets that were added after the rollback
branch was created. Use the same scope options as in the original run.

### What is not restored

- Item history and trends that were removed from the database
- Links between hosts and a template that was deleted
- Values of [secret global macros](../../assets/global-macros/#secret-macros)
