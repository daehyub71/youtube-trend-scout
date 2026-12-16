import type { NextConfig } from "next";

// 서버 없이 정적 파일로 내보낸다 (SPEC N1). 경로는 끝에 / 를 붙인다.
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
};

export default nextConfig;
