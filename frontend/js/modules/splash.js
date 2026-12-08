/* Hello 3DNeko Studio — Cinematic Splash & Sound Import Module */

import { $, onRender, t, toast } from '../core/store.js';

/* =====================================================================
   MAINTAINER AUDIO CONFIG (Quick Finalization Switches)
   - SHOW_SOUND_PICKER : Set to `false` to hide the topbar "🔔 开屏音效" button
                         and lock Studio to your finalized splash sound below.
   - BUNDLED_AUDIO_URL : Optional static file under frontend/audio/, e.g.
                         '/static/audio/splash_meow.ogg'. Leave '' to use preset.
   - DEFAULT_SOUND_MODE: Built-in zero-dependency preset when no audio file is set:
                         'nekobell' | 'kitten' | 'chirp' | 'off'
   ===================================================================== */
const SHOW_SOUND_PICKER = true;
const BUNDLED_AUDIO_URL = '';
const DEFAULT_SOUND_MODE = 'nekobell';

const STORAGE_MODE_KEY = 'hello_3dneko_splash_sound_mode';
const STORAGE_AUDIO_KEY = 'hello_3dneko_splash_custom_audio';
const STORAGE_NAME_KEY = 'hello_3dneko_splash_custom_name';
const MAX_PERSIST_BYTES = 2 * 1024 * 1024; // 2 MB cap for localStorage persistence

const VALID_MODES = new Set(['nekobell', 'kitten', 'chirp', 'custom', 'off']);

let _timers = [];
let _audioCtx = null;
let _reverbNode = null;
let _glottalWave = null;
let _noiseBuffer = null;
let _activeNodes = [];
let _bundledAudioEl = null;
let _customAudioEl = null;
let _customObjectUrl = null;
let _soundMode = DEFAULT_SOUND_MODE;
let _customName = '';

function clearTimers() {
  _timers.forEach((id) => clearTimeout(id));
  _timers = [];
}

function schedule(fn, ms) {
  const id = setTimeout(fn, ms);
  _timers.push(id);
  return id;
}

function loadSavedSoundPrefs() {
  if (BUNDLED_AUDIO_URL) {
    _bundledAudioEl = new Audio(BUNDLED_AUDIO_URL);
  }
  _soundMode = DEFAULT_SOUND_MODE;
  if (!SHOW_SOUND_PICKER) return;

  try {
    const savedMode = localStorage.getItem(STORAGE_MODE_KEY);
    const savedData = localStorage.getItem(STORAGE_AUDIO_KEY);
    const savedName = localStorage.getItem(STORAGE_NAME_KEY) || '';
    if (savedData && savedData.startsWith('data:audio/')) {
      _customAudioEl = new Audio(savedData);
      _customName = savedName || 'custom-audio';
    }
    if (savedMode && VALID_MODES.has(savedMode)) {
      _soundMode = savedMode === 'custom' && !_customAudioEl ? DEFAULT_SOUND_MODE : savedMode;
    }
  } catch {
    _soundMode = DEFAULT_SOUND_MODE;
  }
}

function saveSoundMode(mode) {
  _soundMode = mode;
  try {
    localStorage.setItem(STORAGE_MODE_KEY, mode);
  } catch {
    // Ignore storage quota / privacy mode errors
  }
  syncSoundUI();
}

function ensureAudioEngine() {
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return null;
  if (!_audioCtx) {
    _audioCtx = new AC();

    // Warm glottal PeriodicWave for short kitten/chirp synth options
    const harmonics = 20;
    const real = new Float32Array(harmonics + 1);
    const imag = new Float32Array(harmonics + 1);
    for (let k = 1; k <= harmonics; k++) {
      imag[k] = 1 / Math.pow(k, 1.55);
    }
    _glottalWave = _audioCtx.createPeriodicWave(real, imag, { disableNormalization: false });

    const sr = _audioCtx.sampleRate;
    _noiseBuffer = _audioCtx.createBuffer(1, Math.floor(sr * 0.5), sr);
    const nd = _noiseBuffer.getChannelData(0);
    for (let i = 0; i < nd.length; i++) nd[i] = Math.random() * 2 - 1;

    // Short airy hall tail (~0.58s) so bell/meow feels spatial yet crisp
    const irLen = Math.floor(sr * 0.58);
    const irBuf = _audioCtx.createBuffer(2, irLen, sr);
    for (let ch = 0; ch < 2; ch++) {
      const data = irBuf.getChannelData(ch);
      let lp = 0;
      for (let i = 0; i < irLen; i++) {
        const env = Math.pow(1 - i / irLen, 3.1);
        const raw = (Math.random() * 2 - 1) * env;
        lp = lp * 0.72 + raw * 0.28;
        data[i] = lp;
      }
    }
    _reverbNode = _audioCtx.createConvolver();
    _reverbNode.buffer = irBuf;
    _reverbNode.connect(_audioCtx.destination);
  }
  return _audioCtx;
}

function unlockAudio() {
  const ctx = ensureAudioEngine();
  if (ctx && ctx.state === 'suspended') {
    ctx.resume().catch(() => {});
  }
}

function stopActiveSound() {
  _activeNodes.forEach((n) => {
    try { n.stop(); } catch {}
    try { n.disconnect(); } catch {}
  });
  _activeNodes = [];
  [_customAudioEl, _bundledAudioEl].forEach((el) => {
    if (!el) return;
    try {
      el.pause();
      el.currentTime = 0;
    } catch {}
  });
}

function synthesizeSplashSound(ctx, mode) {
  const now = ctx.currentTime + 0.012;

  // Default: Anime Neko Bell ("叮铃~♪" — crisp, bouncy Japanese collar bell chime)
  if (mode === 'nekobell') {
    const bellNotes = [
      { freq: 987.77, overtone: 2963.3, delay: 0.00, peak: 0.14, tail: 0.24 },  // B5
      { freq: 1318.51, overtone: 3955.5, delay: 0.075, peak: 0.18, tail: 0.56 }, // E6
      { freq: 1975.53, overtone: 3951.1, delay: 0.115, peak: 0.08, tail: 0.42 }, // B6 sparkle
    ];
    bellNotes.forEach((n) => {
      const t0 = now + n.delay;
      const main = ctx.createOscillator();
      main.type = 'sine';
      main.frequency.setValueAtTime(n.freq, t0);
      main.frequency.exponentialRampToValueAtTime(n.freq * 1.006, t0 + 0.04);

      const ov = ctx.createOscillator();
      ov.type = 'triangle';
      ov.frequency.setValueAtTime(n.overtone, t0);

      const gMain = ctx.createGain();
      gMain.gain.setValueAtTime(0.0001, t0);
      gMain.gain.linearRampToValueAtTime(n.peak, t0 + 0.01);
      gMain.gain.exponentialRampToValueAtTime(0.0001, t0 + n.tail);

      const gOv = ctx.createGain();
      gOv.gain.setValueAtTime(0.0001, t0);
      gOv.gain.linearRampToValueAtTime(n.peak * 0.22, t0 + 0.008);
      gOv.gain.exponentialRampToValueAtTime(0.0001, t0 + n.tail * 0.45);

      main.connect(gMain);
      ov.connect(gOv);
      gMain.connect(ctx.destination);
      gOv.connect(ctx.destination);
      if (_reverbNode) {
        const wet = ctx.createGain();
        wet.gain.value = 0.28;
        gMain.connect(wet);
        wet.connect(_reverbNode);
      }
      main.start(t0);
      ov.start(t0);
      main.stop(t0 + n.tail + 0.04);
      ov.stop(t0 + n.tail + 0.04);
      _activeNodes.push(main, ov);
    });
    return;
  }

  // Optional built-in short kitten & perky chirp synths for direct comparison
  const isChirp = mode === 'chirp';
  const dur = isChirp ? 0.26 : 0.30;

  const voiceGain = ctx.createGain();
  voiceGain.gain.setValueAtTime(0.0001, now);
  voiceGain.gain.linearRampToValueAtTime(0.20, now + 0.032);
  voiceGain.gain.linearRampToValueAtTime(0.40, now + dur * 0.34);
  voiceGain.gain.exponentialRampToValueAtTime(0.22, now + dur * 0.72);
  voiceGain.gain.exponentialRampToValueAtTime(0.0001, now + dur);

  const warmth = ctx.createBiquadFilter();
  warmth.type = 'lowpass';
  warmth.frequency.setValueAtTime(5200, now);
  warmth.Q.value = 0.7;

  const dryGain = ctx.createGain();
  dryGain.gain.value = 0.84;
  const wetGain = ctx.createGain();
  wetGain.gain.value = 0.18;

  voiceGain.connect(warmth);
  warmth.connect(dryGain);
  warmth.connect(wetGain);
  dryGain.connect(ctx.destination);
  if (_reverbNode) wetGain.connect(_reverbNode);

  const osc = ctx.createOscillator();
  osc.setPeriodicWave(_glottalWave);
  if (isChirp) {
    osc.frequency.setValueAtTime(690, now);
    osc.frequency.exponentialRampToValueAtTime(910, now + 0.06);
    osc.frequency.exponentialRampToValueAtTime(1120, now + 0.14);
    osc.frequency.exponentialRampToValueAtTime(1240, now + dur * 0.82);
    osc.frequency.exponentialRampToValueAtTime(1060, now + dur);
  } else {
    osc.frequency.setValueAtTime(710, now);
    osc.frequency.exponentialRampToValueAtTime(980, now + 0.055);
    osc.frequency.exponentialRampToValueAtTime(1160, now + dur * 0.38);
    osc.frequency.exponentialRampToValueAtTime(970, now + dur * 0.74);
    osc.frequency.exponentialRampToValueAtTime(840, now + dur);
  }

  const vib = ctx.createOscillator();
  const vibDepth = ctx.createGain();
  vib.frequency.value = 8.4;
  vibDepth.gain.setValueAtTime(0, now);
  vibDepth.gain.linearRampToValueAtTime(10, now + 0.08);
  vibDepth.gain.linearRampToValueAtTime(4, now + dur);
  vib.connect(vibDepth);
  vibDepth.connect(osc.frequency);

  const formants = isChirp
    ? [
        { q: 3.8, gain: 1.05, curve: [[0, 380], [0.04, 620], [0.13, 1080], [dur, 720]] },
        { q: 5.0, gain: 0.90, curve: [[0, 1450], [0.05, 2900], [0.15, 2350], [dur, 1780]] },
        { q: 6.0, gain: 0.30, curve: [[0, 3200], [0.12, 3750], [dur, 3300]] },
      ]
    : [
        { q: 3.8, gain: 1.05, curve: [[0, 360], [0.045, 580], [dur * 0.36, 1060], [dur * 0.75, 720], [dur, 520]] },
        { q: 5.0, gain: 0.90, curve: [[0, 1380], [0.05, 2820], [dur * 0.44, 1980], [dur, 1220]] },
        { q: 6.0, gain: 0.28, curve: [[0, 3150], [dur * 0.35, 3680], [dur, 2950]] },
      ];

  formants.forEach((f) => {
    const bp = ctx.createBiquadFilter();
    bp.type = 'bandpass';
    bp.Q.value = f.q;
    bp.frequency.setValueAtTime(f.curve[0][1], now);
    for (let i = 1; i < f.curve.length; i++) {
      bp.frequency.exponentialRampToValueAtTime(f.curve[i][1], now + f.curve[i][0]);
    }
    const fg = ctx.createGain();
    fg.gain.value = f.gain;
    osc.connect(bp);
    bp.connect(fg);
    fg.connect(voiceGain);
  });

  const breath = ctx.createBufferSource();
  breath.buffer = _noiseBuffer;
  const breathBp = ctx.createBiquadFilter();
  breathBp.type = 'bandpass';
  breathBp.frequency.value = 2850;
  breathBp.Q.value = 1.9;
  const breathGain = ctx.createGain();
  breathGain.gain.setValueAtTime(0.0001, now);
  breathGain.gain.linearRampToValueAtTime(0.042, now + 0.028);
  breathGain.gain.exponentialRampToValueAtTime(0.0001, now + dur * 0.78);
  breath.connect(breathBp);
  breathBp.connect(breathGain);
  breathGain.connect(voiceGain);

  osc.start(now);
  vib.start(now);
  breath.start(now);
  osc.stop(now + dur + 0.04);
  vib.stop(now + dur + 0.04);
  breath.stop(now + dur + 0.04);
  _activeNodes.push(osc, vib, breath);
}

export function playSplashSound(modeOverride) {
  const mode = modeOverride || _soundMode;
  if (mode === 'off') return;
  stopActiveSound();

  // Priority 1: Locally imported preview audio (when picker is enabled and selected)
  if (mode === 'custom' && _customAudioEl) {
    _customAudioEl.currentTime = 0;
    _customAudioEl.volume = 0.68;
    _customAudioEl.play().catch(() => {});
    return;
  }

  // Priority 2: Permanent maintainer-bundled audio under frontend/audio/
  if (!modeOverride && _bundledAudioEl) {
    _bundledAudioEl.currentTime = 0;
    _bundledAudioEl.volume = 0.68;
    _bundledAudioEl.play().catch(() => {});
    return;
  }

  const ctx = ensureAudioEngine();
  if (!ctx) return;
  if (ctx.state === 'suspended') {
    // On cold first load without a user gesture, browser blocks autoplay cleanly without errors
    ctx.resume().then(() => {
      if (ctx.state === 'running') synthesizeSplashSound(ctx, mode);
    }).catch(() => {});
    return;
  }
  synthesizeSplashSound(ctx, mode);
}

function getUnderlays() {
  return [$('onboarding-view'), $('studio-view')].filter(Boolean);
}

function setUnderlaysPre() {
  getUnderlays().forEach((el) => {
    el.classList.remove('splash-underlay-reveal', 'is-quick-skip');
    el.classList.add('splash-underlay-pre');
  });
}

function revealUnderlays(quickSkip = false) {
  getUnderlays().forEach((el) => {
    el.classList.remove('splash-underlay-pre', 'splash-underlay-reveal', 'is-quick-skip');
    void el.offsetWidth;
    el.classList.add('splash-underlay-reveal');
    if (quickSkip) el.classList.add('is-quick-skip');
  });
}

function cleanupUnderlays() {
  getUnderlays().forEach((el) => {
    el.classList.remove('splash-underlay-pre', 'splash-underlay-reveal', 'is-quick-skip');
  });
}

let _statusTimer = null;
function showPopoverStatus(msg) {
  const statusEl = $('splash-snd-status');
  if (statusEl) {
    statusEl.textContent = msg;
    statusEl.classList.remove('hidden');
    clearTimeout(_statusTimer);
    _statusTimer = setTimeout(() => statusEl.classList.add('hidden'), 3200);
  }
  toast(msg);
}

function closeSoundPopover() {
  const pop = $('splash-sound-popover');
  const btn = $('ob-btn-splash-sound');
  if (pop) pop.classList.add('hidden');
  if (btn) btn.setAttribute('aria-expanded', 'false');
}

function syncSoundUI() {
  const pop = $('splash-sound-popover');
  if (!pop) return;
  pop.querySelectorAll('[data-splash-sound]').forEach((el) => {
    el.classList.toggle('is-active', el.dataset.splashSound === _soundMode);
  });
  const customBar = $('splash-snd-custom-bar');
  const customNameEl = $('splash-snd-custom-name');
  if (customBar && customNameEl) {
    const hasCustom = Boolean(_customAudioEl);
    customBar.classList.toggle('hidden', !hasCustom);
    customBar.classList.toggle('is-active', hasCustom && _soundMode === 'custom');
    customNameEl.textContent = _customName;
  }
}

function handleAudioFileSelect(file) {
  if (!file) return;
  if (_customObjectUrl) {
    URL.revokeObjectURL(_customObjectUrl);
    _customObjectUrl = null;
  }
  _customName = file.name;

  const applyElement = (src, persisted) => {
    _customAudioEl = new Audio(src);
    saveSoundMode('custom');
    playSplashSound('custom');
    showPopoverStatus(persisted ? `${t('splashSndLoaded')}: ${file.name}` : `${t('splashSndLoadedSession')}: ${file.name}`);
  };

  if (file.size <= MAX_PERSIST_BYTES) {
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = typeof reader.result === 'string' ? reader.result : '';
      if (!dataUrl.startsWith('data:audio/')) {
        _customObjectUrl = URL.createObjectURL(file);
        applyElement(_customObjectUrl, false);
        return;
      }
      let persisted = false;
      try {
        localStorage.setItem(STORAGE_AUDIO_KEY, dataUrl);
        localStorage.setItem(STORAGE_NAME_KEY, file.name);
        persisted = true;
      } catch {
        // Fallback to in-memory playback if localStorage quota is exceeded
      }
      applyElement(dataUrl, persisted);
    };
    reader.readAsDataURL(file);
  } else {
    _customObjectUrl = URL.createObjectURL(file);
    applyElement(_customObjectUrl, false);
  }
}

function clearCustomAudio() {
  stopActiveSound();
  if (_customObjectUrl) {
    URL.revokeObjectURL(_customObjectUrl);
    _customObjectUrl = null;
  }
  _customAudioEl = null;
  _customName = '';
  try {
    localStorage.removeItem(STORAGE_AUDIO_KEY);
    localStorage.removeItem(STORAGE_NAME_KEY);
  } catch {}
  saveSoundMode(DEFAULT_SOUND_MODE);
}

export function initSplash() {
  loadSavedSoundPrefs();

  const toggleBtn = $('ob-btn-splash-sound');
  const pop = $('splash-sound-popover');
  const fileInput = $('splash-snd-file');

  if (!SHOW_SOUND_PICKER) {
    toggleBtn?.classList.add('hidden');
    pop?.classList.add('hidden');
    return;
  }

  syncSoundUI();

  toggleBtn?.addEventListener('click', (e) => {
    e.stopPropagation();
    unlockAudio();
    if (!pop) return;
    const isOpen = pop.classList.toggle('hidden') === false;
    toggleBtn.setAttribute('aria-expanded', String(isOpen));
    if (isOpen) syncSoundUI();
  });

  $('btn-splash-snd-close')?.addEventListener('click', closeSoundPopover);

  pop?.querySelectorAll('[data-splash-sound]').forEach((btn) => {
    btn.addEventListener('click', () => {
      unlockAudio();
      const mode = btn.dataset.splashSound;
      if (mode === 'custom' && !_customAudioEl) return;
      saveSoundMode(mode);
      if (mode !== 'off') playSplashSound(mode);
    });
  });

  $('btn-splash-snd-upload')?.addEventListener('click', () => {
    unlockAudio();
    if (fileInput) {
      fileInput.value = '';
      fileInput.click();
    }
  });

  fileInput?.addEventListener('change', (e) => {
    const file = e.target.files && e.target.files[0];
    if (file) handleAudioFileSelect(file);
  });

  $('btn-splash-snd-clear')?.addEventListener('click', () => {
    clearCustomAudio();
  });

  $('btn-splash-snd-test')?.addEventListener('click', () => {
    unlockAudio();
    if (_soundMode === 'off') saveSoundMode('nekobell');
    playSplashSound();
  });

  $('btn-splash-snd-replay')?.addEventListener('click', () => {
    unlockAudio();
    closeSoundPopover();
    playHelloNekoSplash(true);
  });

  document.addEventListener('click', (e) => {
    if (!pop || pop.classList.contains('hidden')) return;
    if (e.target.closest('#splash-sound-popover') || e.target.closest('#ob-btn-splash-sound')) return;
    closeSoundPopover();
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeSoundPopover();
  });

  onRender(syncSoundUI);
}

export function playHelloNekoSplash(force = false) {
  if (!force && sessionStorage.getItem('hello_3dneko_splashed') === '1') return;
  sessionStorage.setItem('hello_3dneko_splashed', '1');

  const el = $('splash-screen');
  if (!el) return;

  const aura = $('splash-aura');
  const horizon = $('splash-horizon');
  const spark = $('splash-spark');
  const wordGroup = $('splash-word-group');
  const wHello = $('splash-word-hello');
  const wNeko = $('splash-word-neko');
  const skipText = $('splash-skip-text');

  closeSoundPopover();
  clearTimers();
  stopActiveSound();
  if (force) unlockAudio();

  // Reset all stages cleanly for deterministic frame-0 replay
  el.classList.remove('hidden', 'is-exiting', 'is-quick-skip');
  aura?.classList.remove('is-lit', 'is-parting');
  horizon?.classList.remove('is-expanding', 'is-vanishing');
  spark?.classList.remove('is-sparking');
  wordGroup?.classList.remove('is-bloomed');
  wHello?.classList.remove('is-rising', 'is-settled', 'is-parting');
  wNeko?.classList.remove('is-rising', 'is-settled', 'is-parting');
  skipText?.classList.remove('is-visible');
  setUnderlaysPre();
  void el.offsetWidth;

  const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const T_LINE_START = reduced ? 80 : 500;
  const T_WORD_RISE = reduced ? 240 : 1900;
  const T_BLOOM_LINE = reduced ? 650 : 3780;
  const T_PART_EXIT = reduced ? 1650 : 6380;
  const T_EXIT_DUR = reduced ? 420 : 2480;
  const T_SKIP_DUR = reduced ? 360 : 750;

  const finishSplash = () => {
    el.classList.add('hidden');
    el.classList.remove('is-exiting', 'is-quick-skip');
    cleanupUnderlays();
  };

  const triggerExit = (immediateSkip = false) => {
    if (el.classList.contains('is-exiting')) return;
    clearTimers();
    if (immediateSkip) stopActiveSound();

    if (wHello?.classList.contains('is-rising') || wHello?.classList.contains('is-settled')) {
      wHello.classList.remove('is-rising');
      wNeko?.classList.remove('is-rising');
      wHello.classList.add('is-settled', 'is-parting');
      wNeko?.classList.add('is-settled', 'is-parting');
    }
    if (aura?.classList.contains('is-lit')) {
      aura.classList.add('is-parting');
    }
    if (horizon?.classList.contains('is-expanding')) {
      horizon.classList.remove('is-expanding');
      horizon.classList.add('is-vanishing');
    }
    if (immediateSkip) el.classList.add('is-quick-skip');
    el.classList.add('is-exiting');
    revealUnderlays(immediateSkip);
    schedule(finishSplash, immediateSkip ? T_SKIP_DUR : T_EXIT_DUR);
  };

  el.onclick = () => {
    unlockAudio();
    triggerExit(true);
  };

  // Act 2: Center spark + luminous hairline unfurls (zero halo yet)
  schedule(() => {
    spark?.classList.add('is-sparking');
    horizon?.classList.add('is-expanding');
  }, T_LINE_START);

  // Act 3: Hello Neko AND behind-glow emerge strictly TOGETHER
  schedule(() => {
    wHello?.classList.add('is-rising');
    wNeko?.classList.add('is-rising');
    aura?.classList.add('is-lit');
  }, T_WORD_RISE);

  // Act 4: Words 100% surfaced -> play Neko Bell (or imported sound) + agile in-place bloom + line dissolves
  schedule(() => {
    wHello?.classList.remove('is-rising');
    wNeko?.classList.remove('is-rising');
    wHello?.classList.add('is-settled');
    wNeko?.classList.add('is-settled');
    wordGroup?.classList.add('is-bloomed');
    horizon?.classList.remove('is-expanding');
    horizon?.classList.add('is-vanishing');
    skipText?.classList.add('is-visible');
    playSplashSound();
  }, T_BLOOM_LINE);

  // Act 5: Unified calm soft-focus exit & synchronized underlay reveal
  schedule(() => {
    triggerExit(false);
  }, T_PART_EXIT);
}
