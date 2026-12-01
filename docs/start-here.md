# Start here

**Ask an incident question, and see exactly what the answer rests on.**

Raglemetry is for the moment after something breaks, when the answer is buried in a log, a commit, a metric, or a runbook and you do not have time to read them all. You ask in plain words. It finds the few pieces of evidence that matter, asks a language model to write an answer from only those, and puts the sources right next to the answer so you can check it yourself.

It ships with 15 made-up incident documents, so you can try it right now. There is nothing to set up first and no data of your own to find.

## Try it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
raglemetry
```

Your browser opens on the chat page. The first run downloads Mistral, about 4 GB, so it is a good moment to get a coffee. After that it starts in seconds.

1. Click one of the starter questions, or ask your own.
2. Give it ten to thirty seconds. The model is running on your own machine, and it is thinking it through.
3. Read the answer. The small tags like `[3]` are its citations.
4. Click one. The source opens underneath, with its type and time.

## Reading what you get

Each tag takes the color of the evidence behind it: amber for a log, indigo for a commit, cyan for a metric, green for a runbook. At a glance you can see what an answer is built from.

A red tag means the model cited something it was never shown. Go gently with that sentence. If an answer has no tags at all, the model did not cite anything, and it is worth asking again in different words.

You never have to take an answer on faith. A tag proves the source exists, not that it says what the answer claims. The check catches invented sources, and it cannot catch a real source that was misread. That is why every source is one click away: open it and read it. Nobody should trust this blindly, and it is built so you do not have to.

## Questions you will have first

**Do I need an API key?**
No. By default the model runs on your own machine through Ollama. If you would rather use a hosted model, paste an OpenRouter key under "OpenRouter key" in the top bar. It stays in your browser tab and is gone when you close it.

**Can I paste a ChatGPT, Copilot, or Claude key?**
Not directly, and that is a limit of those products, not of this one. Their subscriptions are logins, and they do not come with an API key. Keys issued by OpenAI or Anthropic themselves are not supported either. An OpenRouter key is the way in, and one key reaches GPT, Claude, Gemini, Llama, and Mistral.

**Can I use a different model?**
Yes. Run `raglemetry up --model llama3.2` for any model Ollama has, or pick any model on OpenRouter with your own key.

**Does it remember what I asked before?**
No. Every question starts fresh, so ask each one in full. "What about the cache?" will not know which incident you mean.

**I do not have Ollama.**
It still starts. Without a model it can show you the sources but not write an answer. Install Ollama (`brew install ollama` on a Mac), or paste an OpenRouter key and carry on.

**Port 8000 is already taken.**
Run `raglemetry up --port 9000`.

## Where to go next

- [How it works](how-it-works.md) for how it is put together.
- [Why it is built this way](why.md) for the reasons behind each choice, including what went wrong along the way.
- [Your data](your-data.md) to point it at your own commits, logs, runbooks, and metrics.
- [Running it for others](running-it.md) for hosting, limits, and what comes next.
