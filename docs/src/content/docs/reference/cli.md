---
title: Command line
description: Actions, arguments, log levels and exit codes of the zabbixci command.
---

```text wrap
zabbixci <action> [arguments]
```

## Actions

| Action | Description |
| --- | --- |
| `push` | Export assets from Zabbix and commit them to Git |
| `pull` | Import assets from Git into Zabbix |
| `clearcache` | Delete the local cache, including rollback branches that were not pushed |
| `version` | Show the versions of ZabbixCI, the Zabbix API and Python |
| `generate-icons` | [Create icons](../../assets/images/#generate-images-in-multiple-sizes) in multiple sizes and commit them |
| `generate-backgrounds` | Create backgrounds in multiple sizes and commit them |

## Arguments

Every [option](../configuration/) is available as an argument. Replace the underscores with dashes, so
`pull_branch` becomes `--pull-branch`. The exceptions are `zabbix_kwargs` and `git_kwargs`, which are only
available in the configuration file. `zabbixci --help` lists all arguments.

These arguments have a short version:

| Short | Long |
| --- | --- |
| `-c` | `--config` |
| `-n` | `--dry-run` |
| `-m` | `--git-commit-message` |
| `-v` | `--verbose` |
| `-vv` | `--debug` |
| `-vvv` | `--debug-all` |
| `-h` | `--help` |

:::tip
Put the action first, directly after `zabbixci`. Otherwise it can be read as the value of the argument before
it, which gives the error `Boolean value expected`.
:::

## Shell completion

ZabbixCI supports completion of its arguments through
[argcomplete](https://github.com/kislyuk/argcomplete). Add this to your `~/.bashrc`
or `~/.zshrc`:

```bash
eval "$(register-python-argcomplete zabbixci)"
```

`register-python-argcomplete` is installed together with ZabbixCI, in the same
virtual environment.

## Log levels

By default, ZabbixCI only shows warnings and errors. If there is no output, the run was successful.

| Argument | Shows |
| --- | --- |
| None | Warnings and errors |
| `-v` | What ZabbixCI does and a summary of the changes |
| `-vv` | Also the settings, skipped assets and a diff of every changed file |
| `-vvv` | Also the debug output of the underlying libraries, including API calls |

Use only one of them. In the diff, green lines are added and red lines are removed from the side that is
updated.

:::caution
The output of `-vvv` can contain secrets. Check it before you add it to a bug report.
:::

## Output

Logs are written to standard error. The output of `zabbixci version` is written to standard output.

Colors are used when the `TERM` environment variable is set to something other than `dumb`. Set `NO_COLOR=true`
to turn them off. Other values of `NO_COLOR` have no effect.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success, also if there was nothing to do |
| `1` | At least one error was logged, or the Zabbix version is not supported |
| `2` | Invalid command line arguments |
| `129` | Unexpected error, the log contains a stack trace |
| `130` | Interrupted by the user |

Warnings do not change the exit code. An error in one asset does not always stop the run, so with exit code `1`
other assets can still be synchronized. Check the log to see what failed, or [monitor your runs](../../guides/monitoring/)
with Zabbix.
