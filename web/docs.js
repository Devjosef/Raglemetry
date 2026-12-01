const API_BASE = window.RAGLEMETRY_API || "";

const scroller = document.getElementById("docs");
const nav = document.getElementById("docs-nav");
const content = document.getElementById("docs-content");

let pages = [];

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function slugify(text) {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
}

function resolveHref(href) {
  if (/^https?:\/\//i.test(href)) return { href, external: true };
  const page = href.match(/^([a-z0-9-]+)\.md$/i);
  if (page) return { href: `#${page[1].toLowerCase()}`, external: false };
  return null;
}

function renderInline(parent, text) {
  const pattern = /`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)\s]+)\)/g;
  let last = 0;
  let match;

  while ((match = pattern.exec(text)) !== null) {
    parent.append(text.slice(last, match.index));
    if (match[1] !== undefined) {
      parent.appendChild(el("code", "", match[1]));
    } else if (match[2] !== undefined) {
      const strong = el("strong");
      renderInline(strong, match[2]);
      parent.appendChild(strong);
    } else {
      const target = resolveHref(match[4]);
      if (target) {
        const link = el("a", "", match[3]);
        link.href = target.href;
        if (target.external) {
          link.target = "_blank";
          link.rel = "noopener noreferrer";
        }
        parent.appendChild(link);
      } else {
        parent.append(match[3]);
      }
    }
    last = match.index + match[0].length;
  }
  parent.append(text.slice(last));
}

function splitRow(line) {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split(/(?<!\\)\|/)
    .map((cell) => cell.trim().replace(/\\\|/g, "|"));
}

function isTableStart(lines, index) {
  return /^\s*\|/.test(lines[index]) && index + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[index + 1]);
}

function isBlockStart(lines, index) {
  const line = lines[index];
  return (
    /^```/.test(line) ||
    /^#{1,4}\s/.test(line) ||
    /^\s*([-*]|\d+\.)\s+/.test(line) ||
    /^>\s?/.test(line) ||
    isTableStart(lines, index)
  );
}

function renderMarkdown(text) {
  const fragment = document.createDocumentFragment();
  const outline = [];
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (!line.trim()) {
      i += 1;
      continue;
    }

    if (/^```/.test(line)) {
      const body = [];
      i += 1;
      while (i < lines.length && !/^```/.test(lines[i])) {
        body.push(lines[i]);
        i += 1;
      }
      i += 1;
      const pre = el("pre");
      pre.appendChild(el("code", "", body.join("\n")));
      fragment.appendChild(pre);
      continue;
    }

    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      const level = heading[1].length;
      const node = el(`h${level}`);
      renderInline(node, heading[2]);
      node.id = slugify(heading[2]);
      if (level === 2) outline.push({ id: node.id, text: heading[2] });
      fragment.appendChild(node);
      i += 1;
      continue;
    }

    if (isTableStart(lines, i)) {
      const table = el("table");
      const head = el("thead");
      const headRow = el("tr");
      splitRow(lines[i]).forEach((cell) => {
        const th = el("th");
        renderInline(th, cell);
        headRow.appendChild(th);
      });
      head.appendChild(headRow);
      table.appendChild(head);
      i += 2;

      const body = el("tbody");
      while (i < lines.length && /^\s*\|/.test(lines[i])) {
        const row = el("tr");
        splitRow(lines[i]).forEach((cell) => {
          const td = el("td");
          renderInline(td, cell);
          row.appendChild(td);
        });
        body.appendChild(row);
        i += 1;
      }
      table.appendChild(body);
      const wrapper = el("div", "table-wrap");
      wrapper.appendChild(table);
      fragment.appendChild(wrapper);
      continue;
    }

    const bullet = line.match(/^\s*([-*]|\d+\.)\s+(.*)$/);
    if (bullet) {
      const list = el(/\d/.test(bullet[1]) ? "ol" : "ul");
      while (i < lines.length) {
        const item = lines[i].match(/^\s*([-*]|\d+\.)\s+(.*)$/);
        if (!item) break;
        const li = el("li");
        let textLine = item[2];
        i += 1;
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*([-*]|\d+\.)\s+/.test(lines[i])) {
          textLine += ` ${lines[i].trim()}`;
          i += 1;
        }
        renderInline(li, textLine);
        list.appendChild(li);
      }
      fragment.appendChild(list);
      continue;
    }

    if (/^>\s?/.test(line)) {
      const quote = el("blockquote");
      const parts = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) {
        parts.push(lines[i].replace(/^>\s?/, ""));
        i += 1;
      }
      renderInline(quote, parts.join(" "));
      fragment.appendChild(quote);
      continue;
    }

    const parts = [];
    while (i < lines.length && lines[i].trim() && !(parts.length && isBlockStart(lines, i))) {
      parts.push(lines[i].trim());
      i += 1;
    }
    const paragraph = el("p");
    renderInline(paragraph, parts.join(" "));
    fragment.appendChild(paragraph);
  }

  return { fragment, outline };
}

function currentSlug() {
  const slug = decodeURIComponent(location.hash.replace(/^#/, "")).split("/")[0];
  return pages.some((page) => page.slug === slug) ? slug : pages[0].slug;
}

function renderNav(activeSlug, outline) {
  nav.replaceChildren();
  pages.forEach((page) => {
    const link = el("a", page.slug === activeSlug ? "active" : "", page.title);
    link.href = `#${page.slug}`;
    nav.appendChild(link);

    if (page.slug === activeSlug && outline.length) {
      const sub = el("div", "docs-outline");
      outline.forEach((entry) => {
        const anchor = el("button", "outline-link", entry.text);
        anchor.type = "button";
        anchor.addEventListener("click", () => {
          document.getElementById(entry.id)?.scrollIntoView({ behavior: "smooth", block: "start" });
        });
        sub.appendChild(anchor);
      });
      nav.appendChild(sub);
    }
  });
}

function renderPager(activeSlug) {
  const index = pages.findIndex((page) => page.slug === activeSlug);
  const pager = el("div", "pager");

  [[pages[index - 1], "Previous"], [pages[index + 1], "Next"]].forEach(([page, label]) => {
    if (!page) {
      pager.appendChild(el("span"));
      return;
    }
    const link = el("a", "pager-link");
    link.href = `#${page.slug}`;
    link.append(el("span", "pager-label", label), el("span", "pager-title", page.title));
    pager.appendChild(link);
  });
  return pager;
}

async function showPage() {
  const slug = currentSlug();
  const page = pages.find((entry) => entry.slug === slug);

  try {
    const response = await fetch(`${API_BASE}/docs-src/${encodeURIComponent(page.file)}`);
    if (!response.ok) throw new Error(`The server returned ${response.status}.`);
    const { fragment, outline } = renderMarkdown(await response.text());

    content.replaceChildren(fragment, renderPager(slug));
    renderNav(slug, outline);
    document.title = `${page.title} | Raglemetry`;
    scroller.scrollTo(0, 0);
  } catch (error) {
    content.replaceChildren(el("p", "", `Could not load this page. ${error.message}`));
  }
}

async function init() {
  try {
    const response = await fetch(`${API_BASE}/api/docs`);
    if (!response.ok) throw new Error(`The server returned ${response.status}.`);
    pages = await response.json();
    if (!pages.length) throw new Error("No documentation pages found.");
    await showPage();
    window.addEventListener("hashchange", showPage);
  } catch (error) {
    content.replaceChildren(el("p", "", `Could not load the documentation. ${error.message}`));
  }
}

init();
