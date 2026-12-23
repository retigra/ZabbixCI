---
title: Templates
description: Synchronize Zabbix templates, including versions, vendors and template groups.
---

Templates are synchronized by default. Set `sync_templates` to `false` if you only want to
synchronize other assets.

ZabbixCI uses the YAML format of Zabbix itself, so you can also import the files by hand in
the Zabbix frontend. The only difference is that the export date is left out, because it
would change every file on every run.

## Select templates

`root_template_group` sets which templates are synchronized, `Templates` by default. It
includes all groups below it. Use a [whitelist or blacklist](../../guides/filtering/) to
make a smaller selection.

A template needs to be in this group to be exported. If you add a template file to Git with
groups outside the root group, it is imported on every `pull`, but removed from Git by the
next `push`.

## Template groups

With `create_template_groups` enabled, which is the default, missing template groups are
created before the import, including every parent group. For `Templates/Network/Cisco`,
ZabbixCI creates `Templates`, `Templates/Network` and `Templates/Network/Cisco`. This also
applies to groups of the template outside the root group. It requires a Super admin user.

## Linked templates

Templates that are linked to each other are imported in the right order, based on their
*level*. A template without links has level 1, a template that links to it has level 2.
You see this in the log:

```text wrap
[INFO]: Importing Linux by Zabbix agent, level 1
```

## Zabbix versions

A template export contains the Zabbix version it was made with. ZabbixCI only processes a
template if this matches the major and minor version of the server, for example `7.4`.
Other templates are skipped with a warning:

```text wrap
[WARNING]: Template Linux by Zabbix agent: 7.0 must match Zabbix release 7.4
```

Set `ignore_template_version` to import templates of an older version. Zabbix converts them
during the import. After that, run a `push` to store them in the current format.

:::tip
After a Zabbix upgrade, run a `push` before the first `pull`. This updates all templates in
Git to the new version.
:::

## Vendor and version

Zabbix 6.4 and newer have a vendor and a version field for templates. ZabbixCI can fill
these for templates that changed, during a `push`:

- `vendor` sets the vendor name, only if the template has none.
- `set_version` sets the version to the current UTC time, for example `2026.12.22 14:23`.

```yaml title="config.yaml"
vendor: Your Company
set_version: true
```

Zabbix requires that both fields are set or both are empty. If one would be missing, the
template is not changed. Usually you want to use both options together.

:::note
These fields are also updated in Zabbix, so that Zabbix and Git stay equal. This is the only
case in which a `push` writes to Zabbix.
:::

## Export speed

Templates are exported in parallel, in batches of `batch_size`. The default is 5. Use a
higher number if your Zabbix frontend can handle it, or a lower number if exports time out.
Exports that fail because of a temporary problem, such as a timeout, are tried up to 5 times. If an
export still fails, the run stops without changing Git or Zabbix.

## Import templates from elsewhere

See [import foreign templates](../../guides/foreign-templates/) for repositories that were not made
by ZabbixCI, such as the official Zabbix templates.
