/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // 开发期将 /api/v1 代理到本地 FastAPI（8000），前端同源访问，避免 CORS。
  // SSE 长连接同样经由此代理（rewrites 对 EventSource 生效）。
  async rewrites() {
    return [
      {
        source: '/api/v1/:path*',
        destination: 'http://localhost:8000/api/v1/:path*',
      },
    ];
  },
};

export default nextConfig;
