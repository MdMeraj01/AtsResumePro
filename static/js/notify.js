// In-page notifications (our own toasts, not the browser's alert box).
(function () {
  var ATS = (window.ATS = window.ATS || {});
  var ICON = {
    error: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>',
    success: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m8 12 3 3 5-6"/></svg>',
    info: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>'
  };
  var X = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';

  // opts: {text, type: error|success|info, action: {label, fn}, link: {href, label}, timeout: ms (0 = stay)}
  ATS.toast = function (opts) {
    var host = document.getElementById("toasts");
    if (!host) { host = document.createElement("div"); host.id = "toasts"; host.className = "toasts"; host.setAttribute("role", "region"); host.setAttribute("aria-label", "Notifications"); document.body.appendChild(host); }
    var type = opts.type || "info", el = document.createElement("div"), timer;
    el.className = "toast " + type;
    el.setAttribute("role", type === "error" ? "alert" : "status");
    var ic = document.createElement("span"); ic.className = "toast-ic"; ic.innerHTML = ICON[type] || ICON.info;
    var tx = document.createElement("span"); tx.className = "toast-text"; tx.textContent = opts.text;
    el.append(ic, tx);
    function dismiss() { clearTimeout(timer); if (el.parentNode) el.remove(); }
    if (opts.action) {
      var a = document.createElement("button"); a.type = "button"; a.className = "toast-act"; a.textContent = opts.action.label;
      a.addEventListener("click", function () { opts.action.fn(); dismiss(); }); el.appendChild(a);
    }
    if (opts.link) {
      var l = document.createElement("a"); l.className = "toast-act"; l.href = opts.link.href; l.textContent = opts.link.label; el.appendChild(l);
    }
    var x = document.createElement("button"); x.type = "button"; x.className = "toast-x"; x.setAttribute("aria-label", "Dismiss notification"); x.innerHTML = X;
    x.addEventListener("click", dismiss); el.appendChild(x);
    while (host.children.length > 3) host.firstChild.remove();
    host.appendChild(el);
    var ms = opts.timeout === undefined ? (type === "error" ? 7000 : 5000) : opts.timeout;
    if (ms) timer = setTimeout(dismiss, ms);
    return { dismiss: dismiss };
  };

  // A billing or limit problem from the server: show the message with a button to fix it (login, pricing...).
  ATS.toastError = function (err) {
    ATS.toast({ text: err.message, type: "error", link: err.url ? { href: err.url, label: err.label || "Get more" } : null, timeout: err.url ? 10000 : 7000 });
  };

  // Our own "are you sure" window instead of the browser's. Returns a promise: true if the person confirms.
  ATS.confirm = function (o) {
    return new Promise(function (resolve) {
      var opener = document.activeElement, wrap = document.createElement("div");
      wrap.className = "cf";
      wrap.innerHTML = '<div class="cf-back"></div><div class="cf-box" role="alertdialog" aria-modal="true" aria-labelledby="cf-t" aria-describedby="cf-d" tabindex="-1">' +
        '<h2 id="cf-t"></h2><p id="cf-d"></p><div class="cf-actions"><button type="button" class="btn btn-secondary" data-no></button><button type="button" class="btn" data-yes></button></div></div>';
      var yes = wrap.querySelector("[data-yes]"), no = wrap.querySelector("[data-no]");
      wrap.querySelector("#cf-t").textContent = o.title || "Are you sure?";
      wrap.querySelector("#cf-d").textContent = o.text || "";
      yes.textContent = o.confirmLabel || "Yes"; no.textContent = o.cancelLabel || "Cancel";
      yes.className = "btn " + (o.danger ? "btn-danger" : "btn-primary");
      function done(v) { document.removeEventListener("keydown", key, true); wrap.remove(); document.documentElement.classList.remove("lock"); if (opener && opener.focus) opener.focus(); resolve(v); }
      function key(e) {
        if (e.key === "Escape") { e.preventDefault(); done(false); }
        else if (e.key === "Tab") { e.preventDefault(); (document.activeElement === no ? yes : no).focus(); }
      }
      yes.addEventListener("click", function () { done(true); });
      no.addEventListener("click", function () { done(false); });
      wrap.querySelector(".cf-back").addEventListener("click", function () { done(false); });
      document.addEventListener("keydown", key, true);
      document.body.appendChild(wrap); document.documentElement.classList.add("lock"); no.focus();
    });
  };

  // Start checkout for one product with a normal form post (needs the csrf-token and checkout-url meta tags).
  ATS.buy = function (productId) {
    var csrf = document.querySelector('meta[name="csrf-token"]'), url = document.querySelector('meta[name="checkout-url"]');
    if (!url) return;
    var f = document.createElement("form"); f.method = "post"; f.action = url.content;
    [["csrf_token", csrf ? csrf.content : ""], ["product_id", productId]].forEach(function (p) {
      var i = document.createElement("input"); i.type = "hidden"; i.name = p[0]; i.value = p[1]; f.appendChild(i);
    });
    document.body.appendChild(f); f.submit();
  };
})();
