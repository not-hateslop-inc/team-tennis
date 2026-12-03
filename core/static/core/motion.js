const motionAllowed = window.matchMedia('(prefers-reduced-motion: no-preference)');
const progress = document.querySelector('.scroll-progress');

let progressFrame = 0;
function updateProgress() {
    progressFrame = 0;
    if (!motionAllowed.matches) return;
    const scrollRange = document.documentElement.scrollHeight - window.innerHeight;
    const fraction = scrollRange > 0 ? Math.min(1, Math.max(0, window.scrollY / scrollRange)) : 0;
    progress.style.setProperty('--scroll-progress', fraction);
}

function scheduleProgress() {
    if (motionAllowed.matches && !progressFrame) {
        progressFrame = window.requestAnimationFrame(updateProgress);
    }
}

window.addEventListener('scroll', scheduleProgress, { passive: true });
window.addEventListener('resize', scheduleProgress);
window.addEventListener('pageshow', scheduleProgress);
motionAllowed.addEventListener('change', scheduleProgress);
scheduleProgress();
