(() => {
  const MAX_RECORDING_SEC = 120;

  let questions = [];
  let mediaRecorder = null;
  let audioChunks = [];
  let recordedBlob = null;
  let timerInterval = null;
  let elapsedSec = 0;
  let progressChart = null;

  // DOM elements
  const navButtons = document.querySelectorAll(".nav-btn");
  const navResultsBtn = document.getElementById("nav-results-btn");
  const views = {
    practice: document.getElementById("view-practice"),
    results: document.getElementById("view-results"),
    history: document.getElementById("view-history"),
  };

  const mockBadge = document.getElementById("mock-badge");
  const questionSelect = document.getElementById("question-select");
  const questionInput = document.getElementById("question-input");
  const randomQuestionBtn = document.getElementById("random-question-btn");

  const recordBtn = document.getElementById("record-btn");
  const stopBtn = document.getElementById("stop-btn");
  const recIndicator = document.getElementById("rec-indicator");
  const timerText = document.getElementById("timer-text");
  const playbackBox = document.getElementById("playback-box");
  const audioPreview = document.getElementById("audio-preview");
  const rerecordBtn = document.getElementById("rerecord-btn");
  const analyzeBtn = document.getElementById("analyze-btn");
  const audioFileInput = document.getElementById("audio-file-input");
  const uploadAnalyzeBtn = document.getElementById("upload-analyze-btn");
  const practiceStatus = document.getElementById("practice-status");

  // Helpers
  function switchView(name) {
    Object.entries(views).forEach(([key, el]) => {
      el.classList.toggle("active", key === name);
    });
    navButtons.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === name);
    });
    if (name === "history") {
      loadHistory();
    }
  }

  function formatTime(totalSec) {
    const mins = String(Math.floor(totalSec / 60)).padStart(2, "0");
    const secs = String(Math.floor(totalSec % 60)).padStart(2, "0");
    return `${mins}:${secs}`;
  }

  function showStatus(msg, type = "info") {
    practiceStatus.textContent = msg;
    practiceStatus.className = `status-banner status-${type}`;
    practiceStatus.classList.remove("hidden");
  }

  function hideStatus() {
    practiceStatus.classList.add("hidden");
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str ?? "";
    return div.innerHTML;
  }

  function scoreClass(val) {
    if (val >= 80) return "score-high";
    if (val >= 65) return "score-mid";
    return "score-low";
  }

  // Initialization
  async function init() {
    navButtons.forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    try {
      const healthRes = await fetch("/api/health");
      if (healthRes.ok) {
        const health = await healthRes.json();
        if (health.mock_mode) {
          mockBadge.classList.remove("hidden");
        }
      }
    } catch {
      // Ignore health check errors on startup
    }

    await loadQuestions();
  }

  async function loadQuestions() {
    try {
      const res = await fetch("/api/questions");
      if (!res.ok) throw new Error("Failed to load question bank");
      questions = await res.json();

      questionSelect.innerHTML = "";
      questions.forEach((q) => {
        const opt = document.createElement("option");
        opt.value = q.question;
        opt.textContent = `[${q.part} · ${q.topic}] ${q.question}`;
        questionSelect.appendChild(opt);
      });

      if (questions.length > 0) {
        questionSelect.value = questions[0].question;
        questionInput.value = questions[0].question;
      }
    } catch (err) {
      questionSelect.innerHTML = `<option value="">Could not load questions</option>`;
      showStatus(err.message, "error");
    }
  }

  questionSelect.addEventListener("change", () => {
    if (questionSelect.value) {
      questionInput.value = questionSelect.value;
    }
  });

  randomQuestionBtn.addEventListener("click", () => {
    if (!questions.length) return;
    const picked = questions[Math.floor(Math.random() * questions.length)];
    questionSelect.value = picked.question;
    questionInput.value = picked.question;
  });

  // Recording
  function pickSupportedMimeType() {
    const candidates = [
      "audio/webm;codecs=opus",
      "audio/webm",
      "audio/mp4",
      "audio/ogg;codecs=opus",
    ];
    for (const mime of candidates) {
      if (window.MediaRecorder && MediaRecorder.isTypeSupported(mime)) {
        return mime;
      }
    }
    return "";
  }

  recordBtn.addEventListener("click", async () => {
    hideStatus();
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showStatus("Microphone recording is not supported in this browser. Use the file upload below.", "error");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimeType = pickSupportedMimeType();
      mediaRecorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      audioChunks = [];
      recordedBlob = null;

      mediaRecorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          audioChunks.push(event.data);
        }
      };

      mediaRecorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        clearInterval(timerInterval);
        recIndicator.classList.add("hidden");
        stopBtn.classList.add("hidden");
        recordBtn.classList.remove("hidden");

        const blobType = mediaRecorder.mimeType || "audio/webm";
        recordedBlob = new Blob(audioChunks, { type: blobType });
        audioPreview.src = URL.createObjectURL(recordedBlob);
        playbackBox.classList.remove("hidden");
      };

      mediaRecorder.start(250);
      elapsedSec = 0;
      timerText.textContent = "00:00";
      recIndicator.classList.remove("hidden");
      playbackBox.classList.add("hidden");
      recordBtn.classList.add("hidden");
      stopBtn.classList.remove("hidden");

      timerInterval = setInterval(() => {
        elapsedSec += 1;
        timerText.textContent = formatTime(elapsedSec);
        if (elapsedSec >= MAX_RECORDING_SEC) {
          stopRecording();
        }
      }, 1000);
    } catch (err) {
      showStatus(`Microphone access denied or unavailable: ${err.message}`, "error");
    }
  });

  function stopRecording() {
    if (mediaRecorder && mediaRecorder.state !== "inactive") {
      mediaRecorder.stop();
    }
  }

  stopBtn.addEventListener("click", stopRecording);

  rerecordBtn.addEventListener("click", () => {
    recordedBlob = null;
    audioPreview.src = "";
    playbackBox.classList.add("hidden");
    timerText.textContent = "00:00";
    hideStatus();
  });

  async function submitAudioForAnalysis(fileOrBlob, filename) {
    const question = questionInput.value.trim();
    if (!question) {
      showStatus("Please select or enter a question before submitting.", "error");
      return;
    }
    if (!fileOrBlob || fileOrBlob.size === 0) {
      showStatus("No audio recorded. Please record or select an audio file.", "error");
      return;
    }

    const formData = new FormData();
    formData.append("question", question);
    formData.append("audio", fileOrBlob, filename);

    analyzeBtn.disabled = true;
    uploadAnalyzeBtn.disabled = true;
    showStatus("Transcribing speech, computing delivery metrics, and generating coaching feedback...", "info");

    try {
      const res = await fetch("/api/analyze", {
        method: "POST",
        body: formData,
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `Analysis failed (HTTP ${res.status})`);
      }

      hideStatus();
      renderResults(data);
      navResultsBtn.disabled = false;
      switchView("results");
    } catch (err) {
      showStatus(err.message, "error");
    } finally {
      analyzeBtn.disabled = false;
      uploadAnalyzeBtn.disabled = false;
    }
  }

  analyzeBtn.addEventListener("click", () => {
    const ext = recordedBlob?.type?.includes("mp4")
      ? "m4a"
      : recordedBlob?.type?.includes("ogg")
      ? "ogg"
      : "webm";
    submitAudioForAnalysis(recordedBlob, `recording.${ext}`);
  });

  uploadAnalyzeBtn.addEventListener("click", () => {
    const file = audioFileInput.files?.[0];
    if (!file) {
      showStatus("Please choose an audio file first.", "error");
      return;
    }
    submitAudioForAnalysis(file, file.name);
  });

  // Render Results
  function renderResults(attempt) {
    document.getElementById("results-empty").classList.add("hidden");
    document.getElementById("results-content").classList.remove("hidden");

    const dt = new Date(attempt.created_at);
    document.getElementById("res-date").textContent = dt.toLocaleString();
    document.getElementById("res-duration").textContent = `Duration: ${attempt.duration_sec.toFixed(1)}s`;
    document.getElementById("res-question").textContent = attempt.question;

    renderComparison(attempt.comparison);
    renderScoreCards(attempt.feedback.scores);
    renderMetrics(attempt.metrics);
    renderTranscript(attempt.metrics.annotated_words, attempt.transcript);
    renderFeedbackLists(attempt.feedback);
  }

  function renderComparison(comp) {
    const banner = document.getElementById("comparison-banner");
    if (!comp) {
      banner.classList.add("hidden");
      banner.innerHTML = "";
      return;
    }

    const fmtDelta = (val, suffix = "") => {
      if (val > 0) return `<span class="delta-pos">+${val}${suffix}</span>`;
      if (val < 0) return `<span class="delta-neg">${val}${suffix}</span>`;
      return `<span class="delta-flat">0${suffix}</span>`;
    };

    const wpmBadge = comp.wpm_improved
      ? `<span class="delta-pos">Pace improved</span>`
      : `<span class="delta-flat">Pace ${comp.wpm_delta >= 0 ? "+" : ""}${comp.wpm_delta} WPM</span>`;

    const fillerBadge = comp.fillers_improved
      ? `<span class="delta-pos">Fillers reduced (${comp.fillers_delta})</span>`
      : comp.fillers_delta === 0
      ? `<span class="delta-flat">Fillers unchanged</span>`
      : `<span class="delta-neg">Fillers +${comp.fillers_delta}</span>`;

    banner.innerHTML = `
      <strong>Compared to Attempt #${comp.previous_attempt_id}:</strong>
      <span>Overall: ${fmtDelta(comp.overall_delta)}</span>
      <span>Fluency: ${fmtDelta(comp.score_deltas.fluency)}</span>
      <span>Grammar: ${fmtDelta(comp.score_deltas.grammar)}</span>
      <span>Vocab: ${fmtDelta(comp.score_deltas.vocabulary)}</span>
      <span>${wpmBadge}</span>
      <span>${fillerBadge}</span>
    `;
    banner.classList.remove("hidden");
  }

  function renderScoreCards(scores) {
    const order = [
      ["overall", "Overall"],
      ["fluency", "Fluency"],
      ["grammar", "Grammar"],
      ["vocabulary", "Vocabulary"],
      ["pronunciation", "Pronunciation*"],
      ["relevance", "Relevance"],
    ];
    const grid = document.getElementById("score-grid");
    grid.innerHTML = order
      .map(
        ([key, label]) => `
      <div class="score-card">
        <div class="score-label">${label}</div>
        <div class="score-value ${scoreClass(scores[key])}">${scores[key]}</div>
      </div>`
      )
      .join("");
  }

  function renderMetrics(m) {
    const grid = document.getElementById("metrics-grid");
    grid.innerHTML = `
      <div class="metric-box">
        <div class="metric-title">Speaking Pace</div>
        <div class="metric-val">${m.words_per_minute} WPM (${escapeHtml(m.wpm_verdict)})</div>
      </div>
      <div class="metric-box">
        <div class="metric-title">Total Words</div>
        <div class="metric-val">${m.total_words}</div>
      </div>
      <div class="metric-box">
        <div class="metric-title">Filler Words</div>
        <div class="metric-val">${m.total_fillers}</div>
      </div>
      <div class="metric-box">
        <div class="metric-title">Pauses &gt; 1s</div>
        <div class="metric-val">${m.pauses_over_1s} (max ${m.longest_pause_sec}s)</div>
      </div>
    `;

    const sounds = Object.entries(m.filler_sounds || {})
      .map(([k, v]) => `${k} (${v})`)
      .join(", ");
    const phrases = Object.entries(m.filler_phrases || {})
      .map(([k, v]) => `${k} (${v})`)
      .join(", ");

    const details = document.getElementById("metrics-details");
    details.innerHTML = `
      <div><strong>Filler sounds:</strong> ${escapeHtml(sounds || "None")}</div>
      <div><strong>Filler phrases:</strong> ${escapeHtml(phrases || "None")}</div>
      <div><strong>Repeated words/phrases:</strong> ${escapeHtml((m.repeated_phrases || []).join(", ") || "None")}</div>
      <div><strong>False starts:</strong> ${escapeHtml((m.false_starts || []).join(", ") || "None")}</div>
      <div><strong>Low-confidence words (&lt; 0.7):</strong> ${escapeHtml((m.low_confidence_words || []).join(", ") || "None")} (avg ASR confidence: ${(m.pronunciation_confidence_avg * 100).toFixed(1)}%)</div>
    `;
  }

  function renderTranscript(annotatedWords, fallbackTranscript) {
    const box = document.getElementById("annotated-transcript");
    if (!annotatedWords || annotatedWords.length === 0) {
      box.textContent = fallbackTranscript;
      return;
    }

    box.innerHTML = annotatedWords
      .map((w) => {
        const text = escapeHtml(w.punctuated_word || w.word);
        const title = `Confidence: ${(w.confidence * 100).toFixed(0)}%`;
        if (w.is_filler && w.is_low_confidence) {
          return `<mark class="tok-both" title="${title} · Filler">${text}</mark>`;
        }
        if (w.is_filler) {
          return `<mark class="tok-filler" title="Filler · ${title}">${text}</mark>`;
        }
        if (w.is_low_confidence) {
          return `<mark class="tok-lowconf" title="Low confidence · ${title}">${text}</mark>`;
        }
        return `<span>${text}</span>`;
      })
      .join(" ");
  }

  function renderFeedbackLists(fb) {
    document.getElementById("res-strengths").innerHTML = fb.strengths
      .map((s) => `<li>${escapeHtml(s)}</li>`)
      .join("");

    document.getElementById("res-top-fixes").innerHTML = fb.top_3_fixes
      .map((f) => `<li>${escapeHtml(f)}</li>`)
      .join("");

    const grammarEl = document.getElementById("res-grammar-fixes");
    grammarEl.innerHTML = fb.grammar_fixes.length
      ? fb.grammar_fixes
          .map(
            (g) => `
          <div class="fix-item">
            <div><span class="fix-orig">${escapeHtml(g.original)}</span> &rarr; <span class="fix-corr">${escapeHtml(g.corrected)}</span></div>
            <div class="fix-reason">${escapeHtml(g.reason)}</div>
          </div>`
          )
          .join("")
      : `<p class="muted">No major grammar errors detected.</p>`;

    const vocabEl = document.getElementById("res-vocab-upgrades");
    vocabEl.innerHTML = fb.vocab_upgrades.length
      ? fb.vocab_upgrades
          .map(
            (v) => `
          <div class="fix-item">
            <div><span class="fix-orig">${escapeHtml(v.original)}</span> &rarr; <span class="fix-corr">${escapeHtml(v.better)}</span></div>
            <div class="fix-reason">${escapeHtml(v.why)}</div>
          </div>`
          )
          .join("")
      : `<p class="muted">No vocabulary upgrades suggested.</p>`;

    document.getElementById("res-upgrade-phrases").innerHTML = fb.upgrade_phrases
      .map((p) => `<li>${escapeHtml(p)}</li>`)
      .join("");

    document.getElementById("res-structure-tip").textContent = fb.answer_structure_tip;
    document.getElementById("res-stronger-answer").textContent = fb.stronger_answer;
  }

  document.getElementById("copy-stronger-btn").addEventListener("click", async () => {
    const text = document.getElementById("res-stronger-answer").textContent;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      const btn = document.getElementById("copy-stronger-btn");
      btn.textContent = "Copied!";
      setTimeout(() => {
        btn.textContent = "Copy";
      }, 1500);
    } catch {
      // Clipboard API unavailable
    }
  });

  // History
  async function loadHistory() {
    const listEl = document.getElementById("history-list");
    try {
      const res = await fetch("/api/attempts");
      if (!res.ok) throw new Error("Failed to fetch attempts");
      const items = await res.json();

      renderProgressChart(items);

      if (!items.length) {
        listEl.innerHTML = `<p class="muted">No attempts recorded yet. Complete your first speaking practice!</p>`;
        return;
      }

      listEl.innerHTML = items
        .map((item) => {
          const dt = new Date(item.created_at).toLocaleString();
          return `
            <div class="history-item" data-id="${item.id}">
              <div>
                <div class="history-q">${escapeHtml(item.question)}</div>
                <div class="history-meta">
                  #${item.id} · ${dt} · ${item.duration_sec.toFixed(1)}s · ${item.words_per_minute} WPM · ${item.total_fillers} fillers
                </div>
              </div>
              <div class="history-score ${scoreClass(item.overall_score)}">${item.overall_score}</div>
            </div>
          `;
        })
        .join("");

      listEl.querySelectorAll(".history-item").forEach((el) => {
        el.addEventListener("click", async () => {
          const id = el.dataset.id;
          const detailRes = await fetch(`/api/attempts/${id}`);
          if (detailRes.ok) {
            const detail = await detailRes.json();
            renderResults(detail);
            navResultsBtn.disabled = false;
            switchView("results");
          }
        });
      });
    } catch (err) {
      listEl.innerHTML = `<p class="muted">${escapeHtml(err.message)}</p>`;
    }
  }

  function renderProgressChart(items) {
    const canvas = document.getElementById("progress-chart");
    if (!window.Chart || !canvas) return;

    const chronological = [...items].reverse();
    const labels = chronological.map((item) => `#${item.id}`);

    if (progressChart) {
      progressChart.destroy();
    }

    progressChart = new Chart(canvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Overall",
            data: chronological.map((i) => i.scores.overall),
            borderColor: "#2563eb",
            backgroundColor: "rgba(37, 99, 235, 0.12)",
            borderWidth: 3,
            tension: 0.25,
          },
          {
            label: "Fluency",
            data: chronological.map((i) => i.scores.fluency),
            borderColor: "#16a34a",
            borderWidth: 2,
            tension: 0.25,
          },
          {
            label: "Grammar",
            data: chronological.map((i) => i.scores.grammar),
            borderColor: "#d97706",
            borderWidth: 2,
            tension: 0.25,
          },
          {
            label: "Vocabulary",
            data: chronological.map((i) => i.scores.vocabulary),
            borderColor: "#7c3aed",
            borderWidth: 2,
            tension: 0.25,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          y: {
            min: 0,
            max: 100,
          },
        },
      },
    });
  }

  document.getElementById("refresh-history-btn").addEventListener("click", loadHistory);

  document.addEventListener("DOMContentLoaded", init);
})();
