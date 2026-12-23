---
title: Global macros
description: Synchronize global macros and decide what to do with secrets.
---

Enable the synchronization of global macros with `sync_global_macros`:

```yaml title="config.yaml"
sync_global_macros: true
```

Every macro is stored in its own file, named after the macro:

```yaml title="global-macros/SNMP_COMMUNITY.yaml"
macro: '{$SNMP_COMMUNITY}'
value: public
description: SNMP community used by all SNMP agents
type: 0
```

| Type | Meaning | Synchronized |
| --- | --- | --- |
| `0` | Text | Yes |
| `1` | Secret text | Only with `sync_secret_global_macros`, without the value |
| `2` | Vault secret | Yes, this only contains the path in the vault |

:::caution
Values of text macros are stored in Git as plain text. Make sure that passwords and keys are
secret or vault macros before you enable this option.
:::

## Macros with a context

The context of a macro can contain any character, so in the file name it is replaced by a
hash. `{$MY_MACRO:"context"}` is stored as `MY_MACRO-1a2b3c4d5e6f.yaml`. The full name is in
the file.

## Secret macros

Zabbix never returns the value of a secret macro. By default ZabbixCI ignores these macros.
Enable `sync_secret_global_macros` to include them anyway, for example to see in Git which secrets
a server needs:

- **On push**, the name, description and type are stored in Git, without a value.
- **On pull**, existing secret macros keep their value in Zabbix. Missing ones are created with
  an empty value and a warning. Set the value in Zabbix afterwards.

You can add a `value` to the file of a secret macro to set it during a `pull`. The next `push`
removes the value from the file again. Until then, every `pull` detects a change and sets the
value. Keep in mind that the value stays in the history of your repository.

## Select macros

Use `global_macro_whitelist` and `global_macro_blacklist` to select macros. Include the braces
in the name:

```yaml title="config.yaml"
global_macro_whitelist: "{$SNMP_COMMUNITY},{$SNMP_PORT}"
```

With `regex_matching`, you have to escape the `$`, and we recommend escaping the braces too:

```yaml title="config.yaml"
regex_matching: true
global_macro_whitelist: '\{\$SNMP_.*\}'
```

## Examples

Push only the global macros:

```bash
zabbixci push --config config.yaml \
  --sync-templates=false \
  --sync-global-macros
```

Pull them, including secret macros:

```bash
zabbixci pull --config config.yaml \
  --sync-templates=false \
  --sync-global-macros \
  --sync-secret-global-macros
```

Check what would change, without applying it:

```bash
zabbixci pull --config config.yaml \
  --sync-templates=false \
  --sync-global-macros \
  --dry-run -v
```
