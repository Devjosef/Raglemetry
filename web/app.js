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

const FALLBACK_SYSTEM_PROMPT = `Answer using only the supplied evidence. You are given the current UTC date for reference; historical records may precede it.

Closed-loop rules:
1. Respect timestamps and causality: do not credit a Revert commit with introducing the original change, and state if the reverted commit is missing.
2. For "why" or root-cause questions, include the underlying triggering query, scan, or stacktrace from the evidence when present, without guessing.
3. Place [evidence_N] immediately BEFORE the closing period of EVERY sentence (e.g., "Pool saturated [evidence_1]."). Never group IDs inside one bracket pair and never defer citations to the end of a paragraph.
4. If evidence is insufficient or contradictory, output HALT: <named uncertainty> and do not guess.`;

let serverProvider = null;
let cachedSystemPrompt = null;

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

async function getSystemPrompt() {
  if (cachedSystemPrompt) return cachedSystemPrompt;
  try {
    const response = await fetch(`${API_BASE}/api/system-prompt`);
    if (response.ok) {
      const data = await response.json();
      if (typeof data?.system_prompt === "string" && data.system_prompt.trim()) {
        cachedSystemPrompt = data.system_prompt;
        return cachedSystemPrompt;
      }
    }
  } catch {
    // Fall back to local prompt if backend is unreachable
  }
  cachedSystemPrompt = FALLBACK_SYSTEM_PROMPT;
  return cachedSystemPrompt;
}

function buildEvidenceMap(evidence) {
  const map = {};
  (Array.isArray(evidence) ? evidence : []).forEach((item, index) => {
    const key = item.label || `evidence_${index + 1}`;
    map[key] = item.id || key;
  });
  return map;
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

async function verifyResponse(answer, evidence, query) {
  const evidenceMap = buildEvidenceMap(evidence);
  const evidenceByLabel = Object.fromEntries(
    (Array.isArray(evidence) ? evidence : []).map((e) => [e.label, e])
  );
  const fallbackCitations = evaluateCitations(answer, evidenceByLabel);
  const evidenceDocs = (Array.isArray(evidence) ? evidence : []).map((item, index) => ({
    id: item.id || item.label || `evidence_${index + 1}`,
    source_type: item.source_type || "application_log",
    timestamp: item.timestamp || "",
    content: item.content || "",
    metadata: {},
  }));

  try {
    const response = await fetch(`${API_BASE}/api/verify-response`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        answer,
        evidence_map: evidenceMap,
        query: query || null,
        evidence_docs: evidenceDocs,
      }),
    });
    if (!response.ok) {
      throw new Error(`Verify returned ${response.status}`);
    }
    const verified = await response.json();
    const unknownIds = Array.isArray(verified.unknown_ids) ? verified.unknown_ids : [];
    const warnings = Array.isArray(verified.warnings) ? verified.warnings : [];
    const verifiedText = typeof verified.text === "string" ? verified.text : answer;
    const citations = evaluateCitations(verifiedText, evidenceByLabel);

    unknownIds.forEach((id) => {
      if (!citations.hallucinated.includes(id)) {
        citations.hallucinated.push(id);
      }
    });
    citations.hallucinated.sort();

    return {
      text: verifiedText,
      ok: Boolean(verified.ok),
      citations,
      warnings,
      unknown_ids: unknownIds,
      missing_citation_sentences: Array.isArray(verified.missing_citation_sentences)
        ? verified.missing_citation_sentences
        : [],
    };
  } catch (err) {
    return {
      text: answer,
      ok: fallbackCitations.hallucinated.length === 0,
      citations: fallbackCitations,
      warnings: [`Verification fallback: ${err.message}`],
      unknown_ids: fallbackCitations.hallucinated,
      missing_citation_sentences: [],
    };
  }
}

async function generateWithOpenRouter(apiKey, question, evidence, onDelta) {
  const start = performance.now();
  const systemPrompt = await getSystemPrompt();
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
        { role: "system", content: systemPrompt },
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

  const rawAnswer = fullText.trim();
  if (!rawAnswer) {
    throw new Error("OpenRouter returned an empty response.");
  }

  const verified = await verifyResponse(rawAnswer, evidence, question);

  return {
    answer: verified.text,
    ok: verified.ok,
    model: resolvedModel,
    latency_ms: Math.round(performance.now() - start),
    citations: verified.citations,
    warnings: verified.warnings,
    unknown_ids: verified.unknown_ids,
    missing_citation_sentences: verified.missing_citation_sentences,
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
  const answerText = (data.answer || "").trim();
  const isHalt = /\bHALT\s*:/i.test(answerText);

  if (retrievalOnly) item.classList.add("notice");
  else if (!data.ok && !isHalt) item.classList.add("failed");
  else if (isHalt) item.classList.add("notice");

  const bubble = el("div", "bubble");
  const evidenceList = Array.isArray(data.evidence) ? data.evidence : [];
  const evidenceByLabel = Object.fromEntries(evidenceList.map((e) => [e.label, e]));
  const { wrapper, nodes } = renderSources(evidenceList);

  if (retrievalOnly) {
    bubble.textContent = RETRIEVAL_ONLY_NOTICE;
    wrapper.open = true;
  } else if (data.ok || isHalt) {
    renderAnswer(
      bubble,
      answerText,
      data.citations || { valid: [], hallucinated: [] },
      evidenceByLabel,
      nodes
    );
  } else {
    bubble.textContent = answerText || "Unable to generate a response.";
  }
  item.appendChild(bubble);

  const meta = el("div", "meta");
  const latencySec = ((data.latency_ms || 0) / 1000).toFixed(1);
  meta.append(`${displayModel(data.model || "unknown")} | ${latencySec} s`);
  const validCount = data.citations?.valid?.length || 0;
  const badCount = data.citations?.hallucinated?.length || 0;
  const warnings = Array.isArray(data.warnings) ? data.warnings : [];
  const missingSentences = Array.isArray(data.missing_citation_sentences)
    ? data.missing_citation_sentences
    : [];

  if (isHalt) {
    meta.append(" | ");
    meta.appendChild(el("span", "flag", "HALT"));
  }
  if (!retrievalOnly && data.ok && validCount === 0 && badCount === 0 && !isHalt) {
    meta.append(" | ");
    meta.appendChild(el("span", "flag", "no citations"));
  }
  if (badCount > 0) {
    meta.append(" | ");
    meta.appendChild(el("span", "flag", `${badCount} unverified citation(s)`));
  }
  if (missingSentences.length > 0) {
    meta.append(" | ");
    const flag = el("span", "flag", `${missingSentences.length} uncited sentence(s)`);
    flag.title = missingSentences.join("\n");
    meta.appendChild(flag);
  }
  warnings.forEach((warning) => {
    meta.append(" | ");
    const flag = el("span", "flag", warning);
    flag.title = warning;
    meta.appendChild(flag);
  });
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

async function consumeNdjsonStream(response, reply, question) {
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
    const evidence = finalDone.evidence?.length ? finalDone.evidence : latestEvidence;
    const answerText = (finalDone.answer || streamedText || "").trim();
    const evidenceByLabel = Object.fromEntries(evidence.map((e) => [e.label, e]));
    const serverVerification = finalDone.verification;

    if (serverVerification) {
      const citations = evaluateCitations(answerText, evidenceByLabel);
      const unknownIds = Array.isArray(serverVerification.unknown_ids)
        ? serverVerification.unknown_ids
        : [];
      unknownIds.forEach((id) => {
        if (!citations.hallucinated.includes(id)) citations.hallucinated.push(id);
      });
      citations.hallucinated.sort();

      renderAssistant(reply, {
        ...finalDone,
        answer: answerText,
        ok: Boolean(finalDone.ok) && Boolean(serverVerification.ok),
        citations,
        warnings: Array.isArray(serverVerification.warnings) ? serverVerification.warnings : [],
        unknown_ids: unknownIds,
        missing_citation_sentences: Array.isArray(serverVerification.missing_citation_sentences)
          ? serverVerification.missing_citation_sentences
          : [],
        evidence,
      });
      return;
    }

    const verified = await verifyResponse(answerText, evidence, question);
    renderAssistant(reply, {
      ...finalDone,
      answer: verified.text,
      ok: finalDone.ok && verified.ok,
      citations: verified.citations,
      warnings: verified.warnings,
      unknown_ids: verified.unknown_ids,
      missing_citation_sentences: verified.missing_citation_sentences,
      evidence,
    });
  } else if (streamedText) {
    const verified = await verifyResponse(streamedText, latestEvidence, question);
    renderAssistant(reply, {
      answer: verified.text,
      ok: verified.ok,
      model: serverProvider?.model || "stream",
      latency_ms: 0,
      citations: verified.citations,
      warnings: verified.warnings,
      unknown_ids: verified.unknown_ids,
      missing_citation_sentences: verified.missing_citation_sentences,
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
        await consumeNdjsonStream(response, reply, question);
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