/* pressure.js - v23 Tooltip Word Wrapping */
console.log("✅ Pressure.js v23 LOADED (Mobile Tooltips)");

let chartInstance = null;
let currentAnalysisData = null;
let ytPlayer = null;
let activePlayerType = 'file'; 

// ==============================================================
// DOM Elements
// ==============================================================
const videoUrlInput = document.getElementById('videoUrlInput');
const videoFileInput = document.getElementById('videoFileInput');
const analyzeBtn = document.getElementById('analyzeBtn');
const statusMsg = document.getElementById('statusMsg');
const consoleLogs = document.getElementById('consoleLogs');
const logContent = document.getElementById('logContent');
const resultsCard = document.getElementById('resultsCard');
const summaryCard = document.getElementById('summaryCard');
const toggleAudioBtn = document.getElementById('toggleAudio');
const forensicPlayer = document.getElementById('forensicPlayer');
const ytPlayerContainer = document.getElementById('ytPlayer');
const logicCard = document.getElementById('logicCard');
const logicLeaksList = document.getElementById('logicLeaksList');

// ==============================================================
// Initialization
// ==============================================================

if (forensicPlayer) {
  forensicPlayer.setAttribute('playsinline', 'true');
  forensicPlayer.setAttribute('webkit-playsinline', 'true');
  forensicPlayer.muted = false; 
}

window.onYouTubeIframeAPIReady = function() {
  console.log("📺 YouTube API Ready");
};

function initYouTubePlayer(videoId) {
  activePlayerType = 'youtube';
  forensicPlayer.style.display = 'none';
  ytPlayerContainer.style.display = 'block';

  if (ytPlayer && typeof ytPlayer.destroy === 'function') {
    ytPlayer.destroy();
  }

  ytPlayer = new YT.Player('ytPlayer', {
    height: '100%',
    width: '100%',
    videoId: videoId,
    playerVars: { 'playsinline': 1, 'modestbranding': 1, 'rel': 0 }
  });
}

function extractYoutubeId(url) {
  const regExp = /^.*(youtu.be\/|v\/|u\/\w\/|embed\/|watch\?v=|&v=)([^#&?]*).*/;
  const match = url.match(regExp);
  return (match && match[2].length === 11) ? match[2] : null;
}

function appendLog(msg) {
  const line = document.createElement('div');
  line.innerText = `> ${msg}`;
  line.style.marginBottom = "4px";
  line.style.borderBottom = "1px solid #111"; 
  logContent.appendChild(line);
  consoleLogs.scrollTop = consoleLogs.scrollHeight; 
}

if (videoFileInput) {
  videoFileInput.addEventListener('change', () => {
    if (videoFileInput.files.length > 0) {
      activePlayerType = 'file';
      ytPlayerContainer.style.display = 'none';
      forensicPlayer.style.display = 'block';
      
      const file = videoFileInput.files[0];
      const sizeMB = file.size / (1024 * 1024);
      
      const fileURL = URL.createObjectURL(file);
      forensicPlayer.src = fileURL;
      forensicPlayer.load();
      
      if(videoUrlInput) {
        videoUrlInput.value = `📂 Selected: ${file.name} (${sizeMB.toFixed(1)}MB)`;
        videoUrlInput.disabled = true;
        videoUrlInput.classList.add('input-success');
      }
    }
  });
}

// ==============================================================
// Chunked Upload Logic
// ==============================================================

async function uploadFileInChunks(file) {
    const CHUNK_SIZE = 5 * 1024 * 1024; 
    const totalChunks = Math.ceil(file.size / CHUNK_SIZE);
    
    const initResp = await fetch('/upload-init', { method: 'POST' });
    if (!initResp.ok) throw new Error("Failed to initialize upload session");
    const { upload_id } = await initResp.json();

    for (let i = 0; i < totalChunks; i++) {
        const start = i * CHUNK_SIZE;
        const end = Math.min(file.size, start + CHUNK_SIZE);
        const chunk = file.slice(start, end);

        const formData = new FormData();
        formData.append('upload_id', upload_id);
        formData.append('chunk_index', i);
        formData.append('file_chunk', chunk);

        const percent = Math.round((i / totalChunks) * 100);
        statusMsg.innerHTML = `<div class="spinner"></div> <span>UPLOADING: ${percent}%</span>`;
        
        const chunkResp = await fetch('/upload-chunk', { method: 'POST', body: formData });
        if (!chunkResp.ok) throw new Error(`Chunk ${i} upload failed`);
        
        await new Promise(r => setTimeout(r, 50));
    }

    statusMsg.innerHTML = '<div class="spinner"></div> <span>ASSEMBLING FILE...</span>';
    
    const finalResp = await fetch('/upload-finalize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ upload_id: upload_id, filename: file.name })
    });

    if (!finalResp.ok) throw new Error("Failed to assemble file");
    return await finalResp.json(); 
}

// ==============================================================
// Main Logic
// ==============================================================

analyzeBtn.addEventListener('click', async () => {
  const file = videoFileInput.files[0];
  let url = videoUrlInput.value.trim();
  if (url.startsWith("📂")) url = ""; 

  if (!url && !file) {
    statusMsg.innerText = "Please provide a URL or upload a file.";
    return;
  }

  if (file) activePlayerType = 'file';
  else if (url) {
    const ytId = extractYoutubeId(url);
    if (ytId) initYouTubePlayer(ytId);
  }

  consoleLogs.classList.remove('hidden');
  logContent.innerHTML = ""; 
  resultsCard.classList.add('hidden');
  summaryCard.classList.add('hidden');
  if (logicCard) logicCard.classList.add('hidden');
  analyzeBtn.disabled = true;

  try {
    let streamToken = null;

    if (file) {
        const result = await uploadFileInChunks(file);
        streamToken = result.token;
    } else {
        statusMsg.innerHTML = '<div class="spinner"></div> <span>INITIALIZING URL...</span>';
        const formData = new FormData();
        formData.append('video_url', url);
        const resp = await fetch('/upload-stage', { method: 'POST', body: formData });
        if (!resp.ok) throw new Error("URL Initialization Failed");
        const data = await resp.json();
        streamToken = data.token;
    }

    statusMsg.innerHTML = '<div class="spinner"></div> <span>NEURAL ANALYSIS...</span>';
    const streamResp = await fetch(`/stream-analysis/${streamToken}`);
    if (!streamResp.ok) throw new Error("Stream Connection Failed");

    const reader = streamResp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    
    const watchdog = setTimeout(() => {
        if (logContent.innerHTML === "") appendLog("⚠️ NETWORK WARNING: Waiting for data...");
    }, 15000);

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop(); 

      for (const line of lines) {
        if (!line.trim()) continue;
        try {
          const json = JSON.parse(line);
          if (json && clearTimeout(watchdog));
          if (json.log) appendLog(json.log);
          if (json.result) {
            currentAnalysisData = json.result;
            renderResults(json.result);
            statusMsg.innerText = "";
            consoleLogs.classList.add('hidden'); 
          }
        } catch (e) {}
      }
    }

  } catch (error) {
    console.error(error);
    statusMsg.innerText = `Error: ${error.message}`;
    appendLog(`FATAL ERROR: ${error.message}`);
  } finally {
    analyzeBtn.disabled = false;
  }
});

// ==============================================================
// 🟢 CHART WRAP HELPER
// ==============================================================

function wrapText(str, maxChars) {
    if (!str) return [];
    // If short enough, return as single element array
    if (str.length <= maxChars) return [str];
    
    const words = str.split(' ');
    const lines = [];
    let currentLine = words[0];

    for (let i = 1; i < words.length; i++) {
        if (currentLine.length + 1 + words[i].length <= maxChars) {
            currentLine += " " + words[i];
        } else {
            lines.push(currentLine);
            currentLine = words[i];
        }
    }
    lines.push(currentLine);
    return lines;
}

// ==============================================================
// Chart & UI Rendering
// ==============================================================

function updateChart(pressureCurve) {
  if (!pressureCurve) return;
  
  const ctx = document.getElementById('pressureChart').getContext('2d');
  const labels = pressureCurve.map(p => `t${p.segment_id}`);
  const dataPoints = pressureCurve.map(p => p.pressure);

  if (chartInstance) chartInstance.destroy();

  chartInstance = new Chart(ctx, {
    type: 'line',
    data: {
      labels: labels,
      datasets: [{
        label: 'Narrative Pressure',
        data: dataPoints,
        borderColor: '#ff4d4d',
        backgroundColor: 'rgba(255, 77, 77, 0.1)',
        borderWidth: 2,
        tension: 0.4,
        fill: true,
        pointRadius: 4, 
        pointHoverRadius: 7
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false, 
      interaction: {
        mode: 'index',
        intersect: false, 
      },
      onClick: (event, elements) => {
        if (elements && elements.length > 0) {
          const index = elements[0].index;
          const segmentData = pressureCurve[index];
          seekPlayer(segmentData.segment_id * 5);
        }
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#000',
          titleColor: '#ff4d4d',
          bodyColor: '#fff',
          titleFont: { size: 14, weight: 'bold' },
          bodyFont: { size: 12 },
          padding: 10,
          callbacks: {
            afterBody: function(context) {
              const index = context[0].dataIndex; 
              if (!currentAnalysisData) return [];

              const audioObj = currentAnalysisData.audio ? currentAnalysisData.audio.find(x => x.segment_id === index) : null;
              const visualObj = currentAnalysisData.visual ? currentAnalysisData.visual.find(x => x.segment_id === index) : null;
              const lingObj = currentAnalysisData.linguistic ? currentAnalysisData.linguistic.find(x => x.segment_id === index) : null;

              const fmtAudio = (obj) => (obj && obj.techniques) ? obj.techniques.join(", ") : "Neutral";
              const fmtFraming = (obj) => (obj && obj.framing) ? obj.framing : "Neutral";
              const fmtLing = (obj) => (obj && obj.features) ? obj.features.join(", ") : "Neutral";
              
              const MAX_LINE = 45; // Max characters per line for Mobile
              
              const lines = [];
              lines.push(''); 
              lines.push(`⏱️ Time: ${index * 5}s`);
              
              // 🟢 USE WRAP HELPER + SPREAD OPERATOR
              // This pushes the wrapped lines individually so Chart.js renders them vertically
              lines.push(...wrapText(`🎧 Audio: ${fmtAudio(audioObj)}`, MAX_LINE));
              lines.push(...wrapText(`📹 Visual: ${fmtFraming(visualObj)}`, MAX_LINE));
              lines.push(...wrapText(`🗣️ Lang: ${fmtLing(lingObj)}`, MAX_LINE));

              return lines;
            }
          }
        }
      },
      scales: {
        y: { beginAtZero: true, max: 1.0, grid: { color: '#333' } },
        x: { grid: { display: false } }
      }
    }
  });
}

function seekPlayer(seconds) {
  if (activePlayerType === 'youtube' && ytPlayer && typeof ytPlayer.seekTo === 'function') {
    ytPlayer.seekTo(seconds, true);
    ytPlayer.playVideo();
  } else if (activePlayerType === 'file' && forensicPlayer) {
    forensicPlayer.currentTime = seconds;
    forensicPlayer.play();
  }
}

function renderResults(data) {
  resultsCard.classList.remove('hidden');
  summaryCard.classList.remove('hidden');

  const pressureData = data.pressure || [];
  updateChart(pressureData);
  renderCoercionIndex(pressureData);
  renderLogicIndex(data.logic_leaks || []);

  const target = data.target || {};
  const synth = data.synthesis || {};

  if(target.primary_emotion) {
      document.getElementById('targetEmotion').innerText = target.primary_emotion;
  }
  if(target.rationale) {
      document.getElementById('targetRationale').innerText = target.rationale;
  }
  if(synth.summary) {
      document.getElementById('strategySummary').innerText = synth.summary;
  }
  
  const list = document.getElementById('keyMomentsList');
  list.innerHTML = '';
  
  const moments = data.key_moments || synth.key_moments || [];
  moments.forEach(moment => {
      const div = document.createElement('div');
      div.style.background = "#1a1a20";
      div.style.padding = "12px";
      div.style.borderRadius = "6px";
      div.style.borderLeft = "4px solid #ff4d4d";
      div.style.cursor = "pointer"; 
      div.onclick = () => seekPlayer(moment.segment_id * 5);
      
      div.innerHTML = `
        <div style="font-size: 0.8rem; color: #ff4d4d; font-weight: bold; margin-bottom: 4px;">
          SEGMENT ${moment.segment_id} (${moment.segment_id * 5}s)
        </div>
        <div style="font-size: 0.95rem; color: #ddd;">${moment.description}</div>
      `;
      list.appendChild(div);
  });
}

function renderCoercionIndex(pressureData) {
  if (!pressureData || pressureData.length === 0) return;
  const total = pressureData.reduce((sum, item) => sum + item.pressure, 0);
  const avg = total / pressureData.length;
  
  const bar = document.getElementById('coercionBar');
  const label = document.getElementById('coercionLabel');
  const score = document.getElementById('coercionScore');
  
  bar.style.width = `${Math.min(avg * 100, 100)}%`;
  score.innerText = `${avg.toFixed(2)} / 1.00`;
  
  if (label) {
      if (avg < 0.35) {
        bar.style.background = "#4caf50"; 
        label.innerHTML = `<span style="color:#4caf50">● LOW THREAT</span>: Informational & Factual`;
      } else if (avg < 0.65) {
        bar.style.background = "#ff9800"; 
        label.innerHTML = `<span style="color:#ff9800">● MEDIUM THREAT</span>: Persuasive Rhetoric`;
      } else if (avg < 0.85) {
        bar.style.background = "#ff5722"; 
        label.innerHTML = `<span style="color:#ff5722">● HIGH THREAT</span>: Coercive & Urgent`;
      } else {
        bar.style.background = "#f44336"; 
        label.innerHTML = `<span style="color:#f44336">● CRITICAL THREAT</span>: Propaganda / Psychological Op`;
      }
  }
}

function renderLogicIndex(leaks) {
  const bar = document.getElementById('logicBar');
  const label = document.getElementById('logicLabel');
  const scoreEl = document.getElementById('logicScore');

  if (!leaks || leaks.length === 0) {
    bar.style.width = "100%";
    bar.style.background = "#00e5ff"; 
    scoreEl.innerText = "1.00 / SOUND";
    if(label) label.innerHTML = `<span style="color:#00e5ff">● LOGICALLY SOUND</span>: No structural flaws detected.`;
    if(logicCard) logicCard.classList.remove('hidden');
    return;
  }

  if (logicCard) logicCard.classList.remove('hidden');
  logicLeaksList.innerHTML = '';
  
  const totalSeverity = leaks.reduce((sum, item) => sum + (item.severity || 0.5), 0);
  let logicHealth = Math.max(0, 1.0 - (totalSeverity * 0.15)); 
  
  bar.style.width = `${logicHealth * 100}%`;
  scoreEl.innerText = `${logicHealth.toFixed(2)} / 1.00`;

  if (label) {
      if (logicHealth > 0.85) {
        bar.style.background = "#00e5ff"; 
        scoreEl.style.color = "#00e5ff";
        label.innerHTML = `<span style="color:#00e5ff">● MINOR GAPS</span>: Mostly sound with slight assumptions.`;
      } else if (logicHealth > 0.6) {
        bar.style.background = "#ffeb3b"; 
        scoreEl.style.color = "#ffeb3b";
        label.innerHTML = `<span style="color:#ffeb3b">● UNFOUNDED ASSUMPTIONS</span>: Relies on unproven premises.`;
      } else if (logicHealth > 0.3) {
        bar.style.background = "#ff9800"; 
        scoreEl.style.color = "#ff9800";
        label.innerHTML = `<span style="color:#ff9800">● FALSE CAUSALITY</span>: Significant logical leaps detected.`;
      } else {
        bar.style.background = "#f44336"; 
        scoreEl.style.color = "#f44336";
        label.innerHTML = `<span style="color:#f44336">● FALLACIOUS / CONTRADICTORY</span>: Critical reasoning failure.`;
      }
  }

  leaks.forEach(leak => {
      const div = document.createElement('div');
      div.style.background = "rgba(0, 229, 255, 0.05)";
      div.style.padding = "12px";
      div.style.borderRadius = "6px";
      div.style.border = "1px solid rgba(0, 229, 255, 0.2)";
      div.onclick = () => seekPlayer(leak.segment_id * 5);
      
      div.innerHTML = `
        <div style="display:flex; justify-content:space-between; margin-bottom:4px;">
            <strong style="color: #00e5ff; font-size: 0.9rem;">${leak.type}</strong>
            <span style="color: #666; font-size: 0.8rem;">@ ${leak.segment_id * 5}s</span>
        </div>
        <div style="color: #ddd; font-size: 0.95rem;">${leak.description}</div>
      `;
      logicLeaksList.appendChild(div);
  });
}

toggleAudioBtn.addEventListener('click', async () => {
  if (!currentAnalysisData) return;
  const isMuted = toggleAudioBtn.innerText.includes("Enable");
  const endpoint = "/recompute";
  toggleAudioBtn.innerText = isMuted ? "🎧 Disable Audio Influence" : "🔇 Enable Audio Influence";
  
  try {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        analysis_id: currentAnalysisData.analysis_id,
        options: { disable_audio: !isMuted }
      })
    });
    const res = await response.json();
    currentAnalysisData.pressure = res.pressure_curve;
    updateChart(currentAnalysisData.pressure);
  } catch (e) {
    console.error(e);
  }
});