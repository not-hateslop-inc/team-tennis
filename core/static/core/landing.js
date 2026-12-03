const landingStage = document.querySelector('.landing-stage');
const laptop = landingStage.querySelector('.landing-laptop');
const laptopCanTilt = window.matchMedia(
    '(min-width: 641px) and (hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)'
);

function resetLaptop() {
    laptop.removeAttribute('data-tilting');
    laptop.style.removeProperty('--laptop-tilt-x');
    laptop.style.removeProperty('--laptop-tilt-y');
}

landingStage.addEventListener('pointermove', (event) => {
    if (!laptopCanTilt.matches || event.pointerType !== 'mouse') return;

    const bounds = landingStage.getBoundingClientRect();
    const x = Math.min(1, Math.max(-1, 2 * (event.clientX - bounds.left) / bounds.width - 1));
    const y = Math.min(1, Math.max(-1, 2 * (event.clientY - bounds.top) / bounds.height - 1));

    laptop.toggleAttribute('data-tilt-ready', true);
    laptop.toggleAttribute('data-tilting', true);
    laptop.style.setProperty('--laptop-tilt-x', `${(-4 * y).toFixed(2)}deg`);
    laptop.style.setProperty('--laptop-tilt-y', `${(5 * x).toFixed(2)}deg`);
}, { passive: true });

landingStage.addEventListener('pointerleave', resetLaptop);
landingStage.addEventListener('pointercancel', resetLaptop);
window.addEventListener('blur', resetLaptop);
laptopCanTilt.addEventListener('change', resetLaptop);
