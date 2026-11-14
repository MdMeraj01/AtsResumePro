// static/js/navbar.js

function toggleMobileMenu() {
    const menu = document.getElementById('mobileMenu');
    if (!menu) return;

    if (menu.classList.contains('translate-x-full')) {
        menu.classList.remove('translate-x-full');
        document.body.style.overflow = 'hidden';
    } else {
        menu.classList.add('translate-x-full');
        document.body.style.overflow = '';
    }
}

/* ============================================
   THEME (light / night): the ONE place that changes it.
   - state lives in two classes that must always agree:  <html class="dark">  and  <body class="light-mode">
   - the choice is saved in localStorage "theme" ("light" or "dark"); first visit = night mode on every page
   - partials/theme_boot.html applies the saved choice before the page is painted; this file handles the clicks
   ============================================ */
function applyTheme(isLight, persist) {
    document.documentElement.classList.toggle('dark', !isLight);
    document.body.classList.toggle('light-mode', isLight);
    if (persist) {
        try { localStorage.setItem('theme', isLight ? 'light' : 'dark'); } catch (e) { /* storage blocked */ }
    }
    updateThemeIcons(isLight);
    window.dispatchEvent(new CustomEvent('themechange', { detail: { light: isLight } }));
}

function toggleTheme() {
    applyTheme(!document.body.classList.contains('light-mode'), true);
}

function updateThemeIcons(isLight) {
    // light mode shows the moon (click = go dark), night mode shows the sun
    const removeClass = isLight ? 'fa-sun' : 'fa-moon';
    const addClass    = isLight ? 'fa-moon' : 'fa-sun';
    document.querySelectorAll('#themeIcon, #mobileThemeIcon, #bottomThemeToggle i, .theme-icon, .theme-toggle-btn i').forEach(icon => {
        icon.classList.remove(removeClass);
        icon.classList.add(addClass);
    });
    // phone bottom bar: gold sun / blue moon
    document.querySelectorAll('#bottomThemeToggle i').forEach(icon => {
        icon.classList.toggle('text-blue-500', isLight);
        icon.classList.toggle('text-yellow-400', !isLight);
    });
}

/* ============================================
   DESKTOP: Builder & Tools Dropdown (Click)
   ============================================ */
function toggleDesktopDropdown(e) {
    e.preventDefault();
    e.stopPropagation();

    const btn = e.currentTarget;
    const dropdown = btn.parentElement.querySelector('.ats-dropdown-menu');
    const allDropdowns = document.querySelectorAll('.ats-dropdown-menu');

    // Close other dropdowns
    allDropdowns.forEach(d => {
        if (d !== dropdown) {
            d.classList.add('hidden');
            d.parentElement.classList.remove('dropdown-open');
        }
    });

    // Toggle current
    const isOpening = dropdown.classList.contains('hidden');
    dropdown.classList.toggle('hidden');
    btn.parentElement.classList.toggle('dropdown-open', isOpening);
}

/* ============================================
   MOBILE: Builder & Tools Accordion
   ============================================ */
function toggleMobileToolsAccordion(e) {
    e.preventDefault();
    e.stopPropagation();

    const btn = e.currentTarget;
    const accordion = btn.nextElementSibling;
    const chevron = btn.querySelector('.mobile-accordion-chevron');

    if (!accordion) return;

    const isOpening = accordion.classList.contains('hidden');
    accordion.classList.toggle('hidden');
    btn.classList.toggle('accordion-open', isOpening);

    if (chevron) {
        chevron.style.transform = isOpening ? 'rotate(180deg)' : 'rotate(0deg)';
    }
}

/* ============================================
   ACTIVE PAGE HIGHLIGHT
   ============================================ */
function setActiveNavLink() {
    let currentPath = window.location.pathname.replace(/\/$/, '') || '/';
    currentPath = currentPath.split('?')[0].split('#')[0];

    const allNavLinks = document.querySelectorAll('[data-nav]');

    allNavLinks.forEach(link => {
        const navPath = link.getAttribute('data-nav').replace(/\/$/, '') || '/';

        const isActive = navPath === '/'
            ? currentPath === '/'
            : currentPath === navPath || currentPath.startsWith(navPath + '/');

        if (isActive) {
            link.classList.add('active');
            link.setAttribute('aria-current', 'page');
        } else {
            link.classList.remove('active');
            link.removeAttribute('aria-current');
        }
    });

    // If a dropdown child is active, also mark parent button
    const activeChild = document.querySelector('.ats-dropdown-menu [data-nav].active');
    if (activeChild) {
        const parentWrap = activeChild.closest('.dropdown-parent');
        if (parentWrap) {
            parentWrap.querySelector('.ats-link-item')?.classList.add('active');
        }
    }
}

/* ============================================
   INIT
   ============================================ */
document.addEventListener('DOMContentLoaded', () => {
    // Theme init
    let savedTheme = 'dark';
    try { savedTheme = localStorage.getItem('theme') || 'dark'; } catch (e) { /* storage blocked */ }
    applyTheme(savedTheme === 'light', false);      // normally a no-op: theme_boot.html already did it

    // Active link
    setActiveNavLink();

    // Theme toggle
     // Theme toggle fallback listener
    document.addEventListener('click', (e) => {
        const toggleBtn = e.target.closest('#darkModeToggle, #themeToggle, #mobileThemeToggle, #bottomThemeToggle, .theme-toggle-btn');
        if (toggleBtn) {
            // Agar button me inline onclick nahi hai to hi trigger karein
            if (!toggleBtn.getAttribute('onclick')) {
                toggleTheme();
            }
        }
    });

    // Close desktop dropdown when clicking outside
    document.addEventListener('click', (e) => {
        if (!e.target.closest('.dropdown-parent')) {
            document.querySelectorAll('.ats-dropdown-menu').forEach(d => {
                d.classList.add('hidden');
                d.parentElement.classList.remove('dropdown-open');
            });
        }
    });

    // Auto-close mobile menu on link click
    document.querySelectorAll('#mobileMenu a').forEach(link => {
        link.addEventListener('click', () => {
            // Don't auto-close if it's the accordion toggle
            if (link.classList.contains('mobile-accordion-toggle')) return;

            const menu = document.getElementById('mobileMenu');
            if (menu && !menu.classList.contains('translate-x-full')) {
                setTimeout(() => toggleMobileMenu(), 200);
            }
        });
    });

    // Escape key
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            const menu = document.getElementById('mobileMenu');
            if (menu && !menu.classList.contains('translate-x-full')) {
                toggleMobileMenu();
            }
            document.querySelectorAll('.ats-dropdown-menu').forEach(d => {
                d.classList.add('hidden');
                d.parentElement.classList.remove('dropdown-open');
            });
        }
    });
});

/* ============================================
   DESKTOP: User Profile Dropdown (1-Click Stable)
   ============================================ */
function toggleUserProfileDropdown(e) {
    e.preventDefault();
    e.stopPropagation();

    const btn = e.currentTarget;
    const parent = btn.closest('.user-dropdown-parent');
    const dropdown = parent.querySelector('#userProfileDropdownMenu');
    const chevron = btn.querySelector('.user-dropdown-chevron');

    // Doosre dropdowns (e.g. Builder & Tools) ko close karein
    document.querySelectorAll('.ats-dropdown-menu').forEach(d => {
        d.classList.add('hidden');
        d.parentElement.classList.remove('dropdown-open');
    });

    if (!dropdown) return;

    const isOpening = dropdown.classList.contains('hidden');
    dropdown.classList.toggle('hidden');

    if (chevron) {
        chevron.style.transform = isOpening ? 'rotate(180deg)' : 'rotate(0deg)';
    }
}

window.toggleUserProfileDropdown = toggleUserProfileDropdown;
window.addEventListener('pageshow', setActiveNavLink);
window.toggleTheme = toggleTheme;
window.updateThemeIcons = updateThemeIcons;