/* SPILL film themes.
   Each film's palette + font live in config/films.json (theme block). This file draws the moving world behind the page.
   A theme effect = { scene(svgLayer) -> html string, start(canvas, ctx) -> stop() }.
   Respects prefers-reduced-motion: draws one still frame instead of animating. */
(function () {
  const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const rand = (a, b) => a + Math.random() * (b - a);

  function sprite(color, r) {            // soft glowing dot, pre-rendered once
    const c = document.createElement("canvas");
    c.width = c.height = r * 2;
    const g = c.getContext("2d");
    const grad = g.createRadialGradient(r, r, 0, r, r, r);
    grad.addColorStop(0, color.replace("ALPHA", "1"));
    grad.addColorStop(0.35, color.replace("ALPHA", "0.55"));
    grad.addColorStop(1, color.replace("ALPHA", "0"));
    g.fillStyle = grad;
    g.fillRect(0, 0, r * 2, r * 2);
    return c;
  }

  function loop(canvas, draw) {
    let raf = 0, t0 = performance.now(), alive = true;
    const ctx = canvas.getContext("2d");
    const size = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      canvas.width = innerWidth * dpr; canvas.height = innerHeight * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    size(); addEventListener("resize", size);
    const frame = now => {
      if (!alive) return;
      if (!document.hidden) draw(ctx, innerWidth, innerHeight, (now - t0) / 1000);
      if (!reduce) raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => { alive = false; cancelAnimationFrame(raf); removeEventListener("resize", size); ctx.clearRect(0, 0, canvas.width, canvas.height); };
  }

  /* ---------- ARCANE: emerald sorcery, a stone staircase rising to a glowing archway ---------- */
  const arcane = {
    scene: () => `
      <div class="fx-glow" style="background:
        radial-gradient(60% 45% at 50% 18%, rgba(61,255,143,.22), transparent 70%),
        radial-gradient(80% 60% at 50% 110%, rgba(20,120,60,.35), transparent 70%),
        radial-gradient(120% 90% at 50% 50%, transparent 55%, rgba(0,0,0,.85))"></div>
      <svg class="fx-stairs" viewBox="0 0 800 700" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
        <defs>
          <linearGradient id="arc-door" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#B8FFD6"/><stop offset=".45" stop-color="#3DFF8F"/><stop offset="1" stop-color="#0B3B20"/></linearGradient>
          <linearGradient id="arc-step" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1C3527"/><stop offset="1" stop-color="#07120B"/></linearGradient>
          <filter id="arc-blur"><feGaussianBlur stdDeviation="18"/></filter>
        </defs>
        <rect x="0" y="0" width="800" height="700" fill="none"/>
        <!-- pillars -->
        <path d="M60 700 L60 120 Q60 80 100 80 L130 80 L130 700 Z" fill="#06100A" stroke="#1F3B2A"/>
        <path d="M740 700 L740 120 Q740 80 700 80 L670 80 L670 700 Z" fill="#06100A" stroke="#1F3B2A"/>
        <!-- archway glow -->
        <ellipse class="fx-pulse" cx="400" cy="190" rx="120" ry="150" fill="#3DFF8F" opacity=".35" filter="url(#arc-blur)"/>
        <path d="M335 300 L335 170 Q335 100 400 90 Q465 100 465 170 L465 300 Z" fill="url(#arc-door)" opacity=".9"/>
        <path d="M318 302 L318 165 Q318 78 400 66 Q482 78 482 165 L482 302" fill="none" stroke="#2C5A3E" stroke-width="10"/>
        <!-- steps: widen toward the viewer -->
        ${Array.from({ length: 11 }, (_, i) => {
          const y = 300 + i * 38, half = 90 + i * 32, h = 38;
          return `<path d="M${400 - half} ${y} L${400 + half} ${y} L${400 + half + 16} ${y + h} L${400 - half - 16} ${y + h} Z" fill="url(#arc-step)" stroke="#3DFF8F" stroke-opacity="${(0.5 - i * 0.04).toFixed(2)}" stroke-width="1.2"/>`;
        }).join("")}
        <path d="M400 300 L400 700" stroke="#3DFF8F" stroke-opacity=".12" stroke-width="160" filter="url(#arc-blur)"/>
      </svg>`,
    start(canvas) {
      const ember = sprite("rgba(80,255,150,ALPHA)", 14);
      const gold = sprite("rgba(230,200,90,ALPHA)", 10);
      const embers = Array.from({ length: 130 }, () => ({ x: rand(0, 1), y: rand(0, 1), v: rand(0.02, 0.09), s: rand(0.3, 1.1), p: rand(0, 6.28), g: Math.random() < 0.15 }));
      const mists = Array.from({ length: 6 }, () => ({ x: rand(0, 1), y: rand(0.3, 1), r: rand(0.25, 0.5), v: rand(-0.01, 0.01) }));
      const glyphs = Array.from({ length: 24 }, (_, i) => ({ a: (i / 24) * Math.PI * 2, k: i % 4 }));
      let flash = 0, nextBolt = 4, bolt = null;
      return loop(canvas, (ctx, W, H, t) => {
        ctx.clearRect(0, 0, W, H);
        // drifting mist
        for (const m of mists) {
          const x = ((m.x + m.v * t) % 1.2 + 1.2) % 1.2 - 0.1, R = m.r * Math.max(W, H);
          const g = ctx.createRadialGradient(x * W, m.y * H, 0, x * W, m.y * H, R);
          g.addColorStop(0, "rgba(40,160,90,0.10)"); g.addColorStop(1, "rgba(40,160,90,0)");
          ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
        }
        // rotating sigil ring behind the title
        const cx = W / 2, cy = Math.min(H * 0.3, 280), R = Math.min(W, H) * 0.42;
        ctx.save(); ctx.translate(cx, cy); ctx.globalAlpha = 0.22; ctx.strokeStyle = "#3DFF8F"; ctx.lineWidth = 1.2;
        for (const [r, dir, dash] of [[R, 1, [2, 10]], [R * 0.82, -1, [18, 8]], [R * 0.64, 1, [1, 5]]]) {
          ctx.save(); ctx.rotate(dir * t * 0.08); ctx.setLineDash(dash); ctx.beginPath(); ctx.arc(0, 0, r, 0, 6.283); ctx.stroke(); ctx.restore();
        }
        ctx.setLineDash([]); ctx.rotate(-t * 0.05);
        for (const gph of glyphs) {
          ctx.save(); ctx.rotate(gph.a); ctx.translate(R * 0.91, 0); ctx.beginPath();
          if (gph.k === 0) { ctx.moveTo(-5, 5); ctx.lineTo(0, -6); ctx.lineTo(5, 5); ctx.closePath(); }
          else if (gph.k === 1) { ctx.moveTo(-6, 0); ctx.lineTo(6, 0); ctx.moveTo(0, -6); ctx.lineTo(0, 6); }
          else if (gph.k === 2) { ctx.arc(0, 0, 4, 0, 6.283); }
          else { ctx.moveTo(-5, -5); ctx.lineTo(5, 5); ctx.moveTo(5, -5); ctx.lineTo(-5, 5); }
          ctx.stroke(); ctx.restore();
        }
        ctx.restore();
        // embers rising
        ctx.globalCompositeOperation = "lighter";
        for (const e of embers) {
          const y = (((e.y - e.v * t) % 1) + 1) % 1, x = e.x + Math.sin(t * 0.7 + e.p) * 0.015;
          const a = 0.35 + 0.65 * Math.abs(Math.sin(t * 2 + e.p));
          ctx.globalAlpha = a * (0.3 + 0.7 * (1 - y));
          const sz = (e.g ? 10 : 14) * e.s;
          ctx.drawImage(e.g ? gold : ember, x * W - sz, y * H - sz, sz * 2, sz * 2);
        }
        ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
        // emerald lightning
        if (t > nextBolt && !reduce) {
          nextBolt = t + rand(6, 12); flash = 1;
          let x = rand(0.15, 0.85) * W, y = 0; bolt = [[x, y]];
          while (y < H * rand(0.3, 0.5)) { x += rand(-30, 30); y += rand(14, 34); bolt.push([x, y]); }
        }
        if (flash > 0.02) {
          ctx.fillStyle = `rgba(120,255,180,${flash * 0.12})`; ctx.fillRect(0, 0, W, H);
          if (bolt) {
            ctx.strokeStyle = `rgba(200,255,225,${flash})`; ctx.lineWidth = 2; ctx.shadowColor = "#3DFF8F"; ctx.shadowBlur = 18;
            ctx.beginPath(); bolt.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.stroke(); ctx.shadowBlur = 0;
          }
          flash *= 0.9;
        }
      });
    },
  };

  /* ---------- SANDSTORM: low sun, heat haze, dunes, wind-driven sand ---------- */
  const sandstorm = {
    scene: () => `
      <div class="fx-glow" style="background:
        linear-gradient(180deg, #3A1F0C 0%, #7A4318 38%, #C27A35 62%, #3A2210 100%)"></div>
      <svg class="fx-dunes" viewBox="0 0 1200 800" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
        <defs>
          <radialGradient id="sun" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#FFF4D6"/><stop offset=".35" stop-color="#FFD08A"/><stop offset="1" stop-color="#FFB060" stop-opacity="0"/></radialGradient>
          <filter id="haze" x="-10%" y="-10%" width="120%" height="120%">
            <feTurbulence type="fractalNoise" baseFrequency="0.012 0.06" numOctaves="2" seed="3">
              ${reduce ? "" : '<animate attributeName="baseFrequency" dur="9s" values="0.012 0.06;0.016 0.09;0.012 0.06" repeatCount="indefinite"/>'}
            </feTurbulence>
            <feDisplacementMap in="SourceGraphic" scale="6"/>
          </filter>
          <linearGradient id="d1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#B86F33"/><stop offset="1" stop-color="#7A4318"/></linearGradient>
          <linearGradient id="d2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8E5225"/><stop offset="1" stop-color="#4E2A10"/></linearGradient>
          <linearGradient id="d3" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5A3215"/><stop offset="1" stop-color="#1E1007"/></linearGradient>
        </defs>
        <g filter="url(#haze)">
          <circle cx="640" cy="270" r="300" fill="url(#sun)" opacity=".85"/>
          <circle cx="640" cy="270" r="78" fill="#FFF1CF" opacity=".9"/>
          <path class="fx-drift-slow" d="M-200 470 C 0 400, 160 430, 330 455 S 650 380, 820 430 S 1150 470, 1400 420 L1400 800 L-200 800 Z" fill="url(#d1)" opacity=".85"/>
        </g>
        <path class="fx-drift-mid" d="M-200 560 C 60 500, 260 520, 440 560 S 760 610, 940 540 S 1250 520, 1400 560 L1400 800 L-200 800 Z" fill="url(#d2)"/>
        <path d="M-50 620 C 150 600, 300 590, 470 640" fill="none" stroke="#E0A060" stroke-opacity=".35" stroke-width="2"/>
        <path class="fx-drift-fast" d="M-200 660 C 100 610, 380 640, 600 690 S 1000 650, 1400 680 L1400 800 L-200 800 Z" fill="url(#d3)"/>
      </svg>`,
    start(canvas) {
      const grains = Array.from({ length: 320 }, () => ({ x: rand(0, 1), y: rand(0, 1), v: rand(0.6, 1.6), l: rand(6, 22), a: rand(0.12, 0.5), w: rand(0.6, 1.6) }));
      const clouds = Array.from({ length: 5 }, () => ({ x: rand(0, 1), y: rand(0.35, 0.9), r: rand(0.3, 0.6), v: rand(0.015, 0.035) }));
      return loop(canvas, (ctx, W, H, t) => {
        ctx.clearRect(0, 0, W, H);
        const gust = 1 + 1.8 * Math.pow(Math.max(0, Math.sin(t * 0.35)), 6);
        // dust clouds rolling through
        for (const c of clouds) {
          const x = ((c.x + c.v * t * gust) % 1.4) - 0.2, R = c.r * Math.max(W, H);
          const g = ctx.createRadialGradient(x * W, c.y * H, 0, x * W, c.y * H, R);
          g.addColorStop(0, `rgba(214,150,80,${0.10 * gust})`); g.addColorStop(1, "rgba(214,150,80,0)");
          ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
        }
        // haze thickens in gusts
        ctx.fillStyle = `rgba(190,120,60,${0.05 * (gust - 1)})`; ctx.fillRect(0, 0, W, H);
        // wind-driven sand streaks
        ctx.lineCap = "round";
        for (const g of grains) {
          const sp = g.v * gust * 260;                       // px per second
          const x = ((g.x * (W + 200) + sp * t) % (W + 200)) - 100;
          const y = g.y * H + Math.sin(t * 1.3 + g.x * 20) * 6 + (x / W) * 18;
          const len = g.l * gust;
          ctx.strokeStyle = `rgba(255,214,160,${g.a})`; ctx.lineWidth = g.w;
          ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - len, y - len * 0.08); ctx.stroke();
        }
      });
    },
  };

  window.SPILL_THEMES = {
    effects: { arcane, sandstorm },
    apply(theme, media) {
      const root = document.documentElement.style;
      const map = { bg: "--bg", card: "--card", line: "--line", ink: "--ink", mute: "--mute", accent: "--acid", accent_ink: "--acid-ink", accent2: "--pink", glow: "--glow" };
      for (const [k, v] of Object.entries(map)) if (theme[k]) root.setProperty(v, theme[k]);
      root.setProperty("--display", `"${theme.display_font}", Anton, sans-serif`);
      root.setProperty("--display-weight", theme.display_weight || "400");
      document.body.dataset.effect = theme.effect;

      const layer = document.getElementById("fx-scene"), canvas = document.getElementById("fx-canvas"), back = document.getElementById("fx-backdrop");
      if (this._stop) this._stop();
      const fx = this.effects[theme.effect];
      layer.innerHTML = fx ? fx.scene() + '<div class="fx-shade"></div>' : "";
      const fit = () => layer.querySelectorAll("svg").forEach(svg => svg.setAttribute("preserveAspectRatio", innerWidth > innerHeight ? "xMidYMax meet" : "xMidYMax slice"));
      fit(); if (!this._fitBound) { addEventListener("resize", () => fit()); this._fitBound = true; }
      this._stop = fx ? fx.start(canvas) : null;
      // Official backdrop (TMDB or your own licensed image) sits behind everything, tinted to the theme
      if (media && media.backdrop) { back.style.backgroundImage = `url("${media.backdrop}")`; back.hidden = false; }
      else { back.style.backgroundImage = ""; back.hidden = true; }
      // transition burst
      const t = document.getElementById("fx-transition");
      t.className = ""; void t.offsetWidth; t.className = "go " + theme.effect;
    },
  };
})();
