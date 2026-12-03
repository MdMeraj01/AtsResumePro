// builder.js

// ---------- CONFIGURATION ----------
const BACKEND_API_URL = '';
const STORAGE_KEY = 'ats_resume_v3';
const STEPS = ['personal', 'education', 'experience', 'projects', 'skills', 'extras', 'certifications', 'finish'];
let currentStepIndex = 0;
let isBatchUpdating = false;
let isSummaryGenerating = false;
let entrySequence = 0;
const persistAndRefresh = debounce(() => {
    saveToLocalStorage();
    updatePreview();
}, 120);
// Function to stop lag (Wait 300ms before updating)
function debounce(func, wait) {
    let timeout = null, lastThis, lastArgs;
    function debounced(...args) {
        lastThis = this; lastArgs = args;
        clearTimeout(timeout);
        timeout = setTimeout(() => { timeout = null; func.apply(lastThis, lastArgs); }, wait);
    }
    // run the pending call right now (used before the PDF is captured)
    debounced.flush = function () {
        if (timeout !== null) { clearTimeout(timeout); timeout = null; func.apply(lastThis, lastArgs); }
    };
    return debounced;
}
// ---------- INITIALIZATION ----------
document.addEventListener('DOMContentLoaded', function() {
    console.log('🚀 ATS Resume Builder Initialized');
    
    // 1. Mobile Styles Inject
    if (typeof injectMobileStyles === 'function') {
        injectMobileStyles();
    }

    // 2. Initialize components
    initThemeToggle();
    initMobileMenu();
    initEventListeners();
    initLiveValidation();
    loadFromLocalStorage();
    updateUI();
    
    // 3. Drag & Drop
    ['educationList', 'experienceList', 'projectsList', 'extraInfoList', 'certificationsList'].forEach(id => {
        if (typeof initDragAndDrop === 'function') initDragAndDrop(id);
    });
    
    // 4. Auto-save & Animations
    setTimeout(() => {
        document.querySelectorAll('.fade-in-up').forEach((el, index) => {
            el.style.animationDelay = `${index * 100}ms`;
        });
    }, 100);

    // ============================================================
    // 5. CRITICAL FIX: URL DETECTION LOGIC
    // ============================================================
    
    // Step A: URL se template ka naam nikalo (e.g., 'modern')
    const urlParams = new URLSearchParams(window.location.search);
    const urlTemplate = urlParams.get('template');

    const targetTemplate = (urlTemplate || 'default').trim().toLowerCase();
    window.currentTemplate = targetTemplate;
    document.body.setAttribute('data-template', targetTemplate);

    console.log(`URL says: ${urlTemplate} | Loading: ${targetTemplate}`);

    // Step C: Dropdown (Select Box) ko sahi value par set karo
    const selector = document.getElementById('templateSelector');
    if (selector) {
        selector.value = targetTemplate;
    }

    // Step D: Template Load karo (HTML + CSS)
    if (typeof loadTemplate === 'function') {
        loadTemplate(targetTemplate);
    }

    // Close Button Fix
    const closeBtn = document.getElementById('closePdfPreviewBtn');
    if (closeBtn) {
        closeBtn.addEventListener('click', function() {
            closePDFPreview();
        });
    }

    // Mobile Close Button (Agar koi aur button bhi ho)
    const mobileClosePreview = document.getElementById('mobileClosePreviewBtn');
    if (mobileClosePreview) {
        mobileClosePreview.addEventListener('click', function() {
            closePDFPreview();
        });
    }
});



 

// ---------- THEME MANAGEMENT ----------
function initThemeToggle() {
    // Light / night mode is handled in ONE place now: static/js/navbar.js (applyTheme / toggleTheme).
    // This page used to run its own copy, which fought with it (two handlers on one button = the click did nothing).
}

// ---------- MOBILE MENU ----------
function initMobileMenu() {
    const mobileMenuBtn = document.getElementById('mobileMenuBtn');
    const mobileCloseBtn = document.getElementById('mobileCloseBtn');
    const mobileMenu = document.getElementById('mobileMenu');
    
    function toggle(open) {
        mobileMenu?.classList.toggle('translate-x-full', !open);
        document.body.classList.toggle('menu-open', open);
    }
    
    mobileMenuBtn?.addEventListener('click', () => toggle(true));
    mobileCloseBtn?.addEventListener('click', () => toggle(false));
    mobileMenu?.querySelectorAll('a').forEach(link => link.addEventListener('click', () => toggle(false)));
}

// ---------- STEP NAVIGATION ----------
function updateUI() {
    const currentStep = STEPS[currentStepIndex];
    
    // Update step buttons
    document.querySelectorAll('.step-btn').forEach(btn => {
        btn.classList.remove('active', 'btn-primary-glow');
        btn.classList.add('glass-panel', 'text-gray-300');
        
        if (btn.dataset.step === currentStep) {
            btn.classList.remove('glass-panel', 'text-gray-300');
            btn.classList.add('active', 'btn-primary-glow');
        }
    });
    
    // Hide all form steps
    document.querySelectorAll('.form-step').forEach(step => {
        step.classList.add('hidden');
    });
    
    // Show current step
    const currentStepElement = document.getElementById(currentStep + 'Step');
    if (currentStepElement) {
        currentStepElement.classList.remove('hidden');
    }
    
    // Update progress bar
    updateProgressBar(currentStep);
    
    // Update navigation buttons
    const prevBtn = document.getElementById('prevStepBtn');
    const nextBtn = document.getElementById('nextStepBtn');
    
    if (prevBtn) {
        if (currentStepIndex === 0) {
            prevBtn.classList.add('hidden');
        } else {
            prevBtn.classList.remove('hidden');
        }
    }
    
    if (nextBtn) {
        if (currentStepIndex === STEPS.length - 1) {
            nextBtn.innerHTML = '<i class="fas fa-check mr-2"></i>Finish';
        } else {
            nextBtn.innerHTML = 'Next Step <i class="fas fa-arrow-right ml-2 group-hover:translate-x-1 transition-transform"></i>';
        }
    }
    
    // Update guidance text
    updateGuidanceText(currentStep);
}

function nextStep() {
    if (currentStepIndex < STEPS.length - 1) {
        currentStepIndex++;
        updateUI();
        saveToLocalStorage();
    } else if (currentStepIndex === STEPS.length - 1) {
        // Finish step - show completion
        showToast('🎉 Resume completed! Ready to download.');
    }
}

function prevStep() {
    if (currentStepIndex > 0) {
        currentStepIndex--;
        updateUI();
    }
}

function updateProgressBar(step) {
    const steps = ['personal', 'education', 'experience', 'projects', 'skills', 'extras', 'certifications', 'finish'];
    const currentIndex = steps.indexOf(step);
    const progressPercent = ((currentIndex + 1) / steps.length) * 100;
    
    const progressBarFill = document.getElementById('progressBarFill');
    if (progressBarFill) {
        progressBarFill.style.width = `${progressPercent}%`;
    }
    
    // Update step indicators
    document.querySelectorAll('.progress-step').forEach((stepEl, index) => {
        if (index <= currentIndex) {
            stepEl.classList.remove('glass-panel', 'text-gray-400');
            stepEl.classList.add('bg-gradient-to-r', 'from-blue-500', 'to-cyan-600', 'text-white');
        } else {
            stepEl.classList.remove('bg-gradient-to-r', 'from-blue-500', 'to-cyan-600', 'text-white');
            stepEl.classList.add('glass-panel', 'text-gray-400');
        }
    });
}

function updateGuidanceText(step) {
    const guidanceTexts = {
        personal: 'Fill in your basic contact details and professional summary. This helps employers get to know you.',
        education: 'Add your educational background, including degrees, institutions, and academic achievements.',
        experience: 'List your work experience with detailed descriptions of responsibilities and achievements.',
        projects: 'Showcase your projects with technologies used, your role, and outcomes achieved.',
        skills: 'Highlight your technical and soft skills relevant to the job you\'re targeting.',
        extras: 'Add optional sections like languages, volunteer work, publications, awards, and portfolio highlights.',
        certifications: 'Add any certifications, awards, or achievements that demonstrate your expertise.',
        finish: 'Review your resume and download it in multiple formats.'
    };
    
    const guidanceElement = document.querySelector('#sectionGuidance p');
    const titleElement = document.querySelector('#sectionGuidance h4');
    
    if (guidanceElement && titleElement) {
        guidanceElement.textContent = guidanceTexts[step] || '';
        titleElement.textContent = step.charAt(0).toUpperCase() + step.slice(1);
    }
}

function createEntryId(prefix) {
    entrySequence += 1;
    return `${prefix}-${Date.now()}-${entrySequence}`;
}

// ---------- DYNAMIC ENTRIES ----------
function addEducationEntry() {
    const container = document.getElementById('educationList');
    if (!container) return;
    
    const id = createEntryId('edu');
    // draggable="true" add kiya gaya hai drag and drop support ke liye
    const html = `
        <div class="entry-card glass-panel p-5 rounded-xl mb-4 relative group cursor-grab active:cursor-grabbing" 
             draggable="true" 
             data-id="${id}">
            
            <div class="absolute left-2 top-1/2 -translate-y-1/2 opacity-0 group-hover:opacity-40 transition-opacity">
                <i class="fas fa-grip-vertical text-lg"></i>
            </div>

            <button type="button" onclick="removeEntry('${id}')" class="absolute top-3 right-3 p-2 rounded-lg bg-red-500/10 text-red-400 hover:bg-red-500/20 transition-colors opacity-0 group-hover:opacity-100 z-10">
                <i class="fas fa-trash text-sm"></i>
            </button>
            
            <div class="grid grid-cols-1 md:grid-cols-2 gap-4 ml-4">
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">School/University</label>
                    <input type="text" class="edu-school form-input w-full" placeholder="Harvard University">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Degree</label>
                    <input type="text" class="edu-degree form-input w-full" placeholder="B.Sc. Computer Science">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Field of Study</label>
                    <input type="text" class="edu-field form-input w-full" placeholder="Computer Science">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Graduation Year</label>
                    <input type="text" class="edu-year form-input w-full" placeholder="2022">
                </div>
                <div class="md:col-span-2">
                    <label class="block text-sm font-medium text-gray-300 mb-2">Achievements/Coursework</label>
                    <textarea class="edu-desc form-input w-full" rows="2" placeholder="Relevant coursework, honors, or achievements..."></textarea>
                </div>
            </div>
        </div>
    `;
    
    container.insertAdjacentHTML('beforeend', html);
    
    if (!isBatchUpdating) {
        saveToLocalStorage();
        updatePreview();
    }
    showToast('Education entry added');
}

function addExperienceEntry() {
    const container = document.getElementById('experienceList');
    if (!container) return;
    
    const id = createEntryId('exp');
    const html = `
        <div class="entry-card glass-panel p-5 rounded-xl mb-4 relative group" data-id="${id}">
            <button type="button" onclick="removeEntry('${id}')" class="absolute top-3 right-3 p-2 rounded-lg bg-red-500/10 text-red-400 hover:bg-red-500/20 transition-colors opacity-0 group-hover:opacity-100">
                <i class="fas fa-trash text-sm"></i>
            </button>
            
            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Company</label>
                    <input type="text" class="exp-company form-input w-full" placeholder="Google">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Job Title</label>
                    <input type="text" class="exp-position form-input w-full" placeholder="Senior Software Engineer">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Start Date</label>
                    <input type="text" class="exp-start form-input w-full" placeholder="Jan 2020">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">End Date</label>
                    <input type="text" class="exp-end form-input w-full" placeholder="Present">
                </div>
                <div class="md:col-span-2">
                    <label class="block text-sm font-medium text-gray-300 mb-2">Responsibilities & Achievements</label>
                    <textarea class="exp-desc form-input w-full" rows="3" placeholder="Describe your role, responsibilities, and key achievements..."></textarea>
                  <button type="button" class="mt-2 px-4 py-1.5 text-sm rounded-lg glass-panel text-blue-400 hover:bg-white/5 auth-lock" onclick="generateAIDescription(this, 'experience')">
                    <i class="fas fa-robot mr-1"></i> Generate with AI
                  </button>
                </div>
            </div>
        </div>
    `;
    
    container.insertAdjacentHTML('beforeend', html);
    if (!isBatchUpdating) {
        saveToLocalStorage();
        updatePreview();
    }
    showToast('Experience entry added');
}

function addProjectEntry() {
    const container = document.getElementById('projectsList');
    if (!container) return;
    
    const id = createEntryId('proj');
    const html = `
        <div class="entry-card glass-panel p-5 rounded-xl mb-4 relative group" data-id="${id}">
            <button type="button" onclick="removeEntry('${id}')" class="absolute top-3 right-3 p-2 rounded-lg bg-red-500/10 text-red-400 hover:bg-red-500/20 transition-colors opacity-0 group-hover:opacity-100">
                <i class="fas fa-trash text-sm"></i>
            </button>
            
            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Project Name</label>
                    <input type="text" class="proj-name form-input w-full" placeholder="E-commerce Platform">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Technologies Used</label>
                    <input type="text" class="proj-tech form-input w-full" placeholder="React, Node.js, MongoDB">
                </div>
                <div class="md:col-span-2">
                    <label class="block text-sm font-medium text-gray-300 mb-2">Project Description</label>
                    <textarea class="proj-desc form-input w-full" rows="3" placeholder="Describe the project, your role, and the outcomes..."></textarea>
                   <button type="button" class="mt-2 px-4 py-1.5 text-sm rounded-lg glass-panel text-blue-400 hover:bg-white/5 auth-lock" onclick="generateAIDescription(this, 'project')">
                    <i class="fas fa-robot mr-1"></i> Generate with AI
                  </button>
                </div>
            </div>
        </div>
    `;
    
    container.insertAdjacentHTML('beforeend', html);
    if (!isBatchUpdating) {
        saveToLocalStorage();
        updatePreview();
    }
    showToast('Project entry added');
}

function addExtraInfoEntry() {
    const container = document.getElementById('extraInfoList');
    if (!container) return;

    const id = createEntryId('extra');
    const html = `
        <div class="entry-card glass-panel p-5 rounded-xl mb-4 relative group" data-id="${id}">
            <button type="button" onclick="removeEntry('${id}')" class="absolute top-3 right-3 p-2 rounded-lg bg-red-500/10 text-red-400 hover:bg-red-500/20 transition-colors opacity-0 group-hover:opacity-100">
                <i class="fas fa-trash text-sm"></i>
            </button>

            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Section Title</label>
                    <input type="text" class="extra-title form-input w-full" placeholder="Languages">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Category</label>
                    <select class="extra-category form-input w-full">
                        <option value="">Select</option>
                        <option value="Languages">Languages</option>
                        <option value="Volunteer Work">Volunteer Work</option>
                        <option value="Publications">Publications</option>
                        <option value="Awards">Awards</option>
                        <option value="Portfolio">Portfolio</option>
                        <option value="Interests">Interests</option>
                        <option value="Other">Other</option>
                    </select>
                </div>
                <div class="md:col-span-2">
                    <label class="block text-sm font-medium text-gray-300 mb-2">Details</label>
                    <textarea class="extra-desc form-input w-full" rows="3" placeholder="Write details, list items, or key highlights here..."></textarea>
                </div>
            </div>
        </div>
    `;

    container.insertAdjacentHTML('beforeend', html);
    if (!isBatchUpdating) {
        saveToLocalStorage();
        updatePreview();
    }
    showToast('Extra information added');
}

function addCertificationEntry() {
    const container = document.getElementById('certificationsList');
    if (!container) return;
    
    const id = createEntryId('cert');
    const html = `
        <div class="entry-card glass-panel p-5 rounded-xl mb-4 relative group" data-id="${id}">
            <button type="button" onclick="removeEntry('${id}')" class="absolute top-3 right-3 p-2 rounded-lg bg-red-500/10 text-red-400 hover:bg-red-500/20 transition-colors opacity-0 group-hover:opacity-100">
                <i class="fas fa-trash text-sm"></i>
            </button>
            
            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Certification Name</label>
                    <input type="text" class="cert-name form-input w-full" placeholder="AWS Certified Solutions Architect">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Issuing Organization</label>
                    <input type="text" class="cert-org form-input w-full" placeholder="Amazon Web Services">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Issue Date</label>
                    <input type="text" class="cert-date form-input w-full" placeholder="2023">
                </div>
                <div>
                    <label class="block text-sm font-medium text-gray-300 mb-2">Credential ID (Optional)</label>
                    <input type="text" class="cert-id form-input w-full" placeholder="ABC123XYZ">
                </div>
            </div>
        </div>
    `;
    
    container.insertAdjacentHTML('beforeend', html);
    if (!isBatchUpdating) {
        saveToLocalStorage();
        updatePreview();
    }
    showToast('Certification entry added');
}

function removeEntry(id) {
    const element = document.querySelector(`[data-id="${id}"]`);
    if (element) {
        element.remove();
        saveToLocalStorage();
        updatePreview();
        showToast('Entry removed');
    }
}

// ---------- PREVIEW GENERATION ----------
// ==========================================
// 🚀 100% COMPLETE & LIVE PREVIEW ENGINE
// ==========================================
const LEGACY_TEMPLATE_ALIASES = {
    'creative-2': 'creative',
    'formal': 'classic',
    'innovative': 'creative',
    'timeline': 'professional',
    'technical': 'compact'
};

function normalizeTemplateId(templateId) {
    const raw = String(templateId || 'default').trim().toLowerCase() || 'default';
    return LEGACY_TEMPLATE_ALIASES[raw] || raw;
}

function escapePreviewHtml(str) {
    return String(str == null ? '' : str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
}

function linesToRichHtml(text) {
    const cleaned = String(text || '').trim();
    if (!cleaned) return '';
    const lines = cleaned.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
    if (!lines.length) return '';
    const hasBullet = lines.some(l => /^[•\-*]\s*/.test(l));
    if (lines.length > 1 || hasBullet) {
        return '<ul>' + lines.map(l => `<li>${escapePreviewHtml(l.replace(/^[•\-*]\s*/, ''))}</li>`).join('') + '</ul>';
    }
    return `<p>${escapePreviewHtml(lines[0])}</p>`;
}

function getUploadedPhotoDataUrl() {
    if (window.currentProfilePhoto && !window.currentProfilePhoto.startsWith('data:image/svg+xml')) {
        return window.currentProfilePhoto;
    }
    const formImg = document.getElementById('profilePhotoPreview');
    const src = formImg ? (formImg.getAttribute('src') || '') : '';
    if (src && !src.startsWith('data:image/svg+xml')) {
        return src;
    }
    return '';
}

function buildAtsPreviewModel(spec) {
    const getVal = (id) => {
        const el = document.getElementById(id);
        return el ? el.value.trim() : '';
    };

    const experience = [];
    document.querySelectorAll('#experienceList .entry-card').forEach(card => {
        const company = card.querySelector('.exp-company')?.value.trim() || '';
        const position = card.querySelector('.exp-position')?.value.trim() || '';
        const start = card.querySelector('.exp-start')?.value.trim() || '';
        const end = card.querySelector('.exp-end')?.value.trim() || '';
        const desc = card.querySelector('.exp-desc')?.value.trim() || '';
        if (company || position || desc) {
            experience.push({
                title: position,
                company: company,
                location: '',
                start: start,
                end: end,
                current: /^present$/i.test(end),
                desc: linesToRichHtml(desc)
            });
        }
    });

    const education = [];
    document.querySelectorAll('#educationList .entry-card').forEach(card => {
        const school = card.querySelector('.edu-school')?.value.trim() || '';
        const degree = card.querySelector('.edu-degree')?.value.trim() || '';
        const field = card.querySelector('.edu-field')?.value.trim() || '';
        const year = card.querySelector('.edu-year')?.value.trim() || '';
        const desc = card.querySelector('.edu-desc')?.value.trim() || '';
        if (school || degree || field) {
            education.push({
                degree: field && degree ? `${degree} in ${field}` : (degree || field),
                school: school,
                location: '',
                start: '',
                end: year,
                cgpa: '',
                percentage: '',
                desc: linesToRichHtml(desc)
            });
        }
    });

    const techSkills = getVal('technicalSkills') || getVal('skills');
    const softSkills = getVal('softSkills');
    const tools = getVal('tools');
    const skills = [];
    if (techSkills) skills.push({ label: 'Technical Skills', items: techSkills });
    if (softSkills) skills.push({ label: 'Soft Skills', items: softSkills });
    if (tools) skills.push({ label: 'Tools & Technologies', items: tools });

    const projects = [];
    document.querySelectorAll('#projectsList .entry-card').forEach(card => {
        const name = card.querySelector('.proj-name')?.value.trim() || '';
        const tech = card.querySelector('.proj-tech')?.value.trim() || '';
        const desc = card.querySelector('.proj-desc')?.value.trim() || '';
        if (name || desc) {
            projects.push({
                name: name,
                link: '',
                tech: tech,
                desc: linesToRichHtml(desc)
            });
        }
    });

    const certs = [];
    document.querySelectorAll('#certificationsList .entry-card').forEach(card => {
        const name = card.querySelector('.cert-name')?.value.trim() || '';
        const org = card.querySelector('.cert-org')?.value.trim() || '';
        const date = card.querySelector('.cert-date')?.value.trim() || '';
        const credId = card.querySelector('.cert-id')?.value.trim() || '';
        if (name || org) {
            certs.push({
                name: name,
                issuer: org + (credId ? ` (ID: ${credId})` : ''),
                year: date
            });
        }
    });

    const additionalParts = [];
    const hobbies = getVal('hobbies');
    if (hobbies) {
        additionalParts.push(`<p><b>Interests:</b> ${escapePreviewHtml(hobbies)}</p>`);
    }
    document.querySelectorAll('#extraInfoList .entry-card').forEach(card => {
        const title = card.querySelector('.extra-title')?.value.trim() || '';
        const category = card.querySelector('.extra-category')?.value.trim() || '';
        const desc = card.querySelector('.extra-desc')?.value.trim() || '';
        const heading = title || category;
        if (heading || desc) {
            if (heading) additionalParts.push(`<p><b>${escapePreviewHtml(heading)}</b>${category && title ? ` (${escapePreviewHtml(category)})` : ''}</p>`);
            if (desc) additionalParts.push(linesToRichHtml(desc));
        }
    });

    const github = getVal('github');
    const portfolio = getVal('portfolio');

    return {
        design: {
            template: (spec && spec.id) || 'default',
            accent: (spec && spec.defaults && spec.defaults.accent) || '#1D3557',
            font: (spec && spec.defaults && spec.defaults.font) || 'arial',
            size: 'md',
            spacing: 'normal'
        },
        personal: {
            name: getVal('fullName'),
            title: getVal('jobTitle'),
            email: getVal('email'),
            phone: getVal('phone'),
            location: getVal('location'),
            linkedin: getVal('linkedin'),
            website: portfolio || github,
            summary: linesToRichHtml(getVal('summary')),
            photo: getUploadedPhotoDataUrl()
        },
        experience: experience,
        education: education,
        skills: skills,
        projects: projects,
        certs: certs,
        languages: getVal('languages'),
        additional: additionalParts.join('')
    };
}

function renderPaperIntoContainer(containerEl, templateId) {
    const ATS = window.ATS;
    if (!containerEl || !ATS || typeof ATS.renderResume !== 'function') return;

    const normalizedId = normalizeTemplateId(templateId);
    const spec = ATS.specOf(normalizedId);
    if (!spec) return;

    let box = containerEl.querySelector('.paper-box');
    let paper = containerEl.querySelector('.paper');
    if (!box || !paper) {
        containerEl.innerHTML = '<div class="paper-box"><div class="paper"></div></div>';
        box = containerEl.querySelector('.paper-box');
        paper = containerEl.querySelector('.paper');
    }

    const model = buildAtsPreviewModel(spec);
    paper.innerHTML = ATS.renderResume(model, spec);
    ATS.applyDesign(paper, model.design, spec);
    const fitWidth = box.clientWidth || containerEl.clientWidth;
    ATS.fit(box, paper, fitWidth);
    requestAnimationFrame(() => {
        if (box.isConnected && paper.isConnected) {
            ATS.fit(box, paper, box.clientWidth || containerEl.clientWidth);
        }
    });
}

let previewResizeBound = false;
function updatePreview() {
    const previewArea = document.getElementById('template-render-area');
    if (!previewArea) return;

    const activeTpl = normalizeTemplateId(
        window.currentTemplate
        || document.getElementById('templateSelector')?.value
        || document.body.getAttribute('data-template')
        || 'default'
    );

    renderPaperIntoContainer(previewArea, activeTpl);

    if (!previewResizeBound) {
        previewResizeBound = true;
        window.addEventListener('resize', () => {
            const area = document.getElementById('template-render-area');
            const box = area?.querySelector('.paper-box');
            const paper = area?.querySelector('.paper');
            if (box && paper && window.ATS && typeof window.ATS.fit === 'function') {
                window.ATS.fit(box, paper, area.clientWidth || box.clientWidth);
            }
        });
    }
}

function generateResumeHTML(data, template, isLightMode) {
    // Default color scheme based on mode
    const colors = isLightMode ? {
        primary: '#1e40af',
        secondary: '#374151',
        light: '#6b7280',
        background: '#ffffff',
        text: '#111827',
        border: '#e5e7eb'
    } : {
        primary: '#60a5fa',
        secondary: '#cbd5e1',
        light: '#94a3b8',
        background: '#0f172a',
        text: '#f8fafc',
        border: '#334155'
    };
    
    // Template-specific styling
    const templates = {
        modern: {
            fontFamily: "'Segoe UI', Tahoma, Geneva, Verdana, sans-serif",
            spacing: '1.5rem',
            accentColor: colors.primary
        },
        classic: {
            fontFamily: "'Times New Roman', Times, serif",
            spacing: '1.2rem',
            accentColor: colors.text
        },
        minimal: {
            fontFamily: "'Inter', 'Arial', sans-serif",
            spacing: '1rem',
            accentColor: colors.primary
        },
        professional: {
            fontFamily: "'Calibri', 'Arial', sans-serif",
            spacing: '1.3rem',
            accentColor: '#2c5282'
        }
    };
    
    const style = templates[template] || templates.modern;
    
    // Helper function to check if section has content
    const hasContent = (section) => {
        if (Array.isArray(section)) return section.length > 0;
        if (typeof section === 'object') return Object.values(section).some(val => val && val.trim());
        return section && section.trim();
    };
    
    const extraInfoSections = (data.extraInfo || []).filter(item => item && (item.title || item.category || item.desc));

    return `
        <div class="resume-template ${template}" style="
            font-family: ${style.fontFamily};
            color: ${colors.text};
            background: ${colors.background};
            padding: 2rem;
            max-width: 800px;
            margin: 0 auto;
            line-height: 1.5;
            border: 1px solid ${colors.border};
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
        ">
            <!-- Header -->
            <div style="text-align: center; margin-bottom: ${style.spacing};">
                <h1 style="
                    color: ${style.accentColor};
                    font-size: 2.2rem;
                    margin: 0 0 0.5rem 0;
                    font-weight: 700;
                ">
                    ${data.personal.fullName || 'Your Name'}
                </h1>
                <div style="
                    color: ${colors.primary};
                    font-size: 1.2rem;
                    font-weight: 600;
                    margin-bottom: 0.75rem;
                ">
                    ${data.personal.jobTitle || 'Professional Title'}
                </div>
                <div style="
                    color: ${colors.light};
                    font-size: 0.9rem;
                    display: flex;
                    justify-content: center;
                    flex-wrap: wrap;
                    gap: 1rem;
                    margin-bottom: 0.5rem;
                ">
                    ${data.personal.email ? `<span>📧 ${data.personal.email}</span>` : ''}
                    ${data.personal.phone ? `<span>📱 ${data.personal.phone}</span>` : ''}
                    ${data.personal.location ? `<span>📍 ${data.personal.location}</span>` : ''}
                    ${data.personal.linkedin ? `<span>💼 ${data.personal.linkedin}</span>` : ''}
                </div>
            </div>
            
            <!-- Professional Summary -->
            ${hasContent(data.personal.summary) ? `
                <div style="margin-bottom: ${style.spacing};">
                    <h2 style="
                        color: ${style.accentColor};
                        font-size: 1.2rem;
                        border-bottom: 2px solid ${style.accentColor};
                        padding-bottom: 0.3rem;
                        margin-bottom: 0.8rem;
                        font-weight: 600;
                    ">
                        PROFESSIONAL SUMMARY
                    </h2>
                    <p style="margin: 0; font-size: 1rem;">
                        ${data.personal.summary}
                    </p>
                </div>
            ` : ''}
            
            <!-- Work Experience -->
            ${hasContent(data.experience) ? `
                <div style="margin-bottom: ${style.spacing};">
                    <h2 style="
                        color: ${style.accentColor};
                        font-size: 1.2rem;
                        border-bottom: 2px solid ${style.accentColor};
                        padding-bottom: 0.3rem;
                        margin-bottom: 0.8rem;
                        font-weight: 600;
                    ">
                        WORK EXPERIENCE
                    </h2>
                    ${data.experience.map(exp => `
                        <div style="margin-bottom: 1rem;">
                            <div style="display: flex; justify-content: space-between; margin-bottom: 0.3rem;">
                                <strong style="font-size: 1.1rem;">${exp.position || 'Position'}</strong>
                                <span style="color: ${colors.light}; font-size: 0.9rem;">
                                    ${exp.start || ''} ${exp.end ? ' - ' + exp.end : ''}
                                </span>
                            </div>
                            <div style="
                                color: ${colors.primary};
                                font-weight: 600;
                                margin-bottom: 0.5rem;
                                font-size: 1rem;
                            ">
                                ${exp.company || 'Company'}
                            </div>
                            <p style="margin: 0; font-size: 0.95rem;">
                                ${exp.desc || 'Responsibilities and achievements...'}
                            </p>
                        </div>
                    `).join('')}
                </div>
            ` : ''}
            
            <!-- Education -->
            ${hasContent(data.education) ? `
                <div style="margin-bottom: ${style.spacing};">
                    <h2 style="
                        color: ${style.accentColor};
                        font-size: 1.2rem;
                        border-bottom: 2px solid ${style.accentColor};
                        padding-bottom: 0.3rem;
                        margin-bottom: 0.8rem;
                        font-weight: 600;
                    ">
                        EDUCATION
                    </h2>
                    ${data.education.map(edu => `
                        <div style="margin-bottom: 1rem;">
                            <div style="display: flex; justify-content: space-between; margin-bottom: 0.3rem;">
                                <strong style="font-size: 1.1rem;">${edu.school || 'University'}</strong>
                                <span style="color: ${colors.light}; font-size: 0.9rem;">
                                    ${edu.year || 'Year'}
                                </span>
                            </div>
                            <div style="margin-bottom: 0.3rem; font-size: 1rem;">
                                ${edu.degree || 'Degree'} ${edu.field ? 'in ' + edu.field : ''}
                            </div>
                            ${edu.desc ? `<div style="font-size: 0.95rem; color: ${colors.light};">${edu.desc}</div>` : ''}
                        </div>
                    `).join('')}
                </div>
            ` : ''}
            
            <!-- Skills -->
            ${hasContent(data.skills) ? `
                <div style="margin-bottom: ${style.spacing};">
                    <h2 style="
                        color: ${style.accentColor};
                        font-size: 1.2rem;
                        border-bottom: 2px solid ${style.accentColor};
                        padding-bottom: 0.3rem;
                        margin-bottom: 0.8rem;
                        font-weight: 600;
                    ">
                        SKILLS
                    </h2>
                    <div style="display: flex; flex-wrap: wrap; gap: 1rem;">
                        ${data.skills.technical ? `
                            <div>
                                <strong style="display: block; margin-bottom: 0.3rem;">Technical:</strong>
                                <div style="font-size: 0.95rem;">${data.skills.technical}</div>
                            </div>
                        ` : ''}
                        ${data.skills.soft ? `
                            <div>
                                <strong style="display: block; margin-bottom: 0.3rem;">Soft Skills:</strong>
                                <div style="font-size: 0.95rem;">${data.skills.soft}</div>
                            </div>
                        ` : ''}
                        ${data.skills.tools ? `
                            <div>
                                <strong style="display: block; margin-bottom: 0.3rem;">Tools:</strong>
                                <div style="font-size: 0.95rem;">${data.skills.tools}</div>
                            </div>
                        ` : ''}
                    </div>
                </div>
            ` : ''}

            <!-- Additional Information -->
            ${extraInfoSections.length ? `
                <div style="margin-bottom: ${style.spacing};">
                    <h2 style="
                        color: ${style.accentColor};
                        font-size: 1.2rem;
                        border-bottom: 2px solid ${style.accentColor};
                        padding-bottom: 0.3rem;
                        margin-bottom: 0.8rem;
                        font-weight: 600;
                    ">
                        ADDITIONAL INFORMATION
                    </h2>
                    ${extraInfoSections.map(item => `
                        <div style="margin-bottom: 0.8rem;">
                            <div style="font-weight: 600; margin-bottom: 0.2rem;">${item.title || item.category || 'Additional Information'}</div>
                            ${item.category ? `<div style="color: ${colors.light}; font-size: 0.85rem; margin-bottom: 0.2rem;">${item.category}</div>` : ''}
                            ${item.desc ? `<div style="font-size: 0.95rem; white-space: pre-line;">${item.desc}</div>` : ''}
                        </div>
                    `).join('')}
                </div>
            ` : ''}
            
            <!-- Certifications -->
            ${hasContent(data.certifications) ? `
                <div style="margin-bottom: ${style.spacing};">
                    <h2 style="
                        color: ${style.accentColor};
                        font-size: 1.2rem;
                        border-bottom: 2px solid ${style.accentColor};
                        padding-bottom: 0.3rem;
                        margin-bottom: 0.8rem;
                        font-weight: 600;
                    ">
                        CERTIFICATIONS
                    </h2>
                    ${data.certifications.map(cert => `
                        <div style="margin-bottom: 0.8rem;">
                            <div style="font-weight: 600; margin-bottom: 0.2rem;">
                                ${cert.name || 'Certification Name'}
                            </div>
                            <div style="color: ${colors.light}; font-size: 0.9rem;">
                                ${cert.org || 'Issuing Organization'} • ${cert.date || 'Date'}
                                ${cert.id ? ` • ID: ${cert.id}` : ''}
                            </div>
                        </div>
                    `).join('')}
                </div>
            ` : ''}
            
            <!-- Projects -->
            ${hasContent(data.projects) ? `
                <div>
                    <h2 style="
                        color: ${style.accentColor};
                        font-size: 1.2rem;
                        border-bottom: 2px solid ${style.accentColor};
                        padding-bottom: 0.3rem;
                        margin-bottom: 0.8rem;
                        font-weight: 600;
                    ">
                        PROJECTS
                    </h2>
                    ${data.projects.map(proj => `
                        <div style="margin-bottom: 1rem;">
                            <div style="font-weight: 600; margin-bottom: 0.3rem;">
                                ${proj.name || 'Project Name'}
                            </div>
                            ${proj.tech ? `
                                <div style="color: ${colors.primary}; font-size: 0.9rem; margin-bottom: 0.3rem;">
                                    Technologies: ${proj.tech}
                                </div>
                            ` : ''}
                            <div style="font-size: 0.95rem;">
                                ${proj.desc || 'Project description...'}
                            </div>
                        </div>
                    `).join('')}
                </div>
            ` : ''}
        </div>
    `;
}

// ---------- DATA MANAGEMENT ----------
function gatherResumeData() {
    return {
        personal: {
            fullName: getValue('fullName'),
            jobTitle: getValue('jobTitle'),
            email: getValue('email'),
            phone: getValue('phone'),
            location: getValue('location'),
            summary: getValue('summary'),
            linkedin: getValue('linkedin'),
            github: getValue('github'),
            portfolio: getValue('portfolio')
        },
        education: Array.from(document.querySelectorAll('#educationList .entry-card')).map(card => ({
            school: card.querySelector('.edu-school')?.value || '',
            degree: card.querySelector('.edu-degree')?.value || '',
            field: card.querySelector('.edu-field')?.value || '',
            year: card.querySelector('.edu-year')?.value || '',
            desc: card.querySelector('.edu-desc')?.value || ''
        })),
        experience: Array.from(document.querySelectorAll('#experienceList .entry-card')).map(card => ({
            company: card.querySelector('.exp-company')?.value || '',
            position: card.querySelector('.exp-position')?.value || '',
            start: card.querySelector('.exp-start')?.value || '',
            end: card.querySelector('.exp-end')?.value || '',
            desc: card.querySelector('.exp-desc')?.value || ''
        })),
        projects: Array.from(document.querySelectorAll('#projectsList .entry-card')).map(card => ({
            name: card.querySelector('.proj-name')?.value || '',
            tech: card.querySelector('.proj-tech')?.value || '',
            desc: card.querySelector('.proj-desc')?.value || ''
        })),
        skills: {
            technical: getValue('technicalSkills'),
            soft: getValue('softSkills'),
            tools: getValue('tools')
        },
        extraInfo: Array.from(document.querySelectorAll('#extraInfoList .entry-card')).map(card => ({
            title: card.querySelector('.extra-title')?.value || '',
            category: card.querySelector('.extra-category')?.value || '',
            desc: card.querySelector('.extra-desc')?.value || ''
        })),
        certifications: Array.from(document.querySelectorAll('#certificationsList .entry-card')).map(card => ({
            name: card.querySelector('.cert-name')?.value || '',
            org: card.querySelector('.cert-org')?.value || '',
            date: card.querySelector('.cert-date')?.value || '',
            id: card.querySelector('.cert-id')?.value || ''
        }))
    };
}

function getValue(id) {
    const element = document.getElementById(id);
    return element ? element.value : '';
}

function saveToLocalStorage() {
    const data = gatherResumeData();
    localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
    
}

// Restore saved resume data, including dynamic entries.
function loadFromLocalStorage() {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (!saved) return;
    
    try {
        const data = JSON.parse(saved);
        importResumeData(data); // Reusing the import logic
    } catch (e) {
        console.error('Error loading saved data:', e);
    }
}

function setValue(id, value) {
    const element = document.getElementById(id);
    if (!element || value === undefined) return;

    // 🟢 Security Check: File input par kabhi value string set mat karo
    if (element.type === 'file') {
        return;
    }

    element.value = value;
}

// ---------- AI INTEGRATION ----------
async function generateAISummary() {
    if (isSummaryGenerating) return;

    const fullName = getValue('fullName');
    const jobTitle = getValue('jobTitle');
    const skeleton = document.getElementById('summarySkeleton');
    const textarea = document.getElementById('summary');

    if (!fullName || !jobTitle) {
        showToast('Please enter your name and job title first', 'error');
        return;
    }

    isSummaryGenerating = true;
    const summaryBtn = document.getElementById('generateSummaryBtn');
    const originalButtonHtml = summaryBtn?.innerHTML;
    if (summaryBtn) {
        summaryBtn.disabled = true;
        summaryBtn.innerHTML = '<i class="fas fa-spinner fa-spin mr-2"></i>Generating...';
    }

    // Show Skeleton & Hide Text
    skeleton.style.display = 'flex';
    textarea.style.color = 'transparent';

    try {
        const response = await fetch(`${BACKEND_API_URL}/api/ai/summary`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                full_name: fullName,
                job_title: jobTitle,
                technical_skills: getValue('technicalSkills')
            })
        });
        
        const data = await response.json();
        if (data.summary) {
            setValue('summary', data.summary);
        }
    } catch (error) {
        console.error('AI Error:', error);
        showToast('Failed to generate AI summary', 'error');
    } finally {
        // Hide Skeleton & Show Text
        skeleton.style.display = 'none';
        textarea.style.color = '';
        saveToLocalStorage();
        updatePreview();
        isSummaryGenerating = false;
        if (summaryBtn) {
            summaryBtn.disabled = false;
            summaryBtn.innerHTML = originalButtonHtml;
        }
    }
}

const aiDescriptionRequests = new WeakSet();
async function generateAIDescription(button, type) {
    const entry = button.closest('.entry-card');
    if (!entry || aiDescriptionRequests.has(button)) return;

    aiDescriptionRequests.add(button);
    const originalButtonHtml = button.innerHTML;
    button.disabled = true;
    button.innerHTML = '<i class="fas fa-spinner fa-spin mr-1"></i>Generating...';
    
    showLoader();
    
    try {
        let content = {};
        let prompt = '';
        
        if (type === 'experience') {
            content = {
                position: entry.querySelector('.exp-position')?.value || '',
                company: entry.querySelector('.exp-company')?.value || ''
            };
            prompt = `Generate a professional work experience description for a ${content.position} at ${content.company}`;
        } else if (type === 'project') {
            content = {
                name: entry.querySelector('.proj-name')?.value || ''
            };
            prompt = `Generate a professional project description for "${content.name}"`;
        }
        
        const response = await fetch(`${BACKEND_API_URL}/api/ai/description`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                section_type: type,
                content: content
            })
        });
        
        const data = await response.json();
        
        if (data.description) {
            const textarea = type === 'experience' 
                ? entry.querySelector('.exp-desc')
                : entry.querySelector('.proj-desc');
            
            if (textarea) {
                textarea.value = data.description;
                saveToLocalStorage();
                updatePreview();
                showToast('AI description generated!');
            }
        }
    } catch (error) {
        console.error('AI Description Error:', error);
        showToast('Using fallback description', 'error');
    } finally {
        hideLoader();
        aiDescriptionRequests.delete(button);
        button.disabled = false;
        button.innerHTML = originalButtonHtml;
    }
}

function importJSON(event) {
    const file = event.target.files[0];
    if (!file) return;
    
    const reader = new FileReader();
    reader.onload = function(e) {
        try {
            const data = JSON.parse(e.target.result);
            // Clear existing dynamic entries first
            clearDynamicEntries();
            
            // Import data
            importResumeData(data);
            showToast('Resume imported successfully!');
        } catch (error) {
            console.error('JSON Import Error:', error);
            showToast('Invalid JSON file', 'error');
        }
    };
    reader.readAsText(file);
    
    // Reset file input
    event.target.value = '';
}

function importResumeData(data) {
    if (!data) return;

    isBatchUpdating = true;
    try {
        // Clear existing dynamic entries first
        clearDynamicEntries();

        // 1. Restore personal info (excluding file input)
        if (data.personal) {
            Object.keys(data.personal).forEach(key => {
                if (key !== 'profilePhoto') {
                    setValue(key, data.personal[key]);
                }
            });

            // 🟢 Photo ko preview tags me safe tarike se lagao
            const photoUrl = data.personal.profilePhoto || data.extracted_photo;
            if (photoUrl) {
                const formImg = document.getElementById('profilePhotoPreview');
                const templateImg = document.getElementById('preview-image');

                if (formImg) {
                    formImg.src = photoUrl;
                }
                if (templateImg) {
                    templateImg.src = photoUrl;
                    templateImg.style.display = 'block';
                    if (templateImg.parentElement) {
                        templateImg.parentElement.style.display = 'block';
                    }
                }
            }
        }
        
        // 2. Restore skills
        if (data.skills) {
            setValue('technicalSkills', data.skills.technical);
            setValue('softSkills', data.skills.soft);
            setValue('tools', data.skills.tools);
        }

        // 3. Restore Extra Info
        if (data.extraInfo) data.extraInfo.forEach(extra => {
            addExtraInfoEntry();
            const lastEntry = document.querySelector('#extraInfoList .entry-card:last-child');
            if(lastEntry) {
                lastEntry.querySelector('.extra-title').value = extra.title || '';
                lastEntry.querySelector('.extra-category').value = extra.category || '';
                lastEntry.querySelector('.extra-desc').value = extra.desc || '';
            }
        });

        // 4. Restore Education
        if (data.education) data.education.forEach(edu => {
            addEducationEntry();
            const lastEntry = document.querySelector('#educationList .entry-card:last-child');
            if(lastEntry) {
                lastEntry.querySelector('.edu-school').value = edu.school || '';
                lastEntry.querySelector('.edu-degree').value = edu.degree || '';
                lastEntry.querySelector('.edu-field').value = edu.field || '';
                lastEntry.querySelector('.edu-year').value = edu.year || '';
                lastEntry.querySelector('.edu-desc').value = edu.desc || '';
            }
        });

        // 5. Restore Experience
        if (data.experience) data.experience.forEach(exp => {
            addExperienceEntry();
            const lastEntry = document.querySelector('#experienceList .entry-card:last-child');
            if(lastEntry) {
                lastEntry.querySelector('.exp-company').value = exp.company || '';
                lastEntry.querySelector('.exp-position').value = exp.position || '';
                lastEntry.querySelector('.exp-start').value = exp.start || '';
                lastEntry.querySelector('.exp-end').value = exp.end || '';
                lastEntry.querySelector('.exp-desc').value = exp.desc || '';
            }
        });

        // 6. Restore Projects
        if (data.projects) data.projects.forEach(proj => {
            addProjectEntry();
            const lastEntry = document.querySelector('#projectsList .entry-card:last-child');
            if(lastEntry) {
                lastEntry.querySelector('.proj-name').value = proj.name || '';
                lastEntry.querySelector('.proj-tech').value = proj.tech || '';
                lastEntry.querySelector('.proj-desc').value = proj.desc || '';
            }
        });

        // 7. Restore Certifications
        if (data.certifications) data.certifications.forEach(cert => {
            addCertificationEntry();
            const lastEntry = document.querySelector('#certificationsList .entry-card:last-child');
            if(lastEntry) {
                lastEntry.querySelector('.cert-name').value = cert.name || '';
                lastEntry.querySelector('.cert-org').value = cert.org || '';
                lastEntry.querySelector('.cert-date').value = cert.date || '';
                lastEntry.querySelector('.cert-id').value = cert.id || '';
            }
        });
        
    } finally {
        isBatchUpdating = false;
        saveToLocalStorage();
        updatePreview();
    }
}

function clearDynamicEntries() {
    // Clear all dynamic entry containers
    ['educationList', 'experienceList', 'projectsList', 'extraInfoList', 'certificationsList'].forEach(id => {
        const container = document.getElementById(id);
        if (container) container.innerHTML = '';
    });
}

// ---------- MODAL FUNCTIONS ----------
function openPDFPreview() {
    const modal = document.getElementById('pdfPreviewModal');
    if (modal) {
        modal.classList.remove('hidden');
        document.body.style.overflow = 'hidden';
        
        // Update PDF preview content using JSON template renderer
        const pdfPreview = document.getElementById('pdfPreview');
        if (pdfPreview) {
            const activeTpl = normalizeTemplateId(
                (typeof window.getCurrentTemplateId === 'function' ? window.getCurrentTemplateId() : null)
                || document.getElementById('templateSelector')?.value
                || document.body.getAttribute('data-template')
                || 'default'
            );
            if (window.ATS && typeof window.ATS.renderResume === 'function') {
                renderPaperIntoContainer(pdfPreview, activeTpl);
            } else {
                const data = gatherResumeData();
                pdfPreview.innerHTML = generateResumeHTML(data, activeTpl, false);
            }
        }
    }
}

function closePDFPreview() {
    const modal = document.getElementById('pdfPreviewModal');
    if (modal) {
        modal.classList.add('hidden');
        document.body.style.overflow = '';
    }
}

// ---------- UTILITY FUNCTIONS ----------
function showToast(message, type = 'success') {
    const toast = document.getElementById('toast');
    const toastMessage = document.getElementById('toastMessage');
    
    if (!toast || !toastMessage) return;
    
    toastMessage.textContent = message;
    
    // --- FIX START: Changed 'bottom-6' to 'bottom-24 md:bottom-6' ---
    let baseClasses = 'fixed bottom-24 md:bottom-6 right-6 text-white px-6 py-4 rounded-xl shadow-xl transform translate-x-full transition-transform duration-500 z-[110]';
    // --- FIX END ---

    // Add type-specific colors
    if (type === 'success') {
        toast.className = `${baseClasses} bg-gradient-to-r from-green-500 to-emerald-600`;
    } else if (type === 'error') {
        toast.className = `${baseClasses} bg-gradient-to-r from-red-500 to-pink-600`;
    } else if (type === 'info') {
        toast.className = `${baseClasses} bg-gradient-to-r from-blue-500 to-cyan-600`;
    } else if (type === 'warning') {
        toast.className = `${baseClasses} bg-gradient-to-r from-yellow-500 to-orange-600`;
    }
    
    // Show toast
    setTimeout(() => {
        toast.classList.remove('translate-x-full');
    }, 10);
    
    // Hide after 3 seconds
    setTimeout(() => {
        toast.classList.add('translate-x-full');
    }, 3000);
}

function showLoader() {
    const loader = document.getElementById('globalLoader');
    if (loader) loader.classList.remove('hidden');
}

function hideLoader() {
    const loader = document.getElementById('globalLoader');
    if (loader) loader.classList.add('hidden');
}

// ---------- EVENT LISTENERS INITIALIZATION ----------
function initEventListeners() {
    console.log("Initializing Event Listeners...");

    // 1. Navigation (Next/Prev)
    document.getElementById('nextStepBtn')?.addEventListener('click', window.nextStep);
    document.getElementById('prevStepBtn')?.addEventListener('click', window.prevStep);

    // 2. Sidebar Steps
    document.querySelectorAll('.step-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const step = btn.dataset.step;
            const index = (typeof STEPS !== 'undefined') ? STEPS.indexOf(step) : -1;
            if (index !== -1) {
                currentStepIndex = index;
                updateUI();
            }
        });
    });

    // 3. Form Inputs (Real-time Instant Preview across ALL fields)
    const form = document.querySelector('.editor-panel') || document.body;
    if (form && form.dataset.previewBound !== 'true') {
        form.dataset.previewBound = 'true';

        // Har type hone wale input par instantly updatePreview chalega
        form.addEventListener('input', (e) => {
            if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) {
                if (typeof persistAndRefresh === 'function') {
                    persistAndRefresh();   // one render after a 120 ms pause (was: instant render + debounced render)
                }
            }
        });

        // Dropdowns, selects aur checkboxes ke change par
        form.addEventListener('change', (e) => {
            if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) {
                if (typeof persistAndRefresh === 'function') {
                    persistAndRefresh();   // one render after a 120 ms pause (was: instant render + debounced render)
                }
            }
        });
    }

    // 4. Add Entry Buttons (Dynamic Card Creation + Instant Preview Sync)
    const bindAddBtn = (id, func) => {
        const btn = document.getElementById(id);
        if (btn && btn.dataset.builderBound !== 'true') {
            btn.dataset.builderBound = 'true';
            btn.addEventListener('click', (event) => {
                event.preventDefault();
                func();
                setTimeout(() => {
                    if (typeof updatePreview === 'function') updatePreview();
                }, 50);
            });
        }
    };

    bindAddBtn('addEducationBtn', () => typeof addEducationEntry === 'function' && addEducationEntry());
    bindAddBtn('addExperienceBtn', () => typeof addExperienceEntry === 'function' && addExperienceEntry());
    bindAddBtn('addProjectBtn', () => typeof addProjectEntry === 'function' && addProjectEntry());
    bindAddBtn('addExtraInfoBtn', () => typeof addExtraInfoEntry === 'function' && addExtraInfoEntry());
    bindAddBtn('addCertificationBtn', () => typeof addCertificationEntry === 'function' && addCertificationEntry());

    // 5. Save Resume Buttons
    ['saveResumeBtn', 'saveResumeFinalBtn'].forEach(id => {
        const saveBtn = document.getElementById(id);
        if (saveBtn && saveBtn.dataset.builderBound !== 'true') {
            saveBtn.dataset.builderBound = 'true';
            saveBtn.addEventListener('click', (event) => {
                event.preventDefault();
                if (typeof saveResume === 'function') saveResume(saveBtn);
            });
        }
    });

    // 6. Download Buttons (Anti-Double Click)
    const setupDownloadButton = (id, actionFunction) => {
        const oldBtn = document.getElementById(id);
        if (oldBtn) {
            const newBtn = oldBtn.cloneNode(true);
            newBtn.removeAttribute('onclick');
            oldBtn.parentNode.replaceChild(newBtn, oldBtn);

            newBtn.addEventListener('click', (e) => {
                e.preventDefault();
                
                newBtn.disabled = true;
                const originalHtml = newBtn.innerHTML;
                newBtn.innerHTML = '<i class="fas fa-spinner fa-spin mr-1"></i> Processing...';

                if (typeof actionFunction === 'function') {
                    actionFunction();
                } else {
                    alert("Download function is still loading. Please try again.");
                }

                setTimeout(() => {
                    newBtn.disabled = false;
                    newBtn.innerHTML = originalHtml;
                }, 3000);
            });
        }
    };

    setupDownloadButton('downloadPdfBtn', () => window.downloadPDF && window.downloadPDF());
    setupDownloadButton('downloadWordBtn', () => window.downloadWord && window.downloadWord());
    setupDownloadButton('downloadPdfFinalBtn', () => window.downloadPDF && window.downloadPDF());
    setupDownloadButton('downloadDocxFinalBtn', () => window.downloadWord && window.downloadWord());

    // 7. Photo Upload Handler
    const photoInput = document.getElementById('profilePhoto') || document.getElementById('profilePhotoInput');
    if (photoInput && typeof handlePhotoUpload === 'function') {
        photoInput.addEventListener('change', handlePhotoUpload);
    }

    // 8. Template Selector with Permission Check
    const templateSelector = document.getElementById('templateSelector');
    if (templateSelector) {
        templateSelector.addEventListener('change', (e) => {
            const newTemplate = e.target.value;
            
            if (typeof checkAndLockTemplate === 'function') {
                const isAllowed = checkAndLockTemplate(newTemplate);
                if (!isAllowed) return;
            }

            console.log("Template Changed to:", newTemplate);
            document.body.setAttribute('data-template', newTemplate);
            if (typeof loadTemplate === 'function') {
                loadTemplate(newTemplate);
            }
        });
    }

    // 9. AI Buttons Handler
    const summaryBtn = document.getElementById('generateSummaryBtn');
    if (summaryBtn) {
        summaryBtn.addEventListener('click', function(e) {
            e.preventDefault();
            console.log("Generating AI Summary...");
            if (typeof generateAISummary === 'function') {
                generateAISummary();
            } else {
                alert("Error: AI function not loaded.");
            }
        });
    }
}


// Function to validate inputs in real-time
function initLiveValidation() {
    const inputs = document.querySelectorAll('.form-input');
    
    inputs.forEach(input => {
        input.addEventListener('blur', function() {
            if (this.type === 'email') {
                const re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
                if (re.test(this.value)) {
                    this.classList.add('valid');
                    this.classList.remove('invalid');
                } else if (this.value !== "") {
                    this.classList.add('invalid');
                    this.classList.remove('valid');
                }
            } else if (this.value.trim().length > 2) {
                // General text validation (min 3 chars)
                this.classList.add('valid');
            } else {
                this.classList.remove('valid', 'invalid');
            }
        });
    });
}


// Function to initialize drag and drop for a specific container (FIXED VERSION)
function initDragAndDrop(containerId) {
    const container = document.getElementById(containerId);
    if (!container) return;

    container.addEventListener('dragstart', e => {
        // FIX 1: Use closest() taaki agar card ke andar kisi text/icon ko drag karein to bhi main card select ho
        const card = e.target.closest('.entry-card');
        if (card) {
            card.classList.add('dragging');
        }
    });

    container.addEventListener('dragend', e => {
        const card = e.target.closest('.entry-card');
        if (card) {
            card.classList.remove('dragging');
            // Reorder hone ke baad data save aur preview update karein
            saveToLocalStorage();
            updatePreview();
        }
        // Safety cleanup: Ensure class is removed from everything
        document.querySelectorAll('.dragging').forEach(el => el.classList.remove('dragging'));
    });

    container.addEventListener('dragover', e => {
        e.preventDefault();
        
        // FIX 2: Safety Check - Pehle check karo ki dragging element exist karta hai ya nahi
        const draggable = document.querySelector('.dragging');
        if (!draggable) return; // Agar null hai to yahi ruk jao (Crash se bachayega)

        const afterElement = getDragAfterElement(container, e.clientY);
        
        if (afterElement == null) {
            container.appendChild(draggable);
        } else {
            container.insertBefore(draggable, afterElement);
        }
    });
}

// Helper function to find the element position
function getDragAfterElement(container, y) {
    const draggableElements = [...container.querySelectorAll('.entry-card:not(.dragging)')];

    return draggableElements.reduce((closest, child) => {
        const box = child.getBoundingClientRect();
        const offset = y - box.top - box.height / 2;
        if (offset < 0 && offset > closest.offset) {
            return { offset: offset, element: child };
        } else {
            return closest;
        }
    }, { offset: Number.NEGATIVE_INFINITY }).element;
}

// ---------- GLOBAL EXPORTS ----------
// Make functions available globally
window.nextStep = nextStep;
window.prevStep = prevStep;
window.addEducationEntry = addEducationEntry;
window.addExperienceEntry = addExperienceEntry;
window.addProjectEntry = addProjectEntry;
window.addCertificationEntry = addCertificationEntry;
window.removeEntry = removeEntry;
window.generateAIDescription = generateAIDescription;
window.exportJSON = exportJSON;
window.importJSON = importJSON;
window.openPDFPreview = openPDFPreview;
window.closePDFPreview = closePDFPreview;
/* builder.js के सबसे नीचे (Bottom) यह पेस्ट करें */



// ==========================================
// MOBILE BOTTOM NAV LOGIC (Universal)
// ==========================================

document.addEventListener('DOMContentLoaded', () => {
    
    // 1. Highlight Active Tab based on URL
    const currentPath = window.location.pathname;
    const bottomLinks = document.querySelectorAll('.bottom-nav-item');
    
    bottomLinks.forEach(link => {
        // Check if link's href matches current path
        // (link.getAttribute('href') checks the relative path like '/builder')
        if (link.getAttribute('href') === currentPath) {
            link.classList.add('active');
            link.classList.remove('text-gray-400');
        }
    });

    // 2. Bottom bar theme button: handled by static/js/navbar.js

});

// builder.js -> End mein check karo

// builder.js -> loadTemplate (Cache Buster Fix)

async function loadTemplate(templateId) {
    const normalizedId = normalizeTemplateId(templateId);
    window.currentTemplate = normalizedId;
    document.body.setAttribute('data-template', normalizedId);

    const selector = document.getElementById('templateSelector');
    if (selector && selector.value !== normalizedId) {
        selector.value = normalizedId;
    }

    const previewArea = document.getElementById('template-render-area');
    if (previewArea) {
        previewArea.dataset.template = normalizedId;
        previewArea.style.opacity = '0.5';
    }

    try {
        console.log(`🔄 Loading JSON Template: ${normalizedId}`);

        if (window.ATS && (!Array.isArray(window.ATS.TEMPLATES) || !window.ATS.TEMPLATES.length)) {
            const response = await fetch(`/template/${normalizedId}?format=json`);
            if (response.ok) {
                const spec = await response.json();
                window.ATS.TEMPLATES = [spec];
            }
        }

        if (typeof updatePreview === 'function') updatePreview();
        if (previewArea) previewArea.style.opacity = '1';
    } catch (error) {
        console.error("Template Error:", error);
        if (previewArea) {
            previewArea.innerHTML = `<div class="text-red-500 p-10">
                <h3>Error Loading Template</h3>
                <p>Could not load JSON spec for <b>${normalizedId}</b>.</p>
            </div>`;
            previewArea.style.opacity = '1';
        }
    }
}

function setupEventListeners() {
    const inputs = document.querySelectorAll('input, textarea');
    inputs.forEach(input => {
        input.addEventListener('input', persistAndRefresh);
    });
}

// Helper to add more experience (DOM only)
function addExperienceField() {
    const container = document.getElementById('experienceFields');
    const newField = container.firstElementChild.cloneNode(true);
    // Clear values
    newField.querySelectorAll('input, textarea').forEach(i => i.value = '');
    container.appendChild(newField);
    
    // Re-attach listeners
    setupEventListeners();
}

// ========== PHOTO UPLOAD HANDLER ==========
function handlePhotoUpload(event) {
    const file = event.target.files[0];
    if (!file) return;

    // File reader banate hain image ko padhne ke liye
    const reader = new FileReader();

    reader.onload = function(e) {
        const imageDataUrl = e.target.result; // Base64 image data

        // 1. Form ke andar wale chote preview ko update karo
        const formPreview = document.getElementById('photoPreview');
        if (formPreview) {
            formPreview.src = imageDataUrl;
        }

        // 2. Template (Right Side) wale main image ko update karo
        const templateImage = document.getElementById('preview-image');
        if (templateImage) {
            templateImage.src = imageDataUrl;
            // Optional: Agar koi placeholder class hai to hata sakte hain
            // templateImage.classList.remove('hidden'); 
        }
    };

    // Image ko Data URL ki tarah padho
    reader.readAsDataURL(file);
}

// ========== PHOTO UPLOAD LOGIC (Fixed for your ID) ==========

function handlePhotoUpload(event) {
    const file = event.target.files[0];
    if (!file) return;

    const reader = new FileReader();

    reader.onload = function(e) {
        const imageDataUrl = e.target.result;
        window.currentProfilePhoto = imageDataUrl;

        // 1. Update Form Preview (Left Side)
        const formImg = document.getElementById('profilePhotoPreview');
        if (formImg) {
            formImg.src = imageDataUrl;
        }

        // 2. Re-render JSON Preview (Right Side)
        if (typeof updatePreview === 'function') updatePreview();
    };

    reader.readAsDataURL(file);
}

// ========== ADD THIS FUNCTION TO builder.js (End of file) ==========

function exportJSON() {
    // Data gather karo (jo function already builder.js me hai)
    const data = gatherResumeData(); 
    const jsonString = JSON.stringify(data, null, 2);
    const blob = new Blob([jsonString], { type: 'application/json' });
    const url = window.URL.createObjectURL(blob);
    
    const a = document.createElement('a');
    a.href = url;
    a.download = `${data.personal.fullName || 'resume'}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    window.URL.revokeObjectURL(url);
    
    // Toast notification agar function available hai
    if (typeof showToast === 'function') {
        showToast('Resume exported as JSON');
    } else {
        alert('Resume exported as JSON');
    }
}

// Mobile Menu Toggle Fix (Agar mobile menu nahi khul raha)
document.addEventListener('click', function(e) {
    const mobileMenuBtn = document.getElementById('mobileMenuBtn');
    const mobileMenu = document.getElementById('mobileMenu');
    
    if (mobileMenuBtn && mobileMenuBtn.contains(e.target)) {
        mobileMenu.classList.toggle('hidden');
    }
});

// --- FIX: Make functions global for inline HTML handlers ---
window.updatePreview = updatePreview;
window.saveToLocalStorage = saveToLocalStorage;
window.handlePhotoUpload = handlePhotoUpload; // Photo upload fix

// builder.js - Connector
// PDF export & download count tracking are handled solely by /api/export/pdf inside pdf.js (downloadPDF)
// so we never double-count downloads from the client.
window.exportResumePDF = function() {
    if (typeof window.downloadPDF === 'function') {
        window.downloadPDF();
    } else {
        alert("Wait... pdf.js is loading.");
    }
};

async function generateWithAI() {
    const btn = document.getElementById('generateCoverLetterBtn');
    
    // ... (Loading state code) ...
    btn.innerText = "Checking Credits...";

    try {
        const response = await fetch('/api/ai/write-cover-letter', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ job_role: "Developer", company: "Google" }) // Data example
        });

        const data = await response.json();

        if (data.error === 'NO_CREDITS') {
            // 🛑 Credits Khatam! Upgrade Modal Dikhao
            showUpgradeModal();
            return; 
        }

        if (data.success) {
            // Success! Text area mein content dalo
            document.getElementById('coverLetterOutput').value = data.content;
            
            // Credits Update karo UI par (Agar Dashboard par count dikha rahe ho)
            updateCreditDisplay(data.credits_left);
            
            alert(`Generated! Credits Left: ${data.credits_left}`);
        }

    } catch (error) {
        console.error(error);
        alert("Something went wrong!");
    } finally {
        btn.innerText = "Generate with AI"; // Reset Button
    }
}

// UI Function: Credits Update karne ke liye
function updateCreditDisplay(count) {
    const creditBadges = document.querySelectorAll('.ai-credit-count');
    creditBadges.forEach(el => el.innerText = count);
}

// ==========================================
// 💾 SAVE RESUME FUNCTION (Corrected)
// ==========================================
async function saveResume(clickedButton) {
    const saveBtn = clickedButton || document.getElementById('saveResumeBtn') || document.getElementById('saveResumeFinalBtn');
    const originalText = saveBtn ? saveBtn.innerHTML : 'Save';
    
    // 1. Loading State दिखाएं
    if(saveBtn) {
        saveBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Saving...';
        saveBtn.disabled = true;
    }

    try {
        // 2. Form से डेटा निकालें (ensure करें collectFormData() function मौजूद है)
        const resumeData = collectFormData(); 
        
        const activeTpl = (typeof window.getCurrentTemplateId === 'function' ? window.getCurrentTemplateId() : null)
            || window.currentTemplate
            || document.body.getAttribute('data-template')
            || 'default';

        // 3. Payload तैयार करें
        const payload = {
            data: resumeData,
            template_name: activeTpl,
            resume_id: window.currentResumeId || null // अगर पुराना है तो अपडेट करे
        };

        console.log("Saving Data...", payload);

        // 4. API Call (महत्वपूर्ण: /api/save-resume को कॉल करें)
        const res = await fetch('/api/save-resume', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        const result = await res.json();

        if (result.success) {
            // Success! ID सेव करें ताकि अगली बार नया न बने
            window.currentResumeId = result.resume_id;
            alert("✅ Resume Saved Successfully!");
        } else {
            alert("❌ Save Failed: " + result.message);
        }

    } catch (error) {
        console.error("Save Error:", error);
        alert("System Error: Could not save resume.");
    } finally {
        // बटन वापस ठीक करें
        if(saveBtn) {
            saveBtn.innerHTML = originalText;
            saveBtn.disabled = false;
        }
    }
}

// ==========================================
// 🛠️ DATA COLLECTION LOGIC (इसे saveResume के ऊपर पेस्ट करें)
// ==========================================

function collectFormData() {
    return {
        personal: {
            // Full Name ko First aur Last name me todna
            firstName: document.getElementById('fullName')?.value.split(' ')[0] || '',
            lastName: document.getElementById('fullName')?.value.split(' ').slice(1).join(' ') || '',
            email: document.getElementById('email')?.value || '',
            phone: document.getElementById('phone')?.value || '',
            city: document.getElementById('location')?.value || '',
            jobTitle: document.getElementById('jobTitle')?.value || '',
            summary: document.getElementById('summary')?.value || '',
            links: {
                linkedin: document.getElementById('linkedin')?.value || '',
                github: document.getElementById('github')?.value || '',
                portfolio: document.getElementById('portfolio')?.value || ''
            }
        },
        // Skills Section (Comma separated values ko array banana)
        skills: {
            technical: document.getElementById('technicalSkills')?.value.split(',').map(s => s.trim()).filter(s => s) || [],
            soft: document.getElementById('softSkills')?.value.split(',').map(s => s.trim()).filter(s => s) || [],
            languages: document.getElementById('languages')?.value.split(',').map(s => s.trim()).filter(s => s) || [],
            hobbies: document.getElementById('hobbies')?.value.split(',').map(s => s.trim()).filter(s => s) || []
        },
        // Dynamic Lists (Education, Experience etc ke liye helper function use karenge)
        education: getDynamicData('educationList'),
        experience: getDynamicData('experienceList'),
        projects: getDynamicData('projectsList'),
        certifications: getDynamicData('certificationsList')
    };
}

// Helper Function: Dynamic Lists se data nikalne ke liye
function getDynamicData(containerId) {
    const container = document.getElementById(containerId);
    if (!container) return [];
    
    const items = [];
    // Har item card ke input fields ko scan karo
    container.querySelectorAll('.item-card, .education-item, .experience-item, .project-item').forEach(card => {
        const inputs = card.querySelectorAll('input, textarea, select');
        const itemObj = {};
        
        inputs.forEach(input => {
            if(input.name) {
                itemObj[input.name] = input.value;
            }
        });
        
        // Agar object khali nahi hai to list me add karo
        if(Object.keys(itemObj).length > 0) {
            items.push(itemObj);
        }
    });
    
    return items;
}

// Builder Page par Download Button ka code example:
// fetch('/api/export/pdf', {
//     method: 'POST',
//     headers: { 'Content-Type': 'application/json' },
//     body: JSON.stringify({ 
//         resume_data: yourResumeData,
//         template_name: currentTemplateName // <--- YE BHEJNA ZAROORI HAI (e.g., 'Modern', 'Creative')
//     })
// })
// ==========================================
// 🛡️ STRICT TEMPLATE ACCESS GUARD (
// ==========================================

function showAuthLockToast(title, message) {
    const existing = document.querySelector('.auth-toast');
    if (existing) existing.remove();

    const toast = document.createElement('div');
    const isLight = document.body.classList.contains('light-mode');

    // Screenshot styling classes
    const bgClass = isLight ? "bg-white border-red-300 text-slate-900 shadow-xl" : "bg-[#0b0f19]/90 border-red-500/40 text-white shadow-2xl backdrop-blur-md";
    const textClass = isLight ? "text-slate-600" : "text-gray-400";
    const iconBg = isLight ? "bg-red-100 text-red-600" : "bg-red-500/20 text-red-500";

    toast.className = `auth-toast fixed top-24 right-5 z-[9999] px-6 py-4 rounded-2xl flex items-center gap-4 animate-bounce border ${bgClass} transition-all duration-300`;
    
    toast.innerHTML = `
        <div class="w-11 h-11 rounded-2xl ${iconBg} flex items-center justify-center shrink-0">
            <i class="fas fa-lock text-xl"></i>
        </div>
        <div class="text-left">
            <h4 class="font-bold text-base leading-tight">${title}</h4>
            <p class="text-xs ${textClass} mt-0.5">${message}</p>
        </div>
    `;

    document.body.appendChild(toast);

    setTimeout(() => {
        if (toast) toast.remove();
    }, 3000);
}

// ==========================================
// 🛡️ STRICT TEMPLATE ACCESS GUARD (USING AUTH TOAST)
// ==========================================
async function verifyTemplatePermission(targetTemplate) {
    try {
        const res = await fetch('/api/check-template-access', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ template_name: targetTemplate })
        });
        const data = await res.json();

        if (!data.has_access) {
            // 🛑 Browser Alert Hatakar Screenshot Wala Toast Trigger
            if (data.reason === 'LOGIN_REQUIRED') {
                showAuthLockToast('Access Restricted', 'Please Sign Up to unlock this template.');
                setTimeout(() => {
                    window.location.href = `/login?tab=signup&redirect=/builder?template=${targetTemplate}`;
                }, 2000);
            } else {
                showAuthLockToast('Access Restricted', `"${data.template_name || targetTemplate}" is a Premium Template.`);
                setTimeout(() => {
                    window.location.href = `/templates`;
                }, 2000);
            }
            return false;
        }
        return true;
    } catch (e) {
        console.error("Permission check failed", e);
        return false;
    }
}

window.isCurrentTemplateLocked = false;

// Instant Check and Lock
// builder.js ke andar checkAndLockTemplate function ko update karein:
function checkAndLockTemplate(templateName) {
    const tName = String(templateName || '').toLowerCase();
    const premiumList = window.DYNAMIC_PREMIUM_TEMPLATES || [];
    const unlockedList = window.USER_UNLOCKED || [];
    const isPro = window.IS_PRO_USER || false;

    const isPremiumInDB = premiumList.includes(tName);
    const hasAccess = isPro || unlockedList.includes(tName);

    if (isPremiumInDB && !hasAccess) {
        window.isCurrentTemplateLocked = true;
        
        // 🟢 Template ka naam popup me dynamically show karo
        const nameEl = document.getElementById('lockedTemplateDisplayName');
        if (nameEl) {
            nameEl.textContent = `"${tName.toUpperCase()}"`;
        }
        
        // 🟢 Direct template store link bind karo
        const singleBtn = document.getElementById('unlockSingleTemplateBtn');
        if (singleBtn) {
            singleBtn.href = `/templates?highlight=${encodeURIComponent(tName)}`;
        }
        
        // 🔴 Modal Show Karo
        if (typeof showUpgradeModal === 'function') {
            showUpgradeModal();
        }
        
        // Dropdown ko wapas free 'default' template par reset karo
        const selector = document.getElementById('templateSelector');
        if (selector) selector.value = 'default';
        if (typeof loadTemplate === 'function') loadTemplate('default');
        window.history.replaceState({}, document.title, window.location.pathname);
        return false;
    } else {
        window.isCurrentTemplateLocked = false;
        return true;
    }
}

// URL Param Check on Load
document.addEventListener('DOMContentLoaded', () => {
    const urlParams = new URLSearchParams(window.location.search);
    const reqTemplate = urlParams.get('template');
    if (reqTemplate) {
        checkAndLockTemplate(reqTemplate);
    }
});

// Download Buttons Hard Lock (Instant Block)
document.body.addEventListener('click', function(e) {
    const downloadBtn = e.target.closest('#downloadPdfBtn, #downloadWordBtn, #downloadPdfFinalBtn, #downloadDocxFinalBtn');
    
    if (downloadBtn && window.isCurrentTemplateLocked) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        
        if (typeof showUpgradeModal === 'function') {
            showUpgradeModal();
        } else {
            alert("⚠️ This is a Premium Template. Please upgrade or choose a Free template to download!");
        }
        return false;
    }
}, true);
// the live preview re-renders when the theme changes (navbar.js fires this event)
window.addEventListener('themechange', () => { if (typeof updatePreview === 'function') updatePreview(); });
