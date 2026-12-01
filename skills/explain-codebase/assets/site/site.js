/* explain-codebase site: all behaviour for the single-page explanation. No dependencies;
   highlight.js and Mermaid are optional and arrive later through the hooks at the bottom. */
(function () {
  "use strict";

  const data = JSON.parse(document.getElementById("site-data").textContent);
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const articles = $$("article.doc");
  const main = $("#main");
  const CODE_LINE_PX = 20; // must match --code-line in site.css
  document.documentElement.classList.add("js");
  document.body.classList.add("js");

  // ── small helpers ─────────────────────────────────────────────────────
  const store = {
    get(key, fallback) {
      try {
        const raw = localStorage.getItem(`${data.storageKey}:${key}`);
        return raw === null ? fallback : JSON.parse(raw);
      } catch (_) {
        return fallback;
      }
    },
    set(key, value) {
      try {
        localStorage.setItem(`${data.storageKey}:${key}`, JSON.stringify(value));
      } catch (_) {
        /* private mode or storage blocked: the page still works, it just forgets */
      }
    },
  };
  const escapeHtml = (text) =>
    text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const escapeRegExp = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function toast(message) {
    const el = $("#toast");
    el.textContent = message;
    el.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => (el.hidden = true), 1800);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch (_) {
      const area = document.createElement("textarea");
      area.value = text;
      document.body.append(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    toast("Copied");
  }

  // ── theme ─────────────────────────────────────────────────────────────
  const themes = ["auto", "light", "dark"];
  let theme = store.get("theme", "auto");
  function applyTheme() {
    if (theme === "auto") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", theme);
    $("#theme-button").setAttribute("aria-label", `Theme: ${theme === "auto" ? "automatic" : theme}`);
  }
  const isDark = () =>
    theme === "dark" || (theme === "auto" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  $("#theme-button").addEventListener("click", () => {
    theme = themes[(themes.indexOf(theme) + 1) % themes.length];
    store.set("theme", theme);
    applyTheme();
    renderDiagrams();
    toast(`Theme: ${theme === "auto" ? "automatic" : theme}`);
  });
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => theme === "auto" && renderDiagrams());
  applyTheme();

  // ── documents and routing ─────────────────────────────────────────────
  let current = null;
  const sidebar = $("#sidebar");
  function showDocument(article) {
    if (article === current) return;
    current = article;
    articles.forEach((a) => a.classList.toggle("active", a === article));
    $$(".nav-doc").forEach((n) => n.classList.toggle("active", n.dataset.doc === article.dataset.doc));
    document.title = `${article.dataset.title} · ${data.title}`;
    observeHeadings();
    updateReadProgress();
  }
  function route() {
    const id = decodeURIComponent(location.hash.slice(1));
    const target = id ? document.getElementById(id) : null;
    const article = (target && target.closest("article.doc")) || current || articles[0];
    showDocument(article);
    if (target && target !== article) {
      target.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" });
    } else if (!target || target === article) {
      window.scrollTo(0, 0);
    }
    closeMenu();
  }
  window.addEventListener("hashchange", route);
  document.addEventListener("click", (event) => {
    const link = event.target.closest('a[href^="#"]');
    if (link && link.getAttribute("href") === location.hash) {
      event.preventDefault();
      route(); // same hash: no hashchange event, navigate anyway
    }
  });
  $("#brand").setAttribute("href", `#${articles[0].id}`);

  // ── mobile menu ───────────────────────────────────────────────────────
  const menuButton = $("#menu-button");
  function closeMenu() {
    sidebar.classList.remove("open");
    menuButton.setAttribute("aria-expanded", "false");
  }
  menuButton.addEventListener("click", () => {
    const open = sidebar.classList.toggle("open");
    menuButton.setAttribute("aria-expanded", String(open));
  });

  // ── scroll spy and reading progress ───────────────────────────────────
  let observer = null;
  function observeHeadings() {
    if (observer) observer.disconnect();
    const headings = $$("h2[id], h3[id]", current);
    const tocLinks = new Map($$(".toc a").map((a) => [decodeURIComponent(a.getAttribute("href").slice(1)), a]));
    observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (!visible.length) return;
        $$(".toc a.current").forEach((a) => a.classList.remove("current"));
        const link = tocLinks.get(visible[0].target.id);
        if (link) {
          link.classList.add("current");
          if (sidebar.scrollHeight > sidebar.clientHeight) link.scrollIntoView({ block: "nearest" });
        }
      },
      { rootMargin: "-60px 0px -70% 0px" },
    );
    headings.forEach((h) => observer.observe(h));
  }
  function updateReadProgress() {
    const max = document.documentElement.scrollHeight - window.innerHeight;
    $("#read-progress").style.width = `${max > 0 ? Math.min(100, (window.scrollY / max) * 100) : 0}%`;
  }
  window.addEventListener("scroll", updateReadProgress, { passive: true });

  // ── sections marked as read ───────────────────────────────────────────
  const done = new Set(store.get("done", []));
  const sections = [];
  articles.forEach((article) => {
    if (article.dataset.doc === "watch") return;
    $$("h2[id]", article).forEach((h) => {
      const label = document.createElement("span");
      label.className = "heading-text";
      while (h.firstChild) label.append(h.firstChild);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "done-toggle";
      button.dataset.section = h.id;
      h.append(label, button);
      sections.push(h.id);
    });
  });
  function refreshDone() {
    $$(".done-toggle").forEach((b) => {
      const isDone = done.has(b.dataset.section);
      b.setAttribute("aria-pressed", String(isDone));
      b.textContent = isDone ? "✓ Read" : "Mark read";
    });
    $$(".toc a").forEach((a) => a.classList.toggle("done", done.has(decodeURIComponent(a.getAttribute("href").slice(1)))));
    const count = sections.filter((s) => done.has(s)).length;
    $("#progress-meter").hidden = sections.length < 3;
    $("#progress-text").textContent = `${count} of ${sections.length}`;
    $("#progress-fill").style.width = `${sections.length ? (count / sections.length) * 100 : 0}%`;
  }
  document.addEventListener("click", (event) => {
    const button = event.target.closest(".done-toggle");
    if (!button) return;
    const id = button.dataset.section;
    done.has(id) ? done.delete(id) : done.add(id);
    store.set("done", Array.from(done));
    refreshDone();
  });
  refreshDone();

  // ── search ────────────────────────────────────────────────────────────
  // Text of a block with a space between its pieces, so table cells don't run together.
  function textOf(node) {
    const parts = [];
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    let text;
    while ((text = walker.nextNode())) parts.push(text.nodeValue);
    return parts.join(" ").replace(/\s+/g, " ");
  }
  const index = [];
  articles.forEach((article) => {
    const docTitle = article.dataset.title;
    let entry = { id: article.id, title: docTitle, doc: docTitle, text: "" };
    index.push(entry);
    for (const node of Array.from(article.children)) {
      if (/^H[1-3]$/.test(node.tagName) && node.id) {
        const title = (node.querySelector(".heading-text") || node).textContent.trim();
        entry = { id: node.id, title, doc: docTitle, text: "" };
        index.push(entry);
      } else if (!node.classList.contains("diagram")) {
        entry.text += " " + textOf(node);
      }
    }
  });
  const searchInput = $("#search");
  const results = $("#search-results");
  let selected = -1;
  function snippet(text, terms) {
    const lower = text.toLowerCase();
    const at = Math.max(0, Math.min(...terms.map((t) => lower.indexOf(t)).filter((i) => i >= 0)) - 50);
    let piece = (at > 0 ? "…" : "") + text.slice(at, at + 150).trim() + (text.length > at + 150 ? "…" : "");
    piece = escapeHtml(piece);
    terms.forEach((t) => (piece = piece.replace(new RegExp(escapeRegExp(escapeHtml(t)), "gi"), (m) => `<mark>${m}</mark>`)));
    return piece;
  }
  function search(query) {
    const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
    results.hidden = !terms.length;
    selected = -1;
    if (!terms.length) return;
    const scored = index
      .map((e) => {
        const title = e.title.toLowerCase();
        const text = e.text.toLowerCase();
        if (!terms.every((t) => title.includes(t) || text.includes(t))) return null;
        const score = terms.reduce((s, t) => s + (title.includes(t) ? 10 : 0) + Math.min(5, text.split(t).length - 1), 0);
        return { e, score };
      })
      .filter(Boolean)
      .sort((a, b) => b.score - a.score)
      .slice(0, 20);
    results.innerHTML = scored.length
      ? scored
          .map(({ e }) => {
            const text = e.text.trim() ? `<span class="result-text">${snippet(e.text.trim(), terms)}</span>` : "";
            return `<li><a href="#${encodeURIComponent(e.id)}" role="option"><span class="result-title">${escapeHtml(e.title)}</span><span class="result-doc">${escapeHtml(e.doc)}</span>${text}</a></li>`;
          })
          .join("")
      : '<li class="empty">No matches</li>';
  }
  let searchTimer = null;
  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => search(searchInput.value), 80);
  });
  searchInput.addEventListener("keydown", (event) => {
    const links = $$("a", results);
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      selected = Math.max(0, Math.min(links.length - 1, selected + (event.key === "ArrowDown" ? 1 : -1)));
      links.forEach((a, i) => a.setAttribute("aria-selected", String(i === selected)));
    } else if (event.key === "Enter" && links.length) {
      links[Math.max(selected, 0)].click();
    } else if (event.key === "Escape") {
      searchInput.value = "";
      search("");
      searchInput.blur();
    }
  });
  results.addEventListener("click", (event) => {
    if (event.target.closest("a")) {
      results.hidden = true;
      closeMenu();
    }
  });
  function focusSearch() {
    sidebar.classList.add("open");
    searchInput.focus();
    searchInput.select();
  }
  $("#search-button").addEventListener("click", focusSearch);
  document.addEventListener("keydown", (event) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) || document.activeElement.isContentEditable;
    if (event.key === "/" && !typing) {
      event.preventDefault();
      focusSearch();
    } else if (event.key === "Escape") {
      closeCode();
      closeLightbox();
      closeMenu();
    }
  });

  // ── code panel ────────────────────────────────────────────────────────
  const panel = $("#code-panel");
  const codeBody = $("#code-body");
  let lastRef = "";
  function parseRef(ref) {
    const match = /^(.*?)(?::(\d+)(?:-(\d+))?)?$/.exec(ref);
    const start = match[2] ? Number(match[2]) : null;
    return { path: match[1], start, end: match[3] ? Number(match[3]) : start };
  }
  function onlineUrl(path, start, end) {
    if (!data.permalinkBase) return null;
    const lines = start ? (data.permalinkStyle === "gitlab" ? `#L${start}-${end}` : `#L${start}-L${end}`) : "";
    return `${data.permalinkBase}/${path.split("/").map(encodeURIComponent).join("/")}${lines}`;
  }
  function filesUnder(dir) {
    return Object.keys(data.snippets || {}).filter((p) => p.startsWith(dir)).sort();
  }
  function canOpen(ref) {
    const { path } = parseRef(ref);
    return path.endsWith("/") ? filesUnder(path).length > 0 : Boolean(data.snippets && data.snippets[path]);
  }
  function highlightBlock(code, language) {
    if (!window.hljs || !language || language === "plaintext") return;
    try {
      code.innerHTML = window.hljs.highlight(code.textContent, { language, ignoreIllegals: true }).value;
    } catch (_) {
      /* unknown language: leave it plain */
    }
  }
  function openCode(ref) {
    const { path, start, end } = parseRef(ref);
    lastRef = ref;
    panel.hidden = false;
    codeBody.innerHTML = "";
    $("#code-path").textContent = path;
    const online = onlineUrl(path.replace(/\/$/, ""), start, end);
    $("#code-online").hidden = !online;
    if (online) $("#code-online").href = online;
    if (path.endsWith("/")) {
      $("#code-lines").textContent = "folder";
      const list = document.createElement("ul");
      list.className = "file-list";
      filesUnder(path).forEach((file) => {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = file;
        button.addEventListener("click", () => openCode(file));
        item.append(button);
        list.append(item);
      });
      codeBody.append(list);
      codeBody.focus();
      return;
    }
    const snip = data.snippets[path];
    $("#code-lines").textContent = start ? (end && end !== start ? `lines ${start}–${end}` : `line ${start}`) : `${snip.total} lines`;
    let firstBand = null;
    snip.chunks.forEach(([first, lines], k) => {
      if (k > 0 || first > 1) {
        const gap = document.createElement("div");
        gap.className = "code-gap";
        gap.textContent = `⋯ lines ${k > 0 ? snip.chunks[k - 1][0] + snip.chunks[k - 1][1].length : 1}–${first - 1} not shown`;
        codeBody.append(gap);
      }
      const chunk = document.createElement("div");
      chunk.className = "code-chunk";
      const gutter = document.createElement("pre");
      gutter.className = "gutter";
      gutter.textContent = lines.map((_, i) => first + i).join("\n");
      const source = document.createElement("pre");
      source.className = "source";
      const code = document.createElement("code");
      code.textContent = lines.join("\n");
      highlightBlock(code, snip.lang);
      source.append(code);
      chunk.append(gutter, source);
      const last = first + lines.length - 1;
      if (start && end >= first && start <= last) {
        const band = document.createElement("div");
        band.className = "code-band";
        const from = Math.max(start, first);
        const to = Math.min(end, last);
        band.style.top = `${(from - first) * CODE_LINE_PX}px`;
        band.style.height = `${(to - from + 1) * CODE_LINE_PX}px`;
        chunk.append(band);
        firstBand = firstBand || band;
      }
      codeBody.append(chunk);
    });
    if (start && snip.chunks.length && snip.chunks[snip.chunks.length - 1][0] + snip.chunks[snip.chunks.length - 1][1].length - 1 < snip.total) {
      const tail = document.createElement("div");
      tail.className = "code-gap";
      tail.textContent = `⋯ ${snip.total} lines in the file`;
      codeBody.append(tail);
    }
    requestAnimationFrame(() => {
      codeBody.scrollTop = firstBand ? Math.max(0, firstBand.offsetTop + firstBand.parentElement.offsetTop - codeBody.clientHeight / 3) : 0;
      codeBody.focus({ preventScroll: true });
    });
  }
  function closeCode() {
    panel.hidden = true;
  }
  $("#code-close").addEventListener("click", closeCode);
  $("#code-copy").addEventListener("click", () => copyText(lastRef));
  document.addEventListener("click", (event) => {
    const el = event.target.closest("[data-ref]");
    if (!el || !canOpen(el.dataset.ref)) return;
    event.preventDefault();
    openCode(el.dataset.ref);
  });
  document.addEventListener("keydown", (event) => {
    const el = event.target.closest && event.target.closest("code.ref[data-ref]");
    if (el && (event.key === "Enter" || event.key === " ") && canOpen(el.dataset.ref)) {
      event.preventDefault();
      openCode(el.dataset.ref);
    }
  });

  // ── glossary tooltips ─────────────────────────────────────────────────
  const tooltip = $("#tooltip");
  const terms = (data.glossary || [])
    .filter(([term]) => term && term.length > 1)
    .sort((a, b) => b[0].length - a[0].length)
    .map(([term, definition]) => {
      const acronym = term === term.toUpperCase();
      const edge = /^\w/.test(term) ? "\\b" : "";
      const tail = /\w$/.test(term) ? "\\b" : "";
      return { term, definition, pattern: new RegExp(`${edge}${escapeRegExp(term)}${tail}`, acronym ? "" : "i") };
    });
  function markTerms(article) {
    if (!terms.length || article.dataset.doc === "watch") return;
    let used = new Set();
    const walker = document.createTreeWalker(article, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        if (node.nodeType === Node.ELEMENT_NODE) {
          return /^(CODE|PRE|A|H1|H2|H3|H4|BUTTON|TABLE)$/.test(node.tagName) || node.classList.contains("term") || node.classList.contains("diagram")
            ? NodeFilter.FILTER_REJECT
            : NodeFilter.FILTER_SKIP;
        }
        return NodeFilter.FILTER_ACCEPT;
      },
    });
    // Each section (from one h2 to the next) explains a term once, at its first mention.
    const sectionOf = new Map();
    let section = 0;
    for (const child of Array.from(article.children)) {
      if (child.tagName === "H2") section += 1;
      sectionOf.set(child, section);
    }
    const jobs = [];
    let lastSection = -1;
    let node;
    while ((node = walker.nextNode())) {
      let top = node.parentElement;
      while (top && top.parentElement !== article) top = top.parentElement;
      const s = sectionOf.get(top) ?? 0;
      if (s !== lastSection) {
        used = new Set();
        lastSection = s;
      }
      const found = [];
      for (const t of terms) {
        if (used.has(t.term)) continue;
        const match = t.pattern.exec(node.nodeValue);
        const overlaps = match && found.some((f) => match.index < f.index + f.length && f.index < match.index + match[0].length);
        if (match && !overlaps) {
          found.push({ index: match.index, length: match[0].length, t });
          used.add(t.term);
        }
      }
      if (found.length) jobs.push({ node, found: found.sort((a, b) => b.index - a.index) });
    }
    for (const { node: textNode, found } of jobs) {
      // Right to left, so the earlier offsets in the same text stay valid after each split.
      for (const { index: at, length, t } of found) {
        const target = textNode.splitText(at);
        target.splitText(length);
        const span = document.createElement("span");
        span.className = "term";
        span.tabIndex = 0;
        span.dataset.term = t.term;
        span.dataset.definition = t.definition;
        target.replaceWith(span);
        span.append(target);
      }
    }
  }
  articles.forEach(markTerms);
  function showTip(el) {
    tooltip.innerHTML = `<strong>${escapeHtml(el.dataset.term)}</strong>${escapeHtml(el.dataset.definition)}`;
    tooltip.hidden = false;
    const r = el.getBoundingClientRect();
    const t = tooltip.getBoundingClientRect();
    const left = Math.min(Math.max(8, r.left + r.width / 2 - t.width / 2), window.innerWidth - t.width - 8);
    const top = r.top - t.height - 8 > 8 ? r.top - t.height - 8 : r.bottom + 8;
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }
  const hideTip = () => (tooltip.hidden = true);
  document.addEventListener("mouseover", (e) => e.target.closest(".term") && showTip(e.target.closest(".term")));
  document.addEventListener("mouseout", (e) => e.target.closest(".term") && hideTip());
  document.addEventListener("focusin", (e) => (e.target.classList && e.target.classList.contains("term") ? showTip(e.target) : hideTip()));
  window.addEventListener("scroll", hideTip, { passive: true });

  // ── copy buttons on code blocks ───────────────────────────────────────
  $$("article pre > code").forEach((code) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy-button";
    button.textContent = "Copy";
    button.addEventListener("click", () => copyText(code.textContent));
    code.parentElement.append(button);
  });
  window.siteHighlight = () => {
    $$("article pre > code[class*='language-']").forEach((code) => {
      const language = code.className.replace(/.*language-(\S+).*/, "$1");
      if (window.hljs.getLanguage(language)) highlightBlock(code, language);
    });
  };
  if (window.hljs) window.siteHighlight();

  // ── diagrams ──────────────────────────────────────────────────────────
  let mermaid = null;
  let renderCount = 0;
  const diagrams = $$(".diagram");
  diagrams.forEach((d) => {
    const pre = $("pre.mermaid", d);
    d.dataset.source = pre.textContent;
  });
  function nodePaths(source) {
    const map = new Map();
    source.split("\n").forEach((line) => {
      const m = /^\s*%%\s*([A-Za-z_]\w*)\s*:\s*(\S+?)\/?\s*$/.exec(line);
      if (m) map.set(m[1], m[2]);
    });
    return map;
  }
  function refFor(text) {
    for (const token of text.split(/[\s,·()[\]{}"'`]+/)) {
      const candidate = token.replace(/^\.\//, "").replace(/[:;.,]+$/, "");
      if (!candidate || !/[/.]/.test(candidate)) continue;
      const clean = candidate.replace(/\/$/, "");
      if (data.snippets && data.snippets[clean]) return clean;
      if (filesUnder(`${clean}/`).length) return `${clean}/`;
    }
    return null;
  }
  function linkNodes(container, source) {
    const explicit = nodePaths(source);
    $$("g.node", container).forEach((node) => {
      const id = (/^flowchart-(.+)-\d+$/.exec(node.id) || [])[1];
      const mapped = id && explicit.get(id);
      const ref = mapped ? (data.snippets[mapped] ? mapped : filesUnder(`${mapped}/`).length ? `${mapped}/` : null) : refFor(node.textContent);
      if (!ref) return;
      node.classList.add("linked");
      node.setAttribute("tabindex", "0");
      node.setAttribute("role", "button");
      node.setAttribute("aria-label", `Open ${ref}`);
      const open = () => openCode(ref);
      node.addEventListener("click", open);
      node.addEventListener("keydown", (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), open()));
    });
  }
  async function renderDiagrams() {
    if (!mermaid) return;
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: isDark() ? "dark" : "neutral",
      fontFamily: getComputedStyle(document.body).fontFamily,
      flowchart: { curve: "basis", htmlLabels: true },
    });
    for (const d of diagrams) {
      const source = d.dataset.source;
      try {
        renderCount += 1;
        const { svg } = await mermaid.render(`mmd-${renderCount}`, source);
        let out = $(".diagram-svg", d);
        if (!out) {
          out = document.createElement("div");
          out.className = "diagram-svg";
          d.append(out);
          const tools = document.createElement("div");
          tools.className = "diagram-tools";
          const expand = document.createElement("button");
          expand.type = "button";
          expand.className = "button";
          expand.textContent = "Expand";
          expand.addEventListener("click", () => openLightbox(out));
          tools.append(expand);
          d.append(tools);
        }
        out.innerHTML = svg;
        d.classList.add("rendered");
        d.classList.remove("failed");
        linkNodes(out, source);
      } catch (error) {
        d.classList.add("failed");
        if (!$(".note", d)) {
          const note = document.createElement("span");
          note.className = "note";
          note.textContent = `This diagram's source has an error: ${String(error.message || error).split("\n")[0]}`;
          d.append(note);
        }
      }
    }
  }
  window.siteMermaid = (m) => {
    mermaid = m;
    renderDiagrams();
  };
  window.siteMermaidFailed = () => {
    diagrams.forEach((d) => {
      const note = document.createElement("span");
      note.className = "note";
      note.textContent = "Diagram source shown: the drawing library couldn't load (offline?).";
      d.append(note);
    });
  };

  // ── drawn diagrams (diagram.py): light up relations, open code ────────
  function xdRef(path) {
    if (!path) return null;
    const { path: file, start } = parseRef(path.replace(/\/$/, ""));
    if (data.snippets && data.snippets[file]) return start ? `${file}:${start}` : file;
    return filesUnder(`${file}/`).length ? `${file}/` : null;
  }
  function wireXd(svg, { openable = true, onOpen = null } = {}) {
    const nodes = $$(".xd-node", svg);
    const edges = $$(".xd-edge", svg);
    const labels = $$(".xd-label", svg);
    const relations = new Map();
    const relate = (a, b, i) => {
      if (!relations.has(a)) relations.set(a, { edges: new Set(), near: new Set() });
      relations.get(a).edges.add(i);
      relations.get(a).near.add(b);
    };
    edges.forEach((e) => {
      relate(e.dataset.from, e.dataset.to, e.dataset.i);
      relate(e.dataset.to, e.dataset.from, e.dataset.i);
    });
    let pinned = null;
    function show(focus) {
      // focus: {node} or {edge}; null clears.
      svg.classList.toggle("xd-focus", Boolean(focus));
      let lit = new Set();
      let near = new Set();
      let centre = null;
      if (focus && focus.node) {
        const r = relations.get(focus.node) || { edges: new Set(), near: new Set() };
        lit = r.edges;
        near = r.near;
        centre = focus.node;
      } else if (focus && focus.edge) {
        const e = edges.find((x) => x.dataset.i === focus.edge);
        lit = new Set([focus.edge]);
        near = new Set(e ? [e.dataset.from, e.dataset.to] : []);
      }
      nodes.forEach((n) => {
        n.classList.toggle("hi", n.dataset.id === centre);
        n.classList.toggle("near", near.has(n.dataset.id));
      });
      edges.forEach((e) => e.classList.toggle("hi", lit.has(e.dataset.i)));
      labels.forEach((l) => l.classList.toggle("hi", lit.has(l.dataset.i)));
      if (svg.classList.contains("xd-hover-labels")) declutter(labels.filter((l) => lit.has(l.dataset.i)));
    }
    function declutter(shown) {
      // Labels that only appear on hover were never spread apart: nudge the shown ones down.
      labels.forEach((l) => l.removeAttribute("transform"));
      const placed = [];
      shown
        .map((l) => ({ l, b: l.getBBox() }))
        .sort((a, b) => a.b.y - b.b.y)
        .forEach(({ l, b }) => {
          let dy = 0;
          for (const p of placed) {
            const overlapX = b.x < p.x + p.width && p.x < b.x + b.width;
            if (overlapX && b.y + dy < p.y + p.height + 3 && p.y < b.y + dy + b.height) dy = p.y + p.height + 3 - b.y;
          }
          if (dy) l.setAttribute("transform", `translate(0 ${dy.toFixed(1)})`);
          placed.push({ x: b.x, y: b.y + dy, width: b.width, height: b.height });
        });
    }
    const hover = (focus) => () => pinned || show(focus);
    const leave = () => pinned || show(null);
    nodes.forEach((n) => {
      const id = n.dataset.id;
      const ref = openable ? xdRef(n.dataset.path) : null;
      n.setAttribute("tabindex", "0");
      n.setAttribute("role", "button");
      const title = $("text", n) ? $("text", n).textContent : id;
      n.setAttribute("aria-label", ref ? `${title}: open ${ref}` : `${title}: show its connections`);
      if (ref) n.classList.add("linked");
      n.addEventListener("pointerenter", hover({ node: id }));
      n.addEventListener("pointerleave", leave);
      n.addEventListener("focus", () => show({ node: id }));
      n.addEventListener("blur", leave);
      const activate = (touch) => {
        if (ref && !(touch && pinned !== id)) {
          if (onOpen) onOpen();
          openCode(ref);
          return;
        }
        pinned = pinned === id ? null : id;
        show(pinned ? { node: id } : null);
      };
      n.addEventListener("click", (event) => {
        event.stopPropagation();
        activate(event.pointerType === "touch");
      });
      n.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          activate(false);
        }
      });
    });
    [...edges, ...labels].forEach((el) => {
      el.addEventListener("pointerenter", hover({ edge: el.dataset.i }));
      el.addEventListener("pointerleave", leave);
    });
    svg.addEventListener("click", () => {
      pinned = null;
      show(null);
    });
  }
  $$(".xdiagram").forEach((figure) => {
    const svg = $("svg", figure);
    if (!svg) return;
    wireXd(svg);
    const expand = $(".xd-expand", figure);
    if (expand) expand.addEventListener("click", () => openLightbox($(".xd-scroll", figure)));
  });

  // ── diagram lightbox: zoom and pan ────────────────────────────────────
  const lightbox = $("#lightbox");
  const stage = $("#lightbox-stage");
  let view = { scale: 1, x: 0, y: 0 };
  let svgEl = null;
  function applyView() {
    if (svgEl) svgEl.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
  }
  function fit() {
    if (!svgEl) return;
    const box = svgEl.getBBox ? svgEl.getBoundingClientRect() : { width: 800, height: 600 };
    const width = box.width / view.scale;
    const height = box.height / view.scale;
    const scale = Math.min((stage.clientWidth - 40) / width, (stage.clientHeight - 40) / height, 3);
    view = { scale, x: (stage.clientWidth - width * scale) / 2, y: (stage.clientHeight - height * scale) / 2 };
    applyView();
  }
  function openLightbox(container) {
    const original = $("svg", container);
    if (!original) return;
    stage.innerHTML = "";
    svgEl = original.cloneNode(true);
    svgEl.removeAttribute("style");
    svgEl.setAttribute("width", original.getBoundingClientRect().width);
    svgEl.setAttribute("height", original.getBoundingClientRect().height);
    stage.append(svgEl);
    if (svgEl.classList.contains("xd")) wireXd(svgEl, { onOpen: closeLightbox });
    lightbox.hidden = false;
    view = { scale: 1, x: 0, y: 0 };
    requestAnimationFrame(fit);
    $("#lightbox-close").focus();
  }
  function closeLightbox() {
    lightbox.hidden = true;
    stage.innerHTML = "";
    svgEl = null;
  }
  $("#lightbox-close").addEventListener("click", closeLightbox);
  stage.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      const rect = stage.getBoundingClientRect();
      const px = event.clientX - rect.left;
      const py = event.clientY - rect.top;
      const factor = Math.exp(-event.deltaY * 0.0015);
      const scale = Math.min(12, Math.max(0.2, view.scale * factor));
      view.x = px - ((px - view.x) * scale) / view.scale;
      view.y = py - ((py - view.y) * scale) / view.scale;
      view.scale = scale;
      applyView();
    },
    { passive: false },
  );
  let drag = null;
  stage.addEventListener("pointerdown", (e) => {
    drag = { x: e.clientX - view.x, y: e.clientY - view.y };
    stage.classList.add("dragging");
    stage.setPointerCapture(e.pointerId);
  });
  stage.addEventListener("pointermove", (e) => {
    if (!drag) return;
    view.x = e.clientX - drag.x;
    view.y = e.clientY - drag.y;
    applyView();
  });
  stage.addEventListener("pointerup", () => {
    drag = null;
    stage.classList.remove("dragging");
  });
  stage.addEventListener("dblclick", fit);

  // ── video chapters ────────────────────────────────────────────────────
  const video = $("#video");
  if (video) {
    const buttons = $$(".chapter");
    buttons.forEach((b) =>
      b.addEventListener("click", () => {
        video.currentTime = Number(b.dataset.time);
        video.play();
      }),
    );
    video.addEventListener("timeupdate", () => {
      let active = null;
      buttons.forEach((b) => Number(b.dataset.time) <= video.currentTime + 0.25 && (active = b));
      buttons.forEach((b) => b.classList.toggle("current", b === active));
    });
  }

  route();
})();
