// Live ATS readiness score. Checks completeness and common ATS-friendly writing habits.
(function () {
  var ATS = (window.ATS = window.ATS || {});
  var VERBS = ("achieved administered analyzed automated built collaborated completed configured coordinated created delivered " +
    "deployed designed developed directed documented drove enhanced established executed implemented improved increased " +
    "integrated launched led maintained managed migrated mentored modernized monitored optimized organized owned planned " +
    "produced programmed reduced refactored resolved reviewed scaled shipped simplified solved streamlined supported taught " +
    "tested trained translated tracked upgraded wrote prepared handled processed assisted conducted operated").split(" ");

  function words(t) { return (t.match(/\S+/g) || []).length; }
  function bullets(html) {
    var doc = new DOMParser().parseFromString("<body>" + (html || ""), "text/html"), out = [];
    var lis = doc.querySelectorAll("li");
    if (lis.length) lis.forEach(function (li) { out.push(li.textContent.trim()); });
    else doc.body.querySelectorAll("p").forEach(function (p) { if (p.textContent.trim()) out.push(p.textContent.trim()); });
    return out.filter(Boolean);
  }
  function chk(list, pts, max, ok, good, fix) { list.push({ ok: ok, pts: ok ? pts : 0, max: pts, text: ok ? good : fix }); }
  function sum(items) { return items.reduce(function (a, i) { return a + i.pts; }, 0); }
  function cap(items) { return items.reduce(function (a, i) { return a + i.max; }, 0); }

  ATS.score = function (r) {
    var p = r.personal, groups = [];

    var c = [];
    chk(c, 5, 5, !!p.name.trim(), "Name added.", "Add your full name.");
    chk(c, 5, 5, /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(p.email.trim()), "Valid email added.", "Add a valid email address.");
    chk(c, 5, 5, p.phone.replace(/\D/g, "").length >= 8, "Phone number added.", "Add a phone number.");
    chk(c, 3, 3, !!p.location.trim(), "Location added.", "Add your city and state.");
    chk(c, 2, 2, !!(p.linkedin.trim() || p.website.trim()), "Profile link added.", "Add a LinkedIn or portfolio link.");
    groups.push({ name: "Contact details", items: c });

    var s = [], wc = words(ATS.plain(p.summary));
    chk(s, 5, 5, wc > 0, "Summary added.", "Write a short professional summary.");
    chk(s, 10, 10, wc >= 25 && wc <= 90, "Summary length is good.", "Aim for 25 to 90 words in your summary.");
    groups.push({ name: "Summary", items: s });

    var e = [], ex = r.experience.filter(function (x) { return x.title.trim() || x.company.trim(); });
    var allB = [], list = ex.map(function (x) { return bullets(x.desc); });
    list.forEach(function (b) { allB = allB.concat(b); });
    chk(e, 8, 8, ex.some(function (x) { return x.title.trim() && x.company.trim(); }), "Job title and company added.", "Add a job title and company.");
    chk(e, 4, 4, ex.length > 0 && ex.every(function (x) { return x.start.trim(); }), "Dates added for each job.", "Add start dates for every job.");
    chk(e, 6, 6, ex.length > 0 && list.every(function (b) { return b.join(" ").length >= 40; }), "Every job has a description.", "Describe what you did in every job.");
    chk(e, 4, 4, list.some(function (b) { return b.length >= 3; }), "Detailed bullet points found.", "Use 3 or more bullet points for your main job.");
    var vb = allB.filter(function (b) { return VERBS.indexOf(b.split(/\s+/)[0].toLowerCase().replace(/[^a-z]/g, "")) > -1; }).length;
    chk(e, 4, 4, allB.length > 0 && vb / allB.length >= 0.5, "Bullets start with action verbs.", "Start your bullets with action verbs like Built, Led or Improved.");
    chk(e, 4, 4, allB.some(function (b) { return /\d/.test(b); }), "Numbers or results included.", "Add a number or result to at least one bullet.");
    groups.push({ name: "Experience", items: e });

    var d = [], ed = r.education.filter(function (x) { return x.degree.trim() || x.school.trim(); });
    chk(d, 7, 7, ed.some(function (x) { return x.degree.trim() && x.school.trim(); }), "Education added.", "Add your degree and school.");
    chk(d, 3, 3, ed.length > 0 && ed.every(function (x) { return x.end.trim() || x.start.trim(); }), "Education years added.", "Add the years for your education.");
    groups.push({ name: "Education", items: d });

    var sk = [], n = 0;
    r.skills.forEach(function (g) { n += g.items.split(",").filter(function (x) { return x.trim(); }).length; });
    chk(sk, 5, 5, n >= 1, "Skills added.", "List your key skills.");
    chk(sk, 5, 5, n >= 6, "Six or more skills listed.", "List at least 6 skills.");
    chk(sk, 5, 5, n >= 10, "Ten or more skills listed.", "Add more skills. 10 or more helps keyword matching.");
    groups.push({ name: "Skills", items: sk });

    var x = [];
    chk(x, 4, 4, r.projects.some(function (q) { return q.name.trim(); }), "Projects added.", "Add a project if you can.");
    chk(x, 3, 3, r.certs.some(function (q) { return q.name.trim(); }), "Certifications added.", "Add certifications if you have any.");
    chk(x, 3, 3, !!(r.languages.trim() || ATS.plain(r.additional)), "Extra information added.", "Add languages or other information.");
    groups.push({ name: "Extras", items: x });

    var total = 0;
    groups.forEach(function (g) { g.score = sum(g.items); g.max = cap(g.items); total += g.score; });
    var label = total >= 90 ? "Excellent" : total >= 75 ? "Strong" : total >= 50 ? "Good start" : "Needs work";
    return { total: total, label: label, groups: groups };
  };
})();
