import { fileURLToPath, URL } from "node:url";

const webRoot = fileURLToPath(new URL(".", import.meta.url));

/** @type {import('next').NextConfig} */
const config = {
  turbopack: { root: webRoot },
  outputFileTracingRoot: webRoot,
};

export default config;
