// Full view of a saved resume or cover letter: draws live preview and handles downloads.
(function () {
  var ATS = window.ATS, root = document.getElementById("doc-view");
  if (!root || !ATS) return;
  var $ = function (s) { return document.querySelector(s); };
  var kind = root.dataset.kind, data = {};
  try { data = JSON.parse(document.getElementById("doc-data").textContent || "{}"); } catch (e) {}
  var paper = $("#paper"), box = $("#paper-box"), stage = $("#pp-stage");

  function draw() {
    if (!paper || !box) return;
    if (kind === "resume" && ATS.renderResume) {
      var spec = ATS.specOf(data.design && data.design.template);
      paper.innerHTML = ATS.renderResume(data, spec);
      ATS.applyDesign(paper, data.design || {}, spec);
    } else if (ATS.renderLetter) {
      var cs = ATS.cspec(data.design && data.design.template);
      paper.innerHTML = ATS.renderLetter(data, cs);
      ATS.applyLetterDesign(paper, data.design || {}, cs);
    }
    if (ATS.fit) ATS.fit(box, paper);
  }
  draw();
  if (window.ResizeObserver && stage && ATS.fit) {
    new ResizeObserver(function () { ATS.fit(box, paper); }).observe(stage);
  }
  if (document.fonts && document.fonts.addEventListener && ATS.fit) {
    document.fonts.addEventListener("loadingdone", function () { ATS.fit(box, paper); });
  }

  var dlBtn = $("#dl-btn"), dlMenu = $("#dl-menu"), busy = false;
  if (dlBtn && dlMenu) {
    function menu(open) { dlMenu.hidden = !open; dlBtn.setAttribute("aria-expanded", String(open)); }
    dlBtn.addEventListener("click", function () {
      menu(dlMenu.hidden);
      if (!dlMenu.hidden) {
        var first = dlMenu.querySelector("button");
        if (first) first.focus();
      }
    });
    document.addEventListener("click", function (e) { if (!e.target.closest(".dl")) menu(false); });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !dlMenu.hidden) { menu(false); dlBtn.focus(); }
    });

    var NAMES = { pdf: "PDF", docx: "Word file", txt: "text file" };
    dlMenu.addEventListener("click", function (e) {
      var b = e.target.closest("[data-format]");
      if (!b || busy) return;
      var fmt = b.dataset.format;
      busy = true;
      menu(false);
      var pending = ATS.toast ? ATS.toast({ text: "Preparing your " + (NAMES[fmt] || fmt) + "...", type: "info", timeout: 0 }) : null;
      ATS.download(root.dataset.exportUrl, fmt, data).then(function () {
        if (pending) pending.dismiss();
        if (ATS.toast) ATS.toast({ text: "Your " + (NAMES[fmt] || fmt) + " is ready.", type: "success" });
        if (ATS.celebrate) ATS.celebrate();
      }).catch(function (err) {
        if (pending) pending.dismiss();
        if (ATS.toastError) ATS.toastError(err);
      }).then(function () { busy = false; });
    });
  }

  var buy = $("#buy-tpl");
  if (buy) {
    buy.addEventListener("click", function () {
      window.location.href = "/pricing#single-templates";
    });
  }
})();
