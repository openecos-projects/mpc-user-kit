import { defineConfig } from 'vitepress'
const pages = [
  ['user-kit', '获取 User Kit', 'Get User Kit'],
  ['user-guide', '用户指南', 'User guide'],
  ['macro-interface', '接口契约', 'Interface contract'],
  ['simulation-regression', '仿真与波形', 'Simulation'],
  ['macro-export', 'RTL 导出', 'RTL export']
]
export default defineConfig({
  title: 'Macro User Kit',
  description: 'Connect, simulate, and export macro RTL',
  base: process.env.DOCS_BASE || '/mpc-user-kit/',
  cleanUrls: true,
  locales: {
    root: { label: '中文', lang: 'zh-CN' },
    en: { label: 'English', lang: 'en-US', link: '/en/' }
  },
  markdown: { lineNumbers: true, languages: ['system-verilog'], languageAlias: { systemverilog: 'system-verilog' } },
  themeConfig: {
    logo: '/mark.svg',
    sidebar: {
      '/en/': pages.map(([path, , text]) => ({ text, link: `/en/${path}` })),
      '/': pages.map(([path, text]) => ({ text, link: `/${path}` }))
    },
    nav: [{ text: '中文', link: '/' }, { text: 'English', link: '/en/' }],
    search: { provider: 'local' }
  }
})
