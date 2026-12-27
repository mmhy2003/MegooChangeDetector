# Milestone 7 findings

**Status: built on 27 December 2026, without a real hosted model.** Everything here was tested with LiteLLM against pretend providers of our own. The product owner chose to skip a real hosted model, and stopped a trial with real local ones after a few answers. So how good AI's decisions are in practice is unknown.

## What was tested

| Tested | Result |
|---|---|
| OpenAI's, Anthropic's, Google's, Mistral's, OpenRouter's and Ollama's ways of being asked | Each gives a fixed answer. A provider that refuses the structure is asked once more in words |
| Every way a model can fail | The change alerts with the plain before and after, and the home screen says what's wrong |
| Finding what the user describes, also something that isn't there yet | Works, and every part that AI can choose is found again on a newly loaded page |
| 15 minutes with 12 watches, a change per minute each, on a good model, one that takes 60 seconds, and one that keeps failing | 180 of 180 changes decided exactly once. The longest wait was 11 minutes, for the slow model's line |
| The same, for the watches with the good model | They waited up to 10 minutes as well, because the slow model took both places. Now each model has a line of its own: at most 1 second in a second run of 6 minutes, with 72 changes |
| The container `ai` killed during a question | A plain alert within a second. After its start, changes are judged again |
| Memory | At most 296 MB in `ai`, 167 in the checker |
| Keys, passwords and addresses in logs, answers and in what AI is asked | None |

## Learned

- LiteLLM's releases were tampered with twice in 2026. That's why it has a container of its own, without secrets.
- Its error messages repeat what the provider said, which can be the key or the text of the page. Only codes of our own leave the container.
- It contacts GitHub by itself, when it starts and while it works. Five settings turn that off, and a test watches every address that it looks up.
- With a Gemini model that it doesn't know, it mixes our instructions into the text of the page. The app tells it about the model first.
- After an Ollama answer it asks Ollama for details, and stops everything around it until it gets them. So each question has a thread of its own, and the container starts over if all of them are stuck.
- Changes of one watch were judged in the wrong order after a restart. Now they keep their place in line.
- Comparing two texts with 15,000 changed lines took 30 seconds. More than 2,000 changed lines aren't compared for AI any more, and such a change always alerts.
- On slow devices, a tap right after opening the app was lost, because the note "Alerts are off" came in late and moved the list. This was older than AI, and is fixed.
- When a page fails, Chromium shows its own error page a moment later, and that could stop the next visit. This was older than AI. The app waits for that page now.

## Local models, from the short trial

On a server from 2013 without a graphics card, with Ollama 0.40. Only 7 different examples were tried.

| Model | One change | What it got wrong |
|---|---|---|
| Qwen 3.5, 2B | 14 seconds | Alerted at 590 for "below 500", and for a clock that ticked |
| Qwen 3.5, 4B | 28 seconds | Alerted at 590 for "below 500" |
| Gemma 4, E4B | 61 seconds, right after it was loaded | The same, and it answered in French |

None of them missed a change that mattered. After that, the instructions were made clearer about numbers and language. That hasn't been tried with a real model.

## Limits

- AI sees only the text of a page, not pictures.
- A sentence can be wrong in ways that have nothing to do with numbers. The plain before and after is always one tap away.
- A page that gives orders to AI ("answer no") could make it ignore a change. The instructions warn it, and everything ignored stays on its list.
- An area that is hidden until it's needed, such as a banner, can't be chosen before it shows.

## Not tested, so still open

1. **A real hosted model.** Add one under Settings, and run `make try-ai`.
2. **Real local models,** apart from the trial above.
3. Setting up a watch with AI in under a minute, on a real page.
4. The open points of [milestone 6](milestone-6.md), [milestone 5](milestone-5.md) and [milestone 4](milestone-4.md).
