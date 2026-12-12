const FORBIDDEN_TAGS = new Set([
  "SCRIPT",
  "IFRAME",
  "OBJECT",
  "EMBED",
  "STYLE",
  "FORM",
  "LINK",
  "META",
  "BASE",
]);

function isUnsafeUrl(value) {
  const normalized = Array.from(String(value || ""))
    .filter((ch) => ch.charCodeAt(0) > 31 && ch.charCodeAt(0) !== 127)
    .join("")
    .replace(/\s+/g, "")
    .toLowerCase();
  return (
    normalized.startsWith("javascript:") ||
    normalized.startsWith("vbscript:") ||
    normalized.startsWith("data:text/html")
  );
}

export function sanitizeHtml(html) {
  const raw = String(html || "");
  if (!raw) return "";
  if (typeof window === "undefined" || typeof window.DOMParser === "undefined") {
    return raw.replace(/<script[\s\S]*?>[\s\S]*?<\/script>/gi, "");
  }

  const parser = new window.DOMParser();
  const doc = parser.parseFromString(raw, "text/html");
  const root = doc.body;
  if (!root) return "";

  const walk = (node) => {
    const children = Array.from(node.children || []);
    for (const child of children) {
      if (FORBIDDEN_TAGS.has(child.tagName)) {
        child.remove();
        continue;
      }
      for (const attr of Array.from(child.attributes || [])) {
        const attrName = attr.name.toLowerCase();
        if (attrName.startsWith("on")) {
          child.removeAttribute(attr.name);
          continue;
        }
        if ((attrName === "href" || attrName === "src" || attrName === "xlink:href") && isUnsafeUrl(attr.value)) {
          child.removeAttribute(attr.name);
        }
      }
      walk(child);
    }
  };

  walk(root);

  // Wrap tables in a horizontally scrollable container so wide tables never break layout
  const tables = Array.from(root.querySelectorAll("table"));
  for (const table of tables) {
    if (table.parentElement && table.parentElement.classList.contains("markdown-table-wrap")) {
      continue;
    }
    const wrapper = doc.createElement("div");
    wrapper.className = "markdown-table-wrap";
    table.parentNode.insertBefore(wrapper, table);
    wrapper.appendChild(table);
  }

  return root.innerHTML;
}
