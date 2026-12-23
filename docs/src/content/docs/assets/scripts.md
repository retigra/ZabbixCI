---
title: Scripts
description: Synchronize global scripts, including their user groups and menu paths.
---

Enable the synchronization of global scripts with `sync_scripts`:

```yaml title="config.yaml"
sync_scripts: true
```

Scripts are stored in the `scripts` directory. A script with a menu path is stored in
matching subdirectories, so `Ping` in the menu `Network/Tools` becomes
`scripts/Network/Tools/Ping.yaml`. The menu path and name together identify a script. If you
change one of them, the old script is deleted and a new one is created.

A `/` in the name of a script is replaced by `_` in the file name, followed by a hash that
keeps the file name unique. The script `Start/stop` becomes `scripts/Start_stop-<hash>.yaml`.

:::danger[Scripts can contain secrets]
Scripts of the type SSH and Telnet contain a user name and password. ZabbixCI exports these
as plain text. Exclude them with a [blacklist](../../guides/filtering/#scripts-with-a-menu-path) if
they should not be in Git.
:::

## User groups

A script can be limited to one user group. Zabbix refers to this group by ID, which is
different on every server. ZabbixCI therefore stores the name of the group in Git.

If the group does not exist on the server you import to, the script is assigned to the
`script_default_usrgrp`, which is `Zabbix administrators` by default:

```text wrap
[WARNING]: User group not found for Ping, using default Zabbix administrators. User group will not be synchronized with git
```

Set `script_without_usrgrp` to leave the user groups out of the synchronization. All scripts
are then exported with the default group. The default group has to exist in Zabbix.

## Host groups

The host group of a script is stored as an ID. This ID is not converted, so a script that is
limited to a host group can refer to a different host group on another server. Scripts for all
host groups (`groupid: '0'`) do not have this problem.

## Older Zabbix versions

The `url`, `new_window` and `manualinput` fields are only synchronized with Zabbix 7.0 and
newer. For older servers, ZabbixCI only sends the fields that Zabbix 6.0 accepts.
