/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_ENGINE_MODE?: string;
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
