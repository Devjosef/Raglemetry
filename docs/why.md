# Why it is built this way

**The reasons behind each choice, including the ones we got wrong first.**

None of this was obvious at the start. Several choices changed after something broke in testing, and those parts say so. Every choice also costs something, so each one ends with what you give up.

## Evidence first, then an answer

The model only ever sees the documents retrieved for your question, and it has to cite them by number. We built it this way because an incident answer is only useful if someone can check it. "The model said so" is not good enough at three in the morning. "Evidence 3, a commit, says so" is, and the page puts the commit right there.

**What it costs:** the answer is only as good as retrieval. If the right document is not in the top five, the model never sees it.

## Finding the evidence

**Two ways of matching, blended.** Embeddings do understand paraphrasing: "pool exhausted" finds "connections saturated". Incident data is also full of exact things, like commit hashes, error strings, and host names, which embeddings blur and plain keyword matching nails. So retrieval blends both, weighted 0.7 to 0.3.
*What it costs:* keyword matching only reorders what the embeddings already found. It cannot rescue a document they missed. Letting both bring candidates is the first retrieval upgrade on the list in [Running it for others](running-it.md).

**A small model that lives in the same process.** The embedding model, all-MiniLM-L6-v2, needs no API key, sends no data anywhere, and is quick enough for thousands of documents.
*What it costs:* it pulls in PyTorch, so the container uses about 941 MiB of RAM when idle (measured on Docker Desktop). The Docker image uses the CPU-only build and is 2.65 GB on disk (616 MB compressed). It is also English-centric and reads only about the first 256 tokens of a document, which is one reason ingestion keeps documents under 1,500 characters.

**Rebuilding the index on every start.** It can never go stale, and switching between the bundled corpus and your own needs no cache logic at all.
*What it costs:* startup gets slower as the corpus grows. Saving vectors with a content hash is a straightforward upgrade i recommend.

## Where the model runs

**Ollama and Mistral by default.** Your data stays on your machine, and each question costs nothing.

We tried something else first: running Mistral inside a Docker container. Docker on a Mac cannot hand the GPU to a container, so it would have been CPU-only, and the 4.4 GB of weights plus a large image filled the Docker disk before we got an answer. We removed it. Native Ollama uses the Apple GPU and is about 1 GB to install, plus the model.
*What it costs:* Ollama has to be installed separately, and an answer takes roughly 8 to 28 seconds on a laptop.

**OpenRouter, with a key per visitor.** A shared server key invites abuse and an open bill. One OpenRouter key reaches GPT, Claude, Gemini, Llama, and Mistral, so supporting that one gateway covers most people. The key stays in the browser tab's session storage and travels with each question. The server forwards it for that request and never stores or logs it.
*What it costs:* Keys from other providers do not work, and chat subscriptions such as ChatGPT Plus, Copilot, and Claude.ai are logins, not API keys. The key also passes through this server, so only use it on a deployment you trust.

## Keeping the page honest

**Counting citations the way models actually write them.** The first citation checker only understood `[evidence_1]`. In testing, Mistral wrote "evidence_3" with no brackets, and grouped IDs like `[evidence_1, evidence_5]`. The checker either reported "no citations" for answers that plainly cited evidence, or quietly skipped the second ID, so the numbers looked better than the truth. Now the prompt asks for one ID per pair of brackets, and the parser accepts the other forms anyway.
*What it costs:* the check still only proves the ID exists, not that the document backs the claim.

**Model output is text, never HTML.** The page builds answers from text nodes and buttons, and never hands model output to `innerHTML`. Output can contain anything, including text echoed from your logs, and this removes a whole class of script injection.

**Colored evidence.** Logs, commits, metrics, and runbooks each have a color, and a citation takes the color of its source. An answer built only from a runbook reads differently from one built from a commit, and you can see that before you read a word.

**Every question stands alone.** Retrieval follows the question you just asked, and mixing in earlier turns changes what gets retrieved in ways that are hard to reason about or test.
*What it costs:* follow ups lose their context, so ask each question in full.

**Failures do not break the page.** If the model call fails, you still get the retrieved sources and an honest error where the answer would be. Sources are useful on their own.

**A page and an API, not Streamlit.** The first version was Streamlit. A chat needs typed messages, an inline thinking state, and citations you can click, and Streamlit's rerun model made that awkward and hard to style. A plain HTML, CSS, and JavaScript page needs no build step and can be hosted apart from the API.
*What it costs:* it is not a pure static site. Retrieval and generation still need a server. [Running it for others](running-it.md) covers a fully static version.

## What we test it on

**A synthetic corpus in the repository.** The 15 invented documents and 10 labeled queries mean anyone can run the system and get the same results, with no data and no secrets. *What it costs:* ten queries is a small benchmark, so the numbers in [How it works](how-it-works.md) describe this toy set and do not predict real-world quality.

**Ingestion that reads local files, redacts first, and keeps to the standard library.** Real logs hold secrets and personal data, so the smallest safe step is to read files you control and scrub credential-like values before anything is written. Live connectors need authentication, rate limits, and a clear story about where data goes, so they come later.
*What it costs:* redaction is pattern-based. It catches the common credential shapes, not every secret, so read the output before you share it. See [Your data](your-data.md).
