import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { viteSingleFile } from "vite-plugin-singlefile";

// 单文件构建：所有 JS/CSS/字体内联进 dist/index.html，QtWebEngine 以 file:// 加载
// （Chromium 不允许 file:// 加载 ES module 子资源；Houdini 内也无法注册自定义 scheme）。
export default defineConfig({
  plugins: [react(), viteSingleFile({ removeViteModuleLoader: true })],
  base: "./",
  build: {
    target: "chrome108",
    assetsInlineLimit: 100_000_000,
    cssCodeSplit: false,
    chunkSizeWarningLimit: 10_000,
    outDir: "dist",
    emptyOutDir: true,
  },
  server: { port: 5173, strictPort: true },
});
