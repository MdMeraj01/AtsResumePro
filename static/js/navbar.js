// static/js/navbar.js
// Controls theme (Night default / Light toggle), collapsible desktop sidebar, mobile slide-out drawer, and active nav links.

/* ============================================
   THEME (light / night): single source of truth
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
    const removeClass = isLight ? 'fa-sun' : 'fa-moon';
    const addClass    = isLight ? 'fa-moon' : 'fa-sun';
    document.querySelectorAll('#themeIcon, #mobileThemeIcon, #bottomThemeToggle i, .theme-icon, .theme-toggle-btn i').forEach(icon => {
        icon.classList.remove(removeClass);
        icon.classList.add(addClass);
    });
    document.querySelectorAll('.theme-toggle-label').forEach(lbl => {
        lbl.textContent = isLight ? 'Night Mode' : 'Light Mode';
    });
    document.querySelectorAll('#bottomThemeToggle i').forEach(icon => {
        icon.classList.toggle('text-blue-500', isLight);
        icon.classList.toggle('text-yellow-400', !isLight);
    });
}

/* ============================================
   ACTIVE PAGE HIGHLIGHT
   ============================================ */
function setActiveNavLink() {
    let currentPath = (window.location.pathname || '/').replace(/\/$/, '') || '/';
    currentPath = currentPath.split('?')[0].split('#')[0];

    document.querySelectorAll('[data-nav]').forEach(link => {
        const navPath = (link.getAttribute('data-nav') || '/').replace(/\/$/, '') || '/';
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
}

/* ============================================
   SIDEBAR (DESKTOP COLLAPSE) + MOBILE DRAWER
   ============================================ */
function initSidebarNavigation() {
    const root = document.documentElement;
    const sidebar = document.getElementById('sidebar');
    const toggle = document.getElementById('sidebar-toggle');
    const openBtn = document.getElementById('mobile-open');
    const scrim = document.getElementById('scrim');

    if (!sidebar || !toggle) return;
    const mq = window.matchMedia('(max-width: 900px)');

    function setDesktop(state) {
        root.setAttribute('data-sidebar', state);
        try { localStorage.setItem('sidebar-state', state); } catch (e) {}
        const open = state === 'expanded';
        toggle.setAttribute('aria-expanded', String(open));
        toggle.setAttribute('aria-label', open ? 'Collapse sidebar' : 'Expand sidebar');
    }

    function setDrawer(open) {
        if (open) root.setAttribute('data-drawer', '');
        else root.removeAttribute('data-drawer');
        if (scrim) scrim.hidden = !open;
        if (openBtn) openBtn.setAttribute('aria-expanded', String(open));
        if (open) toggle.focus();
        else if (mq.matches && openBtn) openBtn.focus();
    }

    setDesktop(root.getAttribute('data-sidebar') === 'collapsed' ? 'collapsed' : 'expanded');

    toggle.addEventListener('click', () => {
        if (mq.matches) { setDrawer(false); return; }
        setDesktop(root.getAttribute('data-sidebar') === 'collapsed' ? 'expanded' : 'collapsed');
    });

    if (openBtn) openBtn.addEventListener('click', () => setDrawer(true));
    if (scrim) scrim.addEventListener('click', () => setDrawer(false));

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && root.hasAttribute('data-drawer')) {
            setDrawer(false);
        }
    });

    sidebar.addEventListener('click', (e) => {
        if (mq.matches && e.target.closest('a, button.theme-toggle-btn')) {
            setDrawer(false);
        }
    });

    const handleMq = () => {
        root.removeAttribute('data-drawer');
        if (scrim) scrim.hidden = true;
    };
    if (mq.addEventListener) mq.addEventListener('change', handleMq);
    else if (mq.addListener) mq.addListener(handleMq);

    window.toggleMobileMenu = () => setDrawer(!root.hasAttribute('data-drawer'));
}

/* ============================================
   INIT
   ============================================ */
document.addEventListener('DOMContentLoaded', () => {
    let savedTheme = 'dark';
    try { savedTheme = localStorage.getItem('theme') || 'dark'; } catch (e) {}
    applyTheme(savedTheme === 'light', false);
    setActiveNavLink();
    initSidebarNavigation();

    document.addEventListener('click', (e) => {
        const toggleBtn = e.target.closest('#bottomThemeToggle, #darkModeToggle, .theme-toggle-btn');
        if (toggleBtn && !toggleBtn.getAttribute('onclick')) {
            toggleTheme();
        }
    });
});

window.addEventListener('pageshow', setActiveNavLink);
window.toggleTheme = toggleTheme;
window.applyTheme = applyTheme;
window.updateThemeIcons = updateThemeIcons;
