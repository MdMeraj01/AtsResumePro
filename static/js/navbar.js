// static/js/navbar.js
// Controls collapsible desktop sidebar, mobile slide-out drawer, active nav links, and fixed light Emerald mode.

function setActiveNavLink() {
    let currentPath = (window.location.pathname || '/').replace(/\/$/, '') || '/';
    currentPath = currentPath.split('?')[0].split('#')[0];

    document.querySelectorAll('[data-nav]').forEach(link => {
        const navPath = (link.getAttribute('data-nav') || '/').replace(/\/$/, '') || '/';
        const isActive = (navPath === '/' || navPath === '/dashboard')
            ? currentPath === navPath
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
        if (mq.matches && e.target.closest('a')) {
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

// Keep harmless no-ops in case legacy inline callers exist
function toggleTheme() {}
function applyTheme() {}
function updateThemeIcons() {}

function initRoutePrefetch() {
    if (navigator.connection && navigator.connection.saveData) return;
    const prefetched = new Set();
    const skipPrefix = ['/logout', '/login', '/auth/', '/callback/', '/checkout', '/furqan', '/admin', '/dashboard/receipt', '/api/'];

    function prefetchUrl(anchor) {
        if (!anchor || anchor.hasAttribute('download')) return;
        const href = anchor.getAttribute('href') || '';
        if (!href || href.startsWith('#') || href.startsWith('mailto:') || href.startsWith('tel:')) return;
        let url;
        try {
            url = new URL(anchor.href, window.location.origin);
        } catch (e) {
            return;
        }
        if (url.origin !== window.location.origin) return;
        if (url.pathname === window.location.pathname && url.search === window.location.search) return;
        if (skipPrefix.some(p => url.pathname.startsWith(p))) return;

        const key = url.pathname + url.search;
        if (prefetched.has(key) || prefetched.size >= 10) return;
        prefetched.add(key);

        const link = document.createElement('link');
        link.rel = 'prefetch';
        link.as = 'document';
        link.href = key;
        document.head.appendChild(link);
    }

    document.addEventListener('pointerenter', (e) => {
        if (!e.target || typeof e.target.closest !== 'function') return;
        const a = e.target.closest('a[href]');
        if (a) prefetchUrl(a);
    }, { capture: true, passive: true });

    document.addEventListener('touchstart', (e) => {
        if (!e.target || typeof e.target.closest !== 'function') return;
        const a = e.target.closest('a[href]');
        if (a) prefetchUrl(a);
    }, { capture: true, passive: true });
}

document.addEventListener('DOMContentLoaded', () => {
    document.documentElement.classList.remove('dark');
    document.body.classList.remove('light-mode');
    setActiveNavLink();
    initSidebarNavigation();
    initRoutePrefetch();
});

window.addEventListener('pageshow', setActiveNavLink);
window.toggleTheme = toggleTheme;
window.applyTheme = applyTheme;
window.updateThemeIcons = updateThemeIcons;
