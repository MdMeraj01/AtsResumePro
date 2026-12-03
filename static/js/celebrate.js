// A short burst of sparkles rising from the bottom of the screen after a successful download.
(function () {
  var ATS = (window.ATS = window.ATS || {});
  var STAR = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 0 14.6 9.4 24 12l-9.4 2.6L12 24l-2.6-9.4L0 12l9.4-2.6z"/></svg>';
  var COLORS = ["#0F766E", "#059669", "#10B981", "#F59E0B", "#111827"];

  ATS.celebrate = function () {
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    var host = document.createElement("div"), n = window.innerWidth < 700 ? 22 : 38;
    host.className = "sparkles"; host.setAttribute("aria-hidden", "true");
    for (var i = 0; i < n; i++) {
      var s = document.createElement("span"); s.className = "spark"; s.innerHTML = STAR;
      s.style.left = (Math.random() * 96 + 2) + "%";
      s.style.setProperty("--s", (10 + Math.random() * 18).toFixed(0) + "px");
      s.style.setProperty("--c", COLORS[i % COLORS.length]);
      s.style.setProperty("--d", (1.8 + Math.random() * 1.6).toFixed(2) + "s");
      s.style.setProperty("--delay", (Math.random() * 0.7).toFixed(2) + "s");
      s.style.setProperty("--x", (Math.random() * 120 - 60).toFixed(0) + "px");
      host.appendChild(s);
    }
    document.body.appendChild(host);
    setTimeout(function () { host.remove(); }, 4500);
  };
})();
