// Pricing page interactions: INR/USD currency switcher, plan checkouts, Razorpay Top-ups & Single template unlocks.
(function () {
  var body = document.body;
  var loggedIn = body.dataset.user === "1";
  var loginUrl = body.dataset.loginUrl || "/login?next=/pricing";
  var currentCurrency = "INR";
  try {
    var savedCur = (localStorage.getItem("ats_currency") || "INR").toUpperCase();
    if (savedCur === "USD" || savedCur === "INR") currentCurrency = savedCur;
  } catch (_) {}

  function applyCurrency(cur) {
    currentCurrency = cur === "USD" ? "USD" : "INR";
    try { localStorage.setItem("ats_currency", currentCurrency); } catch (_) {}

    document.querySelectorAll(".pr-curr-btn").forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.curr === currentCurrency);
    });

    document.querySelectorAll(".curr-val").forEach(function (el) {
      var val = currentCurrency === "USD" ? el.dataset.usd : el.dataset.inr;
      if (val) el.textContent = val;
    });

    document.querySelectorAll(".buy-plan-btn").forEach(function (btn) {
      var plan = btn.dataset.plan;
      var cycle = btn.dataset.cycle;
      if (plan && cycle) {
        btn.setAttribute("href", "/checkout?plan=" + encodeURIComponent(plan) + "&cycle=" + encodeURIComponent(cycle) + "&currency=" + currentCurrency);
      }
    });
  }

  document.querySelectorAll(".pr-curr-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      applyCurrency(btn.dataset.curr);
    });
  });
  applyCurrency(currentCurrency);

  function say(text, type) {
    if (window.ATS && ATS.toast) ATS.toast({ text: text, type: type || "info" });
    else alert(text);
  }

  function loadRazorpayScript() {
    if (window.Razorpay) return Promise.resolve();
    return new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      s.src = "https://checkout.razorpay.com/v1/checkout.js";
      s.onload = resolve;
      s.onerror = function () { reject(new Error("Could not load Razorpay gateway.")); };
      document.head.appendChild(s);
    });
  }

  function postJSON(url, payload) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, j: j }; });
    });
  }

  // Subscription / Lifetime plan buttons
  document.querySelectorAll(".buy-plan-btn").forEach(function (btn) {
    btn.addEventListener("click", function (e) {
      if (!loggedIn) {
        e.preventDefault();
        window.location.href = loginUrl;
      }
    });
  });

  // Top-up pack checkout
  document.querySelectorAll(".buy-pack-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (!loggedIn) { window.location.href = loginUrl; return; }
      var packId = btn.dataset.pack;
      var title = btn.dataset.title || "Top-Up Pack";
      var oldText = btn.textContent;
      var payCur = currentCurrency;
      btn.disabled = true;
      btn.textContent = "Starting...";

      postJSON("/api/create-pack-order", { pack_id: packId, currency: payCur })
        .then(function (x) {
          if (x.status === 401) { window.location.href = loginUrl; return null; }
          if (!x.ok || !x.j.success) throw new Error(x.j.message || x.j.error || "Unable to create order.");
          if (x.j.demo) {
            return postJSON("/api/verify-pack-payment", {
              demo: true,
              pack_id: packId,
              currency: x.j.currency || payCur,
              razorpay_order_id: x.j.order_id,
              razorpay_payment_id: "demo_pay_" + Date.now()
            }).then(function (v) {
              if (!v.ok || !v.j.success) throw new Error(v.j.message || "Demo verification failed.");
              say(v.j.message || "Demo top-up added!", "success");
              setTimeout(function () { window.location.reload(); }, 900);
              return null;
            });
          }
          return loadRazorpayScript().then(function () { return x.j; });
        })
        .then(function (order) {
          if (!order) return;
          var rzp = new window.Razorpay({
            key: order.key_id,
            amount: order.amount,
            currency: order.currency || payCur,
            name: "ATS Resume Pro",
            description: title,
            order_id: order.order_id,
            handler: function (res) {
              postJSON("/api/verify-pack-payment", {
                razorpay_order_id: res.razorpay_order_id,
                razorpay_payment_id: res.razorpay_payment_id,
                razorpay_signature: res.razorpay_signature
              }).then(function (v) {
                if (!v.ok || !v.j.success) throw new Error(v.j.message || "Verification failed.");
                say(v.j.message || "Top-up added!", "success");
                window.location.href = v.j.redirect_url || ("/payment/success?tx=" + encodeURIComponent(res.razorpay_payment_id || ""));
              }).catch(function (err) { say(err.message, "error"); });
            }
          });
          rzp.open();
        })
        .catch(function (err) { say(err.message, "error"); })
        .then(function () { btn.disabled = false; btn.textContent = oldText; });
    });
  });

  // Single resume / cover letter template checkout
  document.querySelectorAll(".buy-tpl-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (!loggedIn) { window.location.href = loginUrl; return; }
      var tid = btn.dataset.tpl;
      var kind = btn.dataset.kind || "resume";
      var name = btn.dataset.name || tid;
      var oldText = btn.textContent;
      var payCur = currentCurrency;
      btn.disabled = true;
      btn.textContent = "Starting...";

      postJSON("/api/create-template-order", { template_name: tid, plan_type: "single", kind: kind, currency: payCur })
        .then(function (x) {
          if (x.status === 401) { window.location.href = loginUrl; return null; }
          if (!x.ok || !x.j.success) throw new Error(x.j.message || x.j.error || "Unable to start checkout.");
          if (x.j.demo) {
            return postJSON("/api/verify-template-payment", {
              demo: true,
              razorpay_order_id: x.j.order_id,
              razorpay_payment_id: "demo_pay_" + Date.now(),
              template_name: tid,
              kind: kind,
              currency: x.j.currency || payCur,
              plan_type: "single"
            }).then(function (v) {
              if (!v.ok || !v.j.success) throw new Error(v.j.message || "Demo verification failed.");
              say(v.j.message || "Demo template unlocked!", "success");
              setTimeout(function () { window.location.reload(); }, 900);
              return null;
            });
          }
          return loadRazorpayScript().then(function () { return x.j; });
        })
        .then(function (order) {
          if (!order) return;
          var rzp = new window.Razorpay({
            key: order.key_id,
            amount: order.amount,
            currency: order.currency || payCur,
            name: "ATS Resume Pro",
            description: "Unlock " + name + (kind === "cover" ? " Cover Letter" : " Resume") + " Template",
            order_id: order.order_id,
            handler: function (res) {
              postJSON("/api/verify-template-payment", {
                razorpay_order_id: res.razorpay_order_id,
                razorpay_payment_id: res.razorpay_payment_id,
                razorpay_signature: res.razorpay_signature,
                template_name: tid,
                kind: kind,
                plan_type: "single"
              }).then(function (v) {
                if (!v.ok || !v.j.success) throw new Error(v.j.message || "Payment verification failed.");
                say("Template unlocked forever!", "success");
                window.location.href = v.j.redirect_url || ("/payment/success?tx=" + encodeURIComponent(res.razorpay_payment_id || ""));
              }).catch(function (err) { say(err.message, "error"); });
            }
          });
          rzp.open();
        })
        .catch(function (err) { say(err.message, "error"); })
        .then(function () {
          if (btn.isConnected) { btn.disabled = false; btn.textContent = oldText; }
        });
    });
  });
})();
