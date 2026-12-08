/* Hello 3DNeko Studio — First-Entry Splash Animation Module */

import { $ } from '../core/store.js';

let _timerDismiss = null;
let _timerHide = null;

export function playHelloNekoSplash(force = false) {
  if (!force && sessionStorage.getItem('hello_3dneko_splashed') === '1') return;
  sessionStorage.setItem('hello_3dneko_splashed', '1');
  const el = $('splash-screen');
  if (!el) return;
  el.classList.remove('hidden', 'leaving');
  el.querySelectorAll('.splash-wordmark, .splash-sub, .splash-skip').forEach((node) => {
    node.style.animation = 'none';
    void node.offsetWidth;
    node.style.animation = '';
  });
  clearTimeout(_timerDismiss);
  clearTimeout(_timerHide);
  const dismiss = () => {
    clearTimeout(_timerDismiss);
    el.classList.add('leaving');
    _timerHide = setTimeout(() => el.classList.add('hidden'), 520);
  };
  el.onclick = dismiss;
  _timerDismiss = setTimeout(dismiss, 1650);
}
