// Cloudinary originals can be several MB: ask for a card-sized, auto-format copy instead
function optimizeCloudinary(url, width) {
    const m = String(url).match(/^(https?:\/\/res\.cloudinary\.com\/[^/]+\/image\/upload\/)(v\d+\/.+)$/);
    return m ? m[1] + 'w_' + width + ',c_limit,f_auto,q_auto/' + m[2] : url;
}

// Load a script only when it is needed (cached, resolves when ready)
if (typeof window.loadScriptOnce !== 'function') {
    window._scriptPromises = window._scriptPromises || {};
    window.loadScriptOnce = function (url) {
        if (window._scriptPromises[url]) return window._scriptPromises[url];
        window._scriptPromises[url] = new Promise(function (resolve, reject) {
            const el = document.createElement('script');
            el.src = url; el.async = true;
            el.onload = function () { resolve(); };
            el.onerror = function () { delete window._scriptPromises[url]; reject(new Error('Could not load ' + url)); };
            document.head.appendChild(el);
        });
        return window._scriptPromises[url];
    };
}

// ==========================================
// 🚀 ATS RESUME PRO - TEMPLATES LOGIC (100% FIXED)
// ==========================================

let TEMPLATES = [];
let selectedTemplateForBuy = "";
let CURRENT_CURRENCY = "INR";
try {
    const sc = (localStorage.getItem("ats_currency") || "INR").toUpperCase();
    if (sc === "USD" || sc === "INR") CURRENT_CURRENCY = sc;
} catch (_) {}

function getTemplatePriceForCurrency(t, cur) {
    if (cur === "USD") {
        const u = parseFloat(t && t.price_usd);
        if (u > 0) return Number.isInteger(u) ? u : Number(u.toFixed(2));
        const inr = parseFloat((t && t.price) || 0);
        if (inr <= 0) return 0;
        if (inr <= 49) return 1;
        if (inr <= 99) return 2;
        if (inr <= 199) return 3;
        return Math.max(1, Math.round(inr / 55));
    }
    return parseFloat((t && t.price) || 0);
}

function formatTplPrice(val, cur) {
    const sym = cur === "USD" ? "$" : "₹";
    return sym + (Number.isInteger(val) ? String(val) : Number(val).toFixed(2).replace(/\.00$/, ""));
}

window.setTemplatesCurrency = function (cur) {
    CURRENT_CURRENCY = cur === "USD" ? "USD" : "INR";
    try { localStorage.setItem("ats_currency", CURRENT_CURRENCY); } catch (_) {}
    const inrBtn = document.getElementById("tplCurrInr");
    const usdBtn = document.getElementById("tplCurrUsd");
    if (inrBtn && usdBtn) {
        inrBtn.className = "px-3.5 py-2 rounded-lg text-xs font-bold transition-all " + (CURRENT_CURRENCY === "INR" ? "bg-teal-700 text-white" : "text-slate-600");
        usdBtn.className = "px-3.5 py-2 rounded-lg text-xs font-bold transition-all " + (CURRENT_CURRENCY === "USD" ? "bg-teal-700 text-white" : "text-slate-600");
    }
    if (Array.isArray(TEMPLATES) && TEMPLATES.length > 0) {
        renderTemplatesGrid(TEMPLATES);
    }
};

// 1. Single Unified Initialization & Fetch
document.addEventListener('DOMContentLoaded', async function() {
    console.log('🚀 Template Page Initializing...');

    // Base UI Setup
    initThemeToggle();
    initMobileMenu();
    initCategoryFilters();
    initModals();
    initSearch();
    initBottomNav();

    try {
        window.setTemplatesCurrency(CURRENT_CURRENCY);
        if (Array.isArray(window.__INITIAL_TEMPLATES__) && window.__INITIAL_TEMPLATES__.length > 0) {
            TEMPLATES = window.__INITIAL_TEMPLATES__;
            if (CURRENT_CURRENCY === 'USD') renderTemplatesGrid(TEMPLATES);
        } else {
            const res = await fetch('/api/templates');
            const data = await res.json();
            TEMPLATES = data.templates || [];
            renderTemplatesGrid(TEMPLATES);
        }

        const skeleton = document.getElementById('skeletonLoader');
        const grid = document.getElementById('templatesGrid');

        if (skeleton) skeleton.classList.add('hidden');
        if (grid) {
            grid.classList.remove('hidden');
            grid.style.display = 'grid';
        }

        // Enhancements
        if (typeof colorizeBadges === 'function') colorizeBadges();
        if (typeof addColorSwatches === 'function') addColorSwatches();
        if (typeof addHeartButton === 'function') addHeartButton();
        initAnimations();
        initTouchCardActions();

    } catch (error) {
        console.error("Failed to load templates:", error);
        const skeleton = document.getElementById('skeletonLoader');
        if (skeleton) skeleton.classList.add('hidden');
    }
});

// 2. Render Function (Explicit inline opacity & flex display)
function renderTemplatesGrid(templates) {
    const grid = document.getElementById('templatesGrid');
    if (!grid) return;

    grid.className = "grid grid-cols-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3 sm:gap-6 lg:gap-8 w-full";

    const noResultsHTML = `
    <div id="noResults" class="hidden col-span-full text-center py-20">
        <div class="inline-flex items-center justify-center w-20 h-20 rounded-full bg-gray-800/60 mb-4 border border-gray-700">
            <i class="fas fa-search text-3xl text-gray-500"></i>
        </div>
        <h2 class="text-xl font-bold text-white mb-2">No Templates Found</h2>
        <p class="text-gray-400 text-sm mb-6">Try searching for "Modern", "Executive", or "ATS".</p>
        <button type="button" onclick="resetFilters()" class="px-5 py-2.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl transition-all font-semibold text-sm badge-solid">
            Clear Filters
        </button>
    </div>
    `;

    const cardsHTML = templates.map((t, index) => {
        let buttonHTML = '';
        let badgeHTML = '';
        const customBadgeHTML = t.badge
            ? `<div class="badge-solid absolute top-3 left-3 bg-emerald-600 text-white text-[11px] font-bold px-3 py-1 rounded-full shadow-lg z-10">${String(t.badge).replace(/</g, '&lt;').replace(/>/g, '&gt;')}</div>`
            : '';

        const displayAmt = getTemplatePriceForCurrency(t, CURRENT_CURRENCY);
        const displayAmtStr = formatTplPrice(displayAmt, CURRENT_CURRENCY);

        if (t.is_premium) {
            if (t.user_has_access) {
                badgeHTML = `<div class="absolute top-3 right-3 bg-emerald-100 text-emerald-900 border border-emerald-300 text-[11px] font-bold px-3 py-1 rounded-full shadow-lg z-10"><i class="fas fa-check" aria-hidden="true"></i> Owned</div>`;
            } else {
                badgeHTML = `<div class="absolute top-3 right-3 bg-amber-300 text-gray-900 text-[11px] font-bold px-3 py-1 rounded-full shadow-lg z-10"><i class="fas fa-crown" aria-hidden="true"></i> ${displayAmtStr}</div>`;
            }
        } else {
            badgeHTML = `<div class="badge-solid absolute top-3 right-3 bg-teal-700 text-white text-[11px] font-bold px-3 py-1 rounded-full shadow-lg z-10">Free</div>`;
        }

        if (t.user_has_access) {
            buttonHTML = `
                <a href="/builder?template=${t.name}" 
                   class="px-5 py-2.5 rounded-full font-bold shadow-lg transform hover:scale-105 transition-all flex items-center gap-2 bg-teal-700 text-white hover:bg-teal-800 text-sm badge-solid">
                    <i class="fas fa-pen-fancy" aria-hidden="true"></i> <span>Use Template</span>
                </a>`;
        } else {
            buttonHTML = `
                <button type="button" onclick="window.buySingleTemplate('${t.name}', ${t.price}, this, ${t.price_usd || 0})" 
                        class="px-5 py-2.5 rounded-full font-bold shadow-lg transform hover:scale-105 transition-all flex items-center gap-2 bg-gradient-to-r from-amber-500 to-orange-600 text-white text-sm badge-solid">
                    <i class="fas fa-lock" aria-hidden="true"></i> <span>Unlock ${displayAmtStr}</span>
                </button>`;
        }

        // image_src comes from the server (resized Cloudinary URL, or a thumb .webp URL)
        const imageSrc = t.thumb_src || t.image_src || ((t.image_file && t.image_file.startsWith('http')) 
            ? optimizeCloudinary(t.image_file, 340) 
            : `/static/images/template-previews/${t.image_file || 'default.png'}`);

        const isAboveFold = index < 4;
        const imgAttrs = isAboveFold
            ? (index === 0 ? 'loading="eager" fetchpriority="high"' : 'loading="eager"')
            : 'loading="lazy"';

        return `
        <div class="template-card relative rounded-2xl overflow-hidden group bg-slate-900/80 border border-slate-800 flex flex-col transition-all duration-300 hover:shadow-2xl hover:border-blue-500/50 w-full" data-category="${t.category}" data-badge="${(t.badge || '').replace(/"/g, '&quot;')}" style="display: flex !important; opacity: 1 !important; visibility: visible !important;">
            <div class="relative h-72 overflow-hidden bg-slate-950/60">
                ${customBadgeHTML}
                ${badgeHTML}
                <img src="${imageSrc}" ${imgAttrs} width="340" height="480" decoding="async" 
                     alt="${t.display_name}" 
                     class="w-full h-full object-cover object-top transition-transform duration-500 group-hover:scale-105"
                     onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=\\'http://www.w3.org/2000/svg\\' width=\\'300\\' height=\\'400\\' viewBox=\\'0 0 300 400\\'><rect width=\\'100%\\' height=\\'100%\\' fill=\\'%231e293b\\'/><text x=\\'50%\\' y=\\'50%\\' dominant-baseline=\\'middle\\' text-anchor=\\'middle\\' fill=\\'%2394a3b8\\' font-family=\\'sans-serif\\' font-size=\\'18\\'>${t.display_name}</text></svg>'">
                <div class="template-card-actions absolute inset-0 bg-slate-950/80 opacity-0 group-hover:opacity-100 transition-opacity duration-300 flex flex-col items-center justify-center gap-3 backdrop-blur-sm z-20">
                    <button type="button" onclick="previewTemplate('${t.name}')" 
                            class="preview-template w-11 h-11 bg-white/20 hover:bg-white text-white hover:text-slate-900 rounded-full flex items-center justify-center backdrop-blur-md transition-all transform hover:scale-110"
                            aria-label="Preview ${t.display_name} template" title="Preview Template" data-template="${t.name}">
                        <i class="fas fa-eye text-lg" aria-hidden="true"></i>
                    </button>
                    ${buttonHTML}
                </div>
            </div>
            <div class="p-4 border-t border-slate-800 bg-slate-900/90 z-30">
                <h3 class="font-bold text-base text-white truncate">${t.display_name}</h3>
                <p class="text-xs text-gray-400 mt-1 line-clamp-2">${t.description || 'Professional ATS optimized resume template.'}</p>
            </div>
        </div>
        `;
    }).join('');

    grid.innerHTML = noResultsHTML + cardsHTML;
}

// 3. Search & Filter
function initSearch() {
    const searchInput = document.getElementById('templateSearch');
    if (!searchInput) return;

    searchInput.addEventListener('keyup', (e) => {
        const term = e.target.value.toLowerCase().trim();
        const cards = document.querySelectorAll('.template-card');
        let visibleCount = 0;

        cards.forEach(card => {
            const title = card.querySelector('h3')?.textContent.toLowerCase() || '';
            const category = card.getAttribute('data-category')?.toLowerCase() || '';
            const badgeText = card.getAttribute('data-badge')?.toLowerCase() || '';

            if (title.includes(term) || category.includes(term) || badgeText.includes(term)) {
                card.classList.remove('hidden');
                card.style.display = 'flex';
                visibleCount++;
            } else {
                card.classList.add('hidden');
                card.style.display = 'none';
            }
        });

        const noResults = document.getElementById('noResults');
        if (noResults) {
            if (visibleCount === 0) noResults.classList.remove('hidden');
            else noResults.classList.add('hidden');
        }
    });
}

function initCategoryFilters() {
    const buttons = document.querySelectorAll('.category-btn');
    buttons.forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.preventDefault();
            const category = btn.getAttribute('data-category')?.toLowerCase().trim();

            buttons.forEach(b => {
                b.classList.remove('active', 'bg-gradient-to-r', 'from-blue-500', 'to-purple-600', 'text-white');
                b.classList.add('glass-panel', 'text-gray-300');
            });

            btn.classList.remove('glass-panel', 'text-gray-300');
            btn.classList.add('active', 'bg-gradient-to-r', 'from-blue-500', 'to-purple-600', 'text-white');

            const cards = document.querySelectorAll('.template-card');
            let visibleCount = 0;

            cards.forEach(card => {
                const cardCategory = card.getAttribute('data-category')?.toLowerCase().trim();
                if (category === 'all' || cardCategory === category) {
                    card.classList.remove('hidden');
                    card.style.display = 'flex';
                    visibleCount++;
                } else {
                    card.classList.add('hidden');
                    card.style.display = 'none';
                }
            });

            const noResults = document.getElementById('noResults');
            if (noResults) {
                if (visibleCount === 0) noResults.classList.remove('hidden');
                else noResults.classList.add('hidden');
            }
        });
    });
}

window.resetFilters = function() {
    const searchInput = document.getElementById('templateSearch');
    if (searchInput) {
        searchInput.value = '';
        searchInput.dispatchEvent(new Event('keyup'));
    }
    const allBtn = document.querySelector('[data-category="all"]');
    if (allBtn) allBtn.click();
};

// 4. Razorpay Purchase Logic
window.buySingleTemplate = function(templateName, price, buttonElement, priceUsd) {
    selectedTemplateForBuy = templateName;
    const matched = (TEMPLATES || []).find(function (x) { return x.name === templateName; }) || { price: price, price_usd: priceUsd };
    const basePrice = getTemplatePriceForCurrency(matched, CURRENT_CURRENCY);
    const lifetimePrice = Number((basePrice * 3).toFixed(2));
    const fakeStrikePrice = Number((lifetimePrice * 2).toFixed(2));

    const nameEl = document.getElementById('pricingTemplateName');
    if (nameEl) nameEl.innerText = "Selected Template: " + templateName.toUpperCase() + " (" + CURRENT_CURRENCY + ")";

    if (document.getElementById('singlePriceDisplay')) document.getElementById('singlePriceDisplay').innerText = formatTplPrice(basePrice, CURRENT_CURRENCY);
    if (document.getElementById('lifetimePriceDisplay')) document.getElementById('lifetimePriceDisplay').innerText = formatTplPrice(lifetimePrice, CURRENT_CURRENCY);
    if (document.getElementById('lifetimeStrikePrice')) document.getElementById('lifetimeStrikePrice').innerText = formatTplPrice(fakeStrikePrice, CURRENT_CURRENCY);

    document.getElementById('pricingModal')?.classList.remove('hidden');
};

window.initiateTemplateCheckout = async function(planType) {
    document.getElementById('pricingModal')?.classList.add('hidden');
    showLoader();
    const payCurrency = CURRENT_CURRENCY;

    try {
        const res = await fetch('/api/create-template-order', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                template_name: selectedTemplateForBuy,
                plan_type: planType,
                currency: payCurrency
            })
        });

        const orderData = await res.json();
        if (!orderData.success) {
            hideLoader();
            alert("Error: " + (orderData.error || orderData.message));
            return;
        }

        if (orderData.demo) {
            const verifyRes = await fetch('/api/verify-template-payment', {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    demo: true,
                    razorpay_order_id: orderData.order_id,
                    razorpay_payment_id: 'demo_pay_' + Date.now(),
                    template_name: selectedTemplateForBuy,
                    currency: orderData.currency || payCurrency,
                    plan_type: planType
                })
            });
            const verifyData = await verifyRes.json();
            hideLoader();
            if (verifyRes.ok && verifyData.success) {
                alert("✅ " + (verifyData.message || "Demo Template Unlocked!"));
                location.reload();
            } else {
                alert("❌ Verification Failed: " + (verifyData.message || 'Demo error'));
            }
            return;
        }

        const options = {
            "key": orderData.key_id,
            "amount": orderData.amount,
            "currency": orderData.currency || payCurrency,
            "name": "ATS Resume Pro",
            "description": planType === 'lifetime' ? "Lifetime Access" : "Single Export",
            "image": "/static/images/favicon.png",
            "order_id": orderData.order_id,
            "handler": async function (response) {
                showLoader();
                try {
                    const verifyRes = await fetch('/api/verify-template-payment', {
                        method: 'POST',
                        credentials: 'same-origin',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            razorpay_order_id: response.razorpay_order_id,
                            razorpay_payment_id: response.razorpay_payment_id,
                            razorpay_signature: response.razorpay_signature,
                            template_name: selectedTemplateForBuy,
                            plan_type: planType
                        })
                    });

                    const verifyData = await verifyRes.json().catch(() => ({}));
                    if (verifyRes.ok && verifyData.success) {
                        window.location.href = verifyData.redirect_url || ('/payment/success?tx=' + encodeURIComponent(response.razorpay_payment_id || ''));
                    } else {
                        hideLoader();
                        alert("❌ Verification Failed: " + (verifyData.message || 'Please check Dashboard > Billing.'));
                    }
                } catch (verifyErr) {
                    hideLoader();
                    console.error(verifyErr);
                    alert("⚠️ Network error verifying payment. Please check Dashboard > Billing.");
                }
            },
            "theme": { "color": "#4f46e5" }
        };

        await loadScriptOnce('https://checkout.razorpay.com/v1/checkout.js');   // loaded only when someone clicks Buy
        const rzp = new Razorpay(options);
        rzp.on('payment.failed', function (response){
            hideLoader();
            alert("Payment Failed! Reason: " + response.error.description);
        });

        hideLoader();
        rzp.open();

    } catch (error) {
        hideLoader();
        console.error(error);
        alert('Error: ' + error.message);
    }
};

// 5. Preview Modal
function initModals() {
    document.addEventListener('click', function(e) {
        const btn = e.target.closest('.preview-template');
        if (btn) {
            const templateName = btn.getAttribute('data-template');
            previewTemplate(templateName);
        }
    });

    const closeBtn = document.getElementById('closePreviewBtn');
    const modal = document.getElementById('templatePreviewModal');

    if (closeBtn) closeBtn.addEventListener('click', closeModal);
    if (modal) {
        modal.addEventListener('click', (e) => {
            if (e.target === modal) closeModal();
        });
    }

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeModal();
    });
}

function initTouchCardActions() {
    if (window.templateTouchActionsBound) return;
    window.templateTouchActionsBound = true;

    // Mobile screen par tap toggle logic
    document.addEventListener('click', (event) => {
        // Desktop par hover automatically kaam karega
        if (window.innerWidth > 640) return;

        // Agar user ne Eye button ya Use Template button par tap kiya hai, to card band mat karo
        if (event.target.closest('.preview-template, .template-card-actions a, .template-card-actions button')) {
            return;
        }

        const clickedCard = event.target.closest('.template-card');

        // Sabhi open cards ko pehle band karo
        document.querySelectorAll('.template-card.is-touch-active').forEach(activeCard => {
            if (activeCard !== clickedCard) {
                activeCard.classList.remove('is-touch-active');
            }
        });

        // Current clicked card ko toggle karo
        if (clickedCard) {
            clickedCard.classList.toggle('is-touch-active');
        }
    });
}

function closeModal() {
    document.getElementById('templatePreviewModal')?.classList.add('hidden');
}

function previewTemplate(templateName) {
    const template = TEMPLATES.find(t => t.name === templateName);
    if (!template) {
        alert('Template details not found');
        return;
    }

    showLoader();
    const modal = document.getElementById('templatePreviewModal');
    const modalTitle = document.getElementById('previewModalTitle');
    const contentDiv = document.getElementById('templatePreviewContent');

    if (modal && contentDiv) {
        modalTitle.textContent = template.display_name;
        const previewImgSrc = template.image_src || template.thumb_src || ((template.image_file && template.image_file.startsWith('http'))
            ? template.image_file
            : `/static/images/template-previews/${template.image_file || 'classic.webp'}`);

        contentDiv.innerHTML = `
            <div class="bg-gray-50 dark:bg-gray-900 p-6 rounded-xl animate-fade-in">
                <div class="text-center mb-6">
                    <h2 class="text-3xl font-bold text-gray-800 dark:text-white mb-2">${template.display_name}</h2>
                    <p class="text-gray-600 dark:text-gray-400 text-sm">${template.description || ''}</p>
                </div>
                <div class="border border-gray-700 rounded-2xl overflow-hidden shadow-2xl bg-white dark:bg-gray-800 max-w-xl mx-auto">
                    <img src="${previewImgSrc}" 
                         alt="${template.display_name}" 
                         class="w-full h-auto object-cover rounded-lg"
                         onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=\\'http://www.w3.org/2000/svg\\' width=\\'400\\' height=\\'500\\'><rect width=\\'100%\\' height=\\'100%\\' fill=\\'%231e293b\\'/><text x=\\'50%\\' y=\\'50%\\' dominant-baseline=\\'middle\\' text-anchor=\\'middle\\' fill=\\'%2394a3b8\\'>Preview</text></svg>'">
                </div>
                <div class="mt-8 flex flex-col sm:flex-row justify-center gap-4">
                    <button onclick="useTemplate('${template.name}', ${template.is_premium})" 
                            class="px-8 py-3.5 bg-gradient-to-r from-blue-600 to-purple-600 text-white rounded-xl hover:scale-105 transition-transform font-bold text-base shadow-xl">
                        <i class="fas fa-magic mr-2"></i> ${template.is_premium ? 'Unlock / Use' : 'Use This Template'}
                    </button>
                    <button onclick="closeModal()" 
                            class="px-8 py-3.5 bg-gray-200 dark:bg-gray-800 text-gray-800 dark:text-white rounded-xl hover:bg-gray-300 dark:hover:bg-gray-700 font-bold text-base">
                        Close
                    </button>
                </div>
            </div>
        `;
        modal.classList.remove('hidden');
    }
    hideLoader();
}

// 6. Navigation & Theme
// ==========================================
function initThemeToggle() {
    // Light / night mode is handled in ONE place now: static/js/navbar.js (applyTheme / toggleTheme).
    // This page used to run its own copy, which fought with it (two handlers on one button = the click did nothing).
}

// ==========================================
// 📱 1. MOBILE SIDE-DRAWER MENU (HAMBURGER)
// ==========================================
function initMobileMenu() {
    const mobileMenuBtn = document.getElementById('mobileMenuBtn');
    const mobileCloseBtn = document.getElementById('mobileCloseBtn');
    const mobileMenu = document.getElementById('mobileMenu');

    if (!mobileMenuBtn || !mobileMenu) return;

    function openMenu(e) {
        if (e) e.preventDefault();
        mobileMenu.classList.remove('translate-x-full');
        document.body.style.overflow = 'hidden'; // Stop background scrolling
    }

    function closeMenu(e) {
        if (e) e.preventDefault();
        mobileMenu.classList.add('translate-x-full');
        document.body.style.overflow = '';
    }

    mobileMenuBtn.onclick = openMenu;
    if (mobileCloseBtn) mobileCloseBtn.onclick = closeMenu;

    // Link click karne par auto-close
    mobileMenu.querySelectorAll('a').forEach(link => {
        link.addEventListener('click', closeMenu);
    });
}

// ==========================================
// 📱 2. MOBILE BOTTOM NAVIGATION (ACTIVE TAB)
// ==========================================
function initBottomNav() {
    const currentPath = window.location.pathname.replace(/\/$/, '') || '/';
    const bottomLinks = document.querySelectorAll('.bottom-nav-item');

    bottomLinks.forEach(link => {
        const linkHref = (link.getAttribute('href') || '').replace(/\/$/, '') || '/';
        
        if (linkHref === currentPath) {
            link.classList.add('active', 'text-blue-400');
            link.classList.remove('text-gray-400');
        } else if (!link.id || link.id !== 'bottomThemeToggle') {
            link.classList.remove('active', 'text-blue-400');
            link.classList.add('text-gray-400');
        }
    });
}
// Light / night mode: handled by static/js/navbar.js (one controller for every page)

function initAnimations() {
    document.querySelectorAll('.template-card').forEach(card => {
        card.style.opacity = '1';
        card.style.visibility = 'visible';
    });
}

function showLoader() { document.getElementById('globalLoader')?.classList.remove('hidden'); }
function hideLoader() { document.getElementById('globalLoader')?.classList.add('hidden'); }