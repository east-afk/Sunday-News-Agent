const statusEl = document.getElementById("status");
const voiceStatusEl = document.getElementById("voiceStatus");
const transcriptEl = document.getElementById("transcript");
const pulseOrbEl = document.getElementById("pulseOrb");
const levelsEl = document.querySelector(".levels");
const modeValueEl = document.getElementById("modeValue");
const clockValueEl = document.getElementById("clockValue");

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const assistantName = (window.SUNDAY_ASSISTANT?.assistantName || "Sunday").toLowerCase();
const wakePhrase = (window.SUNDAY_ASSISTANT?.wakePhrase || "what's going on today").toLowerCase();
const normalizedWakePhrase = wakePhrase.replace(/[^\w\s]/g, "").replace(/\s+/g, " ");

let latestNewsData = {};
let recognition = null;
let isListening = false;
let isSpeaking = false;
let shouldKeepListening = true;
let awaitingCommandAfterWake = false;
let assistantStandby = false;
let lastFetchFullMode = false;

const STOP_PHRASES = new Set([
  "stop",
  "stop now",
  "stop listening",
  "you may stop now",
  "please stop",
  "thank you",
  `thank you ${assistantName}`,
  "thanks",
  `thanks ${assistantName}`,
  "goodbye",
  "quit",
  "exit",
  "shutdown",
]);

function normalizeText(value) {
  return value.toLowerCase().trim().replace(/[^\w\s]/g, "").replace(/\s+/g, " ");
}

function updateClock() {
  clockValueEl.textContent = new Date().toLocaleTimeString();
}

function setTranscript(text) {
  transcriptEl.textContent = text ? `You said: "${text}"` : "";
}

function setMode(mode) {
  modeValueEl.textContent = mode;
}

function setVoiceVisual(mode) {
  pulseOrbEl.classList.remove("listening", "speaking", "standby");
  levelsEl.classList.remove("active");
  if (mode === "speaking") {
    pulseOrbEl.classList.add("speaking");
    levelsEl.classList.add("active");
    setMode("Speaking");
    return;
  }
  if (mode === "standby") {
    pulseOrbEl.classList.add("standby");
    setMode("Standby");
    return;
  }
  pulseOrbEl.classList.add("listening");
  levelsEl.classList.add("active");
  setMode("Listening");
}

function updateVoiceStatus(text) {
  voiceStatusEl.textContent = text;
}

function isStopPhrase(command) {
  return STOP_PHRASES.has(command);
}

async function loadNews(full = false) {
  statusEl.textContent = "Refreshing briefing cache...";
  try {
    const response = await fetch(`/api/news?full=${full}`);
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "Failed to fetch news.");
    }
    latestNewsData = payload.data || {};
    lastFetchFullMode = full;
    statusEl.textContent = "Briefing cache ready.";
  } catch (error) {
    statusEl.textContent = `Error: ${error.message}`;
    throw error;
  }
}

function buildReadingScript(full) {
  const categories = window.SUNDAY_CATEGORIES || Object.keys(latestNewsData || {});
  const lines = [`Hello. Here is your ${full ? "detailed" : "quick"} news briefing.`];

  categories.forEach((category) => {
    const items = latestNewsData[category] || [];
    if (items.length === 0) {
      return;
    }
    lines.push(`${category.charAt(0).toUpperCase() + category.slice(1)} updates.`);
    items.forEach((item, index) => {
      lines.push(`Headline ${index + 1}. ${item.title}`);
      if (full) {
        lines.push(`Summary. ${item.summary}`);
      }
    });
  });

  if (lines.length === 1) {
    lines.push("No news stories are available right now.");
  }
  return lines;
}

function stopRecognition() {
  if (recognition && isListening) {
    recognition.stop();
  }
}

function startRecognition() {
  if (!recognition || isListening || !shouldKeepListening) {
    return;
  }
  try {
    recognition.start();
  } catch (_error) {
    setTimeout(startRecognition, 800);
  }
}

function speakLines(lines, keepListening = true) {
  window.speechSynthesis.cancel();
  stopRecognition();
  isSpeaking = true;
  setVoiceVisual("speaking");

  return new Promise((resolve) => {
    const queue = [...lines];

    function speakNext() {
      const line = queue.shift();
      if (!line) {
        isSpeaking = false;
        if (!assistantStandby) {
          setVoiceVisual("listening");
          updateVoiceStatus(`Listening for "hey ${assistantName}"...`);
        } else {
          setVoiceVisual("standby");
        }
        if (keepListening && shouldKeepListening && !assistantStandby) {
          setTimeout(startRecognition, 450);
        }
        resolve();
        return;
      }

      const utterance = new SpeechSynthesisUtterance(line);
      utterance.rate = 1;
      utterance.pitch = 1;
      utterance.onend = speakNext;
      utterance.onerror = speakNext;
      window.speechSynthesis.speak(utterance);
    }

    speakNext();
  });
}

async function shutdownAssistant() {
  assistantStandby = true;
  awaitingCommandAfterWake = false;
  shouldKeepListening = false;
  window.speechSynthesis.cancel();
  updateVoiceStatus(`Assistant stopped. Say "hey ${assistantName}" to re-activate.`);
  await speakLines(["You're welcome. Looking forward to speaking with you again soon."], false);
  setVoiceVisual("standby");
  shouldKeepListening = true;
  setTimeout(startRecognition, 500);
}

async function readNewsAloud(full) {
  try {
    assistantStandby = false;
    updateVoiceStatus("Preparing spoken briefing...");
    await loadNews(full);
    await speakLines(buildReadingScript(full), true);
  } catch (error) {
    updateVoiceStatus(`Unable to read news: ${error.message}`);
  }
}

async function handleVoiceCommand(rawText) {
  const command = normalizeText(rawText);
  if (!command) {
    return;
  }

  if (isStopPhrase(command)) {
    await shutdownAssistant();
    return;
  }

  const hasWakeWord =
    command.includes(`hey ${assistantName}`) ||
    command.includes(assistantName) ||
    command.includes(normalizedWakePhrase);
  const asksNews = command.includes("news") || command.includes("briefing");
  const asksDetails = command.includes("details") || command.includes("full");

  if (assistantStandby) {
    if (hasWakeWord) {
      assistantStandby = false;
      awaitingCommandAfterWake = true;
      updateVoiceStatus("Assistant re-activated. Say 'news' or 'news details'.");
      await speakLines(["Yes, I am listening."], true);
    }
    return;
  }

  if (hasWakeWord && asksNews) {
    awaitingCommandAfterWake = false;
    await readNewsAloud(asksDetails);
    return;
  }

  if (hasWakeWord) {
    awaitingCommandAfterWake = true;
    updateVoiceStatus("Wake word detected. Say 'news' or 'news details'.");
    await speakLines(["Yes, I am listening."], true);
    return;
  }

  if (awaitingCommandAfterWake) {
    awaitingCommandAfterWake = false;
    if (asksNews) {
      await readNewsAloud(asksDetails);
      return;
    }
    await speakLines(["Please say news, or news details."], true);
    return;
  }
}

function setupRecognition() {
  if (!SpeechRecognition) {
    setVoiceVisual("standby");
    updateVoiceStatus("Speech recognition is not supported in this browser.");
    setMode("Unavailable");
    return;
  }

  recognition = new SpeechRecognition();
  recognition.lang = "en-US";
  recognition.interimResults = false;
  recognition.continuous = true;

  recognition.onstart = () => {
    isListening = true;
    if (assistantStandby) {
      setVoiceVisual("standby");
      updateVoiceStatus(`Standby mode. Say "hey ${assistantName}" to re-activate.`);
    } else {
      setVoiceVisual("listening");
      updateVoiceStatus(`Listening for "hey ${assistantName}"...`);
    }
  };

  recognition.onend = () => {
    isListening = false;
    if (shouldKeepListening && !isSpeaking) {
      setTimeout(startRecognition, 500);
    }
  };

  recognition.onerror = (event) => {
    isListening = false;
    if (event.error === "not-allowed") {
      shouldKeepListening = false;
      setVoiceVisual("standby");
      updateVoiceStatus("Microphone permission denied. Please allow mic access and reload.");
      setMode("Permission Blocked");
      return;
    }
    updateVoiceStatus(`Voice recognition error: ${event.error}. Retrying...`);
    if (shouldKeepListening) {
      setTimeout(startRecognition, 1000);
    }
  };

  recognition.onresult = async (event) => {
    const result = event.results[event.results.length - 1];
    if (!result || !result[0]) {
      return;
    }
    const text = result[0].transcript.trim();
    setTranscript(text);
    await handleVoiceCommand(text);
  };

  startRecognition();
}

updateClock();
setInterval(updateClock, 1000);
setVoiceVisual("standby");

loadNews(false).finally(() => {
  setupRecognition();
});
