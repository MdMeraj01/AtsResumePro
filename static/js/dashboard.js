// User dashboard interactions: delete confirmation via ATS.confirm, referral sharing & settings forms.
(function () {
  function toast(msg, type) {
    if (window.ATS && ATS.toast) ATS.toast({ text: msg, type: type || "info" });
    else alert(msg);
  }

  // Delete / destructive form confirmation
  document.addEventListener("submit", function (e) {
    var f = e.target;
    var text = f.getAttribute && f.getAttribute("data-confirm");
    if (!text || f.dataset.confirmed || !window.ATS || !ATS.confirm) return;
    e.preventDefault();
    ATS.confirm({
      title: f.getAttribute("data-confirm-title") || "Are you sure?",
      text: text,
      confirmLabel: f.getAttribute("data-confirm-label") || "Yes",
      danger: true
    }).then(function (ok) {
      if (ok) { f.dataset.confirmed = "1"; f.submit(); }
    });
  });

  // Referral copy & WhatsApp share
  var copyBtn = document.getElementById("copyRefBtn");
  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var input = document.getElementById("refLinkInput");
      if (!input) return;
      if (navigator.clipboard) {
        navigator.clipboard.writeText(input.value).then(function () { toast("Referral link copied!", "success"); });
      } else {
        input.select();
        document.execCommand("copy");
        toast("Referral link copied!", "success");
      }
    });
  }

  var waBtn = document.getElementById("waShareBtn");
  if (waBtn) {
    waBtn.addEventListener("click", function () {
      var input = document.getElementById("refLinkInput");
      var url = input ? input.value.trim() : window.location.origin + "/login?tab=signup";
      var code = input && input.dataset ? (input.dataset.refCode || "") : "";
      var msg = "Create ATS-ready resumes & cover letters with ATS Resume Pro! Sign up using my code *" + code + "*: " + url;
      window.open("https://api.whatsapp.com/send?text=" + encodeURIComponent(msg), "_blank");
    });
  }

  // Settings: update full name
  var nameForm = document.getElementById("settingsNameForm");
  if (nameForm) {
    nameForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var inp = document.getElementById("settingsNameInput");
      var btn = nameForm.querySelector('button[type="submit"]');
      var fullName = inp ? inp.value.trim() : "";
      if (!fullName) { toast("Name cannot be empty.", "error"); return; }
      btn.disabled = true;
      fetch("/api/user/update-profile", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ full_name: fullName })
      }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (res) {
          if (!res.ok || !res.j.success) throw new Error(res.j.message || "Could not update profile.");
          toast(res.j.message || "Profile updated!", "success");
          setTimeout(function () { window.location.reload(); }, 700);
        }).catch(function (err) { toast(err.message, "error"); })
        .then(function () { btn.disabled = false; });
    });
  }

  // Settings: change password
  var pwForm = document.getElementById("settingsPasswordForm");
  if (pwForm) {
    pwForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var cur = document.getElementById("currentPassword").value;
      var nw = document.getElementById("newPassword").value;
      var cnf = document.getElementById("confirmPassword").value;
      if (nw !== cnf) { toast("New passwords do not match.", "error"); return; }
      var btn = pwForm.querySelector('button[type="submit"]');
      btn.disabled = true;
      fetch("/api/user/change-password", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_password: cur, new_password: nw })
      }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (res) {
          if (!res.ok || !res.j.success) throw new Error(res.j.message || "Could not update password.");
          pwForm.reset();
          toast(res.j.message || "Password changed successfully!", "success");
        }).catch(function (err) { toast(err.message, "error"); })
        .then(function () { btn.disabled = false; });
    });
  }
})();
