/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "export", // `npm run build` deja el sitio estático en out/
  images: { unoptimized: true },
  poweredByHeader: false,
  reactStrictMode: true,
};

export default nextConfig;
