/**
 * Interactive Blender 3D Hero Viewer for ATS Resume Pro Home Page.
 * Renders /static/models/home-ats-hero.glb using Three.js with mouse hover tilt,
 * pointer/touch drag rotation, subtle gem levitation, and instant WebP poster fallback.
 */
(function () {
    const stage = document.getElementById('home3dStage');
    const canvasHost = document.getElementById('home3dCanvasHost');
    const posterImg = document.getElementById('home3dPoster');
    if (!stage || !canvasHost) return;

    const modelUrl = stage.getAttribute('data-model-src');
    if (!modelUrl) return;

    const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const chips = stage.querySelectorAll('.home-3d-chip');

    let hoverTargetX = 0;
    let hoverTargetY = 0;

    function updateChipParallax(nx, ny) {
        if (reducedMotion) return;
        chips.forEach((chip, idx) => {
            const depth = (idx % 2 === 0 ? 10 : 14);
            chip.style.transform = `translate3d(${(nx * depth).toFixed(1)}px, ${(ny * depth).toFixed(1)}px, 0)`;
        });
    }

    // Immediate CSS 3D fallback parallax even before WebGL finishes loading
    stage.addEventListener('pointermove', (e) => {
        if (e.pointerType === 'touch') return;
        const rect = stage.getBoundingClientRect();
        const nx = (e.clientX - rect.left) / rect.width - 0.5;
        const ny = (e.clientY - rect.top) / rect.height - 0.5;
        hoverTargetX = nx * 0.42;
        hoverTargetY = ny * 0.28;
        updateChipParallax(nx, ny);
        if (posterImg && posterImg.style.opacity !== '0' && !reducedMotion) {
            posterImg.style.transform = `rotateY(${(nx * 14).toFixed(2)}deg) rotateX(${(-ny * 12).toFixed(2)}deg) scale(1.02)`;
        }
    });

    stage.addEventListener('pointerleave', () => {
        hoverTargetX = 0;
        hoverTargetY = 0;
        updateChipParallax(0, 0);
        if (posterImg) posterImg.style.transform = 'rotateY(0deg) rotateX(0deg) scale(1)';
    });

    function initWebGL() {
        if (!window.THREE || !window.THREE.GLTFLoader) return;

        let renderer;
        try {
            renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
        } catch (err) {
            return;
        }

        const scene = new THREE.Scene();
        const width = canvasHost.clientWidth || 480;
        const height = canvasHost.clientHeight || 460;

        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        renderer.setSize(width, height);
        renderer.outputEncoding = THREE.sRGBEncoding;
        renderer.toneMapping = THREE.ACESFilmicToneMapping;
        renderer.toneMappingExposure = 1.15;
        canvasHost.appendChild(renderer.domElement);

        const camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 50);
        camera.position.set(0, 0.12, 6.2);

        // Studio Three-Point + Hemisphere Emerald Lighting
        const hemi = new THREE.HemisphereLight(0xf2fbf8, 0x0f766e, 1.05);
        scene.add(hemi);

        const keyLight = new THREE.DirectionalLight(0xfffcf7, 1.25);
        keyLight.position.set(-4, 5, 6);
        scene.add(keyLight);

        const fillLight = new THREE.DirectionalLight(0xd1fae5, 0.72);
        fillLight.position.set(5, 1.5, 4);
        scene.add(fillLight);

        const rimLight = new THREE.DirectionalLight(0x34d399, 0.85);
        rimLight.position.set(3, 4, -5);
        scene.add(rimLight);

        const pivot = new THREE.Group();
        scene.add(pivot);

        const gems = [];
        let orbitRing = null;
        let isDragging = false;
        let dragVelX = 0;
        let dragVelY = 0;
        let dragRotY = 0.12;
        let dragRotX = 0.04;
        let lastPointerX = 0;
        let lastPointerY = 0;
        let inView = true;

        if ('IntersectionObserver' in window) {
            const obs = new IntersectionObserver((entries) => {
                inView = entries[0] ? entries[0].isIntersecting : true;
            }, { threshold: 0.05 });
            obs.observe(stage);
        }

        const loader = new THREE.GLTFLoader();
        loader.load(
            modelUrl,
            (gltf) => {
                const model = gltf.scene;

                // Center bounding box cleanly at origin
                const box = new THREE.Box3().setFromObject(model);
                const center = box.getCenter(new THREE.Vector3());
                const size = box.getSize(new THREE.Vector3());
                model.position.sub(center);

                const maxDim = Math.max(size.x, size.y, size.z) || 3;
                const scale = 3.15 / maxDim;
                model.scale.setScalar(scale);

                model.traverse((node) => {
                    if (node.name && node.name.indexOf('Gem') === 0) {
                        gems.push({ obj: node, baseY: node.position.y, phase: gems.length * 1.4 });
                    }
                    if (node.name === 'OrbitRing') {
                        orbitRing = node;
                    }
                });

                pivot.add(model);
                canvasHost.classList.add('is-ready');
                if (posterImg) posterImg.classList.add('is-hidden');
            },
            undefined,
            () => {
                // Keep crisp WebP poster visible if GLB fails to load
            }
        );

        // Pointer & Touch Drag Rotation
        canvasHost.addEventListener('pointerdown', (e) => {
            isDragging = true;
            lastPointerX = e.clientX;
            lastPointerY = e.clientY;
            canvasHost.setPointerCapture(e.pointerId);
            stage.classList.add('is-grabbing');
        });

        canvasHost.addEventListener('pointermove', (e) => {
            if (!isDragging) return;
            const dx = e.clientX - lastPointerX;
            const dy = e.clientY - lastPointerY;
            lastPointerX = e.clientX;
            lastPointerY = e.clientY;
            dragVelY = dx * 0.0085;
            dragVelX = dy * 0.0075;
            dragRotY += dragVelY;
            dragRotX = Math.max(-0.55, Math.min(0.55, dragRotX + dragVelX));
        });

        function stopDrag(e) {
            if (!isDragging) return;
            isDragging = false;
            stage.classList.remove('is-grabbing');
            try { canvasHost.releasePointerCapture(e.pointerId); } catch (_) {}
        }

        canvasHost.addEventListener('pointerup', stopDrag);
        canvasHost.addEventListener('pointercancel', stopDrag);

        // Double click / double tap resets 3D angle cleanly
        canvasHost.addEventListener('dblclick', () => {
            dragRotY = 0.12;
            dragRotX = 0.04;
            dragVelX = 0;
            dragVelY = 0;
        });

        // Responsive Resize
        function handleResize() {
            const w = canvasHost.clientWidth;
            const h = canvasHost.clientHeight;
            if (!w || !h) return;
            camera.aspect = w / h;
            camera.updateProjectionMatrix();
            renderer.setSize(w, h);
        }
        window.addEventListener('resize', handleResize);

        const clock = new THREE.Clock();
        function animate() {
            requestAnimationFrame(animate);
            if (!inView || !canvasHost.classList.contains('is-ready')) return;

            const t = clock.getElapsedTime();

            if (!isDragging) {
                dragRotY += dragVelY;
                dragRotX = Math.max(-0.55, Math.min(0.55, dragRotX + dragVelX));
                dragVelX *= 0.92;
                dragVelY *= 0.92;
            }

            const autoSway = reducedMotion ? 0 : Math.sin(t * 0.65) * 0.08;
            const floatY = reducedMotion ? 0 : Math.sin(t * 1.4) * 0.05;

            const targetY = dragRotY + hoverTargetX + autoSway;
            const targetX = dragRotX + hoverTargetY;

            pivot.rotation.y += (targetY - pivot.rotation.y) * 0.10;
            pivot.rotation.x += (targetX - pivot.rotation.x) * 0.10;
            pivot.position.y += (floatY - pivot.position.y) * 0.08;

            if (!reducedMotion && gems.length) {
                for (let i = 0; i < gems.length; i++) {
                    const g = gems[i];
                    g.obj.position.y = g.baseY + Math.sin(t * 1.7 + g.phase) * 0.06;
                    g.obj.rotation.y += 0.008;
                    g.obj.rotation.x += 0.005;
                }
            }

            if (orbitRing && !reducedMotion) {
                orbitRing.rotation.z = 0.175 + Math.sin(t * 0.8) * 0.04;
            }

            renderer.render(scene, camera);
        }

        animate();
    }

    // Wait until deferred Three.js scripts execute
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initWebGL);
    } else {
        initWebGL();
    }
})();
