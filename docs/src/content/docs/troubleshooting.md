---
title: Troubleshooting
description: Solutions for common problems with ZabbixCI.
---

Start by running the command again with `--dry-run -vv`. This shows your settings and why assets are skipped,
without changing anything.

## Installing

### git2.h: No such file or directory

There is no prebuilt version of pygit2 for your platform. Install the
[pygit2 prerequisites](https://www.pygit2.org/install.html) and try again.

## Connecting

### You're not logged in Zabbix API

No credentials were found. If you set `ZABBIX_TOKEN` as an environment variable, check that your configuration file
does not contain an empty `zabbix_token`. The file [overrides the environment](../reference/configuration/#order-of-precedence).

### invalid or unknown remote ssh hostkey

The Git server is not in `~/.ssh/known_hosts`. See [Git over SSH](../guides/authentication/#git-over-ssh). In a container,
[mount the file](../guides/containers/#with-ssh-keys).

### SSH agent was unable to provide credentials

The Git server did not accept your key, or `ssh-agent` has no key. Check that the public key is added to your Git
account, and list the keys in the agent with `ssh-add -l`.

### Remote repository not set

Set the `remote` option.

## Templates

### No templates are found or exported

- Check that `root_template_group` is the exact name of a template group in Zabbix.
- Check that the Zabbix user can access the templates.
- Check your [whitelist and blacklist](../guides/filtering/).

### Template must match Zabbix release

The template was made with another Zabbix version. See [Zabbix versions](../assets/templates/#zabbix-versions).

### A template is not deleted

It is still in use. The warning tells you by how many hosts or by which templates. See
[templates that are in use](../guides/deletion-and-rollback/#templates-that-are-in-use).

### A template I imported is not in Git

It is probably in a group outside the `root_template_group`. See
[check the template groups](../guides/foreign-templates/#check-the-template-groups).

### ScannerError or ParserError

A YAML file in the repository is not valid. The last line of the error shows the file and line number.

## Git

### Changes in Git are not imported

- Check that they are on the `pull_branch`, not only on the `push_branch`.
- Check that the files are in the [directory](../how-it-works/#repository-structure) of their asset type.
- Check that the asset type is enabled.

### The wrong repository is used

The cache still belongs to the previous `remote`. Run `zabbixci clearcache`.

### Repository not found

If the error shows the path of your cache, a previous run could not clone the repository and left an empty
cache. Run `zabbixci clearcache` and try again. If the clone fails again, that run shows the real error.

### Resolve a merge conflict

A `push` stops with `The cache has an unfinished merge` when the cache contains a
[commit that was never pushed](../how-it-works/#unpushed-commits), and someone else changed the
same lines on the remote. The conflict stays in the cache, where you can resolve it with Git:

```bash
cd cache
git status        # shows the conflicting files
# edit the conflicting files
git add .
git commit
```

Then run the `push` again. ZabbixCI does not continue while the merge is unfinished.

If you do not need the local changes, run `zabbixci clearcache` instead. This also deletes
[rollback branches](../guides/deletion-and-rollback/#keep-rollback-branches-on-the-remote) that are not on the remote.

## Images

### Icon not found in images

An icon map uses an icon that is not synchronized. See
[all icons must be in scope](../assets/images/#all-icons-must-be-in-scope).

### ImportError: MagickWand shared library not found

ImageMagick is not installed. Follow the
[Wand installation guide](https://docs.wand-py.org/en/latest/guide/install.html), or use the container image.

## Monitoring

These warnings are about [reporting runs to Zabbix](../guides/monitoring/). They do not affect the synchronization.

### No permissions to referred object or it does not exist

- Check that `trapper_host` is the technical name of a host that is linked to the template.
- Check that the Zabbix user has read permissions on this host.
- Wait a minute if you just created the host.

### Client IP or connection source address is not in item's allowed hosts list

The macro `{$ZABBIXCI.ALLOWED_HOSTS}` is empty or misses an address. See
[restrict who can send values](../guides/monitoring/#restrict-who-can-send-values).

## Still stuck?

Ask a question in the [discussions](https://github.com/retigra/ZabbixCI/discussions/new?category=q-a). If you found a bug, open
an [issue](https://github.com/retigra/ZabbixCI/issues/new/choose) and include:

- The output of `zabbixci version`
- Your configuration, without tokens and passwords
- The output of the command with `-vv`
