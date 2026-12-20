// Cover letter builder: form state, steps, live preview, templates, AI writing, save and download.
(function () {
  var ATS = window.ATS, root = document.getElementById("builder");
  if (!root || !ATS || !ATS.CSPECS || !ATS.cspec) return;

  var KEY = "atsrp-cover-draft-v1", RESUME_KEY = "atsrp-draft-v1", STEPS = 3, step = 0, state, resume = null, busy = false, filledFromResume = false;
  var $ = function (s, c) { return (c || document).querySelector(s); };
  var $$ = function (s, c) { return Array.prototype.slice.call((c || document).querySelectorAll(s)); };
  var form = $("#form-pane"), paper = $("#paper"), box = $("#paper-box"), stage = $("#pp-stage"), D = root.dataset;

  function today() { return new Date().toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }); }
  function readResume() {
    try {
      var r = JSON.parse(localStorage.getItem(RESUME_KEY) || "null");
      if (r && r.personal && (r.personal.name || r.personal.title || (r.experience && r.experience.some(function (e) { return e.title || e.company; })))) return r;
    } catch (e) {}
    return null;
  }
  function emptyState() {
    var d0 = ATS.cspec("classic").defaults;
    return { design: { template: "classic", accent: d0.accent, font: d0.font, size: "md", spacing: "normal" },
      sender: { name: "", title: "", email: "", phone: "", location: "", linkedin: "" },
      recipient: { manager: "", company: "", location: "" }, job: { position: "", description: "" },
      date: today(), subject: "", salutation: "", closing: "", signature: "", body: "", ai: { tone: "professional", use_resume: true } };
  }
  function fillBlank(s) {
    var p = resume && resume.personal || {};
    ["name", "title", "email", "phone", "location", "linkedin"].forEach(function (k) {
      var from = k === "linkedin" ? p.linkedin : p[k];
      if (!s.sender[k] && from) { s.sender[k] = from; filledFromResume = true; }
    });
    if (!s.sender.name && D.userName) s.sender.name = D.userName;
  }
  function normalize(d) {
    var s = emptyState(); d = d || {};
    Object.assign(s.design, d.design || {});
    var legacy = { sans: "arial", serif: "times" };
    s.design.font = legacy[s.design.font] || s.design.font;
    if (!ATS.CSPECS.some(function (t) { return t.id === s.design.template; })) s.design.template = "classic";
    if (!ATS.FONTS.some(function (f) { return f.id === s.design.font; })) s.design.font = ATS.cspec(s.design.template).defaults.font;
    if (!/^#[0-9a-fA-F]{6}$/.test(s.design.accent || "")) s.design.accent = ATS.cspec(s.design.template).defaults.accent;
    ["sender", "recipient", "job"].forEach(function (g) {
      Object.keys(s[g]).forEach(function (k) { if (d[g] && typeof d[g][k] === "string") s[g][k] = d[g][k]; });
    });
    ["date", "subject", "salutation", "closing", "signature", "body"].forEach(function (k) { if (typeof d[k] === "string") s[k] = d[k]; });
    if (d.ai) { if (["professional", "friendly", "confident"].indexOf(d.ai.tone) > -1) s.ai.tone = d.ai.tone; s.ai.use_resume = d.ai.use_resume !== false; }
    return s;
  }
  function getPath(o, p) { return p.split(".").reduce(function (a, k) { return a && a[k]; }, o); }
  function setPath(o, p, v) { var k = p.split("."), last = k.pop(); k.reduce(function (a, x) { return a[x]; }, o)[last] = v; }

  // ---------- form <-> state ----------
  function fillForm() {
    $$("[data-path]", form).forEach(function (el) {
      var v = getPath(state, el.dataset.path);
      if (el.classList.contains("rte")) ATS.rte.setValue(el, v);
      else if (el.type === "checkbox") el.checked = !!v;
      else el.value = v == null ? "" : v;
    });
    renderControls(); renderResumeNote(); changed(true);
  }
  function write(el, val) {
    setPath(state, el.dataset.path, val);
    var f = el.closest(".field"), er = f && $(".error", f);
    if (er) { er.hidden = true; f.classList.remove("has-error"); }
    changed();
  }
  form.addEventListener("input", function (e) {
    var t = e.target;
    if (t.classList.contains("rte-area")) { var r = t.closest(".rte"); ATS.rte.count(r); write(r, ATS.rte.getValue(r)); }
    else if (t.matches("input,textarea,select") && t.dataset.path) write(t, t.type === "checkbox" ? t.checked : t.value);
  });
  form.addEventListener("click", function (e) {
    var ai = e.target.closest("[data-ai]"), imp = e.target.closest("[data-ai-improve]");
    if (ai) runAI(ai.closest(".rte"), false);
    if (imp) runAI(imp.closest(".rte"), true);
  });

  function renderResumeNote() {
    var wrap = $("#resume-use"), fill = $("#resume-fill");
    if (resume) {
      var jobs = (resume.experience || []).filter(function (x) { return x.title || x.company; }).length;
      var skills = (resume.skills || []).map(function (g) { return g.items; }).join(",").split(",").filter(function (x) { return x.trim(); }).length;
      $("#resume-note").textContent = "Use the details from my resume (" + jobs + (jobs === 1 ? " job" : " jobs") + ", " + skills + " skills)";
      wrap.hidden = false;
    } else wrap.hidden = true;
    fill.textContent = filledFromResume ? "We filled these in from your resume." : "";
  }

  // ---------- preview ----------
  var renderTimer, draftTimer;
  function hasContent(s) {
    return !!(s.sender.name || s.sender.title || s.recipient.company || s.recipient.manager || s.job.position || ATS.plain(s.body));
  }
  function renderPreview() {
    var real = hasContent(state), data = real ? state : Object.assign({}, ATS.SAMPLE_LETTER, { design: state.design }), spec = ATS.cspec(state.design.template);
    paper.innerHTML = ATS.renderLetter(data, spec);
    ATS.applyLetterDesign(paper, state.design, spec);
    var pages = ATS.fit(box, paper);
    $("#page-count").textContent = "Approx. " + pages + (pages === 1 ? " page" : " pages");
    $("#sample-note").textContent = real ? "" : "Sample preview. Your letter appears here as you type.";
    var words = (ATS.plain(state.body).match(/\S+/g) || []).length, bar = $("#len-bar");
    $("#len-num").textContent = words; $("#len-fill").style.width = Math.min(100, Math.round(words / 350 * 100)) + "%";
    bar.classList.toggle("good", words >= 200 && words <= 350); bar.classList.toggle("long", words > 350);
    $("#len-note").textContent = words === 0 ? "Aim for 200 to 350 words, about one page." : words < 120 ? "Too short. Add a paragraph about your experience." :
      words < 200 ? "A little short. 200 to 350 words works best." : words <= 350 ? "Good length for one page." : "A bit long. Try to keep it to one page.";
  }
  function changed(now) {
    clearTimeout(renderTimer); renderTimer = setTimeout(renderPreview, now ? 0 : 60);
    clearTimeout(draftTimer);
    draftTimer = setTimeout(function () { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} }, 500);
  }

  // ---------- template / design / color / font ----------
  var ENT = (function () { try { return JSON.parse(document.getElementById("ent-data").textContent); } catch (e) { return { pro: false, cover: [] }; } })();
  function unlocked(spec) { return !spec.premium || ENT.pro || (ENT.cover || []).indexOf(spec.id) > -1; }
  function renderPremium() {
    var spec = ATS.cspec(state.design.template), note = $("#premium-note");
    note.hidden = unlocked(spec);
    if (note.hidden) return;
    $("#premium-text").textContent = "Premium template. Try it free here. To download with it, buy it for \u20b9" + spec.price + " or get Pro.";
    var b = $("#premium-buy"); b.textContent = "Buy for \u20b9" + spec.price; b.dataset.tid = spec.id; b.dataset.pid = "tpl-cover-" + spec.id;
  }
  function loadRazorpayScript() {
    if (window.Razorpay) return Promise.resolve();
    return new Promise(function (resolve, reject) {
      var s = document.createElement("script"); s.src = "https://checkout.razorpay.com/v1/checkout.js";
      s.onload = resolve; s.onerror = function () { reject(new Error("Could not load payment gateway.")); };
      document.head.appendChild(s);
    });
  }
  $("#premium-buy").addEventListener("click", function () {
    if (D.user !== "1") { window.location.href = D.loginUrl; return; }
    var tid = this.dataset.tid || state.design.template;
    var busyToast = ATS.toast({ text: "Starting checkout for " + tid + "...", type: "info", timeout: 0 });
    ATS.api.post("/api/create-template-order", { template_name: tid, plan_type: "single", kind: "cover" })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (x) {
        if (!x.ok || !x.j.success) throw new Error(x.j.message || x.j.error || "Could not start template checkout.");
        if (x.j.demo) {
          return ATS.api.post("/api/verify-template-payment", {
            demo: true,
            razorpay_order_id: x.j.order_id,
            razorpay_payment_id: "demo_pay_" + Date.now(),
            template_name: tid,
            kind: "cover",
            plan_type: "single"
          }).then(function (r) { return r.json(); }).then(function (v) {
            busyToast.dismiss();
            if (!v.success) throw new Error(v.message || "Demo verification failed.");
            ENT.cover = ENT.cover || [];
            if (ENT.cover.indexOf(tid) === -1) ENT.cover.push(tid);
            thumbsBuilt = false; $("#thumbs").textContent = "";
            renderControls();
            document.dispatchEvent(new CustomEvent("ats:purchases-updated"));
            say(v.message || "Demo payment successful! Cover letter template unlocked.", null, "success");
            return null;
          });
        }
        return loadRazorpayScript().then(function () { return x.j; });
      }).then(function (order) {
        if (!order) return;
        busyToast.dismiss();
        var rzp = new window.Razorpay({
          key: order.key_id,
          amount: order.amount,
          currency: "INR",
          name: "ATS Resume Pro",
          description: "Unlock " + tid.toUpperCase() + " Cover Letter Template",
          order_id: order.order_id,
          handler: function (res) {
            ATS.api.post("/api/verify-template-payment", {
              razorpay_order_id: res.razorpay_order_id,
              razorpay_payment_id: res.razorpay_payment_id,
              razorpay_signature: res.razorpay_signature,
              template_name: tid,
              kind: "cover",
              plan_type: "single"
            }).then(function (r) { return r.json(); }).then(function (v) {
              if (!v.success) throw new Error(v.message || "Payment verification failed.");
              ENT.cover = ENT.cover || [];
              if (ENT.cover.indexOf(tid) === -1) ENT.cover.push(tid);
              thumbsBuilt = false; $("#thumbs").textContent = "";
              renderControls();
              document.dispatchEvent(new CustomEvent("ats:purchases-updated"));
              say("Payment successful! Cover letter template unlocked.", null, "success");
            }).catch(function (err) { say(err.message, null, "error"); });
          }
        });
        rzp.open();
      }).catch(function (err) { busyToast.dismiss(); say(err.message, null, "error"); });
  });

  var thumbsBuilt = false;
  function renderThumbs() {
    var wrap = $("#thumbs");
    if (!thumbsBuilt) {
      ATS.CSPECS.forEach(function (t) {
        var b = document.createElement("button"); b.type = "button"; b.className = "thumb"; b.dataset.t = t.id; b.setAttribute("aria-label", t.name + " template");
        b.innerHTML = '<span class="thumb-box"><span class="paper"></span></span><span class="thumb-name"></span>';
        $(".thumb-name", b).textContent = t.name; wrap.appendChild(b);
        var d = { template: t.id, accent: t.defaults.accent, font: t.defaults.font, size: "md", spacing: "normal" }, p = $(".paper", b);
        p.innerHTML = ATS.renderLetter(Object.assign({}, ATS.SAMPLE_LETTER, { design: d }), t);
        ATS.applyLetterDesign(p, d, t);
        p.style.transform = "scale(" + (80 / ATS.PAGE_W) + ")";
        if (!unlocked(t)) { var tag = document.createElement("span"); tag.className = "thumb-tag"; tag.textContent = "\u20b9" + t.price; $(".thumb-box", b).appendChild(tag); }
      });
      thumbsBuilt = true;
    }
    $$(".thumb", wrap).forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.t === state.design.template)); });
  }
  function renderSwatches() {
    var sw = $("#swatches"), list = ATS.ACCENTS.slice(), cur = state.design.accent.toLowerCase(), own = ATS.cspec(state.design.template).defaults.accent;
    if (!list.some(function (a) { return a.v.toLowerCase() === own.toLowerCase(); })) list.unshift({ name: "Template color", v: own });
    if (!list.some(function (a) { return a.v.toLowerCase() === cur; })) list.push({ name: "Custom color", v: state.design.accent });
    sw.textContent = "";
    list.forEach(function (a) {
      var b = document.createElement("button"); b.type = "button"; b.className = "swatch"; b.dataset.v = a.v; b.setAttribute("role", "radio");
      b.setAttribute("aria-label", a.name); b.style.setProperty("--c", a.v); b.setAttribute("aria-checked", String(a.v.toLowerCase() === cur)); sw.appendChild(b);
    });
    $("#accent-custom").value = state.design.accent;
  }
  function renderControls() {
    renderThumbs(); renderSwatches(); renderPremium();
    var sel = $("#font-select");
    if (!sel.options.length) ATS.FONTS.forEach(function (f) { var o = document.createElement("option"); o.value = f.id; o.textContent = f.label; sel.appendChild(o); });
    sel.value = state.design.font;
    $$(".seg").forEach(function (seg) { $$("button", seg).forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.v === state.design[seg.dataset.opt])); }); });
  }
  function setDesign(k, v) { state.design[k] = v; renderControls(); changed(true); }
  function chooseTemplate(id) {
    var spec = ATS.cspec(id);
    state.design.template = spec.id; state.design.accent = spec.defaults.accent; state.design.font = spec.defaults.font;
    renderControls(); changed(true);
  }
  $("#thumbs").addEventListener("click", function (e) { var b = e.target.closest(".thumb"); if (b) chooseTemplate(b.dataset.t); });
  $("#swatches").addEventListener("click", function (e) { var b = e.target.closest(".swatch"); if (b) setDesign("accent", b.dataset.v); });
  $("#accent-custom").addEventListener("input", function (e) { state.design.accent = e.target.value; renderSwatches(); changed(true); });
  $("#font-select").addEventListener("change", function (e) { setDesign("font", e.target.value); });
  $$(".seg").forEach(function (seg) { seg.addEventListener("click", function (e) { var b = e.target.closest("button"); if (b) setDesign(seg.dataset.opt, b.dataset.v); }); });
  if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener("loadingdone", function () { ATS.fit(box, paper); });

  var tabs = $$(".tab");
  function selectTab(t) {
    tabs.forEach(function (x) {
      var on = x === t; x.setAttribute("aria-selected", String(on)); x.tabIndex = on ? 0 : -1;
      document.getElementById(x.getAttribute("aria-controls")).hidden = !on;
    });
    ATS.fit(box, paper);
  }
  tabs.forEach(function (t, i) {
    t.addEventListener("click", function () { selectTab(t); });
    t.addEventListener("keydown", function (e) {
      var k = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (k) { var n = tabs[(i + k + tabs.length) % tabs.length]; selectTab(n); n.focus(); }
    });
  });

  // ---------- messages ----------
  function say(text, linkLabel, type) {
    return ATS.toast({ text: text, type: type || "info", link: linkLabel ? { href: D.loginUrl, label: linkLabel } : null });
  }

  // ---------- steps ----------
  function validate(s) {
    var bad = null;
    $$('.panel[data-panel="' + s + '"] [data-required]', form).forEach(function (el) {
      var f = el.closest(".field"), er = $(".error", f), v = el.value.trim(), msg = "";
      if (!v) msg = "This field is required.";
      else if (el.type === "email" && !/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(v)) msg = "Enter a valid email address.";
      f.classList.toggle("has-error", !!msg); er.hidden = !msg; er.textContent = msg;
      el.setAttribute("aria-invalid", msg ? "true" : "false");
      if (msg && !bad) bad = el;
    });
    return bad;
  }
  function showStep(i) {
    step = Math.max(0, Math.min(STEPS - 1, i));
    $$(".panel", form).forEach(function (p) { p.hidden = +p.dataset.panel !== step; });
    $$(".step").forEach(function (s, idx) {
      s.classList.toggle("is-active", idx === step); s.classList.toggle("is-done", idx < step);
      if (idx === step) s.setAttribute("aria-current", "step"); else s.removeAttribute("aria-current");
    });
    $("#prev-btn").disabled = step === 0;
    $("#next-btn").hidden = step === STEPS - 1;
    var head = $("#cl-tool"); if (head && window.scrollY > head.offsetTop + 120) head.scrollIntoView({ block: "start" });
  }
  function goStep(i, force) {
    if (!force && i > step) {
      for (var s = step; s < i; s++) {
        var bad = validate(s);
        if (bad) { if (s !== step) showStep(s); bad.focus(); return; }
      }
    }
    showStep(i);
  }
  $$(".step").forEach(function (s) { s.addEventListener("click", function () { goStep(+s.dataset.step); }); });
  $("#next-btn").addEventListener("click", function () { goStep(step + 1); });
  $("#prev-btn").addEventListener("click", function () { goStep(step - 1); });

  // ---------- mobile preview sheet ----------
  var openBtn = $("#open-preview");
  function openPreview() { root.classList.add("preview-open"); document.documentElement.classList.add("lock"); ATS.fit(box, paper); $("#close-preview").focus(); }
  function closePreview() {
    if (!root.classList.contains("preview-open")) return;
    root.classList.remove("preview-open"); document.documentElement.classList.remove("lock"); openBtn.focus();
  }
  openBtn.addEventListener("click", openPreview);
  $("#close-preview").addEventListener("click", closePreview);
  if (window.ResizeObserver) new ResizeObserver(function () { ATS.fit(box, paper); }).observe(stage);

  // ---------- download menu ----------
  var dlBtn = $("#dl-btn"), dlMenu = $("#dl-menu");
  function menu(open) { dlMenu.hidden = !open; dlBtn.setAttribute("aria-expanded", String(open)); }
  dlBtn.addEventListener("click", function () { menu(dlMenu.hidden); if (!dlMenu.hidden) $("button", dlMenu).focus(); });
  document.addEventListener("click", function (e) { if (!e.target.closest(".dl")) menu(false); });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { if (!dlMenu.hidden) { menu(false); dlBtn.focus(); } else closePreview(); }
    if (!dlMenu.hidden && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      var items = $$("button", dlMenu), i = items.indexOf(document.activeElement);
      items[(i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length].focus(); e.preventDefault();
    }
  });
  var NAMES = { pdf: "PDF", docx: "Word file", txt: "text file" };
  function doDownload(fmt) {
    if (busy) return; busy = true; menu(false);
    var pending = ATS.toast({ text: "Preparing your " + NAMES[fmt] + "...", type: "info", timeout: 0 });
    ATS.download(D.exportUrl, fmt, state).then(function () {
      pending.dismiss();
      ATS.toast({ text: "Your " + NAMES[fmt] + " is ready. Good luck with your application!", type: "success" });
      ATS.celebrate();
    }).catch(function (err) { pending.dismiss(); ATS.toastError(err); }).then(function () { busy = false; });
  }
  document.addEventListener("click", function (e) { var b = e.target.closest("[data-format]"); if (b) doDownload(b.dataset.format); });

  // ---------- save ----------
  var letterId = D.letterId ? +D.letterId : null;
  $("#save-btn").addEventListener("click", function () {
    if (D.user !== "1") { say("Your letter is saved in this browser. To keep it in your account,", "log in"); return; }
    var saving = ATS.toast({ text: "Saving...", type: "info", timeout: 0 });
    ATS.api.post(D.saveUrl, { id: letterId, data: state }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (x) {
        if (!x.ok || x.j.success === false) throw new Error(x.j.message || "Could not save. Please try again.");
        letterId = x.j.id; history.replaceState(null, "", "?id=" + letterId); saving.dismiss(); say("Saved to your account.", null, "success");
      }).catch(function (err) { saving.dismiss(); say(err.message, null, "error"); });
  });

  // ---------- AI writing ----------
  function list(arr) { return arr.filter(Boolean).join(" | "); }
  function plainShort(h, n) { return ATS.plain(h).replace(/\s+/g, " ").slice(0, n); }
  function resumeProfile(r) {
    var rng = function (a, b, c) { return [a, c ? "Present" : b].filter(Boolean).join(" - "); };
    return {
      experience: list((r.experience || []).filter(function (e) { return e.title || e.company; }).map(function (e) {
        var when = rng(e.start, e.end, e.current);
        return e.title + (e.company ? " at " + e.company : "") + (when ? " (" + when + ")" : "") + (plainShort(e.desc, 200) ? ": " + plainShort(e.desc, 200) : ""); })),
      education: list((r.education || []).filter(function (e) { return e.degree || e.school; }).map(function (e) { return [e.degree, e.school].filter(Boolean).join(", "); })),
      projects: list((r.projects || []).filter(function (x) { return x.name; }).map(function (x) { return x.name + (x.tech ? " [" + x.tech + "]" : ""); })),
      skills: (r.skills || []).map(function (g) { return g.items; }).filter(Boolean).join(", "),
      certifications: (r.certs || []).filter(function (c) { return c.name; }).map(function (c) { return c.name; }).join(", ")
    };
  }
  function context() {
    var ctx = { position: state.job.position, company: state.recipient.company, manager: state.recipient.manager, title: state.sender.title,
      jd: state.job.description, tone: state.ai.tone };
    if (state.ai.use_resume && resume) {
      var p = resumeProfile(resume);
      Object.keys(p).forEach(function (k) { ctx[k] = p[k]; });
      if (!ctx.title) ctx.title = resume.personal.title;
    }
    return ctx;
  }
  function flag(el, text) {
    var f = el.closest(".field"), er = f && $(".error", f);
    if (!f) return;
    f.classList.add("has-error"); el.setAttribute("aria-invalid", "true");
    if (er) { er.textContent = text; er.hidden = false; }
  }
  function requireForAI() {
    var need = [$('[data-path="job.position"]'), $('[data-path="recipient.company"]')], empty = need.filter(function (el) { return !el.value.trim(); });
    if (!empty.length) return true;
    empty.forEach(function (el) { flag(el, "Fill this box to use AI suggestions."); });
    ATS.toast({ type: "error", text: "Add the position and the company name so AI can write for this job.",
      action: step !== 1 ? { label: "Go to Employer", fn: function () { showStep(1); empty[0].focus(); } } : null });
    if (step === 1) empty[0].focus();
    return false;
  }
  function addUndo(msg, restore) {
    var undo = document.createElement("button"); undo.type = "button"; undo.className = "link-btn inline"; undo.textContent = "Undo";
    undo.addEventListener("click", function () { restore(); msg.textContent = "Your previous text is back."; });
    msg.appendChild(undo);
  }
  function loggedIn(msg) {
    if (D.user === "1") return true;
    msg.textContent = ""; var a = document.createElement("a"); a.href = D.loginUrl; a.textContent = "Log in";
    msg.append(a, " to use AI writing.");
    say("Log in to use AI writing.", "Log in", "error");
    return false;
  }
  function runAI(r, improve) {
    var msg = $(".ai-msg", r), btn = $(improve ? "[data-ai-improve]" : "[data-ai]", r);
    if (!loggedIn(msg) || !requireForAI()) return;
    var before = ATS.rte.getValue(r), label = $("span", btn), old = label.textContent;
    btn.disabled = true; label.textContent = "Writing..."; msg.textContent = "";
    ATS.api.post(D.aiUrl, { kind: "cover_letter", context: context(), text: improve ? before : "" })
      .then(function (res) { return res.json().catch(function () { return {}; }).then(function (j) { return { ok: res.ok, j: j }; }); })
      .then(function (x) {
        if (!x.ok) { var err = new Error(x.j.message || "AI could not write this right now. Please try again."); err.url = x.j.url; err.label = x.j.label; throw err; }
        ATS.rte.setValue(r, x.j.html); write(r, ATS.rte.getValue(r));
        msg.textContent = "Draft added. Please read it and make it your own. ";
        if (before) addUndo(msg, function () { ATS.rte.setValue(r, before); write(r, before); });
        if (x.j.credits_left !== undefined) msg.append(" " + x.j.credits_left + " AI credit" + (x.j.credits_left === 1 ? "" : "s") + " left.");
      }).catch(function (e) { msg.textContent = e.message; ATS.toastError(e); })
      .then(function () { btn.disabled = false; label.textContent = old; });
  }

  $("#reset-btn").addEventListener("click", function () {
    ATS.confirm({ title: "Start over?", text: "This clears everything you typed in this letter. Saved letters in your account are not touched.", confirmLabel: "Clear everything", danger: true })
      .then(function (ok) {
        if (!ok) return;
        try { localStorage.removeItem(KEY); } catch (e) {}
        letterId = null; filledFromResume = false; state = emptyState(); fillBlank(state); fillForm(); goStep(0, true);
      });
  });

  // ---------- start ----------
  function start(data) {
    resume = readResume();
    state = normalize(data); fillBlank(state);
    if (!state.date) state.date = today();
    var want = D.template;
    if (want && ATS.CSPECS.some(function (t) { return t.id === want; })) {
      var spec = ATS.cspec(want);
      state.design.template = spec.id; state.design.accent = spec.defaults.accent; state.design.font = spec.defaults.font;
    }
    fillForm(); showStep(0);
  }
  if (D.letterId) {
    ATS.api.get(D.loadUrl + D.letterId).then(function (r) {
      if (r.status === 401) { window.location.href = D.loginUrl; return null; }
      return r.ok ? r.json() : null;
    }).then(function (j) {
      var rawData = j && j.data;
      if (!rawData) {
        letterId = null;
        try { history.replaceState(null, "", window.location.pathname); } catch (e) {}
      }
      start(rawData);
      if (!j) say("We could not open that saved letter.", null, "error");
    });
  } else {
    var draft = null;
    try { draft = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) {}
    start(draft);
  }
})();
