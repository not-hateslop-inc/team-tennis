const landingStage = document.querySelector('.landing-stage');
const laptop = landingStage.querySelector('.landing-laptop');
const laptopMotion = window.matchMedia('(prefers-reduced-motion: no-preference)');
const degreesPerPixel = 0.38;

let rotation = new DOMMatrix();
let lastPoint = null;
let deltaX = 0;
let deltaY = 0;
let rotationFrame = 0;

function rotateLaptop() {
    rotationFrame = 0;
    const distance = Math.hypot(deltaX, deltaY);
    if (distance) {
        // Rotate around axes relative to the viewer, even after the laptop turns over.
        const turn = new DOMMatrix().rotateAxisAngle(-deltaY / distance, deltaX / distance, 0, distance * degreesPerPixel);
        rotation = turn.multiply(rotation);
        laptop.style.setProperty('--laptop-rotation', rotation.toString());
    }
    deltaX = 0;
    deltaY = 0;
}

landingStage.addEventListener('pointermove', (event) => {
    if (!laptopMotion.matches || event.pointerType !== 'mouse') return;

    if (lastPoint) {
        deltaX += event.clientX - lastPoint.x;
        deltaY += event.clientY - lastPoint.y;
        if (!rotationFrame) rotationFrame = requestAnimationFrame(rotateLaptop);
    }
    lastPoint = { x: event.clientX, y: event.clientY };
}, { passive: true });

landingStage.addEventListener('pointerleave', () => {
    lastPoint = null;
});

laptopMotion.addEventListener('change', () => {
    cancelAnimationFrame(rotationFrame);
    rotationFrame = 0;
    lastPoint = null;
    deltaX = 0;
    deltaY = 0;
    rotation = new DOMMatrix();
    laptop.style.removeProperty('--laptop-rotation');
});
