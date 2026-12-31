// Finds names that do not exist, code that nothing reaches and other slips in the scripts.
// npm ci --prefix tests/page, then: node tests/page/node_modules/eslint/bin/eslint.js .
import js from "./tests/page/node_modules/@eslint/js/src/index.js";

const browser = ["window", "document", "fetch", "navigator", "location", "history", "setTimeout", "clearTimeout",
  "setInterval", "clearInterval", "requestAnimationFrame", "cancelAnimationFrame", "getComputedStyle",
  "performance", "console", "Event", "FormData", "URL", "URLSearchParams", "Blob", "File", "XMLHttpRequest",
  "HTMLElement", "Element", "Node", "Option", "ResizeObserver", "MutationObserver", "IntersectionObserver",
  "matchMedia", "localStorage", "sessionStorage", "CSS", "crypto", "AbortController", "queueMicrotask", "globalThis",
  "Response", "Headers", "Request", "DOMRect", "innerWidth", "innerHeight", "addEventListener", "scrollTo", "structuredClone", "getSelection"];
const node = ["process", "Buffer", "global"];
const names = (list) => Object.fromEntries(list.map((n) => [n, "readonly"]));

export default [
  { ignores: ["**/node_modules/**", "**/data*/**", "build/**", "dist/**", ".venv/**", "docs/assets/data.js"] },
  js.configs.recommended,
  {
    files: ["**/*.mjs", "**/*.js"],
    languageOptions: { ecmaVersion: 2025, sourceType: "module", globals: names([...browser, ...node]) },
    linterOptions: { reportUnusedDisableDirectives: true },
    rules: { "no-unused-vars": ["error", { varsIgnorePattern: "^_", argsIgnorePattern: "^_", caughtErrors: "none" }], eqeqeq: ["error", "smart"],
      "no-var": "error", "prefer-const": ["error", { destructuring: "all" }], "no-empty": ["error", { allowEmptyCatch: true }],
      "no-shadow-restricted-names": "error", "no-eval": "error", "no-implied-eval": "error" },
  },
  { files: ["docs/assets/site.js"], languageOptions: { globals: { STUDY: "readonly" } } },     // from data.js
];
