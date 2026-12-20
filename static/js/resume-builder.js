// Resume builder: form state, steps, live preview, templates, AI writing, save and download.
(function () {
  var ATS = window.ATS, root = document.getElementById("builder");
  if (!root || !ATS) return;

  var KEY = "atsrp-draft-v1", STEPS = 8, step = 0, state, busy = false;
  var $ = function (s, c) { return (c || document).querySelector(s); };
  var $$ = function (s, c) { return Array.prototype.slice.call((c || document).querySelectorAll(s)); };
  var form = $("#form-pane"), paper = $("#paper"), box = $("#paper-box"), stage = $("#pp-stage");
  var D = root.dataset;

  function uid() { return Math.random().toString(36).slice(2, 10); }
  var LISTS = {
    experience: { tpl: "tpl-experience", name: "Experience", blank: function () { return { id: uid(), title: "", company: "", location: "", start: "", end: "", current: false, desc: "" }; } },
    education: { tpl: "tpl-education", name: "Education", blank: function () { return { id: uid(), degree: "", school: "", location: "", start: "", end: "", cgpa: "", percentage: "", desc: "" }; } },
    skills: { tpl: "tpl-skills", name: "Skill group", blank: function () { return { id: uid(), label: "", items: "" }; } },
    projects: { tpl: "tpl-projects", name: "Project", blank: function () { return { id: uid(), name: "", link: "", tech: "", desc: "" }; } },
    certs: { tpl: "tpl-certs", name: "Certification", blank: function () { return { id: uid(), name: "", issuer: "", year: "" }; } }
  };
  var STARTER = ["experience", "education", "skills"];

  function emptyState() {
    var d0 = ATS.specOf("classic").defaults;
    var s = { design: { template: "classic", accent: d0.accent, font: d0.font, size: "md", spacing: "normal" },
      personal: { name: "", title: "", email: "", phone: "", location: "", linkedin: "", website: "", summary: "", photo: "" },
      languages: "", additional: "" };
    Object.keys(LISTS).forEach(function (n) { s[n] = STARTER.indexOf(n) > -1 ? [LISTS[n].blank()] : []; });
    return s;
  }
  var ALIASES = { "creative-2": "creative", formal: "classic", innovative: "creative", timeline: "professional", technical: "compact" };
  function escTxt(v) { return String(v || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function toRich(val) {
    var txt = String(val || "").trim();
    if (!txt) return "";
    if (/<(p|ul|ol|li|b|i|u|br)\b/i.test(txt)) return txt;
    var lines = txt.split(/\r?\n/).map(function (l) { return l.trim(); }).filter(Boolean);
    if (!lines.length) return "";
    var bulleted = lines.length > 1 || lines.some(function (l) { return /^[•\-*]\s*/.test(l); });
    return bulleted ? "<ul>" + lines.map(function (l) { return "<li>" + escTxt(l.replace(/^[•\-*]\s*/, "")) + "</li>"; }).join("") + "</ul>"
      : "<p>" + escTxt(lines[0]) + "</p>";
  }
  function normalize(d) {
    var s = emptyState(); d = d || {};
    Object.assign(s.design, d.design || {});
    s.design.template = ALIASES[s.design.template] || s.design.template;
    var legacy = { sans: "arial", serif: "times" };
    s.design.font = legacy[s.design.font] || s.design.font;
    if (!ATS.TEMPLATES.some(function (t) { return t.id === s.design.template; })) s.design.template = "classic";
    if (!ATS.FONTS.some(function (f) { return f.id === s.design.font; })) s.design.font = ATS.specOf(s.design.template).defaults.font;
    if (!/^#[0-9a-fA-F]{6}$/.test(s.design.accent || "")) s.design.accent = ATS.specOf(s.design.template).defaults.accent;
    if (d.personal) {
      var dp = d.personal;
      s.personal.name = typeof dp.name === "string" ? dp.name : (dp.fullName || [dp.firstName, dp.lastName].filter(Boolean).join(" ") || "");
      s.personal.title = typeof dp.title === "string" ? dp.title : (dp.jobTitle || "");
      s.personal.email = dp.email || "";
      s.personal.phone = dp.phone || "";
      s.personal.location = dp.location || dp.address || "";
      s.personal.linkedin = dp.linkedin || "";
      s.personal.website = typeof dp.website === "string" ? dp.website : (dp.portfolio || dp.github || "");
      s.personal.summary = toRich(dp.summary || "");
      var rawPhoto = dp.photo || dp.profilePhoto || "";
      s.personal.photo = /^data:image\/(jpeg|png|webp);base64,/.test(rawPhoto) ? rawPhoto : "";
    }
    if (typeof d.languages === "string") s.languages = d.languages;
    if (typeof d.additional === "string") s.additional = toRich(d.additional);
    else if (Array.isArray(d.extraInfo) || d.hobbies) {
      var extraParts = [];
      if (d.hobbies) extraParts.push("<p><b>Interests:</b> " + escTxt(d.hobbies) + "</p>");
      (d.extraInfo || []).forEach(function (x) {
        var hd = (x.title || x.category || "").trim();
        if (hd) extraParts.push("<p><b>" + escTxt(hd) + "</b>" + (x.title && x.category ? " (" + escTxt(x.category) + ")" : "") + "</p>");
        if (x.desc) extraParts.push(toRich(x.desc));
      });
      s.additional = extraParts.join("");
    }
    if (Array.isArray(d.experience) && d.experience.length) {
      s.experience = d.experience.map(function (x) {
        return Object.assign(LISTS.experience.blank(), x, {
          title: x.title || x.position || "",
          desc: toRich(x.desc || "")
        });
      });
    }
    if (Array.isArray(d.education) && d.education.length) {
      s.education = d.education.map(function (x) {
        return Object.assign(LISTS.education.blank(), x, {
          degree: x.degree ? (x.field ? x.degree + " in " + x.field : x.degree) : (x.field || ""),
          end: x.end || x.year || "",
          desc: toRich(x.desc || "")
        });
      });
    }
    if (Array.isArray(d.skills) && d.skills.length) {
      s.skills = d.skills.map(function (x) { return Object.assign(LISTS.skills.blank(), x); });
    } else if (d.skills && typeof d.skills === "object" && !Array.isArray(d.skills)) {
      var mappedSkills = [];
      if (d.skills.technical) mappedSkills.push({ id: uid(), label: "Technical Skills", items: d.skills.technical });
      if (d.skills.soft) mappedSkills.push({ id: uid(), label: "Soft Skills", items: d.skills.soft });
      if (d.skills.tools) mappedSkills.push({ id: uid(), label: "Tools & Technologies", items: d.skills.tools });
      if (mappedSkills.length) s.skills = mappedSkills;
    }
    if (Array.isArray(d.projects) && d.projects.length) {
      s.projects = d.projects.map(function (x) { return Object.assign(LISTS.projects.blank(), x, { desc: toRich(x.desc || "") }); });
    }
    var rawCerts = Array.isArray(d.certs) && d.certs.length ? d.certs : (Array.isArray(d.certifications) ? d.certifications : []);
    if (rawCerts.length) {
      s.certs = rawCerts.map(function (x) {
        return Object.assign(LISTS.certs.blank(), x, {
          issuer: x.issuer || (x.org ? x.org + (x.id ? " (ID: " + x.id + ")" : "") : ""),
          year: x.year || x.date || ""
        });
      });
    }
    return s;
  }
  function getPath(o, p) { return p.split(".").reduce(function (a, k) { return a && a[k]; }, o); }
  function setPath(o, p, v) { var k = p.split("."), last = k.pop(); k.reduce(function (a, x) { return a[x]; }, o)[last] = v; }
  function itemOf(entry) { return state[entry.dataset.list].filter(function (x) { return x.id === entry.dataset.id; })[0]; }

  // ---------- form <-> state ----------
  function fillEntry(entry, item) {
    entry.dataset.id = item.id;
    $$("[data-field]", entry).forEach(function (el) {
      var f = el.dataset.field;
      if (el.classList.contains("rte")) ATS.rte.setValue(el, item[f]);
      else if (el.type === "checkbox") el.checked = !!item[f];
      else el.value = item[f] || "";
    });
    var end = entry.querySelector('[data-field="end"]');
    if (end) end.disabled = !!item.current;
  }
  function renderList(name) {
    var boxEl = $('[data-list-box="' + name + '"]'), tpl = document.getElementById(LISTS[name].tpl), n = state[name].length;
    boxEl.textContent = "";
    state[name].forEach(function (item, i) {
      var entry = tpl.content.firstElementChild.cloneNode(true);
      fillEntry(entry, item);
      var h = $("h3", entry);
      if (h) h.textContent = LISTS[name].name + (n > 1 ? " " + (i + 1) : "");
      $('[data-act="up"]', entry).disabled = i === 0;
      $('[data-act="down"]', entry).disabled = i === n - 1;
      $('[data-act="remove"]', entry).disabled = n === 1 && STARTER.indexOf(name) > -1 && false;
      boxEl.appendChild(entry);
    });
  }
  function fillForm() {
    $$("[data-path]", form).forEach(function (el) {
      var v = getPath(state, el.dataset.path);
      if (el.classList.contains("rte")) ATS.rte.setValue(el, v); else el.value = v || "";
    });
    Object.keys(LISTS).forEach(renderList);
    renderControls();
    changed(true);
  }
  function write(el, val, entry) {
    if (el.dataset.path) setPath(state, el.dataset.path, val);
    else if (entry) {
      var item = itemOf(entry);
      if (!item) return;
      item[el.dataset.field] = val;
      if (el.dataset.field === "current") { var end = entry.querySelector('[data-field="end"]'); end.disabled = !!val; }
    }
    var err = el.closest(".field") && $(".error", el.closest(".field"));
    if (err) { err.hidden = true; el.closest(".field").classList.remove("has-error"); }
    changed();
  }
  form.addEventListener("input", function (e) {
    var t = e.target, entry = t.closest(".entry");
    if (t.classList.contains("rte-area")) {
      var r = t.closest(".rte");
      ATS.rte.count(r);
      write(r, ATS.rte.getValue(r), entry);
    } else if (t.matches("input,textarea")) write(t, t.type === "checkbox" ? t.checked : t.value, entry);
  });

  form.addEventListener("click", function (e) {
    var add = e.target.closest("[data-add]"), act = e.target.closest("[data-act]");
    if (add) {
      var n = add.dataset.add;
      state[n].push(LISTS[n].blank());
      renderList(n);
      changed();
      var last = $$('[data-list-box="' + n + '"] .entry').pop();
      var first = last && last.querySelector("input,textarea");
      if (first) first.focus();
    } else if (act) {
      var entry = act.closest(".entry"), name = entry.dataset.list, arr = state[name], i = arr.indexOf(itemOf(entry));
      if (act.dataset.act === "remove") {
        arr.splice(i, 1);
        if (!arr.length && STARTER.indexOf(name) > -1) arr.push(LISTS[name].blank());
      } else {
        var j = act.dataset.act === "up" ? i - 1 : i + 1;
        if (j < 0 || j >= arr.length) return;
        arr.splice(j, 0, arr.splice(i, 1)[0]);
      }
      renderList(name);
      changed();
    }
    var ai = e.target.closest("[data-ai]"), aiI = e.target.closest("[data-ai-improve]"), aiS = e.target.closest("[data-ai-skills]");
    if (ai) runAI(ai.closest(".rte"), false);
    if (aiI) runAI(aiI.closest(".rte"), true);
    if (aiS) runSkillsAI(aiS.closest(".entry"));
  });

  // ---------- preview ----------
  var renderTimer, draftTimer;
  function hasContent(s) {
    var p = s.personal;
    if (Object.keys(p).some(function (k) { return k !== "photo" && ATS.plain(p[k]); })) return true;
    return Object.keys(LISTS).some(function (n) {
      return s[n].some(function (it) { return Object.keys(it).some(function (k) { return k !== "id" && typeof it[k] === "string" && ATS.plain(it[k]); }); });
    });
  }
  function renderPreview() {
    var real = hasContent(state), data = real ? state : Object.assign({}, ATS.SAMPLE, { design: state.design });
    var spec = ATS.specOf(state.design.template);
    paper.innerHTML = ATS.renderResume(data, spec);
    ATS.applyDesign(paper, state.design, spec);
    var pages = ATS.fit(box, paper);
    $("#page-count").textContent = "Approx. " + pages + (pages === 1 ? " page" : " pages");
    $("#sample-note").textContent = real ? "" : "Sample preview. Your details appear here as you type.";
    var sc = ATS.score(state);
    $("#ats-num").textContent = sc.total; $("#ats-fill").style.width = sc.total + "%";
    $("#score-num").textContent = sc.total; $("#score-fill").style.width = sc.total + "%";
    $("#score-label").textContent = sc.label;
    $("#summary-sources").textContent = sourcesText();
    var g = $("#score-groups"); g.textContent = "";
    sc.groups.forEach(function (grp) {
      var wrap = document.createElement("div"); wrap.className = "sg";
      var h = document.createElement("div"); h.className = "sg-h";
      h.innerHTML = "<span></span><span></span>"; h.children[0].textContent = grp.name; h.children[1].textContent = grp.score + "/" + grp.max;
      var ul = document.createElement("ul");
      grp.items.forEach(function (it) {
        var li = document.createElement("li"); li.className = it.ok ? "ok" : "todo";
        var mk = document.createElement("span"); mk.className = "mk"; mk.setAttribute("aria-hidden", "true");
        var sr = document.createElement("span"); sr.className = "visually-hidden"; sr.textContent = it.ok ? "Done: " : "To do: ";
        var tx = document.createElement("span"); tx.textContent = it.text;
        li.append(mk, sr, tx); ul.appendChild(li);
      });
      wrap.append(h, ul); g.appendChild(wrap);
    });
  }
  function changed(now) {
    clearTimeout(renderTimer);
    renderTimer = setTimeout(renderPreview, now ? 0 : 60);
    clearTimeout(draftTimer);
    draftTimer = setTimeout(function () { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} }, 500);
  }

  // ---------- template / design / color / font ----------
  // premium templates can be tried for free; the server only asks for payment when you download
  var ENT = (function () {
    try {
      var el = document.getElementById("ent-data");
      if (el) return JSON.parse(el.textContent);
      if (D.ent) return JSON.parse(D.ent);
    } catch (e) {}
    return { pro: false, resume: [] };
  })();
  function unlocked(spec) { return !spec.premium || ENT.pro || ENT.resume.indexOf(spec.id) > -1; }
  function getPrefCurrency() {
    try { return (localStorage.getItem("ats_currency") || "INR").toUpperCase() === "USD" ? "USD" : "INR"; } catch (_) { return "INR"; }
  }
  function specMoneyText(spec) {
    var cur = getPrefCurrency();
    if (cur === "USD") {
      var u = Number(spec.price_usd || 0);
      if (!(u > 0)) {
        var inr = Number(spec.price || 0);
        u = inr <= 49 ? 1 : (inr <= 99 ? 2 : (inr <= 199 ? 3 : Math.max(1, Math.round(inr / 55))));
      }
      return "$" + (Number.isInteger(u) ? u : u.toFixed(2).replace(/\.00$/, ""));
    }
    return "\u20b9" + spec.price;
  }
  function renderPremium() {
    var spec = ATS.specOf(state.design.template), note = $("#premium-note");
    note.hidden = unlocked(spec);
    if (note.hidden) return;
    var pText = specMoneyText(spec);
    $("#premium-text").textContent = "Premium template. Try it free here. To download with it, buy it for " + pText + " or get Pro.";
    var b = $("#premium-buy"); b.textContent = "Buy for " + pText; b.dataset.tid = spec.id; b.dataset.pid = "tpl-resume-" + spec.id;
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
    var payCur = getPrefCurrency();
    var busyToast = ATS.toast({ text: "Starting checkout for " + tid + "...", type: "info", timeout: 0 });
    ATS.api.post("/api/create-template-order", { template_name: tid, plan_type: "single", currency: payCur })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (x) {
        if (!x.ok || !x.j.success) throw new Error(x.j.message || x.j.error || "Could not start template checkout.");
        if (x.j.demo) {
          return ATS.api.post("/api/verify-template-payment", {
            demo: true,
            razorpay_order_id: x.j.order_id,
            razorpay_payment_id: "demo_pay_" + Date.now(),
            template_name: tid,
            currency: x.j.currency || payCur,
            plan_type: "single"
          }).then(function (r) { return r.json(); }).then(function (v) {
            busyToast.dismiss();
            if (!v.success) throw new Error(v.message || "Demo verification failed.");
            if (ENT.resume.indexOf(tid) === -1) ENT.resume.push(tid);
            thumbsBuilt = false; $("#thumbs").textContent = "";
            renderControls();
            document.dispatchEvent(new CustomEvent("ats:purchases-updated"));
            say(v.message || "Demo payment successful! Template unlocked.", null, "success");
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
          description: "Unlock " + tid.toUpperCase() + " Template",
          order_id: order.order_id,
          handler: function (res) {
            ATS.api.post("/api/verify-template-payment", {
              razorpay_order_id: res.razorpay_order_id,
              razorpay_payment_id: res.razorpay_payment_id,
              razorpay_signature: res.razorpay_signature,
              template_name: tid,
              plan_type: "single"
            }).then(function (r) { return r.json(); }).then(function (v) {
              if (!v.success) throw new Error(v.message || "Payment verification failed.");
              if (ENT.resume.indexOf(tid) === -1) ENT.resume.push(tid);
              thumbsBuilt = false; $("#thumbs").textContent = "";
              renderControls();
              document.dispatchEvent(new CustomEvent("ats:purchases-updated"));
              say("Payment successful! Template unlocked.", null, "success");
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
      ATS.TEMPLATES.forEach(function (t) {
        var b = document.createElement("button"); b.type = "button"; b.className = "thumb"; b.dataset.t = t.id;
        b.setAttribute("aria-label", t.name + " template");
        b.innerHTML = '<span class="thumb-box"><span class="paper"></span></span><span class="thumb-name"></span>';
        $(".thumb-name", b).textContent = t.name; wrap.appendChild(b);
        // every template drawn with its own default look and sample data
        var d = { template: t.id, accent: t.defaults.accent, font: t.defaults.font, size: "md", spacing: "normal" }, p = $(".paper", b);
        p.innerHTML = ATS.renderResume(Object.assign({}, ATS.SAMPLE, { design: d }), t);
        ATS.applyDesign(p, d, t);
        p.style.transform = "scale(" + (80 / ATS.PAGE_W) + ")";
        if (!unlocked(t)) { var tag = document.createElement("span"); tag.className = "thumb-tag"; tag.textContent = specMoneyText(t); $(".thumb-box", b).appendChild(tag); }
      });
      thumbsBuilt = true;
    }
    $$(".thumb", wrap).forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.t === state.design.template)); });
  }
  function renderSwatches() {
    var sw = $("#swatches"), list = ATS.ACCENTS.slice(), cur = state.design.accent.toLowerCase(), own = ATS.specOf(state.design.template).defaults.accent;
    if (!list.some(function (a) { return a.v.toLowerCase() === own.toLowerCase(); })) list.unshift({ name: "Template color", v: own });
    if (!list.some(function (a) { return a.v.toLowerCase() === cur; })) list.push({ name: "Custom color", v: state.design.accent });
    sw.textContent = "";
    list.forEach(function (a) {
      var b = document.createElement("button"); b.type = "button"; b.className = "swatch"; b.dataset.v = a.v; b.setAttribute("role", "radio");
      b.setAttribute("aria-label", a.name); b.style.setProperty("--c", a.v); b.setAttribute("aria-checked", String(a.v.toLowerCase() === cur)); sw.appendChild(b);
    });
    $("#accent-custom").value = state.design.accent;
  }
  // ---- profile photo ----
  function photoTemplates() { return ATS.TEMPLATES.filter(function (t) { return t.photo; }); }
  function renderPhoto() {
    var spec = ATS.specOf(state.design.template), has = !!state.personal.photo, img = $("#photo-img");
    $("#photo-box").className = "photo-box " + (spec.photo && spec.photo.shape === "square" ? "square" : "round");
    img.hidden = !has; $("#photo-empty").hidden = has;
    if (has) img.src = state.personal.photo; else img.removeAttribute("src");
    $("#photo-remove").hidden = !has;
    var names = photoTemplates().map(function (t) { return t.name; }), list = names.slice(0, -1).join(", ") + " and " + names.slice(-1);
    $("#photo-note").textContent = spec.photo
      ? "The " + spec.name + " template shows your photo as a " + (spec.photo.shape === "circle" ? "round" : "square") + " picture, in the PDF and Word file too."
      : "The " + spec.name + " template does not use a photo. Photos appear in " + list + ".";
  }
  function readPhoto(file) {
    return new Promise(function (resolve, reject) {
      if (!/^image\/(jpeg|png|webp)$/.test(file.type)) return reject(new Error("Choose a JPG, PNG or WebP picture."));
      if (file.size > 10 * 1024 * 1024) return reject(new Error("That picture is too large. Choose one under 10 MB."));
      var fr = new FileReader();
      fr.onerror = function () { reject(new Error("That picture could not be read.")); };
      fr.onload = function () {
        var img = new Image();
        img.onerror = function () { reject(new Error("That picture could not be read.")); };
        img.onload = function () { // centre crop to a square and shrink, so it stays small
          var side = Math.min(img.naturalWidth, img.naturalHeight), c = document.createElement("canvas");
          c.width = c.height = 400;
          c.getContext("2d").drawImage(img, (img.naturalWidth - side) / 2, (img.naturalHeight - side) / 2, side, side, 0, 0, 400, 400);
          resolve(c.toDataURL("image/jpeg", 0.85));
        };
        img.src = fr.result;
      };
      fr.readAsDataURL(file);
    });
  }
  $("#photo-input").addEventListener("change", function (e) {
    var f = e.target.files[0]; e.target.value = "";
    if (!f) return;
    readPhoto(f).then(function (url) { state.personal.photo = url; renderPhoto(); changed(true); say("Photo added.", null, "success"); })
      .catch(function (err) { say(err.message, null, "error"); });
  });
  $("#photo-remove").addEventListener("click", function () { state.personal.photo = ""; renderPhoto(); changed(true); });

  function renderControls() {
    renderThumbs(); renderSwatches(); renderPhoto(); renderPremium();
    var sel = $("#font-select");
    if (!sel.options.length) ATS.FONTS.forEach(function (f) { var o = document.createElement("option"); o.value = f.id; o.textContent = f.label; sel.appendChild(o); });
    sel.value = state.design.font;
    $$(".seg").forEach(function (seg) {
      $$("button", seg).forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.v === state.design[seg.dataset.opt])); });
    });
  }
  function setDesign(k, v) { state.design[k] = v; renderControls(); changed(true); }
  // picking a template also takes its own color and font, so it looks like the gallery photo
  function chooseTemplate(id) {
    var spec = ATS.specOf(id);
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

  // ---------- steps ----------
  function validateStep0() {
    var bad = null;
    $$('[data-required]', form).forEach(function (el) {
      var f = el.closest(".field"), er = $(".error", f), v = el.value.trim(), msg = "";
      if (!v) msg = "This field is required.";
      else if (el.type === "email" && !/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(v)) msg = "Enter a valid email address.";
      f.classList.toggle("has-error", !!msg); er.hidden = !msg; er.textContent = msg;
      el.setAttribute("aria-invalid", msg ? "true" : "false");
      if (msg && !bad) bad = el;
    });
    if (bad) { bad.focus(); return false; }
    return true;
  }
  function goStep(i, force) {
    if (!force && i > step && step === 0 && !validateStep0()) return;
    step = Math.max(0, Math.min(STEPS - 1, i));
    $$(".panel", form).forEach(function (p) { p.hidden = +p.dataset.panel !== step; });
    $$(".step").forEach(function (s, idx) {
      s.classList.toggle("is-active", idx === step); s.classList.toggle("is-done", idx < step);
      if (idx === step) s.setAttribute("aria-current", "step"); else s.removeAttribute("aria-current");
    });
    $("#prev-btn").disabled = step === 0;
    $("#next-btn").hidden = step === STEPS - 1;
    var act = $(".step.is-active"); if (act && act.scrollIntoView) act.scrollIntoView({ inline: "center", block: "nearest" });
    var head = $(".b-head"); if (head && window.scrollY > head.offsetTop + 200) head.scrollIntoView({ block: "start" });
  }
  $$(".step").forEach(function (s) { s.addEventListener("click", function () { goStep(+s.dataset.step); }); });
  $("#next-btn").addEventListener("click", function () { goStep(step + 1); });
  $("#prev-btn").addEventListener("click", function () { goStep(step - 1); });

  // ---------- mobile preview sheet ----------
  var pane = $("#preview-pane"), openBtn = $("#open-preview");
  function openPreview() {
    root.classList.add("preview-open"); document.documentElement.classList.add("lock");
    ATS.fit(box, paper); $("#close-preview").focus();
  }
  function closePreview() {
    if (!root.classList.contains("preview-open")) return;
    root.classList.remove("preview-open"); document.documentElement.classList.remove("lock"); openBtn.focus();
  }
  openBtn.addEventListener("click", openPreview);
  $("#close-preview").addEventListener("click", closePreview);
  $("#ats-bar").addEventListener("click", function () { closePreview(); goStep(STEPS - 1, true); });
  if (window.ResizeObserver) new ResizeObserver(function () { ATS.fit(box, paper); }).observe(stage);

  // ---------- messages ----------
  function say(text, linkLabel, type) {
    return ATS.toast({ text: text, type: type || "info", link: linkLabel ? { href: D.loginUrl, label: linkLabel } : null });
  }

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
      ATS.toast({ text: "Your " + NAMES[fmt] + " is ready. Good luck with your applications!", type: "success" });
      ATS.celebrate();
    }).catch(function (err) { pending.dismiss(); ATS.toastError(err); }).then(function () { busy = false; });
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-format]"); if (b) doDownload(b.dataset.format);
  });

  // ---------- save ----------
  var resumeId = D.resumeId ? +D.resumeId : null;
  $("#save-btn").addEventListener("click", function () {
    if (D.user !== "1") { say("Your work is saved in this browser. To keep it in your account,", "log in"); return; }
    var saving = ATS.toast({ text: "Saving...", type: "info", timeout: 0 });
    ATS.api.post(D.saveUrl, { id: resumeId, resume_id: resumeId, template_name: state.design.template, data: state })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (x) {
        if (!x.ok || x.j.success === false) throw new Error(x.j.message || "Could not save. Please try again.");
        resumeId = x.j.id || x.j.resume_id;
        history.replaceState(null, "", "?id=" + resumeId); saving.dismiss(); say("Saved to your account.", null, "success");
      }).catch(function (err) { saving.dismiss(); say(err.message, null, "error"); });
  });

  // ---------- AI writing ----------
  var MON = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };
  function parseDate(t) {
    t = (t || "").toLowerCase();
    var y = /\b(19|20)\d{2}\b/.exec(t);
    if (!y) return null;
    var m = /\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)/.exec(t), n = /\b(\d{1,2})\s*[\/-]\s*(19|20)\d{2}/.exec(t);
    return { y: +y[0], m: m ? MON[m[1]] : n ? Math.min(12, Math.max(1, +n[1])) : 1 };
  }
  function span(start, end, current) {
    var a = parseDate(start), now = new Date(), z = current ? { y: now.getFullYear(), m: now.getMonth() + 1 } : parseDate(end);
    if (!a || !z) return "";
    var mo = (z.y - a.y) * 12 + (z.m - a.m);
    if (mo < 1) return "";
    var yy = Math.floor(mo / 12), rest = mo % 12;
    return [yy ? yy + (yy > 1 ? " years" : " year") : "", rest ? rest + (rest > 1 ? " months" : " month") : ""].filter(Boolean).join(" ");
  }
  function range(start, end, current) { return [start, current ? "Present" : end].filter(Boolean).join(" - "); }
  function bullets(html, n) { return ATS.plain(html).replace(/\s+/g, " ").slice(0, n); }
  function list(arr) { return arr.filter(Boolean).join(" | "); }
  function allSkills() { return state.skills.map(function (g) { return g.items; }).filter(Boolean).join(", "); }
  function certNames() { return state.certs.filter(function (c) { return c.name.trim(); }).map(function (c) { return c.name + (c.issuer ? " (" + c.issuer + ")" : ""); }).join(", "); }
  function grade(e) { return [e.cgpa ? "CGPA " + e.cgpa : "", e.percentage ? e.percentage + (/^[\d.]+$/.test(e.percentage) ? "%" : "") : ""].filter(Boolean).join(", "); }

  // Everything the user has filled in so far, as one short profile for the summary
  function profile() {
    return {
      title: state.personal.title,
      experience: list(state.experience.filter(function (e) { return e.title || e.company; }).map(function (e) {
        var when = range(e.start, e.end, e.current), d = span(e.start, e.end, e.current);
        return e.title + (e.company ? " at " + e.company : "") + (e.location ? ", " + e.location : "") +
          (when ? " (" + when + (d ? ", " + d : "") + ")" : "") + (bullets(e.desc, 220) ? ": " + bullets(e.desc, 220) : ""); })),
      education: list(state.education.filter(function (e) { return e.degree || e.school; }).map(function (e) {
        var yrs = range(e.start, e.end, false), g = grade(e);
        return [e.degree, e.school].filter(Boolean).join(", ") + (yrs || g ? " (" + [yrs, g].filter(Boolean).join(", ") + ")" : ""); })),
      projects: list(state.projects.filter(function (x) { return x.name; }).map(function (x) {
        return x.name + (x.tech ? " [" + x.tech + "]" : "") + (bullets(x.desc, 150) ? ": " + bullets(x.desc, 150) : ""); })),
      skills: allSkills(), certifications: certNames(), languages: state.languages
    };
  }
  function contextFor(kind, item) {
    var p = state.personal;
    if (kind === "summary") return profile();
    if (kind === "experience") return { title: item.title, company: item.company, location: item.location,
      dates: range(item.start, item.end, item.current), duration: span(item.start, item.end, item.current),
      status: item.current ? "Currently works here (use present tense)" : "Past job (use past tense)" };
    if (kind === "education") return { degree: item.degree, school: item.school, location: item.location,
      dates: range(item.start, item.end, false), cgpa: item.cgpa, percentage: item.percentage, target: p.title };
    if (kind === "project") return { project: item.name, link: item.link, tech: item.tech, target: p.title };
    if (kind === "additional") return { title: p.title, certifications: certNames(), languages: state.languages };
    return { title: p.title };
  }
  function sourcesText() {
    var p = state.personal;
    if (!p.title.trim()) return "Add your job title in Personal info first. AI needs it to write your summary.";
    var n = function (arr, f) { return arr.filter(f).length; }, parts = ["job title (" + p.title.trim() + ")"];
    var ex = n(state.experience, function (e) { return e.title || e.company; }), ed = n(state.education, function (e) { return e.degree || e.school; });
    var pr = n(state.projects, function (x) { return x.name; }), ce = n(state.certs, function (c) { return c.name; });
    var sk = allSkills().split(",").filter(function (x) { return x.trim(); }).length;
    if (ex) parts.push(ex + (ex > 1 ? " jobs" : " job")); if (ed) parts.push(ed + " education"); if (pr) parts.push(pr + (pr > 1 ? " projects" : " project"));
    if (sk) parts.push(sk + " skills"); if (ce) parts.push(ce + (ce > 1 ? " certifications" : " certification"));
    return "AI will use: " + parts.join(", ") + ".";
  }

  // ---- required boxes: turn them red and notify in our own toast ----
  function flag(el, text) {
    var f = el.closest(".field"), er = f && $(".error", f);
    if (!f) return;
    f.classList.add("has-error"); el.setAttribute("aria-invalid", "true");
    if (er) { er.textContent = text; er.hidden = false; }
  }
  function requireForAI(kind, entry) {
    var title = $('[data-path="personal.title"]'), BOX = "Fill this box to use AI suggestions.";
    function f(name) { return $('[data-field="' + name + '"]', entry); }
    var need = kind === "experience" ? [f("title"), f("company")] : kind === "education" ? [f("degree"), f("school")] :
      kind === "project" ? [f("name")] : kind === "skills" ? [f("label")] : [];
    var empty = need.filter(function (el) { return el && !el.value.trim(); });
    empty.forEach(function (el) { flag(el, BOX); });
    var needTitle = (kind === "summary" || kind === "additional" || kind === "skills") && !title.value.trim();
    if (needTitle) flag(title, "Add your job title so AI can write for the right role.");
    var langs = $('[data-path="languages"]'), needExtra = kind === "additional" && !certNames() && !state.languages.trim();
    if (needExtra) flag(langs, "Add the languages you speak, or a certification, to use AI here.");
    if (!empty.length && !needTitle && !needExtra) return true;
    var toPersonal = { label: "Go to Personal info", fn: function () { goStep(0, true); title.focus(); } };
    if (empty.length) {
      empty[0].focus();
      ATS.toast({ type: "error", text: (empty.length > 1 ? "Fill the highlighted boxes" : "Fill the highlighted box") + " to use AI suggestions.", action: needTitle ? toPersonal : null });
    } else if (needTitle) {
      ATS.toast({ type: "error", text: "Add your job title in Personal info to use AI here.", action: toPersonal });
    } else { langs.focus(); ATS.toast({ type: "error", text: "Add the languages you speak, or a certification, to use AI here." }); }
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
  function ai(kind, context, text, btn, msg, onDone) {
    var label = $("span", btn), old = label.textContent;
    btn.disabled = true; label.textContent = "Writing..."; msg.textContent = "";
    ATS.api.post(D.aiUrl, { kind: kind, context: context, text: text })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (x) {
        if (!x.ok) { var err = new Error(x.j.message || "AI could not write this right now. Please try again."); err.url = x.j.url; err.label = x.j.label; throw err; }
        onDone(x.j.html);
        if (x.j.credits_left !== undefined) msg.append(" " + x.j.credits_left + " AI credit" + (x.j.credits_left === 1 ? "" : "s") + " left.");
      }).catch(function (e) { msg.textContent = e.message; ATS.toastError(e); })
      .then(function () { btn.disabled = false; label.textContent = old; });
  }
  function runAI(r, improve) {
    var entry = r.closest(".entry"), item = entry ? itemOf(entry) : null, msg = $(".ai-msg", r), kind = r.dataset.kind;
    if (!loggedIn(msg) || !requireForAI(kind, entry)) return;
    var before = ATS.rte.getValue(r), btn = $(improve ? "[data-ai-improve]" : "[data-ai]", r);
    // Generate writes new content from the form details. Only "Improve my text" sends the existing text.
    ai(kind, contextFor(kind, item), improve ? before : "", btn, msg, function (html) {
      ATS.rte.setValue(r, html); write(r, ATS.rte.getValue(r), entry);
      msg.textContent = "Draft added. Please review and edit it. ";
      if (before) addUndo(msg, function () { ATS.rte.setValue(r, before); write(r, before, entry); });
    });
  }
  function runSkillsAI(entry) {
    var item = itemOf(entry), ta = $('[data-field="items"]', entry), msg = $(".ai-msg", entry);
    if (!loggedIn(msg) || !requireForAI("skills", entry)) return;
    // Suggestions come from the group name and the job title. Existing skills are sent only so they are not repeated.
    var all = allSkills(), group = item.label.trim();
    ai("skills", { title: state.personal.title.trim(), group: group, already_listed: all }, "", $("[data-ai-skills]", entry), msg, function (html) {
      var have = ta.value.split(",").map(function (x) { return x.trim(); }).filter(Boolean), seen = {};
      all.split(",").forEach(function (x) { seen[x.trim().toLowerCase()] = 1; });
      have.forEach(function (x) { seen[x.toLowerCase()] = 1; });
      ATS.plain(html).split(",").forEach(function (x) { x = x.trim().replace(/\.$/, ""); if (x && !seen[x.toLowerCase()]) { have.push(x); seen[x.toLowerCase()] = 1; } });
      ta.value = have.join(", "); write(ta, ta.value, entry);
      msg.textContent = "Added " + group + " skills. Remove any that do not fit you.";
    });
  }

  $("#reset-btn").addEventListener("click", function () {
    ATS.confirm({ title: "Start over?", text: "This clears everything you typed in this resume. Saved resumes in your account are not touched.", confirmLabel: "Clear everything", danger: true })
      .then(function (ok) {
        if (!ok) return;
        try { localStorage.removeItem(KEY); } catch (e) {}
        resumeId = null; state = emptyState(); fillForm(); goStep(0, true);
      });
  });

  // ---------- start ----------
  function start(data) {
    state = normalize(data);
    var want = ALIASES[D.template] || D.template;
    if (want && ATS.TEMPLATES.some(function (t) { return t.id === want; })) {
      var spec = ATS.specOf(want);
      state.design.template = spec.id; state.design.accent = spec.defaults.accent; state.design.font = spec.defaults.font;
    }
    fillForm(); goStep(0, true);
  }
  if (D.resumeId) {
    ATS.api.get(D.loadUrl + D.resumeId).then(function (r) {
      if (r.status === 401) { window.location.href = D.loginUrl; return null; }
      return r.ok ? r.json() : null;
    }).then(function (j) {
      var rawData = j && (j.data || (j.resume && j.resume.resume_data));
      if (rawData && j.resume && j.resume.template_name && (!rawData.design || !rawData.design.template)) {
        rawData.design = Object.assign({}, rawData.design || {}, { template: j.resume.template_name });
      }
      if (!rawData) {
        resumeId = null;
        try { history.replaceState(null, "", window.location.pathname); } catch (e) {}
      }
      start(rawData);
      if (!rawData) say("We could not open that saved resume.", null, "error");
    });
  } else {
    var draft = null;
    try { draft = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) {}
    start(draft);
  }
})();
