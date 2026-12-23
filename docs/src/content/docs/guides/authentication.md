---
title: Authentication and certificates
description: Connect ZabbixCI to Zabbix and to your Git remote.
---

## Zabbix

Use an [API token](https://www.zabbix.com/documentation/current/en/manual/web_interface/frontend_sections/users/api_tokens)
if you can:

```yaml title="config.yaml"
zabbix_url: https://zabbix.example.com
zabbix_token: your_zabbix_api_token
```

A user name and password also work, with `zabbix_user` and `zabbix_password`. If a token is
set as well, the token is used.

:::note
Do not set `ZABBIX_TOKEN` together with `ZABBIX_USER` or `ZABBIX_PASSWORD` as *environment
variables*. The run then fails with `Token cannot be used with username and password`.
:::

### Permissions

We recommend a dedicated user with the Super admin role. Zabbix requires this role to change
images, icon maps, scripts, global macros and template groups. For a user with fewer
permissions, ZabbixCI only sees the templates that this user can access. Templates that
are not visible look deleted to a `push`.

## Git over SSH

```yaml title="config.yaml"
remote: git@github.com:your-org/zabbix-config.git
git_pubkey: /home/user/.ssh/id_ed25519.pub
git_privkey: /home/user/.ssh/id_ed25519
git_keypassphrase: your_passphrase # only if the key has one
```

Without `git_pubkey` and `git_privkey`, ZabbixCI asks your `ssh-agent` for a key.

The host key of the server has to be in `~/.ssh/known_hosts`. If it is not, you get the error
`invalid or unknown remote ssh hostkey`. Add it with:

```bash
ssh-keyscan github.com >> ~/.ssh/known_hosts
```

Compare the key with the fingerprints that your Git provider publishes.

## Git over HTTPS

```yaml title="config.yaml"
remote: https://github.com/your-org/zabbix-config.git
git_username: your_username
git_password: your_access_token
```

Most providers require an access token instead of your password. If `git_password` is set, it is
used instead of SSH keys.

## Private certificate authority

Set `ca_bundle` to a file with the certificates of your own authority. It is used for the
connection to Zabbix and for Git over HTTPS, in addition to the authorities your system already
trusts:

```yaml title="config.yaml"
ca_bundle: /etc/ssl/certs/company-ca.pem
```

`insecure_ssl_verify` turns off all verification for both connections, including SSH host keys.
Only use it for testing, because anyone on the network can then read your credentials.

## Advanced connection settings

`zabbix_kwargs` and `git_kwargs` pass extra arguments to the libraries that ZabbixCI uses. They
can only be set in the configuration file.

```yaml title="config.yaml"
# Arguments of AsyncZabbixAPI from zabbix_utils
zabbix_kwargs:
  timeout: 120
  # Basic authentication of a web server in front of Zabbix
  http_user: proxy_user
  http_password: proxy_password

# Arguments of clone_repository from pygit2, used when the cache is created
git_kwargs:
  checkout_branch: main
```
