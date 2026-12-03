// Template gallery: live search (no page reload) and a preview window.
(function () {
  var grid = document.getElementById("g-grid"), pv = document.getElementById("pv");
  if (!grid || !pv) return;
  var cards = Array.prototype.slice.call(grid.querySelectorAll(".g-card"));
  cards.forEach(function (c, i) { c.dataset.i = i; });

  // ---------------- live search ----------------
  var input = document.getElementById("g-q"), form = document.getElementById("g-form"), x = document.getElementById("g-x");
  var status = document.getElementById("g-status"), none = document.getElementById("g-none"), noneMsg = document.getElementById("g-none-msg");
  var clearRow = document.getElementById("g-clear-row"), count = document.getElementById("g-count");

  function norm(s) { return (s || "").toLowerCase().replace(/\s+/g, " ").trim(); }
  function rank(card, q) {
    var name = norm(card.dataset.name);
    if (name.indexOf(q) === 0) return 0;
    if (name.split(" ").some(function (w) { return w.indexOf(q) === 0; })) return 1;
    if (q.length >= 2 && name.indexOf(q) > -1) return 2;
    if (q.length >= 3 && norm(card.dataset.desc).split(/[^a-z0-9]+/).some(function (w) { return w.indexOf(q) === 0; })) return 3;
    return -1;
  }
  function label(card, q, r) {
    var h = card.querySelector(".g-name"), name = card.dataset.name, at = r !== undefined && r >= 0 && r < 3 ? name.toLowerCase().indexOf(q) : -1;
    h.textContent = "";
    if (at < 0) { h.textContent = name; return; }
    h.append(name.slice(0, at));
    var m = document.createElement("mark"); m.textContent = name.slice(at, at + q.length); h.appendChild(m);
    h.append(name.slice(at + q.length));
  }
  var scrolled = false;
  function apply() {
    var raw = input.value.trim(), q = norm(raw), shown = 0;
    if (q && !scrolled && form.getBoundingClientRect().top > 160) {
      scrolled = true;
      var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      form.scrollIntoView({ block: "start", behavior: calm ? "auto" : "smooth" });
    }
    if (!q) scrolled = false;
    x.hidden = !raw;
    var ranked = cards.map(function (c) { return { c: c, r: q ? rank(c, q) : 0, i: +c.dataset.i }; });
    ranked.sort(function (a, b) { return q ? (a.r - b.r) || (a.i - b.i) : a.i - b.i; });
    ranked.forEach(function (o) {
      var ok = !q || o.r >= 0;
      o.c.hidden = !ok;
      grid.appendChild(o.c);
      label(o.c, q, q ? o.r : undefined);
      if (ok) shown++;
    });
    count.textContent = shown + " design" + (shown === 1 ? "" : "s");
    grid.hidden = shown === 0;
    none.hidden = !(q && shown === 0);
    clearRow.hidden = !q;
    noneMsg.textContent = q && shown === 0 ? "No template matches \u201c" + raw + "\u201d. Try a name like Modern, Classic or Elegant." : "";
    status.textContent = !q ? "" : shown === 0 ? "No templates found." : shown + " template" + (shown === 1 ? "" : "s") + " found for \u201c" + raw + "\u201d.";
  }
  function clearSearch() { input.value = ""; apply(); input.focus(); }
  input.addEventListener("input", apply);
  form.addEventListener("submit", function (e) { e.preventDefault(); apply(); });
  x.addEventListener("click", clearSearch);
  document.getElementById("g-clear-btn").addEventListener("click", clearSearch);
  input.addEventListener("keydown", function (e) { if (e.key === "Escape" && input.value) { e.preventDefault(); clearSearch(); } });
  apply();

  // ---------------- preview window ----------------
  var panel = pv.querySelector(".pv-panel"), img = document.getElementById("pv-img"), title = document.getElementById("pv-title");
  var useBtn = document.getElementById("pv-use"), prev = document.getElementById("pv-prev"), next = document.getElementById("pv-next");
  var current = -1, opener = null;
  function visible() { return cards.filter(function (c) { return !c.hidden; }).sort(function (a, b) { return Array.prototype.indexOf.call(grid.children, a) - Array.prototype.indexOf.call(grid.children, b); }); }

  function show(i) {
    var list = visible();
    current = (i + list.length) % list.length;
    var c = list[current];
    title.textContent = c.dataset.name + " template";
    img.src = c.dataset.img; img.alt = c.dataset.name + " cover letter template preview";
    useBtn.href = c.dataset.use; useBtn.setAttribute("aria-label", "Use the " + c.dataset.name + " template");
    prev.hidden = next.hidden = list.length < 2;
    pv.querySelector(".pv-body").scrollTop = 0;
  }
  function open(card, from) {
    opener = from; show(visible().indexOf(card)); pv.hidden = false; document.documentElement.classList.add("lock"); panel.focus();
  }
  function close() {
    pv.hidden = true; document.documentElement.classList.remove("lock");
    if (opener) opener.focus();
  }
  grid.addEventListener("click", function (e) {
    var b = e.target.closest("[data-preview]");
    if (b) open(b.closest(".g-card"), b);
  });
  pv.addEventListener("click", function (e) { if (e.target.closest("[data-close]")) close(); });
  prev.addEventListener("click", function () { show(current - 1); });
  next.addEventListener("click", function () { show(current + 1); });
  document.addEventListener("keydown", function (e) {
    if (pv.hidden) return;
    if (e.key === "Escape") close();
    else if (e.key === "ArrowLeft") show(current - 1);
    else if (e.key === "ArrowRight") show(current + 1);
    else if (e.key === "Tab") {
      var f = Array.prototype.slice.call(panel.querySelectorAll("button:not([hidden]),a[href]")).filter(function (n) { return n.offsetParent !== null; });
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === panel)) { last.focus(); e.preventDefault(); }
      else if (!e.shiftKey && document.activeElement === last) { first.focus(); e.preventDefault(); }
    }
  });
})();
