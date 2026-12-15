/* Client controllers for Free ATS Resume Tools (/tools/*) */
(function () {
    'use strict';

    const SAMPLE_RESUME = `AARAV SHARMA
Bengaluru, India | +91 9876543210 | aarav.sharma@example.com | linkedin.com/in/aaravsharma | github.com/aaravsharma

PROFESSIONAL SUMMARY
Software Engineer with 3+ years of experience building scalable REST APIs in Python, Flask, and MySQL. Reduced API latency by 42% and automated CI/CD deployments for 120,000+ monthly active users.

EXPERIENCE
Backend Software Engineer — CloudScale Technologies (Jan 2023 – Present)
• Engineered microservices using Python, Flask, Docker, and PostgreSQL, serving 5M+ requests per week with 99.95% uptime.
• Optimized SQL queries and Redis caching, cutting average response time by 42% (from 420ms to 240ms).
• Automated PDF invoice and report pipelines, saving 14 hours/week for operations.

Software Engineer Intern — FinTech Labs (Jun 2022 – Dec 2022)
• Built automated pytest regression suites covering 85% of core payment endpoints.
• Responsible for integrating Razorpay webhooks and debugging production errors.

EDUCATION
B.Tech in Computer Science & Engineering — NIT Surat (2018 – 2022) | CGPA: 8.6/10

SKILLS
Languages: Python, SQL, JavaScript | Frameworks: Flask, FastAPI | Cloud & Tools: Docker, AWS, Git, Redis, MySQL

PROJECTS
ATS Resume Scanner — Built a Python + pypdf parser validating formatting and keyword coverage for 2,000+ test resumes.`;

    const SAMPLE_JD = `We are hiring a Python Backend Engineer to build scalable APIs and cloud services.
Required Skills & Qualifications:
- 2+ years experience with Python, Flask or FastAPI, and REST APIs.
- Strong SQL optimization skills with MySQL or PostgreSQL.
- Hands-on experience with Redis caching, Docker containers, AWS deployment, and CI/CD pipelines.
- Ability to write unit tests (pytest) and integrate payment gateways (Razorpay/Stripe) and webhooks.
- Experience monitoring latency, microservices reliability, and Git workflows.`;

    function showEl(el, show) {
        if (!el) return;
        if (show) el.removeAttribute('hidden');
        else el.setAttribute('hidden', 'hidden');
    }

    function setError(box, msg) {
        if (!box) return;
        if (!msg) {
            box.textContent = '';
            showEl(box, false);
        } else {
            box.textContent = msg;
            showEl(box, true);
        }
    }

    function escHtml(s) {
        return String(s || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function bindPdfUpload(dropId, inputId, statusEl, onExtracted, onErr) {
        const drop = document.getElementById(dropId);
        const input = document.getElementById(inputId);
        if (!drop || !input) return;

        async function uploadFile(file) {
            if (!file) return;
            if (statusEl) statusEl.textContent = `Reading "${file.name}"...`;
            onErr('');
            const fd = new FormData();
            fd.append('file', file);
            try {
                const res = await fetch('/api/tools/extract-pdf', { method: 'POST', body: fd });
                const data = await res.json();
                if (!res.ok || !data.success) {
                    throw new Error(data.message || 'Could not read PDF');
                }
                if (statusEl) {
                    statusEl.textContent = `Loaded ${file.name} (${data.page_count} page${data.page_count > 1 ? 's' : ''}, ${data.word_count} words)`;
                }
                onExtracted(data);
            } catch (err) {
                if (statusEl) statusEl.textContent = 'Upload PDF (max 5 MB) to extract text';
                onErr(err.message || 'PDF extraction failed.');
            }
        }

        drop.addEventListener('click', () => input.click());
        input.addEventListener('change', () => {
            if (input.files && input.files[0]) uploadFile(input.files[0]);
            input.value = '';
        });
        drop.addEventListener('dragover', (e) => {
            e.preventDefault();
            drop.classList.add('drag-over');
        });
        drop.addEventListener('dragleave', () => drop.classList.remove('drag-over'));
        drop.addEventListener('drop', (e) => {
            e.preventDefault();
            drop.classList.remove('drag-over');
            if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
                uploadFile(e.dataTransfer.files[0]);
            }
        });
    }

    // -----------------------------------------
    // 1. ATS RESUME SCORE CHECKER
    // -----------------------------------------
    const atsRoot = document.getElementById('tool-ats-checker');
    if (atsRoot) {
        const ta = document.getElementById('atsTextInput');
        const btn = document.getElementById('atsAnalyzeBtn');
        const sampleBtn = document.getElementById('atsSampleBtn');
        const errBox = document.getElementById('atsError');
        const uploadStatus = document.getElementById('atsUploadStatus');
        const resultBox = document.getElementById('atsResult');

        async function runAtsCheck() {
            setError(errBox, '');
            const text = (ta && ta.value || '').trim();
            if (text.length < 30) {
                setError(errBox, 'Please paste at least 30 characters of your resume or upload a PDF.');
                return;
            }
            btn.disabled = true;
            try {
                const res = await fetch('/api/tools/ats-check', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ text })
                });
                const d = await res.json();
                if (!res.ok || !d.success) throw new Error(d.message || 'Analysis failed');

                document.getElementById('atsScoreRing').style.setProperty('--pct', d.score);
                document.getElementById('atsScoreNum').textContent = `${d.score}`;
                document.getElementById('atsScoreLabel').textContent =
                    d.score >= 80 ? 'Strong ATS Compatibility' : d.score >= 55 ? 'Good Base — Needs Polish' : 'High ATS Rejection Risk';
                document.getElementById('atsScoreMeta').textContent =
                    `${d.word_count} words · ${d.metrics_count} quantified metrics · ${d.strong_verbs.length} action verbs`;

                const list = document.getElementById('atsCheckList');
                list.innerHTML = d.checks.map((c) => `
                    <li class="check-item ${c.ok ? 'ok' : 'warn'}">
                        <strong>${c.ok ? '✓' : '!'}</strong>
                        <div>
                            <div style="font-weight:700;color:#111827;">${escHtml(c.label)}</div>
                            <div style="color:#475569;margin-top:2px;">${escHtml(c.tip)}</div>
                        </div>
                    </li>
                `).join('');
                showEl(resultBox, true);
            } catch (e) {
                setError(errBox, e.message);
            } finally {
                btn.disabled = false;
            }
        }

        bindPdfUpload('atsDropZone', 'atsPdfFile', uploadStatus, (data) => {
            if (data.is_scanned_warning) {
                setError(errBox, 'Warning: Almost no selectable text found. This PDF looks like a scanned image — ATS bots cannot read it.');
            }
            ta.value = data.text || '';
            if ((ta.value || '').trim().length >= 30) runAtsCheck();
        }, (msg) => setError(errBox, msg));

        btn.addEventListener('click', runAtsCheck);
        if (sampleBtn) {
            sampleBtn.addEventListener('click', () => {
                ta.value = SAMPLE_RESUME;
                runAtsCheck();
            });
        }
    }

    // -----------------------------------------
    // 2. JD KEYWORD MATCHER
    // -----------------------------------------
    const jdRoot = document.getElementById('tool-jd-matcher');
    if (jdRoot) {
        const resTa = document.getElementById('jdResumeInput');
        const jdTa = document.getElementById('jdDescInput');
        const btn = document.getElementById('jdMatchBtn');
        const sampleBtn = document.getElementById('jdSampleBtn');
        const errBox = document.getElementById('jdError');
        const uploadStatus = document.getElementById('jdUploadStatus');
        const resultBox = document.getElementById('jdResult');

        async function runJdMatch() {
            setError(errBox, '');
            btn.disabled = true;
            try {
                const res = await fetch('/api/tools/jd-match', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        resume_text: resTa.value || '',
                        jd_text: jdTa.value || ''
                    })
                });
                const d = await res.json();
                if (!res.ok || !d.success) throw new Error(d.message || 'Could not match keywords');

                document.getElementById('jdScoreRing').style.setProperty('--pct', d.match_percent);
                document.getElementById('jdScoreNum').textContent = `${d.match_percent}%`;
                document.getElementById('jdScoreLabel').textContent =
                    d.match_percent >= 70 ? 'Great Keyword Alignment' : d.match_percent >= 45 ? 'Moderate Match — Add Missing Skills' : 'Low Keyword Match';
                document.getElementById('jdScoreMeta').textContent =
                    `${d.matched_count} matched · ${d.missing_count} missing out of ${d.total_keywords} key terms`;

                document.getElementById('jdMatchedChips').innerHTML = d.matched.length
                    ? d.matched.map((k) => `<span class="kw-chip ok">✓ ${escHtml(k.term)}</span>`).join('')
                    : '<span style="color:#64748b;font-size:13px;">No JD keywords matched yet.</span>';

                document.getElementById('jdMissingChips').innerHTML = d.missing.length
                    ? d.missing.map((k) => `<span class="kw-chip miss">+ ${escHtml(k.term)}</span>`).join('')
                    : '<span style="color:#065f46;font-size:13px;font-weight:600;">All extracted keywords found!</span>';

                showEl(resultBox, true);
            } catch (e) {
                setError(errBox, e.message);
            } finally {
                btn.disabled = false;
            }
        }

        bindPdfUpload('jdDropZone', 'jdPdfFile', uploadStatus, (data) => {
            resTa.value = data.text || '';
        }, (msg) => setError(errBox, msg));

        btn.addEventListener('click', runJdMatch);
        if (sampleBtn) {
            sampleBtn.addEventListener('click', () => {
                resTa.value = SAMPLE_RESUME;
                jdTa.value = SAMPLE_JD;
                runJdMatch();
            });
        }
    }

    // -----------------------------------------
    // 3. PDF TO ATS PLAIN-TEXT READER
    // -----------------------------------------
    const pdfRoot = document.getElementById('tool-pdf-reader');
    if (pdfRoot) {
        const errBox = document.getElementById('pdfReaderError');
        const uploadStatus = document.getElementById('pdfReaderUploadStatus');
        const resultBox = document.getElementById('pdfReaderResult');
        const outPre = document.getElementById('pdfExtractedPre');
        const copyBtn = document.getElementById('pdfCopyBtn');
        const dlBtn = document.getElementById('pdfDownloadTxtBtn');

        bindPdfUpload('pdfReaderDropZone', 'pdfReaderFile', uploadStatus, (data) => {
            document.getElementById('pdfPagesCount').textContent = data.page_count;
            document.getElementById('pdfWordsCount').textContent = data.word_count;
            document.getElementById('pdfCharsCount').textContent = data.char_count;
            const statusTxt = data.is_scanned_warning ? 'Scanned / Image PDF' : 'Readable Text';
            document.getElementById('pdfScanStatus').textContent = statusTxt;
            const warnEl = document.getElementById('pdfScanAlert');
            showEl(warnEl, !!data.is_scanned_warning);
            outPre.textContent = data.text || '(No selectable text found inside this PDF.)';
            showEl(resultBox, true);
        }, (msg) => setError(errBox, msg));

        if (copyBtn) {
            copyBtn.addEventListener('click', () => {
                navigator.clipboard.writeText(outPre.textContent || '');
                copyBtn.textContent = 'Copied Text!';
                setTimeout(() => { copyBtn.textContent = 'Copy Extracted Text'; }, 1800);
            });
        }
        if (dlBtn) {
            dlBtn.addEventListener('click', () => {
                const blob = new Blob([outPre.textContent || ''], { type: 'text/plain;charset=utf-8' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'resume-ats-extracted.txt';
                a.click();
                URL.revokeObjectURL(url);
            });
        }
    }

    // -----------------------------------------
    // 4. ACTION VERBS & WEAK WORDS FINDER
    // -----------------------------------------
    const verbsRoot = document.getElementById('tool-action-verbs');
    if (verbsRoot) {
        const VERB_BANK = {
            'Engineering & Tech': ['Architected', 'Automated', 'Built', 'Deployed', 'Engineered', 'Integrated', 'Migrated', 'Optimized', 'Refactored', 'Scaled', 'Shipped', 'Streamlined'],
            'Leadership & Ownership': ['Championed', 'Directed', 'Established', 'Headed', 'Led', 'Mentored', 'Orchestrated', 'Owned', 'Pioneered', 'Spearheaded', 'Supervised', 'Transformed'],
            'Data & Analytics': ['Analyzed', 'Audited', 'Benchmarked', 'Consolidated', 'Forecasted', 'Mapped', 'Modeled', 'Quantified', 'Tracked', 'Uncovered', 'Validated', 'Visualized'],
            'Growth, Product & Ops': ['Accelerated', 'Converted', 'Decreased', 'Delivered', 'Doubled', 'Expanded', 'Generated', 'Grew', 'Launched', 'Negotiated', 'Reduced', 'Resolved'],
        };
        const WEAK_SWAPS = {
            'responsible for': 'Spearheaded / Managed',
            'worked on': 'Built / Engineered',
            'helped with': 'Collaborated on / Accelerated',
            'handled': 'Executed / Resolved',
            'did': 'Delivered / Completed',
            'made': 'Created / Designed',
            'used': 'Leveraged / Implemented',
            'in charge of': 'Directed / Led',
            'tasked with': 'Executed / Shipped',
        };

        const bankEl = document.getElementById('verbBankGrid');
        const ta = document.getElementById('verbInput');
        const scanBtn = document.getElementById('verbScanBtn');
        const sampleBtn = document.getElementById('verbSampleBtn');
        const outEl = document.getElementById('verbScanOutput');

        if (bankEl) {
            bankEl.innerHTML = Object.entries(VERB_BANK).map(([cat, words]) => `
                <div style="margin-bottom:1rem;">
                    <div style="font-size:13px;font-weight:700;color:#0f766e;margin-bottom:6px;">${escHtml(cat)}</div>
                    <div class="chip-wrap">
                        ${words.map((w) => `<button type="button" class="verb-chip" data-copy-verb="${escHtml(w)}">${escHtml(w)}</button>`).join('')}
                    </div>
                </div>
            `).join('');
            bankEl.addEventListener('click', (e) => {
                const btn = e.target.closest('[data-copy-verb]');
                if (!btn) return;
                const verb = btn.getAttribute('data-copy-verb');
                navigator.clipboard.writeText(verb);
                const prev = btn.textContent;
                btn.textContent = `Copied: ${verb}`;
                setTimeout(() => { btn.textContent = prev; }, 1100);
            });
        }

        function scanWeakPhrases() {
            const txt = (ta.value || '').trim();
            if (!txt) {
                outEl.innerHTML = '<p style="color:#64748b;font-size:14px;">Paste your resume bullets on the left to detect weak phrases.</p>';
                return;
            }
            const low = txt.toLowerCase();
            const hits = Object.entries(WEAK_SWAPS).filter(([w]) => low.includes(w));
            if (!hits.length) {
                outEl.innerHTML = '<div class="check-item ok"><strong>✓</strong><div><strong>Clean!</strong> No common weak filler phrases detected in your text.</div></div>';
                return;
            }
            outEl.innerHTML = '<ul class="check-list">' + hits.map(([weak, rep]) => `
                <li class="check-item warn">
                    <strong>!</strong>
                    <div>
                        <div>Found weak phrase: <strong style="color:#991b1b;">"${escHtml(weak)}"</strong></div>
                        <div style="margin-top:3px;">Swap with: <strong style="color:#0f766e;">${escHtml(rep)}</strong></div>
                    </div>
                </li>
            `).join('') + '</ul>';
        }

        if (scanBtn) scanBtn.addEventListener('click', scanWeakPhrases);
        if (sampleBtn) {
            sampleBtn.addEventListener('click', () => {
                ta.value = '• Responsible for managing weekly backend API deployments.\n• Worked on SQL database optimization and helped with customer bug tickets.\n• Handled payment integration testing and did documentation.';
                scanWeakPhrases();
            });
        }
    }

    // -----------------------------------------
    // 5. READABILITY, LENGTH & 6-SECOND SCAN CHECKER
    // -----------------------------------------
    const readRoot = document.getElementById('tool-readability');
    if (readRoot) {
        const ta = document.getElementById('readInput');
        const expSel = document.getElementById('readExpSelect');
        const btn = document.getElementById('readAnalyzeBtn');
        const sampleBtn = document.getElementById('readSampleBtn');
        const errBox = document.getElementById('readError');
        const resultBox = document.getElementById('readResult');

        function analyzeReadability() {
            setError(errBox, '');
            const raw = (ta.value || '').trim();
            if (raw.length < 30) {
                setError(errBox, 'Please paste at least 30 characters of your resume.');
                return;
            }
            const words = raw.match(/\b[\w+#.\-]+\b/g) || [];
            const wc = words.length;
            const chars = raw.length;
            const skimSec = Math.max(4, Math.round(wc / 4.2));
            const expLevel = expSel ? expSel.value : 'fresher';
            const targetMax = expLevel === 'senior' ? 850 : 600;
            const targetMin = expLevel === 'senior' ? 350 : 250;

            const pronouns = (raw.match(/\b(i|me|my|myself|we|our)\b/gi) || []).length;
            const metrics = (raw.match(/\b\d+(?:\.\d+)?%|\$\s?\d+|₹\s?\d+|\b\d+\s?(?:x|ms|hrs?|hours?|days?|months?|years?|users?|clients?|k|m)\b/gi) || []).length;
            const lines = raw.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
            const longLines = lines.filter((l) => l.split(/\s+/).length > 28).length;

            document.getElementById('rdWords').textContent = wc;
            document.getElementById('rdChars').textContent = chars;
            document.getElementById('rdSkim').textContent = `${skimSec}s`;
            document.getElementById('rdMetrics').textContent = metrics;

            const pageRec = wc <= 550 ? '1 Page (Ideal)' : wc <= 950 ? '1–2 Pages' : 'Trim Needed (2+ Pages)';
            const checks = [
                {
                    ok: wc >= targetMin && wc <= targetMax,
                    label: `Page fit recommendation: ${pageRec}`,
                    tip: wc < targetMin ? `Too brief (${wc} words). Aim for ${targetMin}–${targetMax} words.` : wc > targetMax ? `A bit dense (${wc} words). Trim older bullets toward ${targetMax} words.` : `Great length (${wc} words) for your experience level.`,
                },
                {
                    ok: metrics >= 3,
                    label: `Quantified numbers & metrics (${metrics} found)`,
                    tip: metrics < 3 ? 'Add measurable numbers (%, revenue, latency, scale) so recruiters notice impact fast.' : 'Strong metric density for a 6-second recruiter skim.',
                },
                {
                    ok: pronouns === 0,
                    label: `First-person pronouns (${pronouns})`,
                    tip: pronouns > 0 ? 'Remove "I", "me", "my", "our" — start resume bullets directly with action verbs.' : 'Zero first-person pronouns detected.',
                },
                {
                    ok: longLines <= 1,
                    label: `Long dense paragraphs (${longLines})`,
                    tip: longLines > 1 ? `${longLines} lines exceed 28 words. Break walls of text into crisp 1–2 line bullet points.` : 'Scannable line lengths for quick recruiter skimming.',
                },
            ];

            document.getElementById('rdCheckList').innerHTML = checks.map((c) => `
                <li class="check-item ${c.ok ? 'ok' : 'warn'}">
                    <strong>${c.ok ? '✓' : '!'}</strong>
                    <div>
                        <div style="font-weight:700;color:#111827;">${escHtml(c.label)}</div>
                        <div style="color:#475569;margin-top:2px;">${escHtml(c.tip)}</div>
                    </div>
                </li>
            `).join('');
            showEl(resultBox, true);
        }

        btn.addEventListener('click', analyzeReadability);
        if (expSel) expSel.addEventListener('change', () => { if ((ta.value || '').trim().length >= 30) analyzeReadability(); });
        if (sampleBtn) {
            sampleBtn.addEventListener('click', () => {
                ta.value = SAMPLE_RESUME;
                analyzeReadability();
            });
        }
    }

    // -----------------------------------------
    // 6. PREMIUM & YEARLY-EXCLUSIVE AI TOOLS
    // -----------------------------------------
    async function callProApi(endpoint, payload, btn, errBox, onSuccess) {
        setError(errBox, '');
        if (btn) btn.disabled = true;
        try {
            const res = await fetch(endpoint, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (!res.ok || !data.success) {
                throw new Error(data.message || 'Could not generate output.');
            }
            onSuccess(data);
        } catch (err) {
            setError(errBox, err.message || 'Request failed.');
        } finally {
            if (btn) btn.disabled = false;
        }
    }

    const bulletRoot = document.getElementById('tool-pro-bullet');
    if (bulletRoot) {
        const btn = document.getElementById('proBulletBtn');
        const sampleBtn = document.getElementById('proBulletSample');
        const err = document.getElementById('proBulletErr');
        if (sampleBtn) {
            sampleBtn.addEventListener('click', () => {
                document.getElementById('proBulletRole').value = 'Python Backend Developer';
                document.getElementById('proBulletInput').value = 'Responsible for fixing backend API bugs and helping team deploy releases to server.';
            });
        }
        if (btn) {
            btn.addEventListener('click', () => callProApi('/api/tools/pro/bullet-rewriter', {
                role: document.getElementById('proBulletRole').value,
                bullet: document.getElementById('proBulletInput').value,
            }, btn, err, (d) => {
                document.getElementById('proBulletList').innerHTML = (d.rewrites || []).map((line) => `
                    <li class="check-item ok"><strong>✓</strong><div>${escHtml(line)}</div></li>
                `).join('');
                document.getElementById('proBulletVerbs').innerHTML = (d.power_verbs || []).map((v) =>
                    `<span class="kw-chip ok">${escHtml(v)}</span>`
                ).join('');
                showEl(document.getElementById('proBulletOut'), true);
            }));
        }
    }

    const liRoot = document.getElementById('tool-pro-linkedin');
    if (liRoot) {
        const btn = document.getElementById('proLiBtn');
        const sampleBtn = document.getElementById('proLiSample');
        const err = document.getElementById('proLiErr');
        if (sampleBtn) {
            sampleBtn.addEventListener('click', () => {
                document.getElementById('proLiRole').value = 'Python Backend Engineer';
                document.getElementById('proLiResume').value = SAMPLE_RESUME;
            });
        }
        if (btn) {
            btn.addEventListener('click', () => callProApi('/api/tools/pro/linkedin-optimizer', {
                role: document.getElementById('proLiRole').value,
                resume_text: document.getElementById('proLiResume').value,
            }, btn, err, (d) => {
                document.getElementById('proLiHeadline').textContent = d.headline || '';
                document.getElementById('proLiAbout').textContent = d.about || '';
                document.getElementById('proLiSkills').innerHTML = (d.skills || []).map((s) =>
                    `<span class="kw-chip ok">${escHtml(s)}</span>`
                ).join('');
                showEl(document.getElementById('proLiOut'), true);
            }));
        }
    }

    const emRoot = document.getElementById('tool-pro-email');
    if (emRoot) {
        const btn = document.getElementById('proEmBtn');
        const sampleBtn = document.getElementById('proEmSample');
        const copyBtn = document.getElementById('proEmCopy');
        const err = document.getElementById('proEmErr');
        if (sampleBtn) {
            sampleBtn.addEventListener('click', () => {
                document.getElementById('proEmRole').value = 'Backend Software Engineer';
                document.getElementById('proEmComp').value = 'Razorpay';
                document.getElementById('proEmSummary').value = '3 years in Python & Flask, cut API latency 42%, shipped Razorpay webhook automation.';
            });
        }
        if (btn) {
            btn.addEventListener('click', () => callProApi('/api/tools/pro/recruiter-email', {
                email_kind: document.getElementById('proEmKind').value,
                role: document.getElementById('proEmRole').value,
                company: document.getElementById('proEmComp').value,
                summary: document.getElementById('proEmSummary').value,
            }, btn, err, (d) => {
                document.getElementById('proEmSubj').textContent = d.subject || '';
                document.getElementById('proEmBody').textContent = d.body || '';
                showEl(document.getElementById('proEmOut'), true);
            }));
        }
        if (copyBtn) {
            copyBtn.addEventListener('click', () => {
                const txt = `Subject: ${document.getElementById('proEmSubj').textContent}\n\n${document.getElementById('proEmBody').textContent}`;
                navigator.clipboard.writeText(txt);
                copyBtn.textContent = 'Copied!';
                setTimeout(() => { copyBtn.textContent = 'Copy Subject & Body'; }, 1500);
            });
        }
    }

    const tailorRoot = document.getElementById('tool-pro-tailor');
    if (tailorRoot) {
        const btn = document.getElementById('proTailorBtn');
        const sampleBtn = document.getElementById('proTailorSample');
        const err = document.getElementById('proTailorErr');
        if (sampleBtn) {
            sampleBtn.addEventListener('click', () => {
                document.getElementById('proTailorRes').value = SAMPLE_RESUME;
                document.getElementById('proTailorJd').value = SAMPLE_JD;
            });
        }
        if (btn) {
            btn.addEventListener('click', () => callProApi('/api/tools/pro/resume-tailor', {
                resume_text: document.getElementById('proTailorRes').value,
                jd_text: document.getElementById('proTailorJd').value,
            }, btn, err, (d) => {
                document.getElementById('proTailorSum').textContent = d.tailored_summary || '';
                document.getElementById('proTailorBullets').innerHTML = (d.tailored_bullets || []).map((b) =>
                    `<li class="check-item ok"><strong>✓</strong><div>${escHtml(b)}</div></li>`
                ).join('');
                document.getElementById('proTailorSkills').innerHTML = (d.priority_skills || []).map((s) =>
                    `<span class="kw-chip ok">${escHtml(s)}</span>`
                ).join('');
                document.getElementById('proTailorAdvice').textContent = d.gap_advice || '';
                showEl(document.getElementById('proTailorOut'), true);
            }));
        }
    }

    const salRoot = document.getElementById('tool-pro-salary');
    if (salRoot) {
        const btn = document.getElementById('proSalBtn');
        const sampleBtn = document.getElementById('proSalSample');
        const err = document.getElementById('proSalErr');
        if (sampleBtn) {
            sampleBtn.addEventListener('click', () => {
                document.getElementById('proSalRole').value = 'Senior Backend Engineer';
                document.getElementById('proSalCur').value = '₹11 LPA';
                document.getElementById('proSalTgt').value = '₹13.5 LPA';
                document.getElementById('proSalStr').value = 'Cut API latency by 42%, scaled Python/Flask services to 5M+ reqs/week.';
            });
        }
        if (btn) {
            btn.addEventListener('click', () => callProApi('/api/tools/pro/salary-negotiation', {
                role: document.getElementById('proSalRole').value,
                current_ctc: document.getElementById('proSalCur').value,
                target_ctc: document.getElementById('proSalTgt').value,
                strengths: document.getElementById('proSalStr').value,
            }, btn, err, (d) => {
                document.getElementById('proSalSubj').textContent = `Subject: ${d.email_subject || ''}`;
                document.getElementById('proSalEmail').textContent = d.counter_email || '';
                document.getElementById('proSalScript').textContent = d.call_script || '';
                document.getElementById('proSalTips').innerHTML = (d.tips || []).map((t) =>
                    `<li class="check-item ok"><strong>✓</strong><div>${escHtml(t)}</div></li>`
                ).join('');
                showEl(document.getElementById('proSalOut'), true);
            }));
        }
    }
})();
