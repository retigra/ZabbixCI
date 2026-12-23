// @ts-check
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';

const repository = 'https://github.com/retigra/ZabbixCI';

export default defineConfig({
  // Hosted on GitHub Pages. Links between pages are relative, so only these
  // two values have to change when the wiki moves to another (sub)domain.
  site: 'https://retigra.github.io',
  base: '/ZabbixCI',
  trailingSlash: 'always',
  integrations: [
    starlight({
      title: 'ZabbixCI',
      description:
        'Documentation for ZabbixCI, continuous integration between Zabbix and Git.',
      favicon: '/favicon.svg',
      customCss: [
        '@fontsource-variable/source-sans-3/wght.css',
        '@fontsource-variable/source-sans-3/wght-italic.css',
        '@fontsource/barlow-semi-condensed/latin-600.css',
        './src/styles/theme.css',
      ],
      components: { SiteTitle: './src/components/SiteTitle.astro' },
      social: [
        { icon: 'github', label: 'GitHub', href: repository },
        { icon: 'comment-alt', label: 'Discussions', href: `${repository}/discussions` },
      ],
      editLink: { baseUrl: `${repository}/edit/develop/docs/` },
      lastUpdated: true,
      sidebar: [
        'getting-started',
        'how-it-works',
        {
          label: 'Assets',
          items: [
            'assets/templates',
            'assets/images',
            'assets/scripts',
            'assets/global-macros',
          ],
        },
        {
          label: 'Guides',
          items: [
            'guides/authentication',
            'guides/filtering',
            'guides/deletion-and-rollback',
            'guides/branches',
            'guides/containers',
            'guides/ci-cd',
            'guides/monitoring',
            'guides/foreign-templates',
          ],
        },
        {
          label: 'Reference',
          items: [
            'reference/configuration',
            'reference/cli',
            'reference/compatibility',
          ],
        },
        'troubleshooting',
        'development',
      ],
    }),
  ],
});
