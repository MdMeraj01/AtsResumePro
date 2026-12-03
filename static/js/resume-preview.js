// Draws the resume for the live preview from a template spec. Mirrors backend/pdf/pdf_renderer.py and style.py.
(function () {
  var ATS = (window.ATS = window.ATS || {});
  var PAGE_W = 794, PAGE_H = 1123; // A4 at 96 dpi

  var ALIGN = { left: 1, center: 1, right: 1, justify: 1 };
  function escHtml(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function alignOf(el) {
    var m = /text-align\s*:\s*(left|center|right|justify|start)/i.exec(el.getAttribute("style") || "");
    var a = (el.getAttribute("align") || (m && m[1]) || "").toLowerCase();
    if (a === "start") a = "left";
    return ALIGN[a] ? a : "";
  }
  function walkRich(node, out) {
    node.childNodes.forEach(function (ch) {
      if (ch.nodeType === 3) { out.push(escHtml(ch.nodeValue)); return; }
      if (ch.nodeType !== 1) return;
      var t = ch.tagName.toLowerCase(), inner = [];
      walkRich(ch, inner);
      var h = inner.join(""), raw = ch.getAttribute("style") || "", a = alignOf(ch);
      var attr = a && a !== "left" ? ' align="' + a + '"' : "";
      if (t === "span" || t === "font") {
        if (/font-weight\s*:\s*(bold|[6-9]00)/i.test(raw)) h = "<b>" + h + "</b>";
        if (/font-style\s*:\s*italic/i.test(raw)) h = "<i>" + h + "</i>";
        if (/text-decoration[^;]*underline/i.test(raw)) h = "<u>" + h + "</u>";
        out.push(h);
      } else if (t === "b" || t === "strong") out.push("<b>" + h + "</b>");
      else if (t === "i" || t === "em") out.push("<i>" + h + "</i>");
      else if (t === "u") out.push("<u>" + h + "</u>");
      else if (t === "br") out.push("<br>");
      else if (t === "ul" || t === "ol") out.push("<" + t + ">" + (attr ? h.replace(/<li>/g, "<li" + attr + ">") : h) + "</" + t + ">");
      else if (t === "li") out.push("<li" + attr + ">" + h + "</li>");
      else if (t === "p" || t === "div") {
        if (/<(p|ul|ol)[ >]/.test(h)) out.push(attr ? h.replace(/<(li|p)>/g, "<$1" + attr + ">") : h);
        else out.push("<p" + attr + ">" + h + "</p>");
      } else out.push(h);
    });
  }
  function parseRich(html) { return new DOMParser().parseFromString("<body>" + (html || ""), "text/html").body; }
  if (typeof ATS.plain !== "function") {
    ATS.plain = function (html) { return (parseRich(html).textContent || "").replace(/\u00a0/g, " ").trim(); };
  }
  if (typeof ATS.sanitize !== "function") {
    ATS.sanitize = function (html) {
      var out = [];
      walkRich(parseRich(String(html || "").slice(0, 12000)), out);
      var h = out.join("").replace(/(<br>|<p><\/p>|<p><br><\/p>)+$/g, "");
      return ATS.plain(h) ? h.slice(0, 8000) : "";
    };
  }

  function readJSON(id, dataAttr, fallback) {
    var el = document.getElementById(id);
    if (el) {
      try { return JSON.parse(el.textContent); } catch (e) {}
    }
    var cfg = document.getElementById("builder") || document.getElementById("builderRuntimeConfig");
    if (cfg && cfg.dataset && cfg.dataset[dataAttr]) {
      try { return JSON.parse(cfg.dataset[dataAttr]); } catch (e) {}
    }
    return fallback;
  }
  ATS.TEMPLATES = readJSON("tpl-data", "specs", []);          // ordered list of template specs
  ATS.FONTS = readJSON("font-data", "fonts", []);             // [{id, label, stack}]
  ATS.SIZES = { sm: 0.92, md: 1, lg: 1.08 };
  ATS.LEADS = { tight: 1.18, normal: 1.3, relaxed: 1.45 };
  ATS.ACCENTS = [{ name: "Navy", v: "#1D3557" }, { name: "Black", v: "#111111" }, { name: "Blue", v: "#2F5D8C" },
    { name: "Teal", v: "#1F6F6B" }, { name: "Green", v: "#2E7D5B" }, { name: "Gray", v: "#4B5563" }, { name: "Maroon", v: "#7F1D1D" }];
  ATS.specOf = function (id) {
    for (var i = 0; i < ATS.TEMPLATES.length; i++) if (ATS.TEMPLATES[i].id === id) return ATS.TEMPLATES[i];
    return ATS.TEMPLATES[0];
  };
  ATS.fontOf = function (id) {
    for (var i = 0; i < ATS.FONTS.length; i++) if (ATS.FONTS[i].id === id) return ATS.FONTS[i];
    return ATS.FONTS[0] || { id: "arial", stack: "Arial, sans-serif" };
  };
  ATS.SAMPLE = {
    design: {},
    personal: { name: "Aarav Mehta", title: "Backend Developer", email: "aarav@example.com", phone: "+91 90000 00000",
      location: "Pune, India", linkedin: "linkedin.com/in/aarav", website: "github.com/aarav",
      summary: "<p>Backend developer with four years of experience building web services and internal tools.</p>" },
    experience: [
      { title: "Software Engineer", company: "Northwind Systems", location: "Pune", start: "Jan 2022", end: "", current: true,
        desc: "<ul><li>Built REST APIs used by three internal teams.</li><li>Moved slow report jobs to a background queue.</li><li>Wrote tests and documentation for core services.</li></ul>" },
      { title: "Junior Developer", company: "Brightline Software", location: "Pune", start: "2020", end: "2022", current: false,
        desc: "<ul><li>Maintained customer-facing dashboards.</li><li>Fixed production issues with the support team.</li></ul>" }],
    education: [{ degree: "B.E. Computer Engineering", school: "SPPU", location: "Pune", start: "2016", end: "2020", cgpa: "8.3", percentage: "", desc: "" }],
    skills: [{ label: "Languages", items: "Python, SQL, JavaScript" }, { label: "Tools", items: "Flask, Git, Docker" }],
    projects: [], certs: [], languages: "English, Hindi", additional: ""
  };

  function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function dates(a, b, cur) { return [a, cur ? "Present" : b].filter(Boolean).join(" - "); }
  function join(a, b) { return [a, b].filter(Boolean).join(", "); }
  function rich(h) { var c = ATS.sanitize(h); return c ? '<div class="rt">' + c + "</div>" : ""; }
  function grades(cgpa, pct) {
    pct = (pct || "").trim();
    if (/^[\d.]+$/.test(pct)) pct += "%";
    return [cgpa ? "CGPA: " + cgpa : "", pct ? "Percentage: " + pct : ""].filter(Boolean).join("  |  ");
  }

  // ---------- colors (same rules as backend/pdf/style.py) ----------
  function tok(t, ink, muted, accent) {
    if (!t) return null;
    return t === "ink" ? ink : t === "muted" ? muted : t === "accent" ? accent : t === "white" ? "#FFFFFF" : t;
  }
  function resolve(spec, accent) {
    var b = spec.body, lay = spec.layout, sec = spec.section, out = {};
    function ctx(bg, ink, muted, dark) {
      return { bg: bg, ink: ink, muted: muted, dark: dark, accent: accent,
        head: dark ? ink : tok(sec.color, ink, muted, accent), rule: dark ? ink : tok(sec.rule_color, ink, muted, accent) };
    }
    out.page_bg = tok(spec.page_bg, b.ink, b.muted, accent);
    if (lay.type === "sidebar") {
      var sInk = tok(lay.sidebar_ink, b.ink, b.muted, accent), mInk = tok(lay.main_ink, b.ink, b.muted, accent), mDark = lay.main_ink === "white";
      out.side = ctx(tok(lay.sidebar_bg, b.ink, b.muted, accent), sInk, sInk, lay.sidebar_ink === "white");
      out.main = ctx(tok(lay.main_bg, b.ink, b.muted, accent), mInk, mDark ? mInk : b.muted, mDark);
    }
    out.single = ctx(out.page_bg, b.ink, b.muted, false);
    if (spec.header.band) {
      var bi = tok(spec.header.band_ink, b.ink, b.muted, accent);
      out.band = { bg: tok(spec.header.band, b.ink, b.muted, accent), ink: bi, muted: bi, head: bi, rule: bi, accent: accent, dark: true };
    }
    return out;
  }

  // ---------- document model (same as backend build_model) ----------
  ATS.model = function (r, spec) {
    var p = r.personal, S = spec.section, E = spec.entry, K = spec.skills, s = [];
    function title(key, def) { return (S.titles && S.titles[key]) || def; }
    function entry(head, right, sub, desc, meta) {
      var h = "";
      if (E.dates === "right" && right) h += '<div class="r-row"><strong class="r-head">' + esc(head) + '</strong><span class="r-right">' + esc(right) + "</span></div>";
      else { h += '<div class="r-row"><strong class="r-head">' + esc(head) + "</strong></div>"; if (right) h += '<p class="r-dates">' + esc(right) + "</p>"; }
      return '<div class="r-entry">' + h + (sub ? '<p class="r-sub">' + esc(sub) + "</p>" : "") + (meta ? '<p class="r-meta">' + esc(meta) + "</p>" : "") + rich(desc) + "</div>";
    }
    function line(label, text) { return '<p class="r-line">' + (label ? "<strong>" + esc(label) + ":</strong> " : "") + esc(text) + "</p>"; }
    if (ATS.plain(p.summary)) s.push({ key: "summary", title: title("summary", "Professional Summary"), html: rich(p.summary) });
    var ex = r.experience.filter(function (e) { return e.title || e.company; }).map(function (e) {
      return entry(e.title, dates(e.start, e.end, e.current), join(e.company, e.location), e.desc, ""); });
    if (ex.length) s.push({ key: "experience", title: title("experience", "Work Experience"), html: ex.join("") });
    var ed = r.education.filter(function (e) { return e.degree || e.school; }).map(function (e) {
      return entry(e.degree, dates(e.start, e.end, false), join(e.school, e.location), e.desc, grades(e.cgpa, e.percentage)); });
    if (ed.length) s.push({ key: "education", title: title("education", "Education"), html: ed.join("") });
    var sk = r.skills.filter(function (x) { return x.items; }).map(function (x) {
      if (K.style !== "columns") return line(x.label, x.items);
      var chips = x.items.split(",").map(function (t) { return t.trim(); }).filter(Boolean).map(function (t) { return '<span class="r-chip">' + esc(t) + "</span>"; }).join("");
      return (x.label ? '<p class="r-sklabel"><strong>' + esc(x.label) + "</strong></p>" : "") + '<div class="r-grid">' + chips + "</div>"; });
    if (sk.length) s.push({ key: "skills", title: title("skills", "Skills"), html: sk.join("") });
    var pr = r.projects.filter(function (x) { return x.name; }).map(function (x) {
      return entry(x.name, x.link, x.tech ? "Technologies: " + x.tech : "", x.desc, ""); });
    if (pr.length) s.push({ key: "projects", title: title("projects", "Projects"), html: pr.join("") });
    var ce = r.certs.filter(function (x) { return x.name; }).map(function (x) {
      return line("", [x.name, x.issuer].filter(Boolean).join(" - ") + (x.year ? " (" + x.year + ")" : "")); });
    if (ce.length) s.push({ key: "certs", title: title("certs", "Certifications"), html: ce.join("") });
    if (r.languages) s.push({ key: "languages", title: title("languages", "Languages"), html: line("", r.languages) });
    if (ATS.plain(r.additional)) s.push({ key: "additional", title: title("additional", "Additional Information"), html: rich(r.additional) });
    var labeled = [["Email", p.email], ["Phone", p.phone], ["Location", p.location], ["LinkedIn", p.linkedin], ["Website", p.website]].filter(function (x) { return x[1]; });
    var photo = /^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+\/=]+$/.test(p.photo || "") ? p.photo : "";
    return { photo: photo, name: p.name, title: p.title, contact: labeled.map(function (x) { return x[1]; }), contactItems: labeled, sections: s };
  };

  function sectionHtml(sec, spec) {
    return '<section class="r-sec" data-k="' + sec.key + '"><h2 class="r-h">' + esc(sec.title) + "</h2>" + sec.html + "</section>";
  }
  function photoHtml(m, spec) {
    var P = spec.photo;
    return m.photo && P ? '<img class="r-photo r-photo-' + P.shape + '" src="' + esc(m.photo) + '" alt="">' : "";
  }
  function headerHtml(m, spec, band) {
    var H = spec.header, h = [], P = spec.photo, side = P && m.photo && (P.where === "header-left" || P.where === "header-right");
    if (m.name) h.push('<h1 class="r-name">' + esc(m.name) + "</h1>");
    if (m.title) h.push('<p class="r-title">' + esc(m.title) + "</p>");
    if (H.contact === "line" && m.contact.length) h.push('<p class="r-contact">' + esc(m.contact.join("  |  ")) + "</p>");
    else if (H.contact === "stack") m.contactItems.forEach(function (x) { h.push('<p class="r-contact"><strong>' + esc(x[0]) + ":</strong> " + esc(x[1]) + "</p>"); });
    else if (H.contact === "row" && m.contactItems.length)
      h.push('<p class="r-contact">' + m.contactItems.map(function (x) { return '<span class="r-acc"><strong>' + esc(x[0]) + ":</strong></span> " + esc(x[1]); }).join('<span class="r-gapx"></span>') + "</p>");
    if (H.rule) h.push('<hr class="r-hrule">');
    if (side) return '<header class="r-hd has-photo ' + (P.where === "header-left" ? "photo-left" : "photo-right") + '">' + photoHtml(m, spec) +
      '<div class="r-hd-text">' + h.join("") + "</div></header>";
    return '<header class="r-hd' + (band ? " band" : "") + '">' + h.join("") + "</header>";
  }

  ATS.renderResume = function (r, specIn) {
    var spec = specIn || ATS.specOf(r.design && r.design.template), m = ATS.model(r, spec), lay = spec.layout;
    if (lay.type === "sidebar") {
      var sideKeys = lay.sidebar_sections.filter(function (k) { return k !== "contact"; }), by = {};
      m.sections.forEach(function (s) { by[s.key] = s; });
      var side = spec.photo && spec.photo.where === "sidebar-top" ? photoHtml(m, spec) : "";
      if (lay.sidebar_sections.indexOf("contact") > -1 && m.contactItems.length)
        side += '<section class="r-sec" data-k="contact"><h2 class="r-h">' + esc((spec.section.titles && spec.section.titles.contact) || "Contact") + '</h2><dl class="r-clist">' +
          m.contactItems.map(function (x) { return "<dt>" + esc(x[0]) + "</dt><dd>" + esc(x[1]) + "</dd>"; }).join("") + "</dl></section>";
      sideKeys.forEach(function (k) { if (by[k]) side += sectionHtml(by[k], spec); });
      var main = headerHtml(m, spec, false);
      m.sections.forEach(function (s) { if (sideKeys.indexOf(s.key) === -1) main += sectionHtml(s, spec); });
      return '<div class="r-page layout-sidebar side-' + lay.side + '"><aside class="r-side">' + side + '</aside><div class="r-mainc">' + main + "</div></div>";
    }
    var body = m.sections.map(function (s) { return sectionHtml(s, spec); }).join("");
    return '<div class="r-page layout-single">' + headerHtml(m, spec, !!spec.header.band) + '<div class="r-body">' + body + "</div></div>";
  };

  function setVars(el, vars) { Object.keys(vars).forEach(function (k) { if (vars[k] != null && vars[k] !== "") el.style.setProperty("--" + k, vars[k]); }); }

  // Sets fonts, sizes and colors. Call after the HTML is in place.
  ATS.applyDesign = function (paper, d, specIn) {
    d = d || {};
    var spec = specIn || ATS.specOf(d.template);
    var accent = d.accent || (spec.defaults && spec.defaults.accent) || "#1D3557";
    var fontId = d.font || (spec.defaults && spec.defaults.font) || "arial";
    var C = resolve(spec, accent), H = spec.header, S = spec.section, E = spec.entry, K = spec.skills, B = spec.body;
    paper.className = "paper";
    paper.dataset.sec = S.style; paper.dataset.case = S.case; paper.dataset.align = H.align; paper.dataset.nameCase = H.name_case;
    paper.dataset.nameWeight = H.name_weight; paper.dataset.titleCase = H.title_case; paper.dataset.titleItalic = H.title_italic ? "1" : "0";
    paper.dataset.dates = E.dates; paper.dataset.subItalic = E.sub_italic ? "1" : "0"; paper.dataset.barItalic = S.bar_italic ? "1" : "0";
    paper.dataset.chip = K.chip_bg ? "1" : "0";
    var k = ATS.SIZES[d.size] || 1;
    setVars(paper, { font: ATS.fontOf(fontId).stack, k: k, lead: ATS.LEADS[d.spacing] || 1.3, body: B.size, "name-size": H.name_size,
      "head-size": S.size, gap: spec.gap, "rule-w": S.rule_width, "bar-bg": S.bar_bg, cols: K.columns, "chip-bg": K.chip_bg || "transparent",
      "page-bg": C.page_bg || "#FFFFFF", "photo-w": spec.photo ? (spec.photo.size === "fill" ? "100%" : spec.photo.size + "pt") : "", sw: Math.round((spec.layout.width || 0.3) * 1000) / 10 + "%" });
    function ctxVars(el, c) {
      setVars(el, { ink: c.ink, muted: c.muted, head: c.head, rule: c.rule, bg: c.bg || "transparent",
        "head-color": tok(E.head_color, c.ink, c.muted, c.accent), "sub-color": tok(E.sub_color, c.ink, c.muted, c.accent) });
    }
    function hdrVars(el, c) {
      setVars(el, { "name-color": tok(H.name_color, c.ink, c.muted, c.accent), "title-color": tok(H.title_color, c.ink, c.muted, c.accent),
        "contact-color": c.muted, "acc": c.accent, "hrule-color": H.rule ? tok(H.rule.color, c.ink, c.muted, c.accent) : "", "hrule-w": H.rule ? H.rule.width : 0 });
    }
    var page = paper.querySelector(".r-page");
    if (spec.layout.type === "sidebar") {
      var side = paper.querySelector(".r-side"), main = paper.querySelector(".r-mainc");
      ctxVars(page, C.main); ctxVars(side, C.side); ctxVars(main, C.main);
      hdrVars(paper.querySelector(".r-hd"), C.main);
    } else {
      ctxVars(page, C.single);
      var hd = paper.querySelector(".r-hd");
      if (spec.header.band) { ctxVars(hd, C.band); hdrVars(hd, C.band); hd.style.setProperty("--band-bg", C.band.bg); }
      else hdrVars(hd, C.single);
    }
  };

  // Scales the fixed-width paper to the box it sits in. Returns the approximate page count.
  ATS.fit = function (box, paper, width) {
    var w = width || box.clientWidth, s = Math.min(1, w / PAGE_W);
    paper.style.transform = "scale(" + s + ")";
    box.style.height = Math.ceil(paper.offsetHeight * s) + "px";
    return Math.max(1, Math.ceil((paper.offsetHeight - 4) / PAGE_H));
  };
  ATS.PAGE_W = PAGE_W;
})();
