const statusMessage = document.querySelector('[data-navigation-status]');
const menuToggle = document.querySelector('.workspace-menu-toggle');

if (menuToggle) {
    const menuLinks = document.getElementById(menuToggle.getAttribute('aria-controls'));
    const mobileLayout = window.matchMedia('(max-width: 800px)');
    const setMenuExpanded = (expanded) => {
        menuToggle.setAttribute('aria-expanded', String(expanded));
        menuLinks.inert = !expanded;
    };
    const adjustWorkspaceMenu = () => {
        menuToggle.hidden = !mobileLayout.matches;
        setMenuExpanded(!mobileLayout.matches);
    };
    menuToggle.addEventListener('click', () => {
        setMenuExpanded(menuToggle.getAttribute('aria-expanded') === 'false');
    });
    mobileLayout.addEventListener('change', adjustWorkspaceMenu);
    adjustWorkspaceMenu();
}
for (const select of document.querySelectorAll('[data-submit-on-change]')) {
    select.addEventListener('change', () => select.form.requestSubmit());
}
let loadingTimer;

function scheduleLoading() {
    window.clearTimeout(loadingTimer);
    loadingTimer = window.setTimeout(() => { statusMessage.hidden = false; }, 240);
}

document.addEventListener('submit', (event) => {
    if (!event.defaultPrevented && event.target.method === 'get') scheduleLoading();
});

document.addEventListener('click', (event) => {
    const link = event.target.closest('#main a[href], .sidebar a[href], .ai-launcher');
    if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey
        || event.shiftKey || event.altKey || link.target || link.hasAttribute('download')) return;
    const destination = new URL(link.href);
    if (destination.origin !== window.location.origin) return;
    if (destination.pathname === window.location.pathname && destination.search === window.location.search) return;
    scheduleLoading();
});

window.addEventListener('pageshow', () => {
    window.clearTimeout(loadingTimer);
    statusMessage.hidden = true;
});
