/**
 * Lightweight mouse-interactive 3D perspective tilt for Blender .webp hero visuals.
 * Usage: add class="tilt-3d-stage" on container and class="tilt-3d-target" on inner img/card.
 */
(function () {
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    document.querySelectorAll('.tilt-3d-stage').forEach(function (stage) {
        var target = stage.querySelector('.tilt-3d-target') || stage.querySelector('img');
        if (!target) return;
        stage.style.perspective = '900px';
        target.style.transition = 'transform 180ms ease-out';
        target.style.willChange = 'transform';
        stage.addEventListener('pointermove', function (e) {
            if (e.pointerType === 'touch') return;
            var r = stage.getBoundingClientRect();
            var x = (e.clientX - r.left) / r.width - 0.5;
            var y = (e.clientY - r.top) / r.height - 0.5;
            target.style.transform = 'rotateY(' + (x * 16).toFixed(2) + 'deg) rotateX(' + (-y * 14).toFixed(2) + 'deg) scale(1.03)';
        });
        stage.addEventListener('pointerleave', function () {
            target.style.transform = 'rotateY(0deg) rotateX(0deg) scale(1)';
        });
    });
})();
