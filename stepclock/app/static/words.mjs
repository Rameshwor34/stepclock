// Every text of the pages goes through t(). English is the key, so a text that nobody has
// translated yet still says something. The languages lie in stepclock/languages.
let texts = {}, one = {}, comma = false;
export let language = "en";

/** t("Step {id} has no end yet", { id: 3 }) in the language of the page. */
export function t(text, values = {}) {
  const single = one[text] && values[one[text].gap] === 1 && one[text].text;     // "1 repeat"
  return (single || texts[text] || text).replace(/\{(\w+)\}/g, (gap, name) => (name in values ? values[name] : gap));
}

/** A number with this many digits behind the point, or behind the comma. */
export const num = (value, digits) => comma ? value.toFixed(digits).replace(".", ",") : value.toFixed(digits);

/** The same without zeros at the end. */
export const brief = (value, most) => String(+value.toFixed(most)).replace(".", comma ? "," : ".");

export function remember(code) {
  document.cookie = `language=${code}; path=/; max-age=31536000; samesite=strict`;
}

/** What the person chose here once, or else the first language of the browser that we have. */
function wanted(codes) {
  const chosen = document.cookie.match(/(?:^|; )language=([a-z]+)/)?.[1];
  const own = (globalThis.navigator?.languages ?? []).map((l) => l.split("-")[0]);
  return [chosen, ...own].find((c) => codes.includes(c)) ?? "en";
}

/** Load the texts and translate the page. Returns all languages, with what is known of each. */
export async function useLanguage() {
  try {
    const all = await (await fetch("/words")).json();
    language = wanted(all.map((l) => l.code));
    remember(language);             // the server reads it too, for its messages and the sheets
    ({ texts, one = {}, comma } = await (await fetch(`/words/${language}`)).json());
    document.documentElement.lang = language;
    document.documentElement.dir = ["ar", "fa", "he", "ur"].includes(language) ? "rtl" : "ltr";
    translatePage(document.documentElement);
    return all;
  } catch {
    return [];                      // the page works in English too
  }
}

const SHOWN = ["placeholder", "title", "aria-label", "alt"];

// An element with words of its own is one text, and the elements inside it are {0}, {1} and so on.
// So a translator gets whole sentences and can move the parts. scripts/words.py reads it alike.
export function translatePage(root) {
  for (const e of [root, ...root.querySelectorAll("*")]) {
    for (const name of SHOWN) {
      const text = e.getAttribute(name);
      if (text) e.setAttribute(name, t(text.trim().replace(/\s+/g, " ")));
    }
    if (["SCRIPT", "STYLE"].includes(e.tagName)) continue;
    const nodes = [...e.childNodes], inside = nodes.filter((n) => n.nodeType === 1);
    if (!nodes.some((n) => n.nodeType === 3 && n.data.trim())) continue;
    const key = nodes.map((n) => n.nodeType === 3 ? n.data : n.nodeType === 1 ? `{${inside.indexOf(n)}}` : "")
      .join("").trim().replace(/\s+/g, " ");
    if (!texts[key]) continue;
    e.replaceChildren(...texts[key].split(/\{(\d+)\}/).map((part, i) => i % 2 ? inside[part] : part));
  }
}
