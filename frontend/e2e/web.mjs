// Runs the same standalone server the Docker image runs.
import { cpSync, existsSync } from "node:fs";

const app = new URL("../.next/standalone/", import.meta.url);
if (!existsSync(new URL("server.js", app))) throw new Error("Run `npm run build` first.");
cpSync(new URL("../.next/static/", import.meta.url), new URL(".next/static/", app), { recursive: true });
cpSync(new URL("../public/", import.meta.url), new URL("public/", app), { recursive: true });
for (const [k, v] of Object.entries({ PORT: "3100", API_ORIGIN: "http://127.0.0.1:8100", PUBLIC_BACKEND_URL: "http://127.0.0.1:8100" })) process.env[k] ??= v;
process.env.HOSTNAME = "localhost";
await import(new URL("server.js", app));
