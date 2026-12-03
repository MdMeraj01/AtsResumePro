// Network helpers: file download (PDF, Word, text), save and AI requests.
(function () {
  var ATS = (window.ATS = window.ATS || {});
  var meta = document.querySelector('meta[name="csrf-token"]');

  ATS.api = {
    post: function (url, body) {
      return fetch(url, { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": meta ? meta.content : "" },
        body: JSON.stringify(body) });
    },
    get: function (url) { return fetch(url, { credentials: "same-origin" }); }
  };

  ATS.download = function (exportBase, fmt, data) {
    return ATS.api.post(exportBase + fmt, { data: data }).then(function (res) {
      if (!res.ok) {
        return res.json().catch(function () { return {}; }).then(function (j) {
          var e = new Error(j.message || (res.status === 429 ? "Too many downloads. Please wait a minute and try again." : "Download failed. Please try again."));
          e.url = j.url; e.label = j.label; e.code = j.error; throw e;
        });
      }
      var cd = res.headers.get("Content-Disposition") || "", m = /filename\*?=(?:UTF-8'')?"?([^";]+)/i.exec(cd);
      return res.blob().then(function (blob) {
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = m ? decodeURIComponent(m[1]) : "Resume." + fmt;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 4000);
      });
    });
  };
})();
