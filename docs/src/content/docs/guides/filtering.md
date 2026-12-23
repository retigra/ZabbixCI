---
title: Select assets
description: Use whitelists, blacklists and regular expressions to limit what is synchronized.
---

Every asset type has a whitelist and a blacklist:

| Assets | Whitelist | Blacklist | Matches |
| --- | --- | --- | --- |
| Templates | `template_whitelist` | `template_blacklist` | Technical name |
| Icons and backgrounds | `image_whitelist` | `image_blacklist` | Name |
| Icon maps | `icon_map_whitelist` | `icon_map_blacklist` | Name |
| Scripts | `script_whitelist` | `script_blacklist` | Menu path and name |
| Global macros | `global_macro_whitelist` | `global_macro_blacklist` | Name with braces |

With a whitelist, only the listed assets are synchronized. With a blacklist, everything except
the listed assets is synchronized. If you use both, an asset has to be on the whitelist and not on
the blacklist.

All lists are empty by default, except `global_macro_whitelist`. Its default matches no macros, so
you have to [select the global macros](../../assets/global-macros/#select-macros) to synchronize.

Assets that are filtered out are ignored completely. They are not deleted either, not in Zabbix
and not in Git.

## Lists of names

By default, a list contains exact names, separated by commas:

```yaml title="config.yaml"
template_whitelist: "Linux by Zabbix agent,Windows by Zabbix agent"
```

Names are case-sensitive. Do not add spaces around the commas, because they become part of the
name.

## Regular expressions

Set `regex_matching` to `true` to use regular expressions instead. This changes **all** whitelists
and blacklists:

```yaml title="config.yaml"
regex_matching: true
template_whitelist: "(Linux|Windows) by .*"
template_blacklist: ".* active"
```

- An expression has to match the complete name. Use `.*` to match any text.
- Use one expression per list, with `|` between the alternatives.
- An expression cannot contain a comma. Everything after the first comma is ignored, so
  write `a{2}|a{3}` instead of `a{2,3}`.

With exact names in a whitelist, ZabbixCI only requests those templates from Zabbix. With regular
expressions it requests all templates in the root group and filters them afterwards.

## Scripts with a menu path

Scripts are matched on their menu path and name together, separated by a `/`:

```yaml title="config.yaml"
script_whitelist: "Ping,Network/Tools/Traceroute"
```

With `regex_matching`, you can select a complete menu:

```yaml title="config.yaml"
regex_matching: true
script_whitelist: "Network/Tools/.*"
```
