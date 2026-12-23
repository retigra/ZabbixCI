---
title: Monitor ZabbixCI with Zabbix
description: Report the outcome and logs of every push and pull to Zabbix, and get a problem when a run fails.
---

ZabbixCI can report every `push` and `pull` to a host in Zabbix. The template creates problems for runs that fail, or that
log warnings or errors.

The Zabbix server that receives the reports must be **version 7.0 or newer**. ZabbixCI sends them through the Zabbix API, so
no other ports or tools are needed.

## Set up

1. Import the template
   [`zabbixci_by_zabbix_trapper.yaml`](https://github.com/retigra/ZabbixCI/blob/main/templates/zabbixci_by_zabbix_trapper.yaml)
   in Zabbix.
2. Create a host with the name `ZabbixCI`, and link the template **ZabbixCI by Zabbix trapper**. The host does not need an
   interface.
3. Enable the `trapper` option:

   ```yaml title="config.yaml"
   trapper: true
   ```

4. Run a `push` or `pull` with `-v`. The last line shows if the report was accepted:

   ```text wrap
   [INFO]: Reported to Zabbix host ZabbixCI: 1 values
   ```

It can take a minute before Zabbix accepts values for a new host. To use another host, set `trapper_host` to its technical
name.

:::caution
The template is in the group `Templates/Applications`, which is in scope by default. Run a `push` after you import it.
Otherwise the next `pull` can delete it, because it is not in Git.
:::

### Permissions

By default, reports use the same Zabbix server and credentials as the synchronization. The user needs read permissions on
the host, and its role must allow the API method `history.push`.

To report with a different user, set `trapper_zabbix_token`, or `trapper_zabbix_user` and `trapper_zabbix_password`.

## What is reported

| Data | Push | Pull |
| --- | --- | --- |
| Status: success, completed with errors, or failed | Yes | Yes |
| Error message of a failed run | Yes | Yes |
| Duration, version, and number of logged warnings and errors | Yes | Yes |
| Files that were added, modified and deleted | Yes | |
| Assets that were imported, deleted, and failed to import or delete, for each type | | Yes |
| [Logs](#logs) | Yes | Yes |

A failed run has no numbers of files or assets, so these items keep their previous value.

Dry runs and the other actions are not reported. If a report cannot be sent, ZabbixCI logs a warning. This does not change
the [exit code](../../reference/cli/#exit-codes).

## Problems

| Problem | Severity | Enabled |
| --- | --- | --- |
| Pull or push failed | High | Yes |
| Pull or push completed with errors | Average | Yes |
| Pull or push completed with warnings | Warning | Yes |
| No pull or push reported in the last 25 hours | Average | No |

A problem is resolved by the next successful run of the same action.

Enable the last trigger if ZabbixCI runs on a schedule. It also detects runs that never started. Change the time with the
macros `{$ZABBIXCI.PULL.NODATA}` and `{$ZABBIXCI.PUSH.NODATA}`.

:::note
[Skipped deletions](../deletion-and-rollback/#templates-that-are-in-use) are logged as a warning on every `pull`, so that
problem stays open until the template is no longer in use.
:::

## Logs

`trapper_log_level` sets which logs are reported: `DEBUG`, `INFO`, `WARNING` (the default) or `ERROR`. It is separate from
`-v` and `-vv`, so you can report more than you show on the command line.

ZabbixCI reports the last 500 lines of a run, and shortens lines of more than 8000 characters.

:::caution
`DEBUG` includes the differences in every changed file. ZabbixCI removes its own passwords and tokens from the logs, if they
are at least 8 characters long. It cannot recognize other secrets, for example in a script.
:::

## Use another Zabbix server

You can report to a different server than the one you synchronize. You then also get a report when the synchronized
server is unavailable.

```yaml title="config.yaml"
zabbix_url: https://zabbix.example.com
zabbix_token: your_zabbix_api_token

trapper: true
trapper_zabbix_url: https://monitoring.example.com
trapper_zabbix_token: your_monitoring_api_token
```

A different server always needs its own credentials. `ca_bundle`, `insecure_ssl_verify` and `skip_version_check` apply to
both servers, `zabbix_kwargs` is only used for the synchronized server.

## Restrict who can send values

By default, the items accept values from every address. The Zabbix server also accepts values for these items on its
trapper port (10051), where no login is required. To restrict this, set the macro `{$ZABBIXCI.ALLOWED_HOSTS}` on the host to
a comma separated list with both of these addresses:

| Address | Zabbix 7.0 | Zabbix 8.0 |
| --- | --- | --- |
| ZabbixCI, as seen by the Zabbix frontend | Required | Required |
| Zabbix frontend, as seen by the Zabbix server | Required | Not used |

If there is a reverse proxy in front of Zabbix, the frontend sees the address of the proxy instead of ZabbixCI.

Do not leave the macro empty. Zabbix 8.0 then rejects all values.
