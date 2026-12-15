import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as esbuild from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");
const outPath = path.join(rootDir, "server", "workbench_app.html");

const templatePath = path.join(__dirname, "src", "template.html");
const stylesPath = path.join(__dirname, "src", "styles.css");
const entryPath = path.join(__dirname, "src", "main.ts");

const trimZodLocalesPlugin = {
  name: "trim-zod-locales",
  setup(build) {
    // zod/v4 re-exports 63 human-language locale bundles via namespace export;
    // keep only the English locale used by @modelcontextprotocol/ext-apps.
    build.onLoad({ filter: /zod[\\/]v4[\\/]locales[\\/]index\.js$/ }, () => ({
      contents: 'export { default as en } from "./en.js";\n',
      loader: "js",
    }));
  },
};

async function build() {
  const jsResult = await esbuild.build({
    entryPoints: [entryPath],
    bundle: true,
    minify: true,
    format: "iife",
    platform: "browser",
    target: ["es2020"],
    write: false,
    metafile: true,
    plugins: [trimZodLocalesPlugin],
    define: {
      "process.env.NODE_ENV": '"production"',
    },
  });

  const cssRaw = fs.readFileSync(stylesPath, "utf8");
  const cssResult = await esbuild.transform(cssRaw, {
    loader: "css",
    minify: true,
  });

  const jsCode = jsResult.outputFiles[0].text.replace(/<\/script>/gi, "<\\/script>");
  const cssCode = cssResult.code.replace(/<\/style>/gi, "<\\/style>");

  const template = fs.readFileSync(templatePath, "utf8");
  if (!template.includes("/*__INLINE_CSS__*/") || !template.includes("/*__INLINE_JS__*/")) {
    throw new Error("template.html must contain /*__INLINE_CSS__*/ and /*__INLINE_JS__*/ placeholders");
  }

  const html = template
    .replace("/*__INLINE_CSS__*/", () => cssCode)
    .replace("/*__INLINE_JS__*/", () => jsCode);

  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, html, "utf8");

  const bytes = Buffer.byteLength(html, "utf8");
  const kb = (bytes / 1024).toFixed(1);
  console.log(`Built ${outPath} (${kb} KB / ${bytes} bytes)`);

  if (bytes >= 500 * 1024) {
    throw new Error(`Bundle exceeds 500 KB limit: ${kb} KB`);
  }

  // Guard against accidental external asset references
  if (/<(script|link)\b[^>]*(src|href)\s*=\s*["']https?:\/\//i.test(html)) {
    throw new Error("Forbidden external <script> or <link> URL detected in bundled HTML");
  }
}

build().catch((err) => {
  console.error(err);
  process.exit(1);
});
