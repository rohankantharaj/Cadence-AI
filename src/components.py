"""Bidirectional Streamlit Components v2 widgets (a11y, cam+mic gate, video presentation proctoring, live speech)."""

from __future__ import annotations

from typing import Any, Callable

import streamlit as st

_COMPONENT_CACHE: dict[tuple[int, str], Callable[..., Any]] = {}


def _ensure_component(
    name: str,
    *,
    html: str | None = None,
    css: str | None = None,
    js: str | None = None,
    isolate_styles: bool = True,
) -> Callable[..., Any]:
    """Register a components.v2 widget once per active Streamlit BidiComponentManager."""
    manager = st.components.v2.get_bidi_component_manager()
    cache_key = (id(manager), name)
    if cache_key not in _COMPONENT_CACHE or manager.get(name) is None:
        _COMPONENT_CACHE[cache_key] = st.components.v2.component(
            name,
            html=html,
            css=css,
            js=js,
            isolate_styles=isolate_styles,
        )
    return _COMPONENT_CACHE[cache_key]


# ── 1. Accessibility DOM Sync (applies Dark Mode, High Contrast, Font Scale, RTL) ──
_A11Y_JS = """
export default function(component) {
  const { data } = component;
  if (!data) return;
  const body = document.body;
  const root = document.documentElement;
  body.classList.toggle('dm', Boolean(data.dark));
  body.classList.toggle('hc', Boolean(data.hc));
  if (data.font_px) {
    root.style.fontSize = data.font_px;
    body.style.fontSize = data.font_px;
  }
  if (data.lang) {
    root.setAttribute('lang', data.lang);
    body.setAttribute('lang', data.lang);
  }
  if (data.rtl !== undefined) {
    const dir = data.rtl ? 'rtl' : 'ltr';
    root.setAttribute('dir', dir);
    body.style.direction = dir;
  }
  if (data.exit_fullscreen && document.fullscreenElement && document.exitFullscreen) {
    try {
      const p = document.exitFullscreen();
      if (p && typeof p.catch === 'function') p.catch(() => {});
    } catch (_e) {}
  }
}
"""


def mount_a11y_sync(
    dark: bool,
    hc: bool,
    font_px: str,
    lang: str,
    rtl: bool,
    exit_fullscreen: bool = False,
) -> None:
    """Sync accessibility preferences onto document.body and document.documentElement."""
    comp = _ensure_component(
        "carbon_a11y_dom_sync",
        js=_A11Y_JS,
        isolate_styles=False,
    )
    comp(
        key="a11y_sync",
        data={
            "dark": bool(dark),
            "hc": bool(hc),
            "font_px": font_px,
            "lang": lang,
            "rtl": bool(rtl),
            "exit_fullscreen": bool(exit_fullscreen),
        },
    )


# ── 2. Camera & Microphone Pre-Flight Readiness Gate ────────────────────────────
_CAM_GATE_HTML = """
<div class="cg-wrap">
  <div class="cg-video-box">
    <video id="cgVid" autoplay playsinline muted></video>
    <div id="cgOverlay" class="cg-overlay"><span>Click <strong>Test Camera &amp; Mic</strong> below to verify video and audio before entering</span></div>
  </div>
  <div class="cg-checks">
    <div class="cg-check-item">
      <span class="cg-check-lbl">CAMERA</span>
      <span id="cgCamPill" class="cg-pill warn">Pending</span>
    </div>
    <div class="cg-check-item">
      <span class="cg-check-lbl">MICROPHONE</span>
      <span id="cgMicPill" class="cg-pill warn">Pending</span>
    </div>
    <div class="cg-check-item">
      <span class="cg-check-lbl">SPEECH MODE</span>
      <span id="cgSrPill" class="cg-pill info">Checking...</span>
    </div>
  </div>
  <div class="cg-meter-box">
    <div class="cg-meter-head">
      <span>Microphone Input Level (speak to test)</span>
      <span id="cgMicLevelTxt">0%</span>
    </div>
    <div class="cg-meter-track">
      <div id="cgMicBar" class="cg-meter-fill"></div>
    </div>
  </div>
  <div id="cgStatus" class="cg-status warn">Waiting for camera &amp; microphone check</div>
  <div class="cg-actions">
    <button id="cgStartBtn" type="button" class="cg-btn secondary">Test Camera &amp; Mic</button>
    <button id="cgMicOnlyBtn" type="button" class="cg-btn ghost">Test Mic Only</button>
    <button id="cgConfirmBtn" type="button" class="cg-btn primary" disabled>Enter Interview Room</button>
  </div>
</div>
"""

_CAM_GATE_CSS = """
.cg-wrap {
  font-family: "IBM Plex Sans", system-ui, sans-serif;
  max-width: 580px;
  margin: 0.4rem auto 0;
}
.cg-video-box {
  background: #161616;
  border: 1px solid #393939;
  border-radius: 6px;
  overflow: hidden;
  position: relative;
  aspect-ratio: 16 / 10;
}
#cgVid {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.cg-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 1.2rem;
  background: #161616;
  color: #C6C6C6;
  font-size: 0.88rem;
}
.cg-checks {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.5rem;
  margin-top: 0.7rem;
}
.cg-check-item {
  background: #F4F5F8;
  border: 1px solid #DCE1EA;
  border-radius: 4px;
  padding: 0.45rem 0.6rem;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
.cg-check-lbl {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.64rem;
  font-weight: 600;
  color: #525252;
  letter-spacing: 0.05em;
}
.cg-pill {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.72rem;
  font-weight: 600;
}
.cg-pill.ok { color: #0E6027; }
.cg-pill.warn { color: #8A5A00; }
.cg-pill.err { color: #A2191F; }
.cg-pill.info { color: #0043CE; }
.cg-meter-box {
  margin-top: 0.65rem;
  background: #F4F5F8;
  border: 1px solid #DCE1EA;
  border-radius: 4px;
  padding: 0.5rem 0.7rem;
}
.cg-meter-head {
  display: flex;
  justify-content: space-between;
  font-size: 0.74rem;
  color: #393939;
  font-weight: 600;
  margin-bottom: 0.35rem;
}
.cg-meter-track {
  height: 8px;
  background: #DCE1EA;
  border-radius: 999px;
  overflow: hidden;
}
.cg-meter-fill {
  height: 100%;
  width: 0%;
  background: linear-gradient(90deg, #0F62FE 0%, #007D79 70%, #24A148 100%);
  transition: width 80ms linear;
}
.cg-status {
  margin-top: 0.65rem;
  padding: 0.55rem 0.85rem;
  border-radius: 4px;
  font-size: 0.82rem;
  font-weight: 500;
  text-align: center;
}
.cg-status.warn {
  background: #FFF8E1;
  border: 1px solid #F1C21B;
  color: #6B4F00;
}
.cg-status.ok {
  background: #DEFBE6;
  border: 1px solid #24A148;
  color: #0E6027;
}
.cg-status.err {
  background: #FFF1F1;
  border: 1px solid #DA1E28;
  color: #A2191F;
}
.cg-actions {
  display: grid;
  grid-template-columns: 1fr 0.85fr 1.15fr;
  gap: 0.55rem;
  margin-top: 0.7rem;
}
.cg-btn {
  padding: 0.62rem 0.8rem;
  border-radius: 4px;
  font-size: 0.83rem;
  font-weight: 600;
  cursor: pointer;
  border: none;
  font-family: inherit;
}
.cg-btn.secondary {
  background: #393939;
  color: #FFFFFF;
}
.cg-btn.secondary:hover { background: #525252; }
.cg-btn.ghost {
  background: #E0E0E0;
  color: #161616;
}
.cg-btn.ghost:hover { background: #CACACA; }
.cg-btn.primary {
  background: #0F62FE;
  color: #FFFFFF;
}
.cg-btn.primary:hover:not(:disabled) { background: #0043CE; }
.cg-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
"""

_CAM_GATE_JS = """
export default function(component) {
  const { parentElement, setTriggerValue } = component;
  const vid = parentElement.querySelector('#cgVid');
  const overlay = parentElement.querySelector('#cgOverlay');
  const statusEl = parentElement.querySelector('#cgStatus');
  const camPill = parentElement.querySelector('#cgCamPill');
  const micPill = parentElement.querySelector('#cgMicPill');
  const srPill = parentElement.querySelector('#cgSrPill');
  const micBar = parentElement.querySelector('#cgMicBar');
  const micLevelTxt = parentElement.querySelector('#cgMicLevelTxt');
  const startBtn = parentElement.querySelector('#cgStartBtn');
  const micOnlyBtn = parentElement.querySelector('#cgMicOnlyBtn');
  const confirmBtn = parentElement.querySelector('#cgConfirmBtn');

  let activeStream = null;
  let audioCtx = null;
  let meterRaf = null;
  let camReady = false;
  let micReady = false;

  const hasWebSpeech = Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
  const isBrave = Boolean(navigator.brave);
  if (hasWebSpeech && !isBrave) {
    srPill.className = 'cg-pill ok';
    srPill.textContent = 'Live + Audio Rec';
  } else {
    srPill.className = 'cg-pill info';
    srPill.textContent = 'Use Audio Rec Tab';
  }

  function stopStream() {
    if (meterRaf) {
      cancelAnimationFrame(meterRaf);
      meterRaf = null;
    }
    if (audioCtx) {
      try { audioCtx.close(); } catch (_e) {}
      audioCtx = null;
    }
    if (activeStream) {
      activeStream.getTracks().forEach((t) => t.stop());
      activeStream = null;
    }
    micBar.style.width = '0%';
    micLevelTxt.textContent = '0%';
  }

  function startMicMeter(stream) {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      audioCtx = new AC();
      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      const dataArr = new Uint8Array(analyser.frequencyBinCount);

      function tick() {
        if (!audioCtx) return;
        analyser.getByteFrequencyData(dataArr);
        let sum = 0;
        for (let i = 0; i < dataArr.length; i++) sum += dataArr[i];
        const avg = sum / dataArr.length;
        const pct = Math.min(100, Math.round((avg / 68) * 100));
        micBar.style.width = pct + '%';
        micLevelTxt.textContent = pct + '%';
        meterRaf = requestAnimationFrame(tick);
      }
      tick();
    } catch (_e) {}
  }

  async function runCheck(wantVideo) {
    stopStream();
    camReady = false;
    micReady = false;

    try {
      activeStream = await navigator.mediaDevices.getUserMedia({
        video: wantVideo,
        audio: { echoCancellation: true, noiseSuppression: true },
      });
      const hasV = activeStream.getVideoTracks().length > 0;
      const hasA = activeStream.getAudioTracks().length > 0;

      if (hasV) {
        vid.srcObject = activeStream;
        overlay.style.display = 'none';
        camReady = true;
        camPill.className = 'cg-pill ok';
        camPill.textContent = 'Active';
      } else {
        overlay.style.display = 'flex';
        overlay.innerHTML = 'Audio-only check active (no webcam stream)';
        camPill.className = 'cg-pill warn';
        camPill.textContent = wantVideo ? 'Unavailable' : 'Skipped';
      }

      if (hasA) {
        micReady = true;
        micPill.className = 'cg-pill ok';
        micPill.textContent = 'Active';
        startMicMeter(activeStream);
      } else {
        micPill.className = 'cg-pill err';
        micPill.textContent = 'No Mic';
      }

      if (micReady) {
        statusEl.className = 'cg-status ok';
        statusEl.textContent = camReady
          ? 'Camera & microphone verified — speak briefly to confirm the level bar moves, then enter'
          : 'Microphone verified — you can enter the interview room now';
        confirmBtn.disabled = false;
      } else {
        statusEl.className = 'cg-status err';
        statusEl.textContent = 'No microphone detected — check browser mic permissions';
        confirmBtn.disabled = true;
      }
    } catch (err) {
      if (wantVideo) {
        camPill.className = 'cg-pill err';
        camPill.textContent = 'Denied / Missing';
      }
      micPill.className = 'cg-pill err';
      micPill.textContent = 'Check Failed';
      statusEl.className = 'cg-status err';
      statusEl.textContent =
        'Device access failed (' +
        (err && err.message ? err.message : err) +
        '). Allow Camera/Mic in browser site settings, or click Test Mic Only.';
    }
  }

  startBtn.onclick = () => runCheck(true);
  micOnlyBtn.onclick = () => runCheck(false);

  confirmBtn.onclick = () => {
    confirmBtn.disabled = true;
    try {
      const el = document.documentElement;
      if (el && el.requestFullscreen && !document.fullscreenElement) {
        const fsPromise = el.requestFullscreen();
        if (fsPromise && typeof fsPromise.catch === 'function') fsPromise.catch(() => {});
      }
    } catch (_e) {}
    const payload = { ok: true, cam_ok: camReady, mic_ok: micReady, ts: Date.now() };
    stopStream();
    setTriggerValue('confirmed', payload);
  };

  return () => {
    stopStream();
  };
}
"""


def mount_camera_gate(on_confirmed=None):
    """Render the webcam + microphone verification gate and return ComponentResult."""
    comp = _ensure_component(
        "carbon_camera_gate",
        html=_CAM_GATE_HTML,
        css=_CAM_GATE_CSS,
        js=_CAM_GATE_JS,
    )
    return comp(
        key="camera_gate_widget",
        on_confirmed_change=on_confirmed or (lambda: None),
    )


# ── 3. Silent Client-Side Vision Monitor (FaceMesh + Hands + Under-Cam Gaze Alert) ─
_PROCTOR_HTML = """
<div class="pc-shell">
  <div class="pc-head">
    <span class="pc-badge">● STUDIO CAM</span>
    <span id="pcState" class="pc-pill init">Connecting...</span>
  </div>
  <video id="pcVid" autoplay playsinline muted></video>
  <div id="pcGazeBar" class="pc-gaze-bar ok">
    <span id="pcGazeMsg">● Gaze: Focused on screen</span>
    <span id="pcGazeCnt" class="pc-gaze-cnt">Alerts: 0</span>
  </div>
</div>
"""

_PROCTOR_CSS = """
.pc-shell {
  background: #0B0F17;
  border: 1px solid #263248;
  border-radius: 8px;
  overflow: hidden;
  position: relative;
  font-family: "IBM Plex Mono", monospace;
}
.pc-head {
  position: absolute;
  top: 10px;
  left: 10px;
  right: 10px;
  z-index: 10;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  pointer-events: none;
}
.pc-badge {
  background: rgba(15, 98, 254, 0.88);
  color: #FFFFFF;
  font-size: 0.62rem;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: 999px;
  letter-spacing: 0.06em;
}
.pc-pill {
  font-size: 0.64rem;
  font-weight: 600;
  padding: 3px 9px;
  border-radius: 999px;
  background: rgba(11, 15, 23, 0.78);
  border: 1px solid rgba(255, 255, 255, 0.16);
}
.pc-pill.init { color: #A6C8FF; }
.pc-pill.ok { color: #6EE7B7; }
.pc-pill.warn { color: #FCA5A5; }
#pcVid {
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  display: block;
  background: #0B0F17;
  transform: scaleX(-1);
}
.pc-gaze-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.45rem 0.7rem;
  font-size: 0.7rem;
  font-weight: 600;
  border-top: 1px solid #263248;
  transition: background-color 0.2s ease, color 0.2s ease;
}
.pc-gaze-bar.ok {
  background: #0F172A;
  color: #6EE7B7;
}
.pc-gaze-bar.warn {
  background: #3B0A10;
  color: #FFB3B8;
  border-top-color: #DA1E28;
}
.pc-gaze-cnt {
  background: rgba(255, 255, 255, 0.1);
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 0.64rem;
  white-space: nowrap;
}
"""

_PROCTOR_JS = """
export default function(component) {
  const { parentElement, setTriggerValue } = component;
  const vid = parentElement.querySelector('#pcVid');
  const pill = parentElement.querySelector('#pcState');
  const gazeBar = parentElement.querySelector('#pcGazeBar');
  const gazeMsg = parentElement.querySelector('#pcGazeMsg');
  const gazeCnt = parentElement.querySelector('#pcGazeCnt');

  let disposed = false;
  let stream = null;
  let rafId = null;
  let lastStatsSentAt = 0;
  let totalAlerts = 0;

  // Client-side aggregated behavioral & presentation telemetry (no video frames leave browser)
  let totalFrames = 0;
  let faceFrames = 0;
  let eyeOkFrames = 0;
  let postureSum = 0;
  let composureSum = 0;
  let prevCenterX = null;
  let prevCenterY = null;
  let latestFaceBox = null;
  let handNearFaceStreak = 0;
  let exprOddStreak = 0;
  let awayStreak = 0;
  let noFaceStreak = 0;

  const eventCounts = {
    looking_away: 0,
    no_face: 0,
    hand_near_face: 0,
    unusual_expression: 0,
    head_tilt: 0,
    multiple_faces: 0,
  };
  const lastLoggedAt = {};
  const recentLog = [];

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      if (document.querySelector('script[src="' + src + '"]')) {
        resolve();
        return;
      }
      const s = document.createElement('script');
      s.src = src;
      s.crossOrigin = 'anonymous';
      s.onload = () => resolve();
      s.onerror = () => reject(new Error('Failed to load ' + src));
      document.head.appendChild(s);
    });
  }

  function recordBehavior(key, label) {
    const now = Date.now();
    gazeBar.className = 'pc-gaze-bar warn';
    gazeMsg.textContent = '⚠ ' + label;
    if (now - (lastLoggedAt[key] || 0) < 5500) return;
    lastLoggedAt[key] = now;
    eventCounts[key] = (eventCounts[key] || 0) + 1;
    totalAlerts += 1;
    gazeCnt.textContent = 'Alerts: ' + totalAlerts;
    const t = new Date();
    const hhmmss = t.toTimeString().slice(0, 8);
    recentLog.push({ time: hhmmss, reason: key, label: label });
    if (recentLog.length > 25) recentLog.shift();
  }

  function clearGazeAlert() {
    gazeBar.className = 'pc-gaze-bar ok';
    gazeMsg.textContent = '● Gaze: Focused on screen';
  }

  function isUiBusy() {
    if (window.__cadenceSpeechBusy) return true;
    if (document.querySelector('[data-testid="stStatusWidget"]')) return true;
    const audios = document.querySelectorAll('audio');
    for (let i = 0; i < audios.length; i++) {
      if (!audios[i].paused && !audios[i].ended) return true;
    }
    const active = document.activeElement;
    if (active && (active.tagName === 'TEXTAREA' || active.tagName === 'INPUT')) {
      return true;
    }
    return false;
  }

  function emitSummary(force) {
    const now = Date.now();
    const eyePct = faceFrames > 0 ? Math.round((eyeOkFrames / faceFrames) * 100) : 0;
    const posturePct = faceFrames > 0 ? Math.round(postureSum / faceFrames) : 0;
    const composurePct = faceFrames > 0 ? Math.round(composureSum / faceFrames) : 0;
    const presPct = totalFrames > 0 ? Math.round((faceFrames / totalFrames) * 100) : 0;

    const payload = {
      eye_contact: eyePct,
      posture: posturePct,
      engagement: composurePct,
      presence: presPct,
      samples: totalFrames,
      counts: Object.assign({}, eventCounts),
      events: recentLog.slice(-15),
      ts: now,
    };
    window.__cadenceProctorStats = payload;

    // Only trigger Streamlit reruns when the UI is idle so we never abort in-flight API calls, typing, or AI audio
    if (!force && (totalFrames < 10 || now - lastStatsSentAt < 25000 || isUiBusy())) return;
    lastStatsSentAt = now;

    setTriggerValue('presentation_stats', payload);
  }

  async function start() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      if (disposed) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      vid.srcObject = stream;
      await vid.play();
      pill.className = 'pc-pill ok';
      pill.textContent = 'Camera Active';

      await loadScript('https://cdn.jsdelivr.net/npm/@mediapipe/face_mesh/face_mesh.js');
      try {
        await loadScript('https://cdn.jsdelivr.net/npm/@mediapipe/hands/hands.js');
      } catch (_he) {}
      if (disposed || typeof window.FaceMesh === 'undefined') return;

      const faceMesh = new window.FaceMesh({
        locateFile: (f) => 'https://cdn.jsdelivr.net/npm/@mediapipe/face_mesh/' + f,
      });
      faceMesh.setOptions({
        maxNumFaces: 2,
        refineLandmarks: false,
        minDetectionConfidence: 0.5,
        minTrackingConfidence: 0.5,
      });

      let handsDetector = null;
      if (typeof window.Hands !== 'undefined') {
        try {
          handsDetector = new window.Hands({
            locateFile: (f) => 'https://cdn.jsdelivr.net/npm/@mediapipe/hands/' + f,
          });
          handsDetector.setOptions({
            maxNumHands: 2,
            modelComplexity: 0,
            minDetectionConfidence: 0.52,
            minTrackingConfidence: 0.5,
          });
          handsDetector.onResults((hRes) => {
            if (disposed || !latestFaceBox) return;
            const hands = hRes.multiHandLandmarks || [];
            let touchingFace = false;
            for (let h = 0; h < hands.length; h++) {
              const pts = hands[h];
              for (let p = 0; p < pts.length; p++) {
                const pt = pts[p];
                if (
                  pt.x >= latestFaceBox.minX &&
                  pt.x <= latestFaceBox.maxX &&
                  pt.y >= latestFaceBox.minY &&
                  pt.y <= latestFaceBox.maxY
                ) {
                  touchingFace = true;
                  break;
                }
              }
              if (touchingFace) break;
            }
            if (touchingFace) {
              handNearFaceStreak += 1;
              if (handNearFaceStreak >= 2) {
                recordBehavior('hand_near_face', 'Hand or finger near face, nose, or mouth');
              }
            } else {
              handNearFaceStreak = 0;
            }
          });
        } catch (_e) {
          handsDetector = null;
        }
      }

      faceMesh.onResults((results) => {
        if (disposed) return;
        totalFrames += 1;
        const faces = results.multiFaceLandmarks || [];

        if (faces.length === 0) {
          latestFaceBox = null;
          prevCenterX = null;
          prevCenterY = null;
          noFaceStreak += 1;
          if (noFaceStreak >= 4) {
            recordBehavior('no_face', 'Face out of frame or camera blocked');
          }
          emitSummary(false);
          return;
        }

        noFaceStreak = 0;
        faceFrames += 1;

        if (faces.length > 1) {
          recordBehavior('multiple_faces', 'Multiple faces detected in camera frame');
        }

        const lm = faces[0];
        const nose = lm[1];
        const leftCheek = lm[234];
        const rightCheek = lm[454];
        const forehead = lm[10];
        const chin = lm[152];
        const faceW = Math.abs(leftCheek.x - rightCheek.x) + 0.001;
        const faceH = Math.abs(chin.y - forehead.y) + 0.001;
        const centerX = (leftCheek.x + rightCheek.x) / 2;
        const centerY = nose.y;

        latestFaceBox = {
          minX: Math.min(leftCheek.x, rightCheek.x) - faceW * 0.14,
          maxX: Math.max(leftCheek.x, rightCheek.x) + faceW * 0.14,
          minY: forehead.y - faceH * 0.10,
          maxY: chin.y + faceH * 0.10,
        };

        // 1. Gaze & head orientation (Yaw, Pitch, Roll)
        const yawRatio = Math.abs(nose.x - centerX) / faceW;
        const leftEye = lm[159];
        const rightEye = lm[386];
        const eyeMidY = (leftEye.y + rightEye.y) / 2;
        const pitchDev = Math.abs(nose.y - eyeMidY);
        const eyeDist = Math.abs(rightEye.x - leftEye.x) + 0.001;
        const rollSlope = Math.abs(rightEye.y - leftEye.y) / eyeDist;

        const isLooking = yawRatio <= 0.17 && pitchDev <= 0.14;
        if (isLooking) {
          eyeOkFrames += 1;
          awayStreak = 0;
          if (handNearFaceStreak === 0 && exprOddStreak === 0 && faces.length === 1 && rollSlope <= 0.20) {
            clearGazeAlert();
          }
        } else {
          awayStreak += 1;
          if (awayStreak >= 3) {
            recordBehavior('looking_away', 'Looking away from the screen');
          }
        }

        if (rollSlope > 0.20) {
          recordBehavior('head_tilt', 'Noticeable head tilt or slouching');
        }

        // 2. Posture & framing stability
        let movement = 0;
        if (prevCenterX !== null && prevCenterY !== null) {
          movement = Math.hypot(centerX - prevCenterX, centerY - prevCenterY);
        }
        prevCenterX = centerX;
        prevCenterY = centerY;
        const centerOffset = Math.hypot(centerX - 0.5, centerY - 0.48);
        const framePosture = Math.max(30, Math.min(100, 100 - movement * 450 - centerOffset * 45 - (rollSlope > 0.2 ? 15 : 0)));
        postureSum += framePosture;

        // 3. Facial Composure (yawns, wide grimaces, asymmetric expressions)
        const mouthL = lm[61];
        const mouthR = lm[291];
        const upperLip = lm[13];
        const lowerLip = lm[14];
        const mouthW = Math.hypot(mouthR.x - mouthL.x, mouthR.y - mouthL.y) / faceW;
        const mouthOpen = Math.abs(lowerLip.y - upperLip.y) / faceH;
        const mouthSkew = Math.abs(mouthL.y - mouthR.y) / faceW;
        const leftEyeOpen = Math.abs(lm[145].y - lm[159].y) / faceH;
        const rightEyeOpen = Math.abs(lm[374].y - lm[386].y) / faceH;
        const winkAsym = Math.abs(leftEyeOpen - rightEyeOpen);

        const oddFace =
          mouthOpen > 0.22 ||
          mouthSkew > 0.07 ||
          mouthW > 0.55 ||
          winkAsym > 0.030;

        if (oddFace) {
          exprOddStreak += 1;
          if (exprOddStreak >= 2) {
            recordBehavior('unusual_expression', 'Unusual facial expression, grimace, or wide mouth movement');
          }
        } else {
          exprOddStreak = 0;
        }

        let frameComposure = 94;
        if (oddFace) frameComposure -= 35;
        if (handNearFaceStreak > 0) frameComposure -= 38;
        if (!isLooking) frameComposure -= 18;
        composureSum += Math.max(20, frameComposure);

        emitSummary(false);
      });

      let lastSent = 0;
      let frameTick = 0;
      async function pump(ts) {
        if (disposed) return;
        if (vid.readyState >= 2 && ts - lastSent > 240) {
          lastSent = ts;
          frameTick += 1;
          try {
            await faceMesh.send({ image: vid });
            if (handsDetector && frameTick % 2 === 0) {
              await handsDetector.send({ image: vid });
            }
          } catch (_e) {}
        }
        rafId = requestAnimationFrame(pump);
      }
      rafId = requestAnimationFrame(pump);
    } catch (err) {
      pill.className = 'pc-pill warn';
      pill.textContent = 'Camera unavailable';
    }
  }

  start();

  return () => {
    disposed = true;
    if (rafId) cancelAnimationFrame(rafId);
    if (stream) {
      stream.getTracks().forEach((t) => t.stop());
      stream = null;
    }
  };
}
"""


def mount_proctor_cam(on_stats=None):
    """Mount the silent client-side MediaPipe FaceMesh + Hands presentation monitor."""
    comp = _ensure_component(
        "carbon_proctor_cam",
        html=_PROCTOR_HTML,
        css=_PROCTOR_CSS,
        js=_PROCTOR_JS,
    )
    return comp(
        key="proctor_cam_widget",
        data={"active": True},
        on_presentation_stats_change=on_stats or (lambda: None),
    )


# ── 4. Live Speech Recognition Widget (Web Speech API + Mic Pre-check) ─────────
_SPEECH_HTML = """
<div class="sp-box">
  <div class="sp-head">
    <span class="sp-title">LIVE VOICE DICTATION</span>
    <span id="spStatus" class="sp-status">Ready</span>
  </div>
  <textarea id="spText" class="sp-textarea" rows="4"
    placeholder="Click Record to dictate your answer (you can also edit the transcript before submitting)..."></textarea>
  <div class="sp-bar">
    <button id="spRec" type="button" class="sp-btn rec">Record</button>
    <button id="spStop" type="button" class="sp-btn stop" disabled>Stop</button>
    <button id="spClear" type="button" class="sp-btn clear">Clear</button>
    <button id="spSubmit" type="button" class="sp-btn submit">Submit Answer</button>
  </div>
</div>
"""

_SPEECH_CSS = """
.sp-box {
  font-family: "IBM Plex Sans", system-ui, sans-serif;
  background: #F4F4F4;
  border: 1px solid #E0E0E0;
  border-left: 3px solid #007D79;
  border-radius: 4px;
  padding: 0.85rem 1rem;
}
.sp-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.5rem;
}
.sp-title {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.7rem;
  font-weight: 600;
  color: #005D5D;
  letter-spacing: 0.06em;
}
.sp-status {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.72rem;
  color: #525252;
  text-align: right;
}
.sp-textarea {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #C6C6C6;
  border-radius: 2px;
  padding: 0.6rem 0.75rem;
  font-family: inherit;
  font-size: 0.88rem;
  line-height: 1.5;
  color: #161616;
  background: #FFFFFF;
  resize: vertical;
}
.sp-textarea:focus {
  outline: 2px solid #0F62FE;
  border-color: #0F62FE;
}
.sp-bar {
  display: grid;
  grid-template-columns: 1fr 1fr 0.8fr 1.4fr;
  gap: 0.5rem;
  margin-top: 0.6rem;
}
.sp-btn {
  padding: 0.52rem 0.65rem;
  border: none;
  border-radius: 2px;
  font-family: inherit;
  font-size: 0.82rem;
  font-weight: 600;
  cursor: pointer;
}
.sp-btn.rec { background: #0F62FE; color: #FFFFFF; }
.sp-btn.rec:hover:not(:disabled) { background: #0043CE; }
.sp-btn.stop { background: #DA1E28; color: #FFFFFF; }
.sp-btn.clear { background: #E0E0E0; color: #161616; }
.sp-btn.submit { background: #007D79; color: #FFFFFF; }
.sp-btn.submit:hover:not(:disabled) { background: #005D5D; }
.sp-btn:disabled { opacity: 0.45; cursor: not-allowed; }
"""

_SPEECH_JS = """
export default function(component) {
  const { data, parentElement, setTriggerValue } = component;
  const textarea = parentElement.querySelector('#spText');
  const statusEl = parentElement.querySelector('#spStatus');
  const recBtn = parentElement.querySelector('#spRec');
  const stopBtn = parentElement.querySelector('#spStop');
  const clearBtn = parentElement.querySelector('#spClear');
  const submitBtn = parentElement.querySelector('#spSubmit');

  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recog = null;
  let recording = false;
  let committed = '';

  const locale = (data && data.locale) ? data.locale : 'en-US';
  const qKey = String((data && data.q) ? data.q : 1);
  window.__cadenceSpeechDrafts = window.__cadenceSpeechDrafts || {};
  if (window.__cadenceSpeechDrafts[qKey] && !textarea.value) {
    textarea.value = window.__cadenceSpeechDrafts[qKey];
    committed = textarea.value.trim() ? textarea.value.trim() + ' ' : '';
  }

  textarea.addEventListener('input', () => {
    window.__cadenceSpeechDrafts[qKey] = textarea.value;
  });

  if (!SR) {
    statusEl.textContent = 'Web Speech API unavailable — use Record Audio tab or type below';
    recBtn.disabled = true;
  }

  function setButtons(isRec) {
    recBtn.disabled = isRec || !SR;
    stopBtn.disabled = !isRec;
  }

  recBtn.onclick = async () => {
    if (!SR) return;
    // Verify mic permission cleanly before launching SpeechRecognition
    window.__cadenceIgnoreBlurUntil = Date.now() + 4500;
    try {
      const micTest = await navigator.mediaDevices.getUserMedia({ audio: true });
      micTest.getTracks().forEach((t) => t.stop());
    } catch (permErr) {
      statusEl.textContent = 'Microphone permission denied — allow mic access in browser settings';
      return;
    }

    committed = textarea.value ? textarea.value.trim() + ' ' : '';
    recog = new SR();
    recog.continuous = true;
    recog.interimResults = true;
    recog.lang = locale;
    recording = true;
    window.__cadenceSpeechBusy = true;
    setButtons(true);
    statusEl.textContent = 'Recording...';

    recog.onresult = (e) => {
      let interim = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const piece = e.results[i][0].transcript;
        if (e.results[i].isFinal) {
          committed += piece + ' ';
        } else {
          interim += piece;
        }
      }
      textarea.value = (committed + interim).trimStart();
      window.__cadenceSpeechDrafts[qKey] = textarea.value;
    };

    recog.onerror = (e) => {
      if (e.error === 'network') {
        statusEl.textContent = 'Live dictation blocked by browser privacy (e.g. Brave) — switch to "Record Audio" tab!';
      } else if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        statusEl.textContent = 'Microphone blocked — check browser site permissions or use "Record Audio" tab';
      } else {
        statusEl.textContent = 'Mic error (' + e.error + ') — try the "Record Audio" tab';
      }
      recording = false;
      window.__cadenceSpeechBusy = false;
      setButtons(false);
    };

    recog.onend = () => {
      if (recording) {
        try { recog.start(); } catch (_e) {}
      } else {
        window.__cadenceSpeechBusy = false;
      }
    };

    try {
      recog.start();
    } catch (err) {
      statusEl.textContent = 'Could not start microphone — try the "Record Audio" tab';
      recording = false;
      window.__cadenceSpeechBusy = false;
      setButtons(false);
    }
  };

  stopBtn.onclick = () => {
    recording = false;
    window.__cadenceSpeechBusy = false;
    if (recog) {
      try { recog.stop(); } catch (_e) {}
      recog = null;
    }
    setButtons(false);
    statusEl.textContent = 'Stopped — review and click Submit Answer';
  };

  clearBtn.onclick = () => {
    committed = '';
    textarea.value = '';
    delete window.__cadenceSpeechDrafts[qKey];
    if (!recording) window.__cadenceSpeechBusy = false;
    statusEl.textContent = 'Cleared';
  };

  submitBtn.onclick = () => {
    const text = textarea.value.trim();
    if (!text) {
      statusEl.textContent = 'Record or type an answer first';
      return;
    }
    delete window.__cadenceSpeechDrafts[qKey];
    if (recording && recog) {
      recording = false;
      try { recog.stop(); } catch (_e) {}
      recog = null;
      setButtons(false);
    }
    window.__cadenceSpeechBusy = true;
    setTimeout(() => { if (!recording) window.__cadenceSpeechBusy = false; }, 20000);
    submitBtn.disabled = true;
    statusEl.textContent = 'Submitting to watsonx Orchestrate...';
    setTriggerValue('submitted_text', { text: text, ts: Date.now() });
  };

  return () => {
    recording = false;
    window.__cadenceSpeechBusy = false;
    if (recog) {
      try { recog.stop(); } catch (_e) {}
      recog = null;
    }
  };
}
"""

_LOCALE_BY_LANG: dict[str, str] = {
    "en": "en-US",
    "ar": "ar-SA",
    "fr": "fr-FR",
    "de": "de-DE",
    "es": "es-ES",
    "hi": "hi-IN",
    "zh": "zh-CN",
    "ja": "ja-JP",
    "pt": "pt-BR",
    "ur": "ur-PK",
}


def mount_live_speech(question_num: int, lang_code: str = "en", on_submit=None):
    """Mount the Web Speech API dictation widget keyed per question."""
    comp = _ensure_component(
        "carbon_live_speech",
        html=_SPEECH_HTML,
        css=_SPEECH_CSS,
        js=_SPEECH_JS,
    )
    return comp(
        key=f"live_speech_q_{question_num}",
        data={"locale": _LOCALE_BY_LANG.get(lang_code, "en-US"), "q": question_num},
        on_submitted_text_change=on_submit or (lambda: None),
    )


# ── 5. Fullscreen & 3-Strike Tab-Switch Proctoring Guard ────────────────────────
_GUARD_HTML = """
<div id="igStrip" class="ig-strip ok">
  <span id="igFsBadge" class="ig-badge">FULLSCREEN GUARD</span>
  <span id="igStatus" class="ig-status">Checking fullscreen &amp; tab focus...</span>
  <span id="igWarnCnt" class="ig-cnt">Tab Warnings: 0 / 3</span>
</div>
"""

_GUARD_CSS = """
.ig-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.65rem;
  flex-wrap: wrap;
  padding: 0.5rem 0.85rem;
  border-radius: 6px;
  font-family: "IBM Plex Sans", system-ui, sans-serif;
  font-size: 0.78rem;
  margin-bottom: 0.5rem;
  border: 1px solid #C6C6C6;
  background: #F4F4F4;
  color: #161616;
}
.ig-strip.ok {
  border-left: 4px solid #007D79;
  background: #EDF5FF;
  border-color: #A6C8FF;
  color: #002D9C;
}
.ig-strip.warn {
  border-left: 4px solid #F1C21B;
  background: #FFF8E1;
  border-color: #F1C21B;
  color: #6B4F00;
}
.ig-strip.danger {
  border-left: 4px solid #DA1E28;
  background: #FFF1F1;
  border-color: #DA1E28;
  color: #A2191F;
}
.ig-badge {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.68rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(15, 98, 254, 0.12);
  color: #0043CE;
}
.ig-strip.warn .ig-badge {
  background: rgba(178, 134, 0, 0.18);
  color: #6B4F00;
}
.ig-strip.danger .ig-badge {
  background: rgba(218, 30, 40, 0.16);
  color: #A2191F;
}
.ig-status {
  flex: 1;
  font-weight: 500;
}
.ig-cnt {
  font-family: "IBM Plex Mono", monospace;
  font-size: 0.72rem;
  font-weight: 700;
  white-space: nowrap;
}
"""

_GUARD_JS = """
export default function(component) {
  const { data, parentElement, setTriggerValue } = component;
  const strip = parentElement.querySelector('#igStrip');
  const badgeEl = parentElement.querySelector('#igFsBadge');
  const statusEl = parentElement.querySelector('#igStatus');
  const cntEl = parentElement.querySelector('#igWarnCnt');

  const sessionId = (data && data.session_id) ? String(data.session_id) : 'default';
  const initialWarnings = Number((data && data.initial_warnings) || 0);
  const maxWarnings = Number((data && data.max_warnings) || 3);
  const isRtl = Boolean(data && data.rtl);
  const storageKey = 'cadence_tab_guard_' + sessionId;

  window.__cadenceGuardState = window.__cadenceGuardState || {};
  let stored = {};
  try {
    const raw = sessionStorage.getItem(storageKey);
    if (raw) stored = JSON.parse(raw) || {};
  } catch (_e) {}

  let state = window.__cadenceGuardState[sessionId];
  if (!state) {
    state = {
      count: Math.max(initialWarnings, Number(stored.count || 0)),
      ackCount: Math.max(initialWarnings, Number(stored.ackCount || 0)),
      events: Array.isArray(stored.events) ? stored.events : [],
      terminated: Boolean(stored.terminated) || initialWarnings > maxWarnings,
      fsBypassed: Boolean(stored.fsBypassed),
      fsMessage: '',
      awayActive: false,
      lastViolationAt: 0,
    };
    window.__cadenceGuardState[sessionId] = state;
  } else {
    state.count = Math.max(state.count, initialWarnings);
    if (initialWarnings > maxWarnings) state.terminated = true;
  }

  let disposed = false;
  let blurTimer = null;

  function persistState() {
    try {
      sessionStorage.setItem(
        storageKey,
        JSON.stringify({
          count: state.count,
          ackCount: state.ackCount,
          events: state.events.slice(-15),
          terminated: state.terminated,
          fsBypassed: state.fsBypassed,
        })
      );
    } catch (_e) {}
  }

  function isInFullscreen() {
    return Boolean(document.fullscreenElement || document.webkitFullscreenElement);
  }

  function requestFS() {
    const el = document.documentElement;
    const req = el && (el.requestFullscreen || el.webkitRequestFullscreen);
    if (!req) {
      state.fsBypassed = true;
      state.fsMessage = 'Fullscreen API unavailable in this browser; strict tab-focus monitoring remains active.';
      persistState();
      renderAll();
      return;
    }
    window.__cadenceIgnoreBlurUntil = Date.now() + 750;
    try {
      const p = req.call(el);
      if (p && typeof p.then === 'function') {
        p.then(() => {
          state.fsMessage = '';
          renderAll();
        }).catch(() => {
          if (!isInFullscreen()) {
            if (document.fullscreenEnabled === false) {
              state.fsBypassed = true;
              state.fsMessage = 'Fullscreen is restricted by browser frame policy; continuing in tab-focus proctoring mode.';
            } else {
              state.fsMessage = 'Browser requires clicking the button below to enter fullscreen.';
            }
            persistState();
            renderAll();
          }
        });
      }
    } catch (_e) {
      if (!isInFullscreen() && document.fullscreenEnabled === false) {
        state.fsBypassed = true;
        persistState();
      }
      renderAll();
    }
  }

  function exitFS() {
    try {
      if (document.fullscreenElement && document.exitFullscreen) {
        const p = document.exitFullscreen();
        if (p && typeof p.catch === 'function') p.catch(() => {});
      }
    } catch (_e) {}
  }

  function removePortal() {
    const existing = document.getElementById('cadence-guard-portal');
    if (existing) existing.remove();
  }

  function ensurePortal() {
    let portal = document.getElementById('cadence-guard-portal');
    if (!portal) {
      portal = document.createElement('div');
      portal.id = 'cadence-guard-portal';
      document.body.appendChild(portal);
    }
    portal.setAttribute('dir', isRtl ? 'rtl' : 'ltr');
    return portal;
  }

  function updateStrip() {
    const fsOk = isInFullscreen();
    cntEl.textContent = 'Tab Warnings: ' + Math.min(state.count, maxWarnings) + ' / ' + maxWarnings;
    if (state.terminated) {
      strip.className = 'ig-strip danger';
      badgeEl.textContent = 'TERMINATED';
      statusEl.textContent = 'Interview ended: exceeded 3 tab-switch warnings (4th violation).';
    } else if (state.count >= maxWarnings) {
      strip.className = 'ig-strip danger';
      badgeEl.textContent = 'FINAL WARNING';
      statusEl.textContent = 'Final Warning issued (3/3). Next tab switch ends the interview and affects your score.';
    } else if (state.count > 0) {
      strip.className = 'ig-strip warn';
      badgeEl.textContent = 'WARNING ' + state.count + ' / ' + maxWarnings;
      statusEl.textContent = 'Tab switching affects your final score. Stay in fullscreen on this tab.';
    } else if (fsOk) {
      strip.className = 'ig-strip ok';
      badgeEl.textContent = 'FULLSCREEN ACTIVE';
      statusEl.textContent = 'Tab focus & fullscreen proctored (3 warnings max before auto-end).';
    } else {
      strip.className = 'ig-strip warn';
      badgeEl.textContent = 'FULLSCREEN REQUIRED';
      statusEl.textContent = state.fsMessage || 'Click Enter Fullscreen to resume the interview.';
    }
  }

  function renderModal(opts) {
    const portal = ensurePortal();
    const toneColor = opts.tone === 'danger' ? '#DA1E28' : (opts.tone === 'warn' ? '#B28600' : '#0F62FE');
    const badgeBg = opts.tone === 'danger' ? '#FFF1F1' : (opts.tone === 'warn' ? '#FFF8E1' : '#EDF5FF');
    const badgeFg = opts.tone === 'danger' ? '#A2191F' : (opts.tone === 'warn' ? '#6B4F00' : '#0043CE');

    portal.innerHTML = `
      <style>
        #cadence-guard-portal {
          position: fixed;
          inset: 0;
          z-index: 2147483647;
          background: rgba(11, 15, 23, 0.86);
          backdrop-filter: blur(8px);
          display: flex;
          align-items: center;
          justify-content: center;
          padding: 1.5rem;
          font-family: "IBM Plex Sans", system-ui, -apple-system, sans-serif;
        }
        .cgp-card {
          max-width: 520px;
          width: 100%;
          background: #FFFFFF;
          color: #161616;
          border-radius: 6px;
          border: 1px solid #C6C6C6;
          border-top: 5px solid ${toneColor};
          box-shadow: 0 24px 64px rgba(0, 0, 0, 0.45);
          padding: 1.65rem 1.75rem;
        }
        .cgp-pill {
          display: inline-block;
          font-family: "IBM Plex Mono", monospace;
          font-size: 0.72rem;
          font-weight: 700;
          letter-spacing: 0.06em;
          padding: 0.25rem 0.65rem;
          border-radius: 999px;
          background: ${badgeBg};
          color: ${badgeFg};
          margin-bottom: 0.75rem;
        }
        .cgp-title {
          margin: 0 0 0.6rem;
          font-size: 1.25rem;
          font-weight: 700;
          color: #161616;
          line-height: 1.3;
        }
        .cgp-body {
          margin: 0 0 1rem;
          font-size: 0.94rem;
          line-height: 1.55;
          color: #393939;
        }
        .cgp-meta {
          font-family: "IBM Plex Mono", monospace;
          font-size: 0.76rem;
          color: #525252;
          background: #F4F4F4;
          border-radius: 4px;
          padding: 0.55rem 0.75rem;
          margin-bottom: 1.15rem;
        }
        .cgp-btn {
          width: 100%;
          padding: 0.75rem 1.1rem;
          border: none;
          border-radius: 4px;
          background: ${toneColor};
          color: #FFFFFF;
          font-family: inherit;
          font-size: 0.92rem;
          font-weight: 600;
          cursor: pointer;
        }
        .cgp-btn:hover { filter: brightness(0.92); }
        .cgp-btn:focus-visible { outline: 2px solid #0F62FE; outline-offset: 2px; }
      </style>
      <div class="cgp-card" role="alertdialog" aria-modal="true" aria-labelledby="cgpTitle">
        <div class="cgp-pill">${opts.badge}</div>
        <h2 id="cgpTitle" class="cgp-title">${opts.title}</h2>
        <p class="cgp-body">${opts.bodyHtml}</p>
        ${opts.metaHtml ? `<div class="cgp-meta">${opts.metaHtml}</div>` : ''}
        ${opts.btnLabel ? `<button id="cgpActionBtn" type="button" class="cgp-btn">${opts.btnLabel}</button>` : ''}
      </div>
    `;

    const btn = portal.querySelector('#cgpActionBtn');
    if (btn && opts.onAction) {
      btn.onclick = opts.onAction;
    }
  }

  function renderAll() {
    if (disposed) return;
    updateStrip();

    if (state.terminated) {
      renderModal({
        tone: 'danger',
        badge: 'INTERVIEW TERMINATED // 4TH VIOLATION',
        title: 'Interview Ended — Tab Switching Violation',
        bodyHtml:
          'You switched tabs or left the interview window <strong>4 times</strong> after receiving 3 warnings. ' +
          'As required by proctoring rules, this interview has been terminated and your scorecard is being generated.',
        metaHtml: 'Reason: Exceeded maximum tab-switch limit (4/4 violations).',
        btnLabel: '',
      });
      return;
    }

    if (state.count > state.ackCount && state.count <= maxWarnings) {
      const isFinal = state.count === maxWarnings;
      const remaining = maxWarnings - state.count;
      const badge = isFinal
        ? 'FINAL WARNING — 3 OF 3'
        : 'WARNING ' + state.count + ' OF ' + maxWarnings;
      const title = isFinal
        ? 'Final Warning — Tab Switching Detected (3 of 3)'
        : 'Warning ' + state.count + ' of ' + maxWarnings + ' — Tab Switching Detected';
      const bodyHtml = isFinal
        ? '<strong>This is your FINAL WARNING.</strong> Switching tabs or leaving the interview window will negatively affect your final score. ' +
          'If you switch tabs or leave this window <strong>one more time (4th violation)</strong>, your interview will end immediately.'
        : 'You switched away from the interview tab or window. <strong>Switching tabs will affect your final score.</strong> ' +
          'You have <strong>' + remaining + ' warning' + (remaining === 1 ? '' : 's') + '</strong> remaining before your interview ends.';

      renderModal({
        tone: isFinal ? 'danger' : 'warn',
        badge: badge,
        title: title,
        bodyHtml: bodyHtml,
        metaHtml: 'Warnings issued: ' + state.count + ' / ' + maxWarnings + '  |  Next violation after Final Warning ends the interview',
        btnLabel: isFinal ? 'I Understand — Return to Fullscreen' : 'Return to Fullscreen & Continue',
        onAction: () => {
          state.ackCount = state.count;
          state.awayActive = false;
          persistState();
          if (!isInFullscreen()) {
            requestFS();
          }
          renderAll();
          setTriggerValue('guard_event', {
            count: state.count,
            max_warnings: maxWarnings,
            terminated: false,
            reason: '',
            events: state.events.slice(-10),
            ts: Date.now(),
          });
        },
      });
      return;
    }

    if (!isInFullscreen() && !state.fsBypassed) {
      renderModal({
        tone: 'info',
        badge: 'FULLSCREEN PROCTORING REQUIRED',
        title: 'Enter Fullscreen to Take Your Interview',
        bodyHtml:
          'This live interview runs in <strong>forced fullscreen mode</strong>. ' +
          'Switching tabs gives up to <strong>3 warnings</strong> (affecting your final score), and a <strong>4th switch</strong> ends the interview.',
        metaHtml: state.fsMessage || 'Click below to lock fullscreen and continue your interview.',
        btnLabel: 'Enter Fullscreen & Continue Interview',
        onAction: () => {
          requestFS();
        },
      });
      return;
    }

    removePortal();
  }

  function triggerViolation(source) {
    if (disposed || state.terminated || state.awayActive) return;
    const now = Date.now();
    if (now - state.lastViolationAt < 250) return;
    if (blurTimer) {
      clearTimeout(blurTimer);
      blurTimer = null;
    }
    state.lastViolationAt = now;
    state.awayActive = true;

    state.count += 1;
    const hhmmss = new Date().toTimeString().slice(0, 8);
    const isFinal = state.count === maxWarnings;
    const isTerm = state.count > maxWarnings;
    const label = isTerm
      ? '4th tab/window switch — interview ended'
      : isFinal
        ? '3rd tab/window switch (Final Warning)'
        : 'Tab/window switch #' + state.count + ' (Warning ' + state.count + ' of ' + maxWarnings + ')';

    state.events.push({
      time: hhmmss,
      count: state.count,
      reason: source,
      label: label,
    });
    if (state.events.length > 25) state.events.shift();

    if (isTerm) {
      state.terminated = true;
      persistState();
      exitFS();
      renderAll();
      setTriggerValue('guard_event', {
        count: state.count,
        max_warnings: maxWarnings,
        terminated: true,
        reason: 'Interview ended automatically: switched tabs or left the interview window 4 times (exceeded the 3-warning limit).',
        events: state.events.slice(-10),
        ts: now,
      });
    } else {
      persistState();
      renderAll();
    }
  }

  function onVisibilityChange() {
    if (disposed || state.terminated) return;
    if (document.hidden) {
      triggerViolation('tab_hidden');
    } else {
      state.awayActive = false;
      renderAll();
    }
  }

  function onWindowBlur() {
    if (disposed || state.terminated || state.awayActive) return;
    if (Date.now() < (window.__cadenceIgnoreBlurUntil || 0)) return;
    if (blurTimer) clearTimeout(blurTimer);
    blurTimer = setTimeout(() => {
      if (disposed || state.terminated || state.awayActive) return;
      if (Date.now() < (window.__cadenceIgnoreBlurUntil || 0)) return;
      const ae = document.activeElement;
      if (ae && ae.tagName === 'IFRAME') return;
      if (!document.hasFocus() || document.hidden) {
        triggerViolation(document.hidden ? 'tab_hidden' : 'window_blur');
      }
    }, 180);
  }

  function onWindowFocus() {
    if (blurTimer) {
      clearTimeout(blurTimer);
      blurTimer = null;
    }
    if (!document.hidden) state.awayActive = false;
    renderAll();
  }

  function onFsChange() {
    if (isInFullscreen()) {
      window.__cadenceIgnoreBlurUntil = 0;
    }
    renderAll();
  }

  function onDocPointerDown(e) {
    if (e.target && e.target.closest && e.target.closest('[data-testid="stAudioInput"]')) {
      window.__cadenceIgnoreBlurUntil = Date.now() + 4500;
    }
  }

  document.addEventListener('visibilitychange', onVisibilityChange);
  window.addEventListener('blur', onWindowBlur);
  window.addEventListener('focus', onWindowFocus);
  document.addEventListener('fullscreenchange', onFsChange);
  document.addEventListener('webkitfullscreenchange', onFsChange);
  document.addEventListener('pointerdown', onDocPointerDown, true);

  renderAll();

  return () => {
    disposed = true;
    if (blurTimer) clearTimeout(blurTimer);
    document.removeEventListener('visibilitychange', onVisibilityChange);
    window.removeEventListener('blur', onWindowBlur);
    window.removeEventListener('focus', onWindowFocus);
    document.removeEventListener('fullscreenchange', onFsChange);
    document.removeEventListener('webkitfullscreenchange', onFsChange);
    document.removeEventListener('pointerdown', onDocPointerDown, true);
    removePortal();
  };
}
"""


def mount_interview_guard(
    session_id: str,
    initial_warnings: int = 0,
    max_warnings: int = 3,
    rtl: bool = False,
    on_event=None,
):
    """Mount the forced-fullscreen and 3-warning tab-switch guard during live interviews."""
    comp = _ensure_component(
        "carbon_interview_guard",
        html=_GUARD_HTML,
        css=_GUARD_CSS,
        js=_GUARD_JS,
    )
    return comp(
        key=f"interview_guard_{session_id}",
        data={
            "session_id": session_id,
            "initial_warnings": int(initial_warnings),
            "max_warnings": int(max_warnings),
            "rtl": bool(rtl),
        },
        on_guard_event_change=on_event or (lambda: None),
    )
