const motionAllowed = window.matchMedia('(prefers-reduced-motion: no-preference)');
const finePointer = window.matchMedia('(hover: hover) and (pointer: fine)');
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

for (const scene of document.querySelectorAll('[data-pointer-scene]')) {
    let frame = 0;
    let point = null;

    function updateScene() {
        frame = 0;
        if (!point || !motionAllowed.matches || !finePointer.matches) {
            scene.style.removeProperty('--pointer-x');
            scene.style.removeProperty('--pointer-y');
            return;
        }
        const bounds = scene.getBoundingClientRect();
        const x = Math.max(-.5, Math.min(.5, (point.clientX - bounds.left) / bounds.width - .5));
        const y = Math.max(-.5, Math.min(.5, (point.clientY - bounds.top) / bounds.height - .5));
        scene.style.setProperty('--pointer-x', (x * 14).toFixed(2) + 'px');
        scene.style.setProperty('--pointer-y', (y * 12).toFixed(2) + 'px');
    }

    function scheduleScene() {
        if (!frame) frame = window.requestAnimationFrame(updateScene);
    }

    function resetScene() {
        point = null;
        scheduleScene();
    }

    scene.addEventListener('pointermove', (event) => {
        if (!motionAllowed.matches || !finePointer.matches || event.pointerType !== 'mouse') return;
        point = event;
        scheduleScene();
    }, { passive: true });
    scene.addEventListener('pointerleave', resetScene);
    motionAllowed.addEventListener('change', resetScene);
    finePointer.addEventListener('change', resetScene);
}

if (motionAllowed.matches && 'IntersectionObserver' in window) {
    const viewportBottom = document.documentElement.clientHeight;
    const pending = [...document.querySelectorAll('[data-reveal]')]
        .filter((section) => section.getBoundingClientRect().top >= viewportBottom);

    const observer = new IntersectionObserver((entries) => {
        if (!motionAllowed.matches) return;
        for (const entry of entries) {
            if (!entry.isIntersecting) continue;
            observer.unobserve(entry.target);
            entry.target.classList.remove('scroll-reveal-pending');
            entry.target.classList.add('scroll-reveal-enter');
        }
    });

    for (const section of pending) {
        section.classList.add('scroll-reveal-pending');
        observer.observe(section);
    }

    motionAllowed.addEventListener('change', () => {
        if (motionAllowed.matches) return;
        observer.disconnect();
        for (const section of pending) {
            section.classList.remove('scroll-reveal-pending', 'scroll-reveal-enter');
        }
    });
}
