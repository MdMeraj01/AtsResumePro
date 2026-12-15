"""Structured unique SEO, AEO, and GEO guide content + FAQPage data for /tools/* pages."""

TOOL_SEO_CONTENT = {
    "tools-hub": {
        "faqs": [
            {
                "q": "Are ATS Resume Pro career tools free to use without signup?",
                "a": "Yes. Five core utilities — ATS Resume Score Checker, Job Description Keyword Matcher, PDF-to-ATS Plain-Text Reader, Action Verb Finder, and 6-Second Readability Analyzer — work 100% free with zero signup. Pro subscribers unlock Gemini-powered rewriting tools and career exclusives.",
            },
            {
                "q": "Which tools are exclusive to Pro Yearly and Lifetime plans?",
                "a": "Two flagship tools — AI Job-Specific Resume Tailor and AI Salary Negotiation & Counter-Offer Coach — are reserved strictly for Pro Yearly (₹799) and Lifetime Pro (₹1,999) members, while Pro Monthly (₹149) unlocks the Bullet Rewriter, LinkedIn Optimizer, and Recruiter Email AI.",
            },
            {
                "q": "Does ATS Resume Pro store PDFs uploaded to the free checkers?",
                "a": "No. PDFs uploaded into our free ATS Checker, JD Matcher, or PDF Plain-Text Reader are processed transiently in server memory to extract readable text and are immediately discarded without saving to disk or third-party models.",
            },
        ],
    },
    "ats-resume-checker": {
        "heading": "How Our Free ATS Resume Score Checker Works",
        "sections": [
            {
                "h2": "What score do I need on an ATS resume checker to get interviews?",
                "p": "Aiming for an ATS score between 80 and 95 out of 100 gives your application the strongest chance of clearing automated filters cleanly. Resumes above 80 contain reachable contact links, standard section labels, active impact verbs, measurable numbers, and clean single-column plain text without broken formatting.",
            },
            {
                "h2": "Why do visually designed resumes fail Applicant Tracking Systems?",
                "p": "Heavy graphic resumes built with multi-column tables, text boxes, skill progress bars, or SVG icon fonts confuse legacy ATS parsers when reading left-to-right text streams. Converting to a clean typographic hierarchy ensures Work Experience, Skills, and Education land in the exact database fields recruiters search.",
            },
            {
                "h2": "How do measurable numbers and action verbs improve recruiter shortlisting?",
                "p": "Recruiters filter both on hard keyword eligibility and concrete ownership signals during an initial review. Starting bullet points with verbs like Engineered, Automated, or Reduced followed by percentages, latency improvements, or revenue scale differentiates builders from passive task-followers and raises shortlist rates substantially.",
            },
        ],
        "table_title": "ATS Score Diagnostics: What Gets Checked vs Common Penalties",
        "table_headers": ["Resume Factor", "Target Benchmark (Passed)", "Common Mistake (Score Penalty)"],
        "table_rows": [
            ["Contact Information", "Email + Phone + LinkedIn/GitHub URL in header", "Missing phone, clickable icons without text URLs, or footer-only contact"],
            ["Section Headings", "Standard labels: Summary, Experience, Education, Skills", "Creative labels like 'My Journey' or 'Toolbox' that parsers skip"],
            ["Word Count Range", "250–750 words tailored to target seniority", "Overly terse (<150 words) or sprawling 1,200-word walls of text"],
            ["Quantified Impact", "3–5+ bullets with %, ₹/$, users, time saved, or scale", "Generic responsibility statements with zero numerical outcomes"],
            ["Character Encoding", "Standard ASCII punctuation and standard bullets", "Fancy stars (★), boxes (■), or image-flattened PDFs"],
        ],
        "checklist": [
            "Run your exported PDF through the PDF to ATS Plain-Text Reader to confirm zero garbled text.",
            "Compare your skills directly against the job post using our Resume vs JD Keyword Matcher.",
            "Replace passive filler lines via our Resume Action Verb Finder before exporting.",
            "Switch to an ATS-parseable design in our Free Resume Builder if your PDF uses tables.",
        ],
        "links": [
            {"label": "Check exact PDF reading order in our PDF to ATS Reader", "endpoint": "tool_pdf_reader"},
            {"label": "Match missing keywords with the JD Keyword Matcher", "endpoint": "tool_jd_matcher"},
            {"label": "Build an ATS-friendly Software Engineer resume", "url": "/templates/software-engineer-resume"},
            {"label": "Export clean PDF & Word files in Resume Builder", "endpoint": "builder"},
        ],
        "faqs": [
            {
                "q": "Is uploading my resume PDF safe in this ATS checker?",
                "a": "Yes. Your PDF is parsed in memory strictly to score readability, headings, contact info, metrics, and verbs during your request and is never saved to permanent storage.",
            },
            {
                "q": "How can I fix a low ATS score quickly?",
                "a": "Add missing section headers (Experience, Education, Skills), ensure LinkedIn and email appear as plain text, convert duty lines into quantified achievements, and re-export from a clean template in ATS Resume Pro's builder.",
            },
            {
                "q": "Do Pro plans include automatic JD rewriting alongside the score?",
                "a": "Yes. Pro Yearly and Lifetime members unlock our exclusive AI Job-Specific Resume Tailor tool to rewrite your summary and bullet points for each target role automatically.",
            },
        ],
    },
    "jd-keyword-matcher": {
        "heading": "Mastering Resume-to-Job-Description Keyword Matching",
        "sections": [
            {
                "h2": "What is a good resume keyword match percentage for ATS screening?",
                "p": "A natural keyword alignment of 65% to 80% with a job posting signals strong role readiness to both automated ranking algorithms and human sourcers. Chasing 100% coverage through unnatural repetition often looks robotic to recruiters, so focus on genuinely incorporating core tools, frameworks, and domain responsibilities.",
            },
            {
                "h2": "Where should missing job description keywords appear inside my resume?",
                "p": "Place essential missing skills cleanly inside two locations: first in a categorized Technical Skills list for instant scanning, and second inside concrete Experience or Project bullets showing how you applied that tool to solve real problems, deliver code, or achieve measurable team KPIs.",
            },
            {
                "h2": "How does ATS exact matching treat acronyms and full forms?",
                "p": "Many enterprise Applicant Tracking Systems perform literal string matching rather than semantic synonym expansion. Including both standard acronyms and full phrasing — such as Search Engine Optimization (SEO), CI/CD pipelines, or Structured Query Language (SQL) — protects rankings regardless of which term a recruiter queries.",
            },
        ],
        "table_title": "Keyword Alignment Matrix: Strategic vs Risky Optimization",
        "table_headers": ["Keyword Practice", "Recruiter & ATS Impact", "Recommended Implementation"],
        "table_rows": [
            ["Contextual Integration", "High ranking + passes human review smoothly", "Pair skill name + action + metric inside work bullets"],
            ["Acronym + Full Spelling", "Captures both exact-match queries reliably", "Write 'RESTful APIs (REST)' or 'Power BI (BI)' naturally once"],
            ["Categorized Skills Grid", "Clean scannability during 6-second review", "Group into Languages, Frameworks, Cloud & Databases"],
            ["White-Text Keyword Stuffing", "Automatic disqualification by modern ATS", "Never hide invisible keywords; recruiters spot spam immediately"],
        ],
        "checklist": [
            "Focus first on high-frequency required tools repeated 2+ times in the Job Description.",
            "Verify exact spelling alignment (e.g., PostgreSQL vs Postgres, Next.js vs NextJS) where appropriate.",
            "Measure overall word density in the Readability & Length Checker after adding terms.",
            "Write a matched companion letter in our AI Cover Letter Builder referencing top role goals.",
        ],
        "links": [
            {"label": "Check formatting & sections in ATS Resume Score Checker", "endpoint": "tool_ats_checker"},
            {"label": "Check 6-second skim density with Readability Checker", "endpoint": "tool_readability_checker"},
            {"label": "Auto-tailor full resumes with AI Resume Tailor (Yearly/Lifetime)", "endpoint": "tool_ai_resume_tailor"},
            {"label": "Generate matched letters in Cover Letter Builder", "endpoint": "cover_letter_builder"},
        ],
        "faqs": [
            {
                "q": "Should I tailor my resume keywords for every single job application?",
                "a": "Keeping one master resume and swapping 4–6 targeted skills, your headline, and 2–3 key bullets for each high-priority job application typically raises interview callback rates compared to sending an uncustomized generic file.",
            },
            {
                "q": "Does this tool use AI credits or cost money?",
                "a": "No. The Free Resume vs Job Description Keyword Matcher runs deterministic term frequency comparison locally on our server with zero signup and zero AI credit deduction.",
            },
            {
                "q": "Can ATS Resume Pro rewrite missing keywords into my resume automatically?",
                "a": "Yes. Pro Yearly and Lifetime users can launch the exclusive AI Job-Specific Resume Tailor tool to rewrite tailored summaries and achievement bullets based on missing JD terms.",
            },
        ],
    },
    "pdf-ats-reader": {
        "heading": "Why Inspecting Raw PDF Text Before Applying Matters",
        "sections": [
            {
                "h2": "Why can ATS parsers fail to read some resume PDFs properly?",
                "p": "Not every PDF stores selectable character streams inside clean single-column reading order. Files exported from image editors, flattened Canva prints, or multi-column tables can yield empty pages or scrambled left-right text blocks when processed by Python pypdf, PDFMiner, or enterprise recruiting engines.",
            },
            {
                "h2": "How do I know if my resume PDF is an unreadable scanned image?",
                "p": "If our extractor detects zero or very few characters, or if you cannot highlight individual words inside a desktop PDF viewer, hiring software sees a blank sheet. Rebuilding with text-layer vector PDF generators like ATS Resume Pro ensures 100% character extraction accuracy across all templates.",
            },
            {
                "h2": "Does PDF or Word DOCX parse better inside corporate job portals?",
                "p": "Clean text-based PDFs preserve margins identically across browsers while passing modern Workday, Greenhouse, and Lever parsers cleanly. Certain older recruitment agencies still request Microsoft Word (.docx) files — our Resume Builder exports both ATS-clean PDF and editable DOCX from one saved draft.",
            },
        ],
        "table_title": "PDF Export Quality Comparison for Job Applications",
        "table_headers": ["PDF Origin", "Text Reading Order", "ATS Shortlist Safety"],
        "table_rows": [
            ["ATS Resume Pro Text PDF (ReportLab)", "Clean top-to-bottom structured text layer", "Optimal — zero broken spans or image traps"],
            ["Single-Column Word/Google Docs PDF", "Sequential text stream, minimal risk", "High — safe when avoiding floating tables"],
            ["Two-Column Graphic Design PDF", "Sidebars often interleave mid-sentence", "Medium/Low — dates and skills get jumbled"],
            ["Image-Flattened / Scanned PDF", "Zero selectable characters extracted", "Critical Failure — invisible to search filters"],
        ],
        "checklist": [
            "Confirm your full name, email, phone, and summary appear at the very top of extracted text.",
            "Read across bullet points line-by-line to verify no two columns merged together.",
            "Avoid putting phone/email inside Word headers or footers that some parsers drop completely.",
            "Pick an ATS-verified template in our Resume Templates Gallery if text looks scrambled.",
        ],
        "links": [
            {"label": "Grade extracted text in the Free ATS Score Checker", "endpoint": "tool_ats_checker"},
            {"label": "Browse ATS-parseable templates in Templates Gallery", "endpoint": "templates_section"},
            {"label": "See ATS Resume Pro vs Canva PDF comparison", "url": "/compare/ats-resume-pro-vs-canva"},
            {"label": "Export clean PDF & DOCX files in Resume Builder", "endpoint": "builder"},
        ],
        "faqs": [
            {
                "q": "What PDF library does ATS Resume Pro's plain-text reader use?",
                "a": "It uses Python's pypdf text extractor to simulate strictly sequential raw character parsing without OCR, showing whether real machine-readable text exists inside your document.",
            },
            {
                "q": "Why do spacing gaps or odd symbols show up in my extracted PDF text?",
                "a": "Tight custom kerning, decorative icon glyphs (stars or custom bullet fonts), or layered text boxes in design software frequently map to missing Unicode glyphs when converted to plain text.",
            },
            {
                "q": "Are ATS Resume Pro downloaded PDFs always text-selectable?",
                "a": "Yes. Every PDF generated inside ATS Resume Pro is built programmatically via ReportLab using clean embedded fonts and structured text blocks, never flattened screenshots.",
            },
        ],
    },
    "action-verbs": {
        "heading": "Upgrading Weak Resume Verbs Into Recruiter-Approved Power Words",
        "sections": [
            {
                "h2": "Why should I remove phrases like 'Responsible for' from my resume?",
                "p": "'Responsible for', 'Worked on', and 'Duties included' read like pasted job descriptions rather than personal accomplishments. Hiring managers look for active ownership verbs such as Architected, Automated, Launched, or Negotiated that prove what you specifically changed, built, improved, or led.",
            },
            {
                "h2": "How do you combine strong action verbs with measurable metrics?",
                "p": "Follow the simple Formula: Action Verb + Technical or Process Task + Quantified Business Outcome. For instance, turning 'Handled SQL slow queries' into 'Optimized PostgreSQL indexes and Redis caching, cutting P95 API response time by 42%' communicates senior engineering competence immediately.",
            },
            {
                "h2": "Which action verbs work best for engineering, analytics, and leadership roles?",
                "p": "Software engineers and builders benefit from Architected, Automated, Deployed, Refactored, and Scaled; Data Analysts shine with Forecasted, Modeled, Audited, and Quantified; Product and Management leaders use Spearheaded, Championed, Consolidated, and Directed to highlight team impact.",
            },
        ],
        "table_title": "Weak Duty Phrases vs Strong ATS Action Verb Upgrades",
        "table_headers": ["Weak Filler Phrase", "Recommended Strong Verbs", "High-Impact Bullet Example"],
        "table_rows": [
            ["Responsible for APIs", "Engineered, Architected, Scaled", "Engineered 12 REST APIs serving 500k weekly users at 99.9% uptime"],
            ["Worked on reports", "Automated, Consolidated, Modeled", "Automated weekly SQL executive reports, saving 10 ops hours/week"],
            ["Helped with bugs", "Resolved, Refactored, Streamlined", "Resolved 40+ legacy bugs and lifted test coverage from 45% to 85%"],
            ["Handled onboarding", "Mentored, Directed, Standardized", "Standardized onboarding docs and mentored 4 junior engineers"],
        ],
        "checklist": [
            "Eliminate repeated starter verbs across consecutive bullets on the same role.",
            "Keep current roles in present tense (Lead, Build) and completed roles in past tense (Led, Built).",
            "Want AI to rewrite whole bullets automatically? Check our Pro AI Bullet Rewriter.",
            "Verify your overall word count stays scannable using the Readability & Length Checker.",
        ],
        "links": [
            {"label": "Rewrite full lines with Pro AI Bullet Impact Rewriter", "endpoint": "tool_bullet_rewriter"},
            {"label": "Check passive pronouns in Readability Checker", "endpoint": "tool_readability_checker"},
            {"label": "Inspect Fresher IT Resume bullet templates", "url": "/templates/fresher-it-resume"},
            {"label": "Edit & save polished bullets inside Resume Builder", "endpoint": "builder"},
        ],
        "faqs": [
            {
                "q": "How many action verbs should a single-page resume include?",
                "a": "Aim for 8 to 15 unique strong action verbs distributed naturally at the start of every bullet point across Experience and Projects, avoiding repeating the exact same opener twice in one job block.",
            },
            {
                "q": "Is the Action Verb & Power Words Finder completely free?",
                "a": "Yes. Both the weak-phrase scanner and clickable categorized verb library work 100% free in your browser with instant clipboard copy and zero account required.",
            },
            {
                "q": "What if I want AI to rewrite my entire bullet into 3 STAR variations?",
                "a": "Our Pro AI Bullet Point Impact Rewriter generates three tailored XYZ/STAR achievement bullets for any target job title and is unlocked across Monthly, Yearly, and Lifetime Pro plans.",
            },
        ],
    },
    "readability-checker": {
        "heading": "Optimizing Resume Length & 6-Second Recruiter Readability",
        "sections": [
            {
                "h2": "How long should a resume be for freshers versus experienced professionals?",
                "p": "Graduates, interns, and professionals with zero to six years of experience convert best with a tight one-page resume containing 300 to 550 concise words. Senior engineers, architects, and managers with seven or more years of relevant roles may expand to two pages (550 to 850 words) without filler.",
            },
            {
                "h2": "What do recruiters look for during the initial 6-to-10-second skim?",
                "p": "During a quick triage glance, recruiters check current job title alignment, recent company progression, scannable bold skill clusters, and quantitative results (% growth, savings, scale). Dense three-line paragraphs get skipped, whereas sharp 1-to-2 line bullets under 25 words read effortlessly.",
            },
            {
                "h2": "Why does ATS resume advice recommend removing 'I', 'me', and 'my'?",
                "p": "Standard business resume conventions favor concise implied first-person syntax — opening directly with action verbs like 'Designed' instead of 'I designed'. Stripping first-person pronouns cuts wasted words, raises bullet crispness, and keeps formatting aligned with global recruiter norms.",
            },
        ],
        "table_title": "Recruiter Length & Scannability Benchmarks by Career Stage",
        "table_headers": ["Experience Level", "Ideal Page & Word Target", "Bullet & Readability Focus"],
        "table_rows": [
            ["Fresher / Intern / 0–2 Yrs", "1 Page · 280–480 words", "Highlight projects, internships, GitHub links & core stack"],
            ["Mid-Level / 3–6 Yrs", "1 Page · 400–600 words", "Emphasize system ownership, metrics & cross-team impact"],
            ["Senior / Lead / 7+ Yrs", "1–2 Pages · 550–850 words", "Focus on strategy, architecture scale & older role trimming"],
            ["Every Level Bullet Cap", "12–24 words per bullet max", "Zero 'I/me/my' pronouns; at least 3–5 numeric outcomes"],
        ],
        "checklist": [
            "Break any dense paragraph exceeding 28 words into clean single-idea bullet points.",
            "Include at least 3–5 concrete metrics (%, ₹/$, ms, users) to anchor eye scans.",
            "Test full ATS formatting completeness with our Free ATS Score Checker.",
            "Choose compact ATS typography inside our Resume Builder to fit cleanly on 1 page.",
        ],
        "links": [
            {"label": "Run full format diagnostics in ATS Resume Checker", "endpoint": "tool_ats_checker"},
            {"label": "Swap filler words in Action Verb Finder", "endpoint": "tool_action_verbs"},
            {"label": "Explore Data Analyst 1-page resume structure", "url": "/templates/data-analyst-resume"},
            {"label": "Compare ATS Pro vs Novoresume single-page rules", "url": "/compare/novoresume-alternatives"},
        ],
        "faqs": [
            {
                "q": "Is a two-page resume ever bad for a software or product fresher?",
                "a": "Yes. Unless you have extensive published research or multiple years of full-time work, stretching a fresher resume onto a mostly empty second page signals poor prioritization to recruiters.",
            },
            {
                "q": "How does the 6-Second Readability Checker calculate skim time?",
                "a": "It estimates fast visual triage reading pace (~4.2 scanned words per second for key anchors) alongside total word count, pronoun counts, long dense line detection, and metric density.",
            },
            {
                "q": "How can I shrink a slightly long resume onto one clean page?",
                "a": "Remove repetitive high-school entries, condense soft-skill filler paragraphs, tighten bullets over 26 words, and select our Compact or Classic ATS layout inside the Builder.",
            },
        ],
    },
    "bullet-rewriter": {
        "heading": "How AI Impact Bullet Rewriting Improves Shortlist Conversions",
        "sections": [
            {
                "h2": "What is the XYZ and STAR formula used in high-converting resumes?",
                "p": "Top tech and corporate recruiters endorse Google's XYZ method — Accomplished [X] as measured by [Y] by doing [Z] — alongside STAR framing. Instead of listing job tasks, every bullet pairs your action with measurable speed, scale, quality, or financial proof.",
            },
            {
                "h2": "How does Gemini AI turn plain tasks into structured achievement bullets?",
                "p": "Our AI Bullet Point Impact Rewriter analyzes your raw task and optional target job title to suggest three distinct achievement angles — technical execution, efficiency gain, and team ownership — paired with suggested power verbs ready to review and verify before adding.",
            },
            {
                "h2": "Which subscription plans include unlimited access to AI Bullet Rewriter?",
                "p": "All Pro subscription tiers — Monthly Pro (₹149), Yearly Pro (₹799), and Lifetime Pro (₹1,999) — unlock full AI Bullet Rewriter generation using your plan AI credits, alongside all 15+ premium templates and AI Interview Prep.",
            },
        ],
        "table_title": "Before vs After AI Bullet Impact Transformation",
        "table_headers": ["Input Style", "Example Line", "Why Recruiters Prefer Rewrite"],
        "table_rows": [
            ["Plain Responsibility", "Worked on API bug fixes and database tasks.", "Vague — shows no ownership scale or metric"],
            ["AI Metric Rewrite", "Refactored SQL queries and resolved 35+ API bottlenecks, cutting P95 latency 40%.", "Shows exact stack, volume & speed outcome"],
            ["AI Team Ownership", "Standardized automated pytest checks across 18 endpoints prior to release.", "Demonstrates reliability engineering discipline"],
        ],
        "checklist": [
            "Always adjust suggested numbers (%) to reflect accurate metrics from your actual projects.",
            "Try 2 different target roles to align phrasing cleanly with Backend vs Product tracks.",
            "Need full JD keyword alignment across every section? Upgrade to Yearly/Lifetime AI Resume Tailor.",
        ],
        "links": [
            {"label": "Compare Free vs Pro Monthly, Yearly & Lifetime plans", "endpoint": "pricing"},
            {"label": "Check weak words free first in Action Verb Finder", "endpoint": "tool_action_verbs"},
            {"label": "Write matched cover letters in Cover Letter Builder", "endpoint": "cover_letter_builder"},
        ],
        "faqs": [
            {
                "q": "Should I blindly keep estimated percentages suggested by AI bullets?",
                "a": "Never exaggerate numbers. Use AI metric suggestions as structural templates and swap in authentic numbers from your own projects (response times, user counts, hours saved, or score improvements).",
            },
            {
                "q": "Can Free users unlock the AI Bullet Rewriter?",
                "a": "The dedicated AI Bullet Point Impact Rewriter requires an active Monthly (₹149), Yearly (₹799), or Lifetime (₹1,999) plan, though Free users still get 5 starter AI credits inside the Resume Builder.",
            },
        ],
    },
    "linkedin-optimizer": {
        "heading": "Aligning Your LinkedIn Profile With Your ATS Resume",
        "sections": [
            {
                "h2": "How does LinkedIn's search algorithm rank candidate profiles?",
                "p": "Recruiters search LinkedIn Recruiter filters heavily across three indexed zones: your 220-character Headline, your Skills tags, and keyword density inside your About and Experience descriptions. Packing generic buzzwords like 'passionate learner' wastes valuable search real estate.",
            },
            {
                "h2": "What makes a recruiter-clickable LinkedIn headline in 2026?",
                "p": "Combine your target job title, 3 to 4 verifiable core stack keywords, and a crisp value proposition separated cleanly by vertical pipes (|). Fitting under 220 characters keeps both desktop search snippets and mobile LinkedIn cards sharp and scannable.",
            },
            {
                "h2": "How should your LinkedIn About summary differ from a resume summary?",
                "p": "Unlike a resume where first-person pronouns are omitted, LinkedIn performs best with authentic first-person ('I build...', 'Over 3 years...') storytelling supported by concrete metrics and a clear collaboration or hiring call to action at the close.",
            },
        ],
        "table_title": "Resume vs LinkedIn Optimization Strategy",
        "table_headers": ["Profile Section", "Resume Format Rule", "Optimized LinkedIn Approach"],
        "table_rows": [
            ["Headline / Title", "Target role title only under your name", "220-char keyword stack: Role | Core Tools | Impact Focus"],
            ["Summary / About", "Concise 3-line third-person career snapshot", "2 conversational first-person paragraphs + contact invite"],
            ["Skills Section", "Grouped 1-line technical stack list", "Top 8–10 exact recruiter search tags matching resume"],
        ],
        "checklist": [
            "Ensure job dates and titles match seamlessly between your ATS resume PDF and LinkedIn.",
            "Copy all 8–10 generated skills directly into LinkedIn Skills for search visibility.",
            "Reach out directly to hiring managers using our Pro Recruiter Cold Email Writer.",
        ],
        "links": [
            {"label": "Draft outreach messages in AI Recruiter Email Writer", "endpoint": "tool_recruiter_email"},
            {"label": "Check Monthly, Yearly & Lifetime tool access on Pricing", "endpoint": "pricing"},
            {"label": "Browse Product Manager ATS templates", "url": "/templates/product-manager-resume"},
        ],
        "faqs": [
            {
                "q": "Can recruiters penalize mismatches between LinkedIn and my uploaded PDF?",
                "a": "Inconsistent dates or inflated job titles raise verification red flags during reference checks. Our optimizer uses your actual resume content so both profiles reinforce the exact same timeline cleanly.",
            },
            {
                "q": "Is the LinkedIn Profile Optimizer available on Monthly Pro?",
                "a": "Yes. Pro Monthly (₹149), Pro Yearly (₹799), and Lifetime Pro (₹1,999) subscribers all have access to the AI LinkedIn Profile Optimizer.",
            },
        ],
    },
    "recruiter-email-generator": {
        "heading": "Cold Outreach, Referral DMs & Post-Interview Follow-Up Strategy",
        "sections": [
            {
                "h2": "Why do short cold emails get higher recruiter reply rates than long pitches?",
                "p": "Hiring managers and engineering leads scan cold inbox messages in under 15 seconds on mobile. Keeping emails under 130 words with a clear role subject line, 1 to 2 quantified proof points, and a zero-friction call to action earns far more interviews than three-paragraph autobiographies.",
            },
            {
                "h2": "When should I send a LinkedIn referral request versus a direct HR email?",
                "p": "Send short referral DMs to peers or alumni at your target team before submitting via the public portal, then email hiring managers or talent leads within 24 hours of applying with your tailored PDF resume attached directly.",
            },
            {
                "h2": "How soon should you send a thank-you email after an interview?",
                "p": "Send a concise, specific follow-up note within 12 to 24 hours after your interview wraps. Reference one concrete technical or product topic discussed during the conversation to reinforce fit while keeping next-step communication warm and professional.",
            },
        ],
        "table_title": "Outreach Message Formats Included in This Pro Tool",
        "table_headers": ["Message Format", "Ideal Length", "Best Conversion Use Case"],
        "table_rows": [
            ["HR / Hiring Manager Cold Email", "90–130 words + sharp subject", "Direct email alongside your ATS PDF attachment"],
            ["LinkedIn Referral DM", "60–90 words crisp connection", "Asking engineers/alumni for employee portal referral"],
            ["Post-Interview Follow-Up", "80–120 words personalized", "Sent 12–24h after technical or final HR rounds"],
        ],
        "checklist": [
            "Replace bracketed placeholders ([Name], [Interviewer Name]) carefully before hitting Send.",
            "Attach a cleanly named PDF like FirstName_LastName_Resume.pdf.",
            "Need to negotiate an offer received? Upgrade to Yearly/Lifetime for our Salary Coach.",
        ],
        "links": [
            {"label": "Negotiate job offers with AI Salary Coach (Yearly/Lifetime)", "endpoint": "tool_salary_negotiation"},
            {"label": "Practice answers before emailing in AI Interview Prep", "endpoint": "interview_prep"},
            {"label": "Explore Pro plans & top-up packs on Pricing", "endpoint": "pricing"},
        ],
        "faqs": [
            {
                "q": "Should I attach my resume PDF to a LinkedIn connection or referral DM?",
                "a": "Keep the initial LinkedIn connection request or first DM brief without heavy files; ask politely if you may send your resume or share a link once they accept.",
            },
            {
                "q": "Which plans include the AI Cold Email & HR Follow-Up Writer?",
                "a": "It is unlocked for all active Pro Monthly (₹149), Pro Yearly (₹799), and Lifetime Pro (₹1,999) subscribers.",
            },
        ],
    },
    "ai-resume-tailor": {
        "heading": "Why Job-Specific Resume Tailoring Is a Yearly & Lifetime Flagship",
        "sections": [
            {
                "h2": "How does AI job-specific tailoring differ from a basic keyword scanner?",
                "p": "A standard keyword scanner only tells you which words are missing. Our exclusive AI Job-Specific Resume Tailor compares your full career background against the job posting and rewrites an aligned summary, priority skills cluster, and JD-matched experience bullets — all without fabricating fake employers.",
            },
            {
                "h2": "Why is customizing your resume per role so effective for competitive tech jobs?",
                "p": "Popular roles receive hundreds of generic applications within hours. Recruiter dashboards sort candidates by relevance score against exact job criteria; tailoring your top summary and four key bullets moves your profile from middle-of-the-pack into the top shortlisted tier cleanly.",
            },
            {
                "h2": "Why is AI Resume Tailor exclusive to Pro Yearly and Lifetime plans?",
                "p": "Multi-pass resume synthesis consumes deep Gemini context budgets and delivers repeat career ROI across multiple applications over 12 months. Reserving this flagship feature for Yearly (₹799) and Lifetime (₹1,999) members guarantees dedicated high-throughput access alongside unlimited exports.",
            },
        ],
        "table_title": "Free Keyword Matcher vs Exclusive AI Resume Tailor",
        "table_headers": ["Capability", "Free JD Keyword Matcher", "Yearly/Lifetime AI Resume Tailor"],
        "table_rows": [
            ["Missing Keyword Detection", "Yes — instant term highlight", "Yes — automatic pre-tailor gap scan"],
            ["Custom Summary Rewrite", "Manual editing required", "Yes — tailored 3-line summary generated"],
            ["JD-Aligned Experience Bullets", "Manual editing required", "Yes — 3–4 rewritten role-aligned bullets"],
            ["Zero-Fabrication Guardrail", "N/A", "Built-in grounding on your existing history"],
        ],
        "checklist": [
            "Paste a complete job description (responsibilities + requirements) for deepest accuracy.",
            "Always review rewritten bullets to ensure tool claims reflect hands-on experience.",
            "Paste outputs cleanly into our Resume Builder and export your role-tailored PDF.",
        ],
        "links": [
            {"label": "Try our free Resume vs JD Keyword Matcher anytime", "endpoint": "tool_jd_matcher"},
            {"label": "Unlock Yearly Pro (₹799) or Lifetime Pro (₹1,999)", "endpoint": "pricing"},
            {"label": "Paste tailored text directly into ATS Resume Builder", "endpoint": "builder"},
        ],
        "faqs": [
            {
                "q": "Can Monthly ₹149 subscribers access the AI Job-Specific Resume Tailor?",
                "a": "No. AI Job-Specific Resume Tailor and AI Salary Negotiation Coach are strictly exclusive to Pro Yearly (₹799) and Lifetime Pro (₹1,999) members.",
            },
            {
                "q": "Does AI Resume Tailor invent fake degrees or work experience?",
                "a": "No. Our prompt strictly enforces truthful tailoring — highlighting genuine transferable skills and rewriting your real projects using the employer's exact terminology.",
            },
        ],
    },
    "salary-negotiation": {
        "heading": "Diplomatic CTC Negotiation & Counter-Offer Frameworks",
        "sections": [
            {
                "h2": "When should you negotiate a salary offer without risking withdrawal?",
                "p": "The safest moment to negotiate is immediately after receiving a formal written or verbal offer — when the hiring team has already invested weeks deciding you are their top pick. Polite, appreciative, data-anchored counter-offers rarely risk an offer when framed around collaborative compensation alignment.",
            },
            {
                "h2": "What components can you negotiate beyond fixed annual base pay?",
                "p": "When HR states the base band is capped, candidates successfully increase total first-year compensation through joining bonuses, accelerated 6-month appraisal reviews, relocation allowances, remote flexibility, or performance-linked variable boosts.",
            },
            {
                "h2": "How does the Yearly & Lifetime Salary Coach structure your counter-offer?",
                "p": "Using your role, initial CTC, target CTC, and key interview strengths, our AI Salary Coach generates two ready tools: a diplomatic email draft you can customize carefully, plus a spoken HR phone script addressing common band-cap pushbacks calmly.",
            },
        ],
        "table_title": "Salary Negotiation Approaches: Collaborative vs Weak Framing",
        "table_headers": ["Negotiation Element", "High-Converting Executive Approach", "Common Mistake to Avoid"],
        "table_rows": [
            ["Opening Tone", "Express genuine excitement for role & team first", "Starting abruptly or sounding transactional"],
            ["Justification Anchor", "Cite project scale, market range & unique leverage", "Citing personal rent or personal expenses"],
            ["Fallback Flexibility", "Propose joining bonus or 6-month review if base capped", "Issuing rigid ultimatums early in talks"],
        ],
        "checklist": [
            "Confirm whether compensation is quoted in fixed base vs CTC including bonus/benefits.",
            "Use the Email Draft for paper-trail clarity and the Call Script before speaking with HR.",
            "Still preparing for final rounds? Practice answers in AI Interview Prep.",
        ],
        "links": [
            {"label": "Upgrade to Yearly Pro (₹799) or Lifetime Pro (₹1,999)", "endpoint": "pricing"},
            {"label": "Follow up after interviews with Recruiter Email Writer", "endpoint": "tool_recruiter_email"},
            {"label": "Prepare final-round STAR answers in AI Interview Prep", "endpoint": "interview_prep"},
        ],
        "faqs": [
            {
                "q": "Is AI Salary Negotiation Coach included in Free or Monthly plans?",
                "a": "No. Along with AI Job-Specific Resume Tailor, the AI Salary Negotiation & Counter-Offer Coach is strictly exclusive to Pro Yearly (₹799) and Lifetime Pro (₹1,999) plans.",
            },
            {
                "q": "Can freshers also negotiate an initial job offer politely?",
                "a": "Standard campus batch offers sometimes carry fixed fresher bands, but off-campus startup offers or candidates holding internships and competing interviews can often ask politely for modest alignment or relocation support.",
            },
        ],
    },
}


def get_tool_seo(slug):
    return TOOL_SEO_CONTENT.get(slug, {})
