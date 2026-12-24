// ---------------- AI Loader : Neural Pulse (Perfected) ----------------
(function () {
  const style = document.createElement("style");

  style.innerHTML = `
    #aiLoader {
      position: fixed;
      inset: 0;
      z-index: 99999; /* Higher z-index to ensure it covers everything */
      display: none;
      justify-content: center;
      align-items: center;
      background: var(--loader-bg);
      backdrop-filter: blur(8px); /* Adds a premium frosted glass effect */
      -webkit-backdrop-filter: blur(8px);
      transition: opacity 0.3s ease;
    }

    .pulse {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: clamp(8px, 2vw, 14px); /* Responsive spacing */
      height: 100px; /* Container height to prevent layout shifts */
    }

    .pulse span {
      /* Responsive width and height using clamp */
      width: clamp(6px, 1.5vw, 12px);
      height: clamp(35px, 8vw, 65px);
      background: var(--accent);
      border-radius: 20px; /* Fully rounded bars for a sleek look */
      animation: neuralPulse 1.2s infinite ease-in-out;
      transform-origin: center;
    }

    /* Staggered animation for the "wave" effect */
    .pulse span:nth-child(1) { animation-delay: -1.1s; }
    .pulse span:nth-child(2) { animation-delay: -1.0s; }
    .pulse span:nth-child(3) { animation-delay: -0.9s; }
    .pulse span:nth-child(4) { animation-delay: -0.8s; }

    @keyframes neuralPulse {
      0%, 100% {
        transform: scaleY(0.4);
        opacity: 0.3;
        filter: brightness(0.8);
      }
      50% {
        transform: scaleY(1.5); /* Increased scale for more dramatic "pulse" */
        opacity: 1;
        filter: brightness(1.2);
      }
    }

    :root {
      --loader-bg: rgba(255, 255, 255, 0.8);
      --accent: linear-gradient(180deg, #2979ff, #00e5ff);
    }

    [data-theme="dark"],
    .dark-mode {
      --loader-bg: rgba(10, 12, 22, 0.85);
      --accent: linear-gradient(180deg, #00e5ff, #2979ff);
    }
  `;

  document.head.appendChild(style);

  const el = document.createElement("div");
  el.id = "aiLoader";

  el.innerHTML = `
    <div class="pulse">
      <span></span>
      <span></span>
      <span></span>
      <span></span>
    </div>
  `;

  document.body.appendChild(el);

  window.AILoader = {
    show() {
      el.style.display = "flex";
      // Small timeout to allow for opacity transitions if you add them
      el.style.opacity = "1";
    },
    hide() {
      el.style.opacity = "0";
      setTimeout(() => {
        el.style.display = "none";
      }, 300);
    }
  };
})();

