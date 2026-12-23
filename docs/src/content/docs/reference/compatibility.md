---
title: Compatibility
description: Supported Zabbix versions, and the differences between them.
---

ZabbixCI requires **Zabbix 6.0 or newer**. The automated tests run against Zabbix 6.0, 7.0 and 8.0.

Some features depend on the Zabbix version:

| Feature | Requires | On older versions |
| --- | --- | --- |
| Template groups | Zabbix 6.2 | Host groups are used instead, `root_template_group` is the name of a host group |
| `vendor` and `set_version` | Zabbix 6.4 | The options are ignored |
| Script URLs and manual input | Zabbix 7.0 | These fields are not synchronized |
| [Monitoring](../../guides/monitoring/) | Zabbix 7.0 | Runs are not reported, a warning is logged |

## Newer Zabbix versions

ZabbixCI refuses to connect to a Zabbix version that its API library does not support yet. Set
`skip_version_check` to connect anyway. Test this on a development server first.

## Synchronize between versions

Templates only synchronize between servers with the same major and minor version, such as 7.4.2 and 7.4.12.
`ignore_template_version` turns off this check. Zabbix can import templates from older versions, but not from
newer ones.
