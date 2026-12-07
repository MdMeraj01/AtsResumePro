(function () {
  var cards = document.querySelectorAll("[data-live-purchases-card]");
  if (!cards.length) return;

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderCard(card, data) {
    if (!data || !data.success) return;
    var items = Array.isArray(data.items) ? data.items : [];
    var viewer = data.viewer || {};
    var ownedSet = {};
    (viewer.unlocked || []).forEach(function (u) {
      if (u && u.key) ownedSet[String(u.key).toLowerCase()] = true;
    });

    var totalSold = Number(data.total_sold || 0);
    var uniqueCnt = Number(data.unique_count || 0);

    var totalEl = card.querySelector("[data-lpc-total]");
    var uniqEl = card.querySelector("[data-lpc-unique]");
    var userStatEl = card.querySelector("[data-lpc-user-stat]");
    var gridEl = card.querySelector("[data-lpc-grid]");
    var viewerBarEl = card.querySelector("[data-lpc-viewer-bar]");

    if (totalEl) totalEl.textContent = String(totalSold);
    if (uniqEl) uniqEl.textContent = String(uniqueCnt);

    if (userStatEl) {
      if (viewer.logged_in) {
        userStatEl.hidden = false;
        userStatEl.textContent = viewer.pro
          ? (viewer.plan_type || "Pro") + " Plan Active"
          : "You Bought: " + Number(viewer.unlocked_count || 0);
      } else {
        userStatEl.hidden = true;
      }
    }

    if (gridEl) {
      var tilesHtml =
        '<a class="lpc-tile is-summary" href="/templates">' +
        '<span class="lpc-tile-val" data-lpc-tile-total>' + totalSold + "</span>" +
        '<span class="lpc-tile-name">Total Purchased</span>' +
        '<span class="lpc-tile-sub">By users so far</span>' +
        "</a>" +
        '<a class="lpc-tile is-summary" href="/templates">' +
        '<span class="lpc-tile-val" data-lpc-tile-unique>' + uniqueCnt + "</span>" +
        '<span class="lpc-tile-name">Premium Designs</span>' +
        '<span class="lpc-tile-sub">Unique templates</span>' +
        "</a>";

      if (items.length) {
        tilesHtml += items
          .slice(0, 6)
          .map(function (it) {
            var isOwned = Boolean(viewer.pro || ownedSet[String(it.key || "").toLowerCase()]);
            var cls = "lpc-tile " + (isOwned ? "is-owned" : "is-amber");
            var kindTag = it.kind === "cover" ? "Cover · " : "";
            var badge = isOwned ? '<span class="lpc-tile-badge">&#10003; Unlocked</span>' : "";
            return (
              '<a class="' + cls + '" href="' + esc(it.url || "/templates") + '" title="' + esc(it.name) + " — " + Number(it.count || 0) + ' purchased">' +
              badge +
              '<span class="lpc-tile-val">&times;' + Number(it.count || 0) + "</span>" +
              '<span class="lpc-tile-name">' + esc(kindTag + it.name) + "</span>" +
              '<span class="lpc-tile-sub">Bought by users</span>' +
              "</a>"
            );
          })
          .join("");
      } else {
        tilesHtml +=
          '<a class="lpc-tile is-amber" href="/templates">' +
          '<span class="lpc-tile-val">Pro</span>' +
          '<span class="lpc-tile-name">Premium Designs</span>' +
          '<span class="lpc-tile-sub">Unlock to appear live</span>' +
          "</a>" +
          '<a class="lpc-tile" href="/pricing">' +
          '<span class="lpc-tile-val">&rarr;</span>' +
          '<span class="lpc-tile-name">Explore Plans</span>' +
          '<span class="lpc-tile-sub">Resume &amp; Cover</span>' +
          "</a>";
      }
      gridEl.innerHTML = tilesHtml;
    }

    if (viewerBarEl) {
      var userList = Array.isArray(viewer.unlocked) ? viewer.unlocked : [];
      if (viewer.logged_in && (viewer.pro || userList.length > 0)) {
        viewerBarEl.hidden = false;
        var html = '<span class="lpc-viewer-label">Your Unlocked:</span>';
        if (viewer.pro) {
          html += '<a class="lpc-viewer-chip" href="/templates">' + esc(viewer.plan_type || "Pro") + " Plan &mdash; All Unlocked</a>";
        }
        userList.forEach(function (u) {
          html += '<a class="lpc-viewer-chip" href="' + esc(u.url || "/builder") + '">&#10003; ' + esc(u.name) + "</a>";
        });
        viewerBarEl.innerHTML = html;
      } else {
        viewerBarEl.hidden = true;
        viewerBarEl.innerHTML = "";
      }
    }
  }

  function refreshAll() {
    if (document.visibilityState === "hidden") return;
    fetch("/api/live-template-purchases", { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data || !data.success) return;
        cards.forEach(function (card) { renderCard(card, data); });
      })
      .catch(function () {});
  }

  // SSR already rendered live data into HTML; defer background sync to idle + 20s poll
  // so page navigation never fires a duplicate /api request during initial paint.
  if (typeof window.requestIdleCallback === "function") {
    window.requestIdleCallback(function () { setTimeout(refreshAll, 1500); }, { timeout: 3000 });
  } else {
    setTimeout(refreshAll, 2500);
  }
  setInterval(refreshAll, 20000);
  document.addEventListener("ats:purchases-updated", refreshAll);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") refreshAll();
  });
})();
