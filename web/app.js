const API_BASE = window.RAGLEMETRY_API || "";
const KEY_STORAGE = "raglemetry_openrouter_key";
const SUGGESTIONS = [
  "Why did requests time out waiting for database connections?",
  "What changed before the CPU spike in the cache layer?",
  "Which database events are related to the slow queries?",
];
const RETRIEVAL_ONLY_BADGE = "Retrieval-only mode \u2014 add an Ollama or OpenRouter key for an AI answer";
const RETRIEVAL_ONLY_NOTICE =
  "Retrieval-only mode. These are the most relevant pieces of evidence for your question. Add an Ollama or OpenRouter key for a written answer.";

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
    summary.append(el("span", "tag", SOURCE_LABELS[item.source_type] || item.source_type), `${index + 1}. ${item.summary}`);
    source.appendChild(summary);
    source.appendChild(
      el("div", "detail", `${item.id} | ${item.source_type} | ${item.timestamp} | score ${item.score.toFixed(3)}`)
    );
    source.appendChild(el("pre", "", item.content));
    wrapper.appendChild(source);
    nodes[item.label] = source;
  });

  return { wrapper, nodes };
}

function renderAssistant(item, data) {
  item.replaceChildren();
  const retrievalOnly = data.model === "retrieval-only";
  if (retrievalOnly) item.classList.add("notice");
  else if (!data.ok) item.classList.add("failed");

  const bubble = el("div", "bubble");
  const evidenceByLabel = Object.fromEntries(data.evidence.map((e) => [e.label, e]));
  const { wrapper, nodes } = renderSources(data.evidence);

  if (retrievalOnly) {
    bubble.textContent = RETRIEVAL_ONLY_NOTICE;
    wrapper.open = true;
  } else if (data.ok) {
    renderAnswer(bubble, data.answer.trim(), data.citations, evidenceByLabel, nodes);
  } else {
    bubble.textContent = data.answer;
  }
  item.appendChild(bubble);

  const meta = el("div", "meta");
  meta.append(`${displayModel(data.model)} | ${(data.latency_ms / 1000).toFixed(1)} s`);
  if (data.ok && data.citations.valid.length === 0 && data.citations.hallucinated.length === 0) {
    meta.append(" | ");
    meta.appendChild(el("span", "flag", "no citations"));
  }
  if (data.citations.hallucinated.length) {
    meta.append(" | ");
    meta.appendChild(el("span", "flag", `${data.citations.hallucinated.length} unverified citation(s)`));
  }
  item.appendChild(meta);

  if (data.evidence.length) item.appendChild(wrapper);
}

function showTyping(item) {
  const bubble = el("div", "bubble");
  const dots = el("span", "typing");
  dots.append(el("span"), el("span"), el("span"), el("span"), el("span"));
  dots.setAttribute("role", "status");
  dots.setAttribute("aria-label", "Thinking");
  bubble.appendChild(dots);
  item.appendChild(bubble);
}

async function ask(question) {
  if (busy || !question.trim()) return;
  busy = true;
  sendButton.disabled = true;

  addMessage("user").appendChild(el("div", "bubble", question));
  const reply = addMessage("assistant");
  showTyping(reply);
  scrollToEnd();

  const headers = { "Content-Type": "application/json" };
  const key = sessionStorage.getItem(KEY_STORAGE);
  if (key) headers["X-OpenRouter-Key"] = key;

  try {
    const response = await fetch(`${API_BASE}/api/chat`, {
      method: "POST",
      headers,
      body: JSON.stringify({ question }),
    });
    if (!response.ok) throw new Error(`The server returned ${response.status}.`);
    renderAssistant(reply, await response.json());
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
