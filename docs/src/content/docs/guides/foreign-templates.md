---
title: Import foreign templates
description: Import templates from a repository that was not created by ZabbixCI.
---

You can use any Git repository with Zabbix templates as a source, as long as the templates are
exported in YAML format. The directory structure does not matter. An example is the
[official Zabbix repository](https://github.com/zabbix/zabbix), or a collection from the community.

After the import, you push the templates to your own repository in the structure of ZabbixCI.

:::danger
A `pull` deletes the templates in your root template group that are not in the foreign repository. Use a
whitelist, as shown below, or an empty Zabbix server. Check the result with a dry run first.
:::

## Import the templates

1. Create a separate configuration for the foreign repository, with its own cache:

   ```yaml title="foreign.yaml"
   zabbix_url: https://zabbix.example.com
   zabbix_token: your_zabbix_api_token

   remote: https://github.com/example/zabbix-templates.git
   pull_branch: main
   cache_path: ./cache-foreign

   # Directory in the foreign repository to read templates from
   template_prefix_path: templates

   # Only import these templates, and leave all others alone
   template_whitelist: "Example Router by SNMP,Example Switch by SNMP"
   ```

   Set `template_prefix_path` to `.` to read the complete repository.

2. Check what would be imported:

   ```bash
   zabbixci pull --config foreign.yaml --dry-run -v
   ```

3. Import the templates:

   ```bash
   zabbixci pull --config foreign.yaml -v
   ```

   If templates are skipped because they were made for an older Zabbix version, add
   `--ignore-template-version`.

4. Push them to your own repository, with your normal configuration:

   ```bash
   zabbixci push --config config.yaml -v
   ```

## Check the template groups

A foreign template can be in a group outside your `root_template_group`. It is then imported, but your
next `push` does not export it. Move the template to a group below your root group in Zabbix, and run
the `push` again.

## Files with more than one template

ZabbixCI expects one template per file. Files with multiple templates are imported completely, but
[whitelists, blacklists](../filtering/) and the log only look at the first template in the file. After
your own `push`, every template has its own file.
