import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

function copyStockfishWasmPlugin(): Plugin {
  const syncAssets = () => {
    const pkgDir = resolve(__dirname, "node_modules/stockfish");
    const binDir = resolve(pkgDir, "bin");
    const targetDir = resolve(__dirname, "public/stockfish");
    if (!existsSync(binDir)) return;
    mkdirSync(targetDir, { recursive: true });
    for (const file of ["stockfish-19-lite-single.js", "stockfish-19-lite-single.wasm"]) {
      const src = resolve(binDir, file);
      if (existsSync(src)) {
        copyFileSync(src, resolve(targetDir, file));
      }
    }
    const copyingSrc = resolve(pkgDir, "Copying.txt");
    if (existsSync(copyingSrc)) {
      copyFileSync(copyingSrc, resolve(targetDir, "Copying.txt"));
    }
  };

  return {
    name: "copy-stockfish-wasm",
    buildStart() {
      syncAssets();
    },
    configureServer() {
      syncAssets();
    },
  };
}

export default defineConfig({
  plugins: [react(), copyStockfishWasmPlugin()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
