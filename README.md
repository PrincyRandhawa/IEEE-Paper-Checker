# IEEE Manuscript Compliance Checker (runs on your own computer)

Checks a paper (.pdf or .docx) against the **format** rules of an IEEE conference paper and produces a report:

- page size, margins, two columns, font size, title / abstract / keywords
- section headings (Roman numerals), Introduction / Conclusion / References present
- figures: numbered in order, "Fig. N." captions, every figure cited in the text, image resolution, width
- tables: "TABLE I" style captions, in order, every table cited
- citations: numbered [1], [2]... in order of first appearance, none missing, none uncited, no author-year style
- references: continuous numbering, initials-first names, year present, duplicates, very long (merged) entries
- reference **topic match** (optional): a local model (Llama / Mistral / DeepSeek via Ollama) compares each reference with your title, keywords and abstract

It does **not** look at methodology, results, novelty or technical scope.

## Privacy
- The program only listens on `127.0.0.1` (your own computer).
- At start-up it blocks every network connection except to your own computer, so the paper cannot be sent anywhere. (The one-time library install on first run uses the internet; the checker itself never does.)
- The optional AI model is Ollama on `localhost`. Nothing goes to any cloud AI.

## Run it
1. Install Python 3.10+ (python.org).
2. Windows: double-click `start_windows.bat`. Mac/Linux: run `./start_mac_linux.sh`.
3. Your browser opens at http://127.0.0.1:8765 . Choose your paper and press **Check my paper**.

### Optional: smarter reference check
1. Install Ollama from ollama.com.
2. `ollama pull mistral` (about 4 GB, needs ~8 GB RAM) or `ollama pull llama3.1:8b`; `ollama pull deepseek-r1:8b` also works.
3. Keep Ollama running, reload the page, pick the model from the list.
Without a model the format checks all still work.

## Limits (please read)
- Rule-based checks can misread unusual layouts (scanned PDFs, text in images, heavily customised templates). Treat each flagged item as "please look", and a clean report as "no obvious format problems", not as acceptance.
- Scanned (image-only) PDFs cannot be read.
- Word files have no fixed page layout, so page count is not checked and figure sizes are read from the file.
- Small local models can be wrong about topic match. The report says so.
