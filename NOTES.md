# Notes for working on this app

## Files

- `agreement.py`: Keep only what two readers of a page picture agree on, and tidy their output for comparison.
- `answer.py`: Step 3: answer a question from your notes using a local model.
- `appwindow.py`: Show the app in a window of its own, and tell when that window has been closed.
- `backfill.py`: Add page titles, sections, line numbers and kinds to notes saved before they were recorded.
- `cheatsheet.py`: Cheat sheet: definitions, formulas and lists, quoted from the pages. No model is used.
- `compare_readers.py`: Compare local picture-reading models on hard pages whose correct text you have typed out.
- `converter.py`: The Converter dialog: the converter's graphics card setting, converting a file without adding it, and its watched folder.
- `corrections.py`: The student's corrections to pages that were read wrongly.
- `dates.py`: Important dates: deadlines, quizzes, exams and submissions written in the notes.
- `events.py`: Refuse a date, time or room that the page ties to another event than the one asked about.
- `evaluate.py`: Step 4: score search and answers against questions with known results.
- `exam_job.py`: Run exam_mode.py for the app's Exam mode dialog, and keep what it says for the page.
- `exam_mode.py`: Exam mode: take local language models off this Windows computer, and put them back.
- `examfile.py`: All the ticked sources as one file to take into an open-book exam: a PDF or a web page.
- `fetch.py`: Downloading the sound of one lecture from a link, with yt-dlp, to be transcribed.
- `find.py`: Find in notes: list the passages that hold the typed words. No model is used.
- `grounding.py`: Check an answer against the passages it was supposedly taken from.
- `guide.py`: Study guide: short lines written from the notes, under headings taken from the files.
- `ics.py`: The Important dates list as a calendar (.ics) file, to import into any calendar app.
- `ingest.py`: Step 1: turn a PDF, Word or PowerPoint file into clean, page-numbered passages.
- `jobs.py`: Audio and video files being transcribed.
- `inbox_watch.py`: Starts the converter's watched folder, so that a file stopped partway goes back into the same "PDF check" folder. Runs in the converter's Python.
- `markdown.py`: Sources as one Markdown text, to copy or save and use elsewhere. No model and no converter.
- `misheard.py`: Words in a transcript that may have been heard wrongly, with the word that may have been said.
- `notebook.py`: Notes the student saved from answers, kept in data/notes.json.
- `ollama_service.py`: Run Ollama only while it is needed, without stopping it under another program.
- `web/passages.js`: under an answer, the passages searched in rank order; answering from one (`server.ask_passage`, `generate(only=...)`) and reporting one as the right one.
- `pdfdoc.py`: The few PDF jobs the converter's output does not cover, done with pypdfium2: whether a file can be opened, how many pages it has, and a picture of a page.
- `planted.py`: Orders written to an AI, and text that cannot be seen on the page, listed as pages to check. Nothing is removed. Measurements: `evaluation/prompt_injection.py`.
- `pictures.py`: Read text from page pictures with two local models that can see images.
- `power.py`: Battery saver: whether Windows says the computer is on battery, and the setting. What it holds back is in `server.rest`, `server.load_models`, `server.list_notes`, `switch.request_options` and `converter.hold`.
- `practice.py`: Flashcards the student marked, kept in data/weak_cards.json with the day each is due again, so that they can be practised later without the model. A missed card is due at once; a known one after growing gaps. Past the 2,000 cap, missed cards are kept longest. web/cards.js reloads due cards when the date changes, and goes over carded pages again with their earlier questions so the model writes different ones.
- `quiz.py`: Quiz mode: ask the student a question taken from their notes.
- `record.py`: Records the sound this computer plays, in a process of its own (recordings.py starts it).
- `recordings.py`: Recordings of the computer's sound, made by record.py in a process of its own.
- `reports.py`: Answers the student reported as wrong, kept in data/reports.json.
- `scope.py`: The part of the notes to search: files, a page range, sections and kinds of content.
- `search.py`: Step 2: find the passages that best match a question.
- `sections.py`: A file's sections: named runs of pages, taken only from the file itself.
- `server.py`: A local web page for the assistant. Usage: python server.py [--no-browser]
- `subjects.py`: Subjects (named groups of files) and the filter presets saved inside them.
- `switch.py`: The app's on/off switch for the local model. Off frees the graphics memory: the models are unloaded, and nothing in the running app asks Ollama to load one until it is turned on again. Programs run by hand (evaluate.py and the like) are not affected: here the switch stays on.
- `traces.py`: The steps behind each question asked in the app (passages and scores, drafts, the check that refused, the second check, times, errors), kept in data/traces.json, the last 200. Shown by web/why.js.
- `transcribe.py`: Turns one audio or video file into segments, in a process of its own (jobs.py starts it).
- `transcript.py`: Caption files (.vtt, .srt, and .txt laid out as .srt) as transcript sources. No model and no converter.
- `watch.py`: Caption files waiting in one folder (Downloads unless changed), to be offered to the student.
- `with_ollama.py`: Run a command while signed in to the shared Ollama server (see ollama_service.py).
- `web/`: the page's script, style and markup. The scripts are listed in `server.SCRIPTS` and share one set of names.
- `evaluation/`: scripts that measure search, answers and checks on made-up material.
- `tests/`: run with `python -m pytest tests`. All test text is made up.

## Decisions

- The answer and search models are loaded as the app opens (`server.load_models`). This holds `loading`, not `busy`, and stops before its next step once something else takes `busy`. Switching off and quitting wait for `loading`; exam mode refuses to remove or put back until it is free.
- A typed REMOVE names the run whose list it was typed under (`exam_job` `run`). A REMOVE is never kept for later: it is acted on at once or refused, and once acted on it cannot be cancelled.
- Search data (saved embeddings and word counts) is kept in memory between questions. `embeddings.json` is read again only when its date or size changes.
- While a question is answered, the page shows the step reached (`server.progress`, `GET /api/progress`).
- Recording a trace never changes an answer, and a trace that cannot be saved is dropped. A new check in `grounding.support` or `mixed_by` goes in its named list, with a sentence in `grounding.REFUSALS`.
- A passage the student picks is checked like any answer: the model writes from it alone and only it can be cited, but the checks still see everything that was searched. It is also refused "Supported" when the picked page lacks a word of the question that another searched passage has (`grounding.passed_over`), as the model may then answer a different question. This turns some right picked answers into "Not verified"; do not loosen it without rerunning picks with the model.
- Accuracy comes first. An answer is marked as supported only when the checks in `grounding.py` find it in the cited page. A rejected right answer is preferred to a wrong one marked as supported.
- Everything runs on the user's computer. Nothing from the notes is sent elsewhere.
- Test pages are English only for now.
- Real course material never goes into the repository: no slides, transcripts, quoted lines or course names.
- Tried and not kept: giving the model the text before and after each passage found (no more right answers, a few lost their Supported mark). Searching both halves of a two-part question and merging the passages did no better than the app does now. Answering each half on its own marked far more right answers Supported on partial material; `evaluation/two_part.py` measures it on real notes before it is built into the app.
- The model's second check of an answer does not overrule the checks in code.
