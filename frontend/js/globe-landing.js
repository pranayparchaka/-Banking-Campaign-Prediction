/* Isolated Three.js r149 3D Earth renderer for #globeLanding.
 *
 * Earth textures stored locally in frontend/assets/earth/ are sourced from
 * mrdoob/three.js@r149 (examples/textures/planets/, MIT License), derived from
 * NASA Visible Earth (Blue Marble & Black Marble, public domain).
 */
(function () {
  const TEXTURE_BASE = 'assets/earth/';
  let state = null;

  function supportsWebGL() {
    try {
      const canvas = document.createElement('canvas');
      return Boolean(
        window.WebGLRenderingContext &&
        (canvas.getContext('webgl') || canvas.getContext('experimental-webgl'))
      );
    } catch (error) {
      return false;
    }
  }

  function showFallback(wrap, fallback) {
    if (fallback) fallback.classList.remove('hidden');
    if (wrap) {
      const existing = wrap.querySelector('canvas');
      if (existing) existing.remove();
    }
  }

  function createController() {
    const container = document.getElementById('globeCanvasWrap');
    const fallback = document.getElementById('globeFallback');
    if (!container) return null;

    if (!window.THREE || !supportsWebGL()) {
      showFallback(container, fallback);
      return null;
    }

    const THREE = window.THREE;
    const isMobile = window.matchMedia('(max-width: 760px)').matches;
    const segments = isMobile ? 48 : 64;
    const reducedMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
    let prefersReducedMotion = reducedMotionQuery.matches;

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: !isMobile,
        alpha: true,
        powerPreference: 'high-performance',
      });
    } catch (error) {
      showFallback(container, fallback);
      return null;
    }

    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isMobile ? 1.5 : 2));

    if (fallback) fallback.classList.add('hidden');
    container.prepend(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 100);

    const sunDirection = new THREE.Vector3(-4.8, 2.6, 1.2).normalize();
    const sunLight = new THREE.DirectionalLight(0xfff5e6, 2.55);
    sunLight.position.copy(sunDirection).multiplyScalar(10);
    scene.add(sunLight);

    const hemiLight = new THREE.HemisphereLight(0x5f8ad4, 0x070b16, 0.26);
    scene.add(hemiLight);

    const loader = new THREE.TextureLoader();
    const dayTex = loader.load(`${TEXTURE_BASE}earth_atmos_2048.jpg`);
    const nightTex = loader.load(`${TEXTURE_BASE}earth_lights_2048.png`);
    const cloudTex = loader.load(`${TEXTURE_BASE}earth_clouds_1024.png`);
    const normalTex = loader.load(`${TEXTURE_BASE}earth_normal_2048.jpg`);

    dayTex.encoding = THREE.sRGBEncoding;
    nightTex.encoding = THREE.sRGBEncoding;
    cloudTex.encoding = THREE.sRGBEncoding;

    const maxAnisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy() || 1);
    [dayTex, nightTex, cloudTex, normalTex].forEach(tex => {
      tex.anisotropy = maxAnisotropy;
    });

    const earthGroup = new THREE.Group();
    earthGroup.rotation.x = THREE.MathUtils.degToRad(22);
    earthGroup.rotation.z = THREE.MathUtils.degToRad(16);
    earthGroup.rotation.y = -2.55;
    scene.add(earthGroup);

    const starCount = isMobile ? 280 : 480;
    const starPositions = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i += 1) {
      const u = Math.random();
      const v = Math.random();
      const theta = 2 * Math.PI * u;
      const phi = Math.acos(2 * v - 1);
      const radius = 26 + Math.random() * 14;
      starPositions[i * 3] = radius * Math.sin(phi) * Math.cos(theta);
      starPositions[i * 3 + 1] = radius * Math.sin(phi) * Math.sin(theta);
      starPositions[i * 3 + 2] = radius * Math.cos(phi);
    }
    const starGeo = new THREE.BufferGeometry();
    starGeo.setAttribute('position', new THREE.BufferAttribute(starPositions, 3));
    const starMat = new THREE.PointsMaterial({
      color: 0xdce9ff,
      size: isMobile ? 0.24 : 0.22,
      transparent: true,
      opacity: 0.82,
      sizeAttenuation: true,
      depthWrite: false,
    });
    const starField = new THREE.Points(starGeo, starMat);
    scene.add(starField);

    const earthGeo = new THREE.SphereGeometry(1, segments, segments);
    const earthMat = new THREE.MeshStandardMaterial({
      map: dayTex,
      normalMap: normalTex,
      normalScale: new THREE.Vector2(1.05, 1.05),
      roughness: 0.82,
      metalness: 0.04,
    });

    const sunUniform = { value: sunDirection.clone() };
    const nightUniform = { value: nightTex };
    const dayUniform = { value: dayTex };
    earthMat.onBeforeCompile = shader => {
      shader.uniforms.uNightMap = nightUniform;
      shader.uniforms.uDayMap = dayUniform;
      shader.uniforms.uSunDir = sunUniform;
      shader.vertexShader = shader.vertexShader
        .replace(
          '#include <common>',
          '#include <common>\nvarying vec3 vWorldNormal;'
        )
        .replace(
          '#include <beginnormal_vertex>',
          '#include <beginnormal_vertex>\nvWorldNormal = normalize(mat3(modelMatrix) * objectNormal);'
        );
      shader.fragmentShader = shader.fragmentShader
        .replace(
          '#include <common>',
          '#include <common>\nuniform sampler2D uNightMap;\nuniform sampler2D uDayMap;\nuniform vec3 uSunDir;\nvarying vec3 vWorldNormal;'
        )
        .replace(
          '#include <tonemapping_fragment>',
          `
          vec3 dayTexel = texture2D(uDayMap, vUv).rgb;
          float oceanMask = smoothstep(0.01, 0.09, dayTexel.b - dayTexel.r);
          vec3 deepOceanTint = mix(vec3(1.0), vec3(0.54, 0.74, 1.18), oceanMask);
          gl_FragColor.rgb *= deepOceanTint;
          gl_FragColor.rgb = pow(max(gl_FragColor.rgb, vec3(0.0)), vec3(1.03));

          float dayFactor = dot(normalize(vWorldNormal), normalize(uSunDir));
          float nightMask = smoothstep(0.34, -0.16, dayFactor);
          vec3 nightSample = texture2D(uNightMap, vUv).rgb;
          float lightLum = dot(nightSample, vec3(0.299, 0.587, 0.114));
          float lightStrength = pow(smoothstep(0.018, 0.40, lightLum), 0.82);
          vec3 warmCityLights = mix(nightSample, vec3(1.0, 0.74, 0.32), 0.78) * lightStrength;
          gl_FragColor.rgb += warmCityLights * nightMask * 5.6;
          #include <tonemapping_fragment>
          `
        );
    };

    const earthMesh = new THREE.Mesh(earthGeo, earthMat);
    earthGroup.add(earthMesh);

    const cloudGeo = new THREE.SphereGeometry(1.011, segments, segments);
    const cloudMat = new THREE.MeshLambertMaterial({
      map: cloudTex,
      color: new THREE.Color(0xdce8ff),
      transparent: true,
      opacity: 0.38,
      depthWrite: false,
    });
    const cloudMesh = new THREE.Mesh(cloudGeo, cloudMat);
    earthGroup.add(cloudMesh);

    const atmosGeo = new THREE.SphereGeometry(1.025, segments, segments);
    const atmosMat = new THREE.ShaderMaterial({
      uniforms: {
        uSunDir: sunUniform,
      },
      vertexShader: `
        varying vec3 vNormalWorld;
        varying vec3 vViewDir;
        void main() {
          vec4 worldPos = modelMatrix * vec4(position, 1.0);
          vNormalWorld = normalize(mat3(modelMatrix) * normal);
          vViewDir = normalize(cameraPosition - worldPos.xyz);
          gl_Position = projectionMatrix * viewMatrix * worldPos;
        }
      `,
      fragmentShader: `
        uniform vec3 uSunDir;
        varying vec3 vNormalWorld;
        varying vec3 vViewDir;
        void main() {
          float rim = 1.0 - max(0.0, dot(vNormalWorld, vViewDir));
          float fresnel = pow(rim, 3.4);
          float sunSide = smoothstep(-0.35, 0.72, dot(vNormalWorld, normalize(uSunDir)));
          float alpha = fresnel * (0.32 + 0.68 * sunSide) * 0.92;
          gl_FragColor = vec4(0.22, 0.62, 1.0, alpha);
        }
      `,
      side: THREE.FrontSide,
      blending: THREE.AdditiveBlending,
      transparent: true,
      depthWrite: false,
    });
    const atmosMesh = new THREE.Mesh(atmosGeo, atmosMat);
    scene.add(atmosMesh);

    const flareCanvas = document.createElement('canvas');
    flareCanvas.width = 256;
    flareCanvas.height = 256;
    const fctx = flareCanvas.getContext('2d');
    const grad = fctx.createRadialGradient(128, 128, 2, 128, 128, 124);
    grad.addColorStop(0.0, 'rgba(255, 252, 238, 0.98)');
    grad.addColorStop(0.18, 'rgba(255, 214, 140, 0.66)');
    grad.addColorStop(0.45, 'rgba(120, 185, 255, 0.22)');
    grad.addColorStop(1.0, 'rgba(0, 0, 0, 0)');
    fctx.fillStyle = grad;
    fctx.fillRect(0, 0, 256, 256);
    const flareTex = new THREE.CanvasTexture(flareCanvas);
    flareTex.encoding = THREE.sRGBEncoding;
    const flareMat = new THREE.SpriteMaterial({
      map: flareTex,
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      depthTest: false,
      opacity: 0.92,
    });
    const sunriseSprite = new THREE.Sprite(flareMat);
    sunriseSprite.position.set(-0.71, 0.68, 0.12);
    sunriseSprite.scale.set(1.22, 0.92, 1);
    scene.add(sunriseSprite);

    function resize() {
      const rect = container.getBoundingClientRect();
      const width = Math.max(1, Math.round(rect.width));
      const height = Math.max(1, Math.round(rect.height));
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      const vFovRad = THREE.MathUtils.degToRad(camera.fov);
      const fitHeightDist = 1.08 / Math.tan(vFovRad / 2);
      const fitWidthDist = fitHeightDist / Math.max(0.5, camera.aspect);
      camera.position.set(0, 0, Math.max(fitHeightDist, fitWidthDist) * 1.12);
      camera.updateProjectionMatrix();
    }

    let resizeObserver = null;
    if (window.ResizeObserver) {
      resizeObserver = new ResizeObserver(resize);
      resizeObserver.observe(container);
    }
    window.addEventListener('resize', resize);
    resize();

    let rafId = null;
    let running = false;
    let lastTime = 0;

    function renderFrame(now) {
      if (!running) return;
      const dt = lastTime ? Math.min(0.05, (now - lastTime) / 1000) : 0.016;
      lastTime = now;
      if (!prefersReducedMotion) {
        earthMesh.rotation.y += dt * 0.045;
        cloudMesh.rotation.y += dt * 0.062;
      }
      renderer.render(scene, camera);
      if (!prefersReducedMotion) {
        rafId = requestAnimationFrame(renderFrame);
      }
    }

    function start() {
      if (running) return;
      running = true;
      lastTime = 0;
      resize();
      renderer.render(scene, camera);
      if (!prefersReducedMotion) {
        rafId = requestAnimationFrame(renderFrame);
      }
    }

    function stop() {
      running = false;
      if (rafId !== null) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
    }

    function handleMotionChange(event) {
      prefersReducedMotion = event.matches;
      if (prefersReducedMotion) {
        stop();
        renderer.render(scene, camera);
      } else if (document.getElementById('globeLanding') && !document.getElementById('globeLanding').classList.contains('hidden')) {
        running = false;
        start();
      }
    }

    if (reducedMotionQuery.addEventListener) {
      reducedMotionQuery.addEventListener('change', handleMotionChange);
    }

    function dispose() {
      stop();
      if (resizeObserver) resizeObserver.disconnect();
      window.removeEventListener('resize', resize);
      if (reducedMotionQuery.removeEventListener) {
        reducedMotionQuery.removeEventListener('change', handleMotionChange);
      }
      [earthGeo, cloudGeo, atmosGeo, starGeo].forEach(g => g.dispose());
      [earthMat, cloudMat, atmosMat, starMat, flareMat].forEach(m => m.dispose());
      [dayTex, nightTex, cloudTex, normalTex, flareTex].forEach(t => t.dispose());
      renderer.dispose();
    }

    return { start, stop, dispose };
  }

  window.BankingGlobeLanding = {
    init() {
      if (!state) state = createController();
      return state;
    },
    start() {
      if (!state) state = createController();
      state?.start();
    },
    stop() {
      state?.stop();
    },
    dispose() {
      state?.dispose();
      state = null;
    },
  };
})();
