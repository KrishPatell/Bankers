(() => {
  const container = document.querySelector('[data-conference-live-player]');
  if (!container) return;
  const section = container.parentElement;
  const promo = section.querySelector('[data-conference-promo]');
  const videoUrl = 'https://www.facebook.com/BankersVascularCentre/videos/1025267520204841/';
  const retryDelay = 30000;
  let attempt = 0;
  let playerId = '';
  let sdk;
  let retryTimer;
  let loading = false;
  let available = false;
  let subscriptions = [];

  function showPromo() {
    const wasLive = available;
    available = false;
    section.classList.remove('is-live');
    container.setAttribute('aria-hidden', 'true');
    container.inert = true;
    if (wasLive && promo) promo.play().catch(() => {});
  }

  function showPlayer() {
    available = true;
    if (promo) promo.pause();
    clearTimeout(retryTimer);
    section.classList.add('is-live');
    container.removeAttribute('aria-hidden');
    container.inert = false;
  }

  function retry() {
    clearTimeout(retryTimer);
    retryTimer = setTimeout(() => {
      if (!available) {
        if (sdk) mountPlayer();
        else loadSdk();
      }
    }, retryDelay);
  }

  function mountPlayer() {
    showPromo();
    subscriptions.forEach(subscription => subscription.release());
    subscriptions = [];
    playerId = `bng-live-${++attempt}`;
    const player = document.createElement('div');
    player.id = playerId;
    player.className = 'fb-video';
    player.dataset.href = videoUrl;
    player.dataset.width = String(Math.max(220, Math.round(container.clientWidth)));
    player.dataset.allowfullscreen = 'true';
    player.dataset.autoplay = 'true';
    player.dataset.showText = 'false';
    container.replaceChildren(player);
    sdk.XFBML.parse(container);
    retry();
  }

  function handleReady(message) {
    if (message.type !== 'video' || message.id !== playerId) return;
    const currentId = playerId;
    const player = message.instance;
    let failed = false;
    function ready() {
      if (!failed && currentId === playerId) showPlayer();
    }
    subscriptions.push(player.subscribe('startedPlaying', ready));
    subscriptions.push(player.subscribe('error', () => {
      if (currentId !== playerId) return;
      failed = true;
      showPromo();
      retry();
    }));
    try {
      player.mute();
      player.play();
    } catch (error) {
      // Browsers can require a visitor gesture to start playback.
    }
    // A ready player can be shown even on devices that block autoplay.
    // Give the player a moment to report a Facebook playback error first.
    setTimeout(ready, 2000);
  }

  function loadSdk() {
    if (loading) return;
    loading = true;
    window.fbAsyncInit = () => {
      sdk = window.FB;
      sdk.init({ xfbml: false, version: 'v24.0' });
      sdk.Event.subscribe('xfbml.ready', handleReady);
      loading = false;
      mountPlayer();
    };
    const script = document.createElement('script');
    script.src = 'https://connect.facebook.net/en_US/sdk.js';
    script.async = true;
    script.onerror = () => {
      loading = false;
      script.remove();
      retry();
    };
    document.head.appendChild(script);
  }

  loadSdk();
})();