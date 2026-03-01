const createNextIntlPlugin = require('next-intl/plugin');

const withNextIntl = createNextIntlPlugin('./i18n.ts');

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [
      {
        source: '/api/ecosystem',
        destination: 'http://localhost:8889/api/ecosystem',
      },
      {
        source: '/api/stats',
        destination: 'http://localhost:8889/api/stats',
      },
      {
        source: '/api/skills',
        destination: 'http://localhost:8889/api/skills',
      },
      {
        source: '/api/proxy/:path*',
        destination: 'http://localhost:8889/api/:path*',
      },
      {
        source: '/api/v1/:path*',
        destination: 'http://localhost:8889/api/v1/:path*',
      },
      {
        source: '/a2a/:path*',
        destination: 'http://localhost:8889/a2a/:path*',
      },
    ];
  },
};

module.exports = withNextIntl(nextConfig);
