// Draws the cover letter for the live preview from a template spec. Mirrors backend/pdf/cover_renderer.py.
(function () {
  var ATS = (window.ATS = window.ATS || {});
  var PAGE_W = 794, PAGE_H = 1123; // A4 at 96 dpi

  function readJSON(id, fallback) {
    var el = document.getElementById(id);
    try { return el ? JSON.parse(el.textContent) : fallback; } catch (e) { return fallback; }
  }
  ATS.CSPECS = readJSON("tpl-data", []);
  ATS.FONTS = readJSON("font-data", []);
  ATS.SIZES = { sm: 0.92, md: 1, lg: 1.08 };
  ATS.LEADS = { tight: 1.18, normal: 1.3, relaxed: 1.45 };
  ATS.ACCENTS = [{ name: "Navy", v: "#1D3557" }, { name: "Black", v: "#111111" }, { name: "Blue", v: "#2F5D8C" },
    { name: "Teal", v: "#0F766E" }, { name: "Green", v: "#2E7D5B" }, { name: "Gray", v: "#4B5563" }, { name: "Maroon", v: "#7F1D1D" }];
  ATS.cspec = function (id) {
    for (var i = 0; i < ATS.CSPECS.length; i++) if (ATS.CSPECS[i].id === id) return ATS.CSPECS[i];
    return ATS.CSPECS[0];
  };
  ATS.fontOf = function (id) {
    for (var i = 0; i < ATS.FONTS.length; i++) if (ATS.FONTS[i].id === id) return ATS.FONTS[i];
    return ATS.FONTS[0] || { id: "arial", stack: "Arial, sans-serif" };
  };
  ATS.SAMPLE_LETTER = {
    sender: { name: "Aarav Mehta", title: "Backend Developer", email: "aarav@example.com", phone: "+91 98765 43210", location: "Pune, Maharashtra", linkedin: "linkedin.com/in/aarav" },
    recipient: { manager: "Ms. Priya Nair", company: "Northwind Systems", location: "Bengaluru, India" },
    job: { position: "Backend Developer", description: "" }, date: "30 October 2026", subject: "", salutation: "", closing: "", signature: "",
    body: "<p>I am writing to apply for the Backend Developer position at Northwind Systems. With four years of experience building web services and internal tools, I would bring reliable, well tested code to your engineering team.</p><p>In my current role I built REST APIs used by three internal teams and moved slow report jobs to a background queue. I work mainly with Python, Flask and SQL, and I care about clear documentation and tests that other developers can trust.</p><p>I would welcome the chance to discuss how my experience fits your plans for the team. Thank you for your time and consideration.</p>"
  };

  function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function tok(t, ink, muted, accent) {
    if (!t) return null;
    return t === "ink" ? ink : t === "muted" ? muted : t === "accent" ? accent : t === "white" ? "#FFFFFF" : t;
  }

  // same defaults as backend/services/cover_letter_service.build_model
  ATS.letterModel = function (r) {
    var s = r.sender, rc = r.recipient, job = r.job, manager = rc.manager;
    var labeled = [["Email", s.email], ["Phone", s.phone], ["Location", s.location], ["LinkedIn", s.linkedin]].filter(function (x) { return x[1]; });
    return {
      name: s.name, title: s.title, contact: labeled.map(function (x) { return x[1]; }), contactItems: labeled, date: r.date,
      toLines: [manager || (rc.company ? "Hiring Manager" : ""), rc.company, rc.location].filter(Boolean),
      subject: r.subject || (job.position ? "Application for " + job.position : ""),
      salutation: r.salutation || (manager ? "Dear " + manager + "," : "Dear Hiring Manager,"),
      body: ATS.sanitize(r.body), closing: r.closing || "Sincerely,", signature: r.signature || s.name
    };
  };

  ATS.renderLetter = function (r, specIn) {
    var spec = specIn || ATS.cspec(r.design && r.design.template), m = ATS.letterModel(r), H = spec.header, h = [], right = [];
    if (m.name) h.push('<h1 class="cl-name">' + esc(m.name) + "</h1>");
    if (m.title) h.push('<p class="cl-title">' + esc(m.title) + "</p>");
    if (H.contact === "line" && m.contact.length) h.push('<p class="cl-contact">' + esc(m.contact.join("  |  ")) + "</p>");
    else if (H.contact === "stack") m.contactItems.forEach(function (x) { h.push('<p class="cl-contact"><strong>' + esc(x[0]) + ":</strong> " + esc(x[1]) + "</p>"); });
    else if (H.contact === "split") m.contactItems.forEach(function (x) { right.push('<p class="cl-contact">' + esc(x[1]) + "</p>"); });
    var head = right.length ? '<div class="cl-hd-row"><div class="cl-hd-text">' + h.join("") + '</div><div class="cl-hd-contact">' + right.join("") + "</div></div>" : h.join("");
    if (H.rule) head += '<hr class="cl-hrule">';
    var body = "";
    if (m.date) body += '<p class="cl-date">' + esc(m.date) + "</p>";
    if (m.toLines.length) body += '<div class="cl-to">' + m.toLines.map(function (l) { return "<p>" + esc(l) + "</p>"; }).join("") + "</div>";
    if (m.subject) body += '<p class="cl-subject">' + esc(m.subject) + "</p>";
    body += '<p class="cl-sal">' + esc(m.salutation) + "</p>";
    if (m.body) body += '<div class="rt cl-text">' + m.body + "</div>";
    body += '<p class="cl-close">' + esc(m.closing) + "</p>";
    if (m.signature) body += '<p class="cl-sign">' + esc(m.signature) + "</p>";
    return '<div class="cl-page"><header class="cl-hd' + (H.band ? " band" : "") + '">' + head + '</header><div class="cl-body">' + body + "</div></div>";
  };

  function setVars(el, vars) { Object.keys(vars).forEach(function (k) { if (vars[k] != null && vars[k] !== "") el.style.setProperty("--" + k, vars[k]); }); }

  ATS.applyLetterDesign = function (paper, d, specIn) {
    var spec = specIn || ATS.cspec(d.template), H = spec.header, B = spec.body, accent = d.accent, ink = B.ink, muted = B.muted;
    var bandInk = H.band ? tok(H.band_ink, ink, muted, accent) : null;
    var cInk = bandInk || ink, cMuted = bandInk || muted;
    paper.className = "paper";
    paper.dataset.align = H.align; paper.dataset.nameCase = H.name_case; paper.dataset.nameWeight = H.name_weight; paper.dataset.titleCase = H.title_case;
    paper.dataset.contact = H.contact; paper.dataset.subject = spec.subject.style; paper.dataset.date = spec.date_align; paper.dataset.stripe = spec.stripe ? "1" : "0";
    var stripeW = spec.stripe ? spec.stripe.width : 0;
    setVars(paper, { font: ATS.fontOf(d.font).stack, k: ATS.SIZES[d.size] || 1, lead: ATS.LEADS[d.spacing] || 1.3, body: B.size, "name-size": H.name_size,
      gap: spec.gap, ink: ink, muted: muted, accent: accent, "page-bg": tok(spec.page_bg, ink, muted, accent) || "#FFFFFF",
      "name-color": tok(H.name_color, cInk, cMuted, accent), "title-color": tok(H.title_color, cInk, cMuted, accent), "contact-color": cMuted,
      "hrule-color": H.rule ? tok(H.rule.color, cInk, cMuted, accent) : "", "hrule-w": H.rule ? H.rule.width : 0,
      "stripe-w": stripeW, "stripe-color": spec.stripe ? tok(spec.stripe.color, ink, muted, accent) : "",
      "pad-l": Math.round((86.4 + stripeW * 1.2 * 1.3333) * 10) / 10 + "px" });
    var hd = paper.querySelector(".cl-hd");
    if (H.band && hd) hd.style.setProperty("--band-bg", tok(H.band, ink, muted, accent));
  };

  ATS.fit = function (box, paper, width) {
    var w = width || box.clientWidth, s = Math.min(1, w / PAGE_W);
    paper.style.transform = "scale(" + s + ")";
    box.style.height = Math.ceil(paper.offsetHeight * s) + "px";
    return Math.max(1, Math.ceil((paper.offsetHeight - 4) / PAGE_H));
  };
  ATS.PAGE_W = PAGE_W;
})();
