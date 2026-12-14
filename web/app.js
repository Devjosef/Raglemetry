const API_BASE = window.RAGLEMETRY_API || "";
const KEY_STORAGE = "raglemetry_openrouter_key";
const OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions";
const OPENROUTER_MODEL = "openai/gpt-4o-mini";
const SUGGESTIONS = [
  "Why did requests time out waiting for database connections?",
  "What changed before the CPU spike in the cache layer?",
  "Which database events are related to the slow queries?",
];
const RETRIEVAL_ONLY_BADGE = "Retrieval-only mode \u2014 add an OpenRouter key for an AI answer";
const RETRIEVAL_ONLY_NOTICE =
  "Retrieval-only mode. These are the most relevant pieces of evidence for your question. Add an OpenRouter key for a written answer.";

const SYSTEM_PROMPT = `Answer using only the supplied evidence. You are given the current UTC date for reference, though the evidence corpus may contain historical records. Pay close attention to each evidence item's Timestamp when establishing sequence or causality—do not treat a change dated before an incident as caused by it, and note if a fix predates a later error.

Cite every factual claim—including timestamps, date ranges, or clarifications—with its evidence ID in square brackets, one ID per pair of brackets, for example [evidence_1][evidence_3]. Never omit citations, never cite without brackets, and never group IDs inside one pair of brackets. If the evidence is insufficient, say so.`;

let serverProvider = null;

const SOURCE_LABELS = {
  application_log: "log",
  git_commit: "commit",
  database_telemetry: "metric",
  runbook: "runbook",
};

const PROVIDER_NAMES = { ollama: "Ollama", openrouter: "OpenRouter" };

function displayProvider(name) {
  return PROVIDER_NAMES[name] || name.charAt(0).toUpperCase() + name.slice(1);
}

function displayModel(name) {
  const base = name.split("/").pop();
  if (/^gpt/i.test(base)) return "GPT" + base.slice(3);
  return base.charAt(0).toUpperCase() + base.slice(1);
}

const chat = document.getElementById("chat");
const welcome = document.getElementById("welcome");
const messages = document.getElementById("messages");
const composer = document.getElementById("composer");
const input = document.getElementById("input");
const sendButton = document.getElementById("send");
const badge = document.getElementById("provider-badge");
const settings = document.getElementById("settings");
const keyInput = document.getElementById("key-input");

let busy = false;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function scrollToEnd() {
  chat.scrollTop = chat.scrollHeight;
}

function addMessage(role) {
  const item = el("li", `msg ${role}`);
  messages.appendChild(item);
  welcome.hidden = true;
  return item;
}

function buildUserPrompt(question, evidence) {
  const nowUtc = new Date().toISOString();
  const blocks = evidence.map((item) => {
    return [
      `[${item.label}] (Type: ${item.source_type})`,
      `Timestamp: ${item.timestamp}`,
      "Content:",
      item.content,
      "-".repeat(50),
    ].join("\n");
  });

  return [
    `CURRENT DATE (UTC): ${nowUtc}`,
    "",
    "EVIDENCE:",
    "=".repeat(50),
    ...blocks,
    "",
    "QUESTION:",
    question,
    "",
    "ANSWER:",
  ].join("\n");
}

function evaluateCitations(text, evidenceByLabel) {
  const validSet = new Set();
  const hallucinatedSet = new Set();
  const pattern = /\bevidence_(\d+)\b/gi;
  let match;

  while ((match = pattern.exec(text)) !== null) {
    const label = `evidence_${match[1].toLowerCase()}`;
    if (Object.prototype.hasOwnProperty.call(evidenceByLabel, label)) {
      validSet.add(label);
    } else {
      hallucinatedSet.add(label);
    }
  }

  return {
    valid: Array.from(validSet).sort(),
    hallucinated: Array.from(hallucinatedSet).sort(),
  };
}

async function generateWithOpenRouter(apiKey, question, evidence, onDelta) {
  const start = performance.now();
  const response = await fetch(OPENROUTER_URL, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      model: OPENROUTER_MODEL,
      temperature: 0.1,
      stream: true,
      messages: [
        { role: "system", content: SYSTEM_PROMPT },
        { role: "user", content: buildUserPrompt(question, evidence) },
      ],
    }),
  });

  if (!response.ok) {
    const errText = await response.text().catch(() => "");
    throw new Error(
      `OpenRouter returned ${response.status}${errText ? `: ${errText.slice(0, 160)}` : "."}`
    );
  }

  const contentType = response.headers.get("content-type") || "";
  let fullText = "";
  let resolvedModel = OPENROUTER_MODEL;

  if (!contentType.includes("text/event-stream") || !response.body?.getReader) {
    const payload = await response.json();
    resolvedModel = payload?.model || OPENROUTER_MODEL;
    fullText = payload?.choices?.[0]?.message?.content?.trim() || "";
    if (fullText && typeof onDelta === "function") {
      onDelta(fullText);
    }
  } else {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finished = false;

    function processSseLine(rawLine) {
      const line = rawLine.trim();
      if (!line || line.startsWith(":")) return;
      if (!line.startsWith("data:")) return;

      const dataStr = line.slice(5).trim();
      if (!dataStr) return;
      if (dataStr === "[DONE]") {
        finished = true;
        return;
      }

      const chunk = JSON.parse(dataStr);
      if (chunk?.model) {
        resolvedModel = chunk.model;
      }
      if (chunk?.error?.message) {
        throw new Error(chunk.error.message);
      }

      const delta = chunk?.choices?.[0]?.delta?.content;
      if (typeof delta === "string" && delta.length > 0) {
        fullText += delta;
        if (typeof onDelta === "function") {
          onDelta(fullText);
        }
      }
    }

    while (!finished) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const line of lines) {
        processSseLine(line);
        if (finished) break;
      }
    }

    if (!finished) {
      buffer += decoder.decode();
      if (buffer.trim()) {
        for (const line of buffer.split("\n")) {
          processSseLine(line);
          if (finished) break;
        }
      }
    }
  }

  const answer = fullText.trim();
  if (!answer) {
    throw new Error("OpenRouter returned an empty response.");
  }

  const evidenceByLabel = Object.fromEntries(evidence.map((e) => [e.label, e]));
  const citations = evaluateCitations(answer, evidenceByLabel);

  return {
    answer,
    ok: true,
    model: resolvedModel,
    latency_ms: Math.round(performance.now() - start),
    citations,
    evidence,
  };
}

function renderAnswer(container, answer, citations, evidenceByLabel, sourceNodes) {
  const valid = new Set(citations.valid);
  const pattern = /(?:\[\s*)?\b(evidence_\d+)\b(?:\s*\])?/gi;
  let last = 0;
  let match;

  while ((match = pattern.exec(answer)) !== null) {
    container.append(answer.slice(last, match.index));
    const label = match[1].toLowerCase();
    const number = label.split("_")[1];

    if (valid.has(label) && sourceNodes[label]) {
      const chip = el("button", "cite", `[${number}]`);
      chip.type = "button";
      chip.dataset.type = evidenceByLabel[label].source_type;
      chip.title = evidenceByLabel[label].summary;
      chip.addEventListener("click", () => openSource(sourceNodes[label]));
      container.append(chip);
    } else {
      const chip = el("span", "cite bad", `[${number}]`);
      chip.title = "Not found in the retrieved evidence";
      container.append(chip);
    }
    last = match.index + match[0].length;
  }
  container.append(answer.slice(last));
}

function openSource(node) {
  node.parentElement.open = true;
  node.open = true;
  node.scrollIntoView({ behavior: "smooth", block: "center" });
  node.classList.add("flash");
  setTimeout(() => node.classList.remove("flash"), 1200);
}

function renderSources(evidence) {
  const wrapper = el("details", "sources");
  wrapper.appendChild(el("summary", "", `Sources (${evidence.length})`));
  const nodes = {};

  evidence.forEach((item, index) => {
    const source = el("details", "source");
    source.dataset.type = item.source_type;
    const summary = el("summary", "");
    summary.append(
      el("span", "tag", SOURCE_LABELS[item.source_type] || item.source_type),
      `${index + 1}. ${item.summary}`
    );
    source.appendChild(summary);
    source.appendChild(
      el(
        "div",
        "detail",
        `${item.id} | ${item.source_type} | ${item.timestamp} | score ${item.score.toFixed(3)}`
      )
    );
    source.appendChild(el("pre", "", item.content));
    wrapper.appendChild(source);
    nodes[item.label] = source;
  });

  return { wrapper, nodes };
}

function renderAssistant(item, data) {
  item.replaceChildren();
  item.classList.remove("notice", "failed");
  const retrievalOnly = data.model === "retrieval-only";
  if (retrievalOnly) item.classList.add("notice");
  else if (!data.ok) item.classList.add("failed");

  const bubble = el("div", "bubble");
  const evidenceList = Array.isArray(data.evidence) ? data.evidence : [];
  const evidenceByLabel = Object.fromEntries(evidenceList.map((e) => [e.label, e]));
  const { wrapper, nodes } = renderSources(evidenceList);

  if (retrievalOnly) {
    bubble.textContent = RETRIEVAL_ONLY_NOTICE;
    wrapper.open = true;
  } else if (data.ok) {
    renderAnswer(
      bubble,
      (data.answer || "").trim(),
      data.citations || { valid: [], hallucinated: [] },
      evidenceByLabel,
      nodes
    );
  } else {
    bubble.textContent = data.answer || "Unable to generate a response.";
  }
  item.appendChild(bubble);

  const meta = el("div", "meta");
  const latencySec = ((data.latency_ms || 0) / 1000).toFixed(1);
  meta.append(`${displayModel(data.model || "unknown")} | ${latencySec} s`);
  const validCount = data.citations?.valid?.length || 0;
  const badCount = data.citations?.hallucinated?.length || 0;
  if (data.ok && validCount === 0 && badCount === 0) {
    meta.append(" | ");
    meta.appendChild(el("span", "flag", "no citations"));
  }
  if (badCount > 0) {
    meta.append(" | ");
    meta.appendChild(el("span", "flag", `${badCount} unverified citation(s)`));
  }
  item.appendChild(meta);

  if (evidenceList.length) item.appendChild(wrapper);
}

function showTyping(item) {
  item.replaceChildren();
  item.classList.remove("notice", "failed");
  const bubble = el("div", "bubble");
  const dots = el("span", "typing");
  dots.append(el("span"), el("span"), el("span"), el("span"), el("span"));
  dots.setAttribute("role", "status");
  dots.setAttribute("aria-label", "Thinking");
  bubble.appendChild(dots);
  item.appendChild(bubble);
}

async function consumeNdjsonStream(response, reply) {
  const reader = response.body?.getReader();
  if (!reader) {
    throw new Error("Streaming response body is unavailable.");
  }

  const decoder = new TextDecoder();
  let buffer = "";
  let streamedText = "";
  let streamBubble = null;
  let finalDone = null;
  let latestEvidence = [];

  function ensureStreamBubble() {
    if (!streamBubble) {
      reply.replaceChildren();
      reply.classList.remove("notice", "failed");
      streamBubble = el("div", "bubble", "");
      reply.appendChild(streamBubble);
    }
    return streamBubble;
  }

  function handleLine(rawLine) {
    const line = rawLine.trim();
    if (!line) return;
    const event = JSON.parse(line);

    if (Array.isArray(event.evidence) && event.evidence.length) {
      latestEvidence = event.evidence;
    }

    if (event.type === "delta") {
      const text = event.text || "";
      streamedText += text;
      const bubble = ensureStreamBubble();
      bubble.textContent = streamedText;
      scrollToEnd();
    } else if (event.type === "done") {
      finalDone = event;
    } else if (event.type === "error") {
      const err = new Error(event.error || "Stream failed.");
      err.evidence = latestEvidence;
      throw err;
    }
  }

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";
    for (const line of lines) {
      handleLine(line);
    }
  }

  buffer += decoder.decode();
  if (buffer.trim()) {
    handleLine(buffer);
  }

  if (finalDone) {
    renderAssistant(reply, {
      ...finalDone,
      evidence: finalDone.evidence?.length ? finalDone.evidence : latestEvidence,
    });
  } else if (streamedText) {
    const evidenceByLabel = Object.fromEntries(latestEvidence.map((e) => [e.label, e]));
    renderAssistant(reply, {
      answer: streamedText,
      ok: true,
      model: serverProvider?.model || "stream",
      latency_ms: 0,
      citations: evaluateCitations(streamedText, evidenceByLabel),
      evidence: latestEvidence,
    });
  }
}

async function ask(question) {
  if (busy || !question.trim()) return;
  busy = true;
  sendButton.disabled = true;

  addMessage("user").appendChild(el("div", "bubble", question));
  const reply = addMessage("assistant");
  showTyping(reply);
  scrollToEnd();

  try {
    const key = sessionStorage.getItem(KEY_STORAGE);
    const useServerStream =
      !key &&
      serverProvider &&
      serverProvider.provider !== "none" &&
      serverProvider.provider !== "unreachable";

    const response = await fetch(`${API_BASE}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, stream: Boolean(useServerStream) }),
    });

    if (!response.ok) {
      throw new Error(
        response.status === 429
          ? "Rate limit reached (429). Please wait a moment and try again."
          : `The server returned ${response.status}.`
      );
    }

    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/x-ndjson")) {
      try {
        await consumeNdjsonStream(response, reply);
      } catch (streamErr) {
        renderAssistant(reply, {
          answer: `Streaming interrupted (${streamErr.message}).`,
          ok: false,
          model: "error",
          latency_ms: 0,
          citations: { valid: [], hallucinated: [] },
          evidence: Array.isArray(streamErr.evidence) ? streamErr.evidence : [],
        });
      }
      return;
    }

    const retrievalData = await response.json();

    if (!key) {
      renderAssistant(reply, {
        ...retrievalData,
        ok: false,
        model: "retrieval-only",
        answer: RETRIEVAL_ONLY_NOTICE,
      });
      return;
    }

    let liveBubble = null;
    try {
      const generated = await generateWithOpenRouter(
        key,
        question,
        retrievalData.evidence,
        (currentText) => {
          if (!liveBubble) {
            reply.replaceChildren();
            reply.classList.remove("notice", "failed");
            liveBubble = el("div", "bubble", "");
            reply.appendChild(liveBubble);
          }
          liveBubble.textContent = currentText;
          scrollToEnd();
        }
      );
      renderAssistant(reply, generated);
    } catch (genError) {
      renderAssistant(reply, {
        ...retrievalData,
        ok: false,
        model: "error",
        answer: `OpenRouter generation failed (${genError.message}). Showing retrieved evidence only.`,
      });
    }
  } catch (error) {
    reply.replaceChildren();
    reply.classList.add("failed");
    reply.appendChild(el("div", "bubble", `Could not reach the server. ${error.message}`));
  } finally {
    busy = false;
    sendButton.disabled = false;
    input.focus();
    scrollToEnd();
  }
}

function updateBadge() {
  if (!serverProvider) return;
  const hasKey = Boolean(sessionStorage.getItem(KEY_STORAGE));
  badge.hidden = false;
  badge.classList.remove("off");
  delete badge.dataset.action;

  if (serverProvider.provider === "unreachable") {
    badge.textContent = "Server unreachable";
    badge.classList.add("off");
  } else if (hasKey) {
    badge.textContent = "OpenRouter | your key";
  } else if (serverProvider.provider === "none") {
    badge.textContent = RETRIEVAL_ONLY_BADGE;
    badge.dataset.action = "key";
  } else {
    badge.textContent = `${displayProvider(serverProvider.provider)} | ${displayModel(serverProvider.model)}`;
  }
}

async function loadHealth() {
  try {
    const response = await fetch(`${API_BASE}/api/health`);
    serverProvider = await response.json();
  } catch {
    serverProvider = { provider: "unreachable", model: null };
  }
  updateBadge();
}

function autosize() {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
}

SUGGESTIONS.forEach((text) => {
  const button = el("button", "", text);
  button.type = "button";
  button.addEventListener("click", () => ask(text));
  document.getElementById("suggestions").appendChild(button);
});

composer.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = input.value.trim();
  input.value = "";
  autosize();
  ask(question);
});

input.addEventListener("input", autosize);
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    composer.requestSubmit();
  }
});

function openKeyDialog() {
  keyInput.value = sessionStorage.getItem(KEY_STORAGE) || "";
  settings.showModal();
}

document.getElementById("settings-open").addEventListener("click", openKeyDialog);
badge.addEventListener("click", () => {
  if (badge.dataset.action === "key") openKeyDialog();
});

document.getElementById("key-save").addEventListener("click", () => {
  const value = keyInput.value.trim();
  if (value) sessionStorage.setItem(KEY_STORAGE, value);
  else sessionStorage.removeItem(KEY_STORAGE);
  updateBadge();
});

document.getElementById("key-clear").addEventListener("click", () => {
  sessionStorage.removeItem(KEY_STORAGE);
  keyInput.value = "";
  settings.close();
  updateBadge();
});

loadHealth();
input.focus();