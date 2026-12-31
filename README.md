# Ask My Notes

A study assistant that answers questions from your own lecture notes, shows the page each
answer came from, and says when your notes do not back it up. Reading, searching, answering and
transcribing run on your computer: your notes and questions are not sent to any online service.
The one thing that goes online while you use it is adding a lecture with **From a link**, and only when
you press it (setting up also downloads the programs and models).

![Ask My Notes answering a question, with the cited page beside the chat](docs/screenshot.jpg)

*Made-up sample notes. The two answers were typed in place of a model's, to show how the app
labels them.*

## Why

A language model will happily answer from general knowledge, or invent something, and sound
just as sure as when it is right. For revision that is worse than no answer. Ask My Notes treats
the model's reply as a draft and checks it with ordinary code before showing it.

## How it works

1. **Read the PDF.** Each page becomes short passages that keep their page number. Repeated
   headers and footers are removed. Pages with tables or pictures are also read from their
   picture by two different local models: table rows are kept only if all their words are in
   the PDF's own text, and other picture text only where both models wrote the same lines.
   The second model reads only pages whose picture holds words the PDF text lacks.
   Words the converter's OCR read from a picture or diagram, and the models did not, are added
   too, so they can be searched. They count as picture text, so a number found only there is
   not marked Supported.
   Word and PowerPoint files are read from the file itself, with a PDF copy for the pictures.
2. **Search.** Five passages are chosen by combining two rankings: closeness in meaning,
   from an embedding model (`nomic-embed-text`), and shared exact words, which finds terms
   such as "HTTP" or "mitochondria" that meaning alone can miss. Exact words count for half.
   At most two passages come from any one page, and one that mostly repeats a better match is
   skipped.
3. **Draft.** A local model (`qwen3.5:4b`) answers using only those passages. If nothing
   usable comes back, it is asked once more.
4. **Check.** Code, not the model, decides how the answer is labelled and which page and
   lines are shown. The number after an answer opens the cited page with those lines
   highlighted. A line that cannot be placed on the page with certainty (words in a picture,
   speaker notes, a table row written out by column heading, or signs and number marks that
   differ, such as "-20" and "20") is shown above the page instead.

Flashcards, in the Studio menu, are questions from the ticked and filtered pages that pass the same
check as quiz questions, each with its page. A page that fails the check gives no card. They are
made one page at a time, ten in a go, and can be stopped. Turn a card and mark it **Got it** or
**Missed it**: a missed card comes back after two other cards, and after seven once you get it
right; get it right twice in a row and it takes its normal turn again.

The cards you mark are kept on this computer and come back over the days. A missed card is due
at once. Once you have got it right twice in a row it is due the next day, then after 3, 7, 16, 35
and 90 days, each time you get it right on or after that day; a card never missed starts at 3 days,
and a miss starts a card again. Due cards open the deck, without the model, while their page is
unchanged; a window left open overnight brings them in when you come back to it. Once every page has
been tried, **Make more cards** asks the pages that have a card for a different question. Past 2,000
kept cards, those you are not missing are dropped first. **Show cards not due yet** brings the others into the deck early. **Save for Anki** saves
the cards made
so far as `flashcards.txt`; in Anki, choose File, then Import. The cards go to a deck called Ask My
Notes, and importing a card again (same file, page and question) updates it. Your own cards are
left alone, even where the question is the same.

The study guide, also in the Studio menu, is short lines the model writes from the ticked and
filtered notes, under each file's sections (or its name). A line is shown only if it passes the
same check as an answer and the page it cites holds its numbers; the guide says how many lines
were left out. It is made one part at a time and can be stopped. A line that passes is not proven.
A line is also left out when it drops a "may" or makes a "must" the page does not have. Pages the
model missed or cut are folded under each part, copied as written. A line from captions or a
transcript is marked "Check the recording", never "Supported".

**Mind map**, in the Studio menu, shows each ticked file with its sections and slide titles, as
written in the file. Choosing one opens its page below the map. No model is used, so it works with
the model off. Slides carried over under one title ("cont'd", "(2)") share a node, pages with no
title of their own are listed by number, and captions and transcripts have no headings. It is only
as good as the titles: in a PDF or Word file a title is found by its larger type, so some are
missed. The arrow keys move through the map.

The map also marks what to revise: a topic, its section and its file say how many flashcards of
their pages you have missed, quiz and mock exam questions included. A question you mark **I missed
it** in Quiz, or in a mock exam once you press "See results", is saved as a card. A mark goes once
the card is got right twice in a row. It also goes, and the card is no longer shown, when the text
of its page changes (you correct the page, or its pictures are read later).

Under a marked node, **Practise: Flashcards** or **Quiz** uses only that node's pages, those with
missed cards first. **Use all ticked sources** goes back.

**Revision plan**, in the Studio menu, lays out what to study on each of the next 14 days, from
saved data only: no model is used. It shows the dates written in your sources, the saved flashcards
due each day, and the topics you have missed cards on. Each of those topics is placed once, most
missed first, on the days before the next test of its subject, and the day before the test goes
over them all again. With no test date, they are spread over the next 7 days.

A test date is planned around only if Important dates shows it with nothing to check, its line
names only a quiz, test or exam, and the line is not worded as merely about one (a revision
lecture, a consultation, a practice quiz, solutions). Others that name one are listed as unsure,
and dates can be missed altogether. The wording check is a fixed list, so compare the test dates
shown with your course page. A test today, or an exam week already begun, does not stop topics
being planned for the next test. The app does not know what a test covers, so it plans every weak topic before
it. Topics and cards come from the ticked and filtered sources, dates from all of them. It only
knows what you have missed: a topic you have never been asked about is not listed.

**Cheat sheet**, in the Studio menu, quotes the definitions, formulas and lists from the ticked and
filtered pages, each with its page, and lays them out in columns on A4. No model is used, so it
works with the model off. Items are picked by their shape, so some are missed and some are not
worth keeping: edit, reorder or remove them, set the number of pages, columns and text size, then
print or save as PDF. Anything that does not fit is marked and counted, not cut silently. A quote that may be only
part of a sentence or list is marked "(cut off?)". Table
rows, recordings and captions are not used.

A source with pictures the app could not read in full, or with arrows in a diagram left out, shows
"N pages to check". Each such page opens beside the text the app read, to be passed as right or corrected; any other page can be
corrected from its view. Find, answers and quizzes then use your text and say so. Undo puts the
app's reading back, and the original file is never changed.

A page is also listed there when it holds words that read as an order to an AI ("ignore the previous
instructions"), or, in a file added from now on, text that cannot be seen on the page (white on white,
too small, off the page). The app reads such text like any other, so an answer citing that page says
so too. This finds only some wordings. A false statement planted in a file that gives no order cannot
be told from your notes, so take care with files from people you do not know. Hidden text in Word
files, and text placed off a slide, may not be noticed.

| Label | Meaning |
|---|---|
| Supported | Most of the answer's meaningful words are in one passage, it adds no new numbers, the cited page holds every number it states, a "yes", or an answer to a yes-or-no question, that adds nothing to the question has every word asked about behind it, it does not pair a number with the wrong thing ("15 marks" when the notes say "15 mins"), it does not add or drop a "not", it is not taken wholly from a different clause than the one asked about, its numbers do not rest on text read from a picture, it is more than a bare yes or no, and the question says what it is about. After all that, the model is asked once more whether the passage gives this as the answer, and must say yes. Where the only doubt is that the answer stands in a different sentence or point from the one the question is worded like, that second question decides it |
| Not verified | The model answered, but the check could not back it. The words the checked passage does not hold are marked, or the reason is said (for example, that true words may have been put together from different points) |
| Not found | The model found no answer in the notes |

## Results

Measured on 50 hand-checked questions over three lectures (83 pages): 32 that the
notes answer and 18 that they do not.

The table is from a run on 23 December 2026, on a laptop. One run of each question.

| Questions the notes answer (32) | Each searches its own lecture | All three searched at once |
|---|---|---|
| Correct and labelled Supported | 23 | 22 |
| Correct but labelled Not verified | 8 | 8 |
| Wrong, labelled Not verified | 0 | 0 |
| Wrong but labelled Supported | 1 | 2 |

| Questions the notes do not answer (18) | Each searches its own lecture | All three searched at once |
|---|---|---|
| Not found | 18 | 15 |
| Guessed, labelled Not verified | 0 | 2 |
| Answered, labelled Supported | 0 | 1 |

The checks have changed since, and these 50 have not been run again.

Two later runs searched all the sources at once, on new questions:

- 30 questions (28 the slides answer, 2 they do not): 15 right and Supported, **2 wrong and
  Supported**, 9 right but Not verified, 2 wrong and Not verified, and both unanswerable ones
  refused. The checks were then changed for the wrong ones.
- 55 questions (40 the notes answer, 15 they do not): 24 Supported with none wrong, 14 right but
  Not verified, 2 wrong and Not verified, all 15 refused. After a change made from these same
  questions, 33 were Supported with none wrong, so that figure is not a fresh test.

A separate test uses made-up PDF, Word and PowerPoint files that place one fact per question in
a known layout (columns, tables, charts and so on). On 22 December, also before the later
tightening, 193 of 205 such questions were correct and Supported and 3 were wrong but labelled
Supported: two chart values with no printed labels, which the picture readers estimated, and one
value taken from the wrong row of a drawn table.

Also measured with the old reader, and not repeated: the right page was among the five
passages searched for all 32. Adding exact-word matching did not change that, but on questions
naming a single term from the notes ("What is X?", 60 terms picked at random) it found a page
containing the term 59 times, against 27 by meaning alone.

Follow-up questions were tested separately: 12 follow-ups, each after one earlier question. On
23 December, 5 of the 8 the notes answer were correct and Supported, 3 were Not verified, and all
4 the notes do not answer were refused.

An answer took about 8.5 seconds in the latest run, on a laptop with an RTX 4060 (8 GB) and
16 GB of memory. Earlier runs on it took about 1 second. The likely cause is that Ollama on that
laptop now keeps one model in memory at a time, so each question loads the models again; this
has not been tested with both kept loaded.
Reading a lecture's pictures when it is first added takes about 2 minutes (about 7 seconds
per picture page, plus 5 seconds where the second model is needed); this is done once.
In the app the file is listed first and its pictures are read afterwards. You can ask questions
meanwhile: the answer says which pictures were not searched yet, and a page being read is set
aside until the question is answered. Closing the app loses nothing; reading carries on the next
time. It waits while the model is off or the battery saver is on. A question asked while pictures
are being read may wait for its model to be loaded again.

A study guide made on 23 December was checked against the slides and caption text: of 45 lines
from slides 2 were wrong or misleading, and of 147 lines from one lecture's captions 14 were wrong
and 8 garbled, mostly from misheard words. Many topics got no line. An earlier check of 36
flashcards from five lectures found 1 wrong and 5 weak.

Read these numbers with care:

- The design was adjusted after looking at mistakes on these same questions, so results on
  new material are likely to be worse.
- All three lectures come from one module.
- Scoring looks for expected words in the answer, which is a rough test of correctness.

A smaller model (`llama3.2:3b`), tried first, invented answers more often.

## Find in notes, filters and subjects

**Find in notes** lists every passage that holds the words you type, without using a model, so
it works with Ollama stopped. It matches whole words, or an exact phrase in quotes. Passages that
match only through another English ending, such as a plural, are listed apart.

**Filters** narrow Find in notes, questions, quizzes, flashcards and study guides by file, page range, section and kind
(text, table, picture text, speaker notes). A line at the top shows what is filtered, with
**Clear** to undo it. A file has sections only if it marks them itself (PDF bookmarks, Word
"Heading 1", PowerPoint sections or divider pages) and they pass a check; otherwise it shows
"No reliable sections".

**Subjects** group your files, with each file in one subject at most. Choosing a subject limits
everything to its files. A **preset** saves the current filters in a subject, either for the
ticked files only or for everything in the subject, including files added later. Pick one from
the list at the top of Sources; it shows a preset's name whenever your ticks and filters equal it.

**Copy as Markdown**, in the `⋯` menu of a source or a preset, puts its text on the clipboard with
file names and page numbers; **Save as .md file** downloads the same. It is the text the app
searches, your corrections included. A preset's copy keeps to its page range, sections and kinds.
The copy does not mark the pages you still need to check.

## Exam file for open-book exams

**Exam file (open book)**, under Sources, puts all the ticked sources (all of them unless you untick
some) into one file, made without any model, so it can be made and read after the language models are
removed.

- **PDF**: contents, the original pages (Word and PowerPoint files as their PDF copies), one page number
  sequence, a keyword index, bookmarks and clickable links. Speaker notes and comments follow their file.
- **Web page (HTML)**: the same with the same page numbers, in one file that loads nothing from the
  network, with a search box. Each page is a picture, so its links and selectable text are lost; the
  text the app saved is under it.

Transcripts go in as text. What is left out or changed is listed on the contents page and in the app.
The index is every word that is not a common English one and not on too many pages, plus pairs of words
seen together twice or more, so it has noise; it is built for English. Pages that are pictures cannot be
searched with Ctrl+F.

**Add AI-written notes** (off unless ticked): before the exam, **Write notes** has the local model sum
up and explain the ticked files a page at a time, and the file made afterwards holds the notes after
each file. A page where no written note passes, or where some were dropped and the rest hold less than
half of its words, has its own lines copied into the notes, up to
500 characters and marked "Copied from the page" rather than "AI-written"; title pages, transcripts
and text read from a page picture are not copied. A note is kept only if it passes the study guide's word and number check against the page it
names; that does not prove it right. A line that says "page 16 defines" is checked against page 16.
The pages of each file that got no note are listed, on screen and in the file, so look those up in the
pages themselves. Notes written under an older check are kept until **Write notes** does them again.
Every written note is marked "AI-written" in the PDF, the web page and on
paper, each note names its page, and can be removed. "Same words on" links are found by the code, not the model.
Writing needs the model switched on; making and reading the file does not.

## Adding a zip

**+ Add sources** also takes a zip, such as several course files downloaded at once from your
course site. The app unpacks it and adds each PDF, Word, PowerPoint, caption, audio and video
file in it, one at a time, then says which were not added and why. Other kinds of file, zips
inside the zip and files with a password are left out. Folders in the zip are ignored; two
different files of one name are numbered. At most 200 files are taken from one zip, each PDF or
Office file up to 100 MB. Closing the app stops it; adding the zip again adds the rest (a
recording already added is listed as not added).

## Lecture captions, audio and video

A caption file (`.vtt`, `.srt`, or a `.txt` laid out as `.srt`, which is what some lecture sites' caption
download gives) can be added like any other source. It needs no converter. It
is cut into parts of about a minute, and a citation shows the time in the lecture instead of a
page number. It is marked **Machine transcript** wherever it is shown or cited, and an answer
that rests on it says so. A part's text can be corrected and the correction undone. A file that
cannot be read in full is refused with the reason, so no captions are dropped without saying so.
A file with fewer than 50 words is flagged as possibly cut short; one that stops part way through
a long lecture is not detected.
A page range leaves transcripts out, as they have no pages.

The app also watches one folder, your Downloads folder unless you change it, and lists caption
files and zips there that you have not added. Nothing is added until you press **Add**, after
choosing the subject; **Ignore** stops a file being listed until it changes. It looks only at
`.vtt`, `.srt`, `.txt` and `.zip` files directly in that folder: at the start of a caption file
to see whether it holds captions, and at the names inside a zip to see whether it holds a PDF,
Word, PowerPoint, `.vtt` or `.srt` file. An added file is copied into the app's `data` folder and the original stays
where it was. **Change folder** takes a full path; leave it empty to stop watching. This has not
been tried on Windows, including a Downloads folder that has been moved (to OneDrive, say),
where you would need to set the path yourself.

Captions can mishear, especially numbers, symbols, names and course terms, and can hold words
that were never said. "Supported" then means the answer matches the transcript, not the lecture.

**Captions, transcribing and recording have had little testing.** Real caption files have been
used on a laptop, and the misheard-word suggestions tried on the captions of one lecture, where
none of 3 looked right. Recording and transcribing have been run only with a computer voice, which
says nothing about accuracy on a real speaker.

An audio or video file (`.mp3`, `.m4a`, `.wav`, `.mp4`, `.mkv`, `.webm` and other common kinds,
up to 4 GB) is transcribed on your computer, one at a time, with progress and a **Stop** button.
It can be resumed after a stop or after closing the app. It becomes a source only when all of it
has been transcribed, and you can ask questions meanwhile. The graphics card is used; if that
fails, the processor carries on, which is much slower. The result is treated like captions, and
also:

- Stretches the transcriber was unsure of, or that repeat in a loop, are listed as "parts to
  check" with their times. The limits for this are not yet set on real lectures, so an unmarked
  stretch is not proven right.
- Stretches of 2 seconds or more with no words are listed with their part. They may be silence, or
  speech that was missed. At 10 seconds or more the part is also listed as one to check. A miss
  shorter than 2 seconds, or one with other words written over it, is not listed.
- An answer that cites a part marked unsure says so, until you have checked or corrected it.

A copy of the file stays in `data/uploads`, so that you can check the transcript by listening.
Open a citation or a part and press **Play from** its time, or **Play** beside an unsure stretch
or a stretch with no words. A citation gives the time its part of about a minute starts, not the
moment a line was said. The bin beside the player deletes the sound and keeps the transcript;
removing the source deletes both. Whether a file plays depends on the browser: `.wav`, `.mp3`
and `.webm` usually do, while `.wma`, `.avi` and some `.mkv` or `.mov` files may not.

### Adding a lecture from a link

**From a link** takes a link that starts with https, downloads the sound of that one
lecture with [yt-dlp](https://github.com/yt-dlp/yt-dlp), and transcribes it like any other audio
file. Use it only for recordings you are allowed to download, and keep them and their transcripts
to yourself.

- This goes online. To sign in to the site, yt-dlp reads the cookies of the browser you pick
  (Firefox unless you change it) and sends them to it, as the browser would. The app does not
  save the cookies or the link, and never asks for a password.
- Sign in with that browser first. On Windows, Chrome, Edge and Brave often stop other programs
  reading their cookies, so Firefox is the one most likely to work.
- Copy protection (DRM) is not worked around, and a list of videos or a live stream is refused.
  Where the site offers no separate sound, the video is downloaded and only its sound is used.
- A download that is stopped or cut off starts again from the beginning. Once it has finished, the
  file is kept and listed with its title as any added file is.
- On the one real lecture site tried, it did not work, as the browser's sign-in could not be read.
  Downloading the site's caption file does work.

It needs the transcriber (below), which also installs yt-dlp. If a site stops working, upgrade it
with `python -m pip install -U yt-dlp`.

### Recording the computer's sound

**Record sound** records what the computer plays, not the microphone, until you press
**Stop recording**. Then name it, choose its subject, and transcribe it now or later. Check first
that you are allowed to record the lecture, and keep recordings and transcripts to yourself.

- Notification sounds and other programs are recorded too. Play the lecture at normal speed.
- A level meter and the time show while it runs, with a warning after 30 seconds of silence.
- You are likely to be watching the lecture elsewhere, so a warning (silence, sound that cannot
  be captured, or a recording that ended by itself) also goes in the app tab's title and, if you
  allow it when the browser asks, in a silent notification. Keep the app's tab open. A browser
  can hold a hidden tab's warning back for about a minute, and Windows can hide notifications
  while a video is full screen.
- It can be stopped from the app only. Closing the app's own window stops the app, which ends
  the recording without asking; the sound is kept. Where the app runs in an ordinary browser tab
  instead, recording carries on when the tab is closed, until the app itself is closed. The sound is written to `data/recording` as it arrives (about 115 MB an hour), so
  after the app crashes, what was recorded is offered for saving next time. A power cut or a
  computer crash can lose the last of it, as Windows may not have put it on the disk yet.
- The app asks Windows not to go to sleep. Keep the lid open: closing it can still sleep.
- After about 30 minutes of unbroken silence the recording ends, in case it was forgotten. The
  sound is kept for saving, and the page says why. Any sound, a notification too, starts the 30
  minutes again. This stop has not yet been run on Windows.
- If no sound can be captured for 10 minutes (no speakers or headphones, or the computer
  asleep), the recording ends. What was recorded is kept for saving.
- If the output device changes (headphones plugged in), recording moves to the new one. The time
  lost is filled with silence, so later times stay right, and is listed when you save. This
  includes the end, if you press Stop before the sound has come back.
- If the app stops answering while recording (it crashed or was closed), the page says so, in
  the tab title and notification too.

Recording is Windows only.

### Setting up transcribing (optional)

Install into the Python that the converter uses, then fetch the model once (about 1.6 GB). After
that transcribing needs no network.

    python -m pip install -r requirements-transcribe.txt
    python transcribe.py --download

The NVIDIA libraries in that file are about 1.3 GB. Recording needs the packages but not the
model. Without them, the rest of the app works as before, and recording or adding an audio or
video file says what is missing.

A transcript's words can be wrong ("cable" for "table"). A part is put among the pages to
check when a word the slides never use, said only once, is one letter from a term they use often
or sounds the same, and a word in the same sentence of the transcript (not only next to it) is
in one clause of the slides with that term. Two words said for one the slides write joined
("data base" for "database") skip the said-once and same-sentence rules, so they are flagged each
time they are said. The suggestion shows where to listen and is never applied by itself: "Use"
edits the text, and nothing is kept until you save it. No model is called. It misses most errors,
on purpose, so that fewer right words are flagged: in made-up lectures it found 6 of 32 planted
errors and flagged no other word (`python evaluation/misheard.py`). 20 of those 32 are in the
lectures used to tune the rules; of the other 12 it found 3. On this project's own prose, read as
if it were speech, it still flagged up to 1 word in 2,000, all wrongly. On the captions of one real
lecture it made 3 suggestions, none of which looked right, and clear mishearings were missed.

## Notes and saved questions

**Save to note** keeps an answer with its question, label and citation. Open **Notes** in the
**Studio** menu to edit or delete them. An edited note loses its label, and notes are never used
to answer anything. **Saved questions**, in the same menu, lists past questions and their answers.

**Report as wrong** under an answer keeps the question, answer, label, cited page and an optional
note in `data/reports.json` (for a Not verified answer: the pages searched and why it was not
verified), to be turned into fixes later. It is sent nowhere. **Wrong answers**,
in the Studio menu, lists the reports and deletes them.

**Not what you expected?** under an answer lists the passages search found, best first. **Answer
from this passage** has the model write a new answer from that one passage, checked like any other:
only that passage can be cited, and picking it never makes an answer count as supported.
**Report this as the right passage** saves a report that names the passage and its rank.

**Why this answer?** under an answer, or under a failed question, lists the steps taken: the
passages found with their scores and the next few that just missed, each draft the model wrote,
which check refused it, the second check's reply, the time each step took and any error. These
traces are kept for the last 200 questions in `data/traces.json`, hold bits of your notes, and are
sent nowhere. **Clear all traces**, in the same box, deletes them. When something else in the app
fails, the full error is written to `data/app.log`.

## Important dates

Studio, **Important dates**, lists the dates written in your sources with a deadline, quiz, test,
exam or submission, coming ones first, for the chosen subject. No model is used: each date is
shown as written, with its line, and opens the page. A date with no year, a week number, "next
Friday", 12/03, several days written together ("10 and 17 March" is not read as a range) or a year that could
be a clock time is listed as needing a check and never turned into a day. A line that may say
something is cancelled or moved, names a time zone or gives midnight is shown with a warning. Two different dates for the same item are pointed
out. It can miss dates in pictures that could not be read, dates split over two lines, dates
spoken in words, and forms such as "the first Friday of March", "mid-March", "25-3" with no
year or "Quiz Fri"; it can also list a line that is not a deadline of yours.

**Save as calendar file** makes an `.ics` file to import into a calendar app; nothing is sent
anywhere. Only dates with nothing to check go in, each with its source file, page and line; the
app says how many were left out. The same item written on several pages is one event. An event is
all day unless one clock time stands right beside its date, such as "12 March 2026, 23:59", and then it is that time on your computer's clock.

## Quiz mode

Choose **Quiz** in the **Studio** menu to get a question from the ticked notes. The model writes it, and it is asked
only if its answer is in the passage it came from and the app, searching the notes afresh,
reaches the same answer. You mark yourself against the lines from the notes; no model marks
you. In one run of 20 questions every answer matched its page, and about two questions were
weak (about an example or a class task). A question took about 2 seconds.

## Mock exam

Choose **Mock exam** in the **Studio** menu, then how many questions and minutes. The questions pass
the same check as quiz questions, are spread across topics (a section of a file, or the whole file
where it has none) and are all written before the clock starts. You may get fewer than you asked for.
At the end you mark your own answers, and see the topics you missed most with the pages to go back
to. Missed questions join your flashcards, as do quiz questions you miss. If the time runs out while you are elsewhere in the app,
it says so. The exam is not kept if the app is closed or reloaded, and the app asks first.

## Exam mode (Windows)

For exams that ban having language models installed. Press **Exam mode** at the top of the app.
It shows whether the models are there and offers to remove them or put them back. If the models
are not installed, it runs the full check and shows what is left. If a model has not come back
after putting them back, it offers to finish.

- **Removing**: it shows each Ollama model and its size, the other things it will delete and the
  total. Type `REMOVE` to go ahead, or press **Show every file** first. It waits until the app has
  no question, file, recording or download in hand, and until the models it loads as it opens
  have loaded. Once you press **Remove** it cannot be cancelled. Removal uninstalls
  Ollama and deletes **every** Ollama model, including ones you added yourself or that other
  programs use, and any model a browser downloaded into the app's own window. It also deletes
  exact copies of the two files `surya-test` is made from (in Documents, Desktop, Downloads,
  OneDrive's copies of those, the app and the converter). A file that was not on the list, or that
  changed since, is left and reported, as are files in a model folder that are not Ollama's.
  Ollama's own uninstaller also removes its settings, logs, chat history and temporary files.
  Other models you built or imported yourself cannot be downloaded again.
- **Putting back**: type `INSTALL` to install Ollama and download the models again (several GB). It
  uses `winget`, which comes with Windows 11. `surya-test` is made again from
  [Datalab's Surya OCR 2.5 files](https://huggingface.co/datalab-to/surya-ocr-2.5-gguf), taken
  from a fixed revision and checked by SHA-256. It needs about 3 GB free while it is made.

Notes, sources and settings are kept. Speech-to-text and file-reading (OCR, file type) models are
not language models, so they stay. After removing, it lists what it checked, what is left, what it
found but did not touch (other AI apps, your own browser's model, loose model files) and what it
did not look at, and saves that to `data/exam_mode_report.txt`. It cannot prove that a computer
has no AI model; check your exam's rules. A model folder you chose that is missing or cannot be
read (such as one on a drive that is not connected) is listed under **COULD NOT LOOK**, and the
run is not counted as clear; connect the drive and run it again. The folder is remembered in
`data/exam_mode.json` until it has been looked in and holds no models. While the models are gone, **Find in notes** and
**Important dates** still work; questions, quizzes and adding files do not. Removing and putting back
has been run twice from the app on one Windows computer. The command line has not been tried
there.

## Limits

- "Supported" does not mean proven. The check compares words and where they sit. It catches some
  mix-ups (one term's definition given for another, "testing comes before design" for the
  reverse) but not all, such as parts told apart only by a letter ("task A", "task B") or two
  ideas in one sentence, and it may mark some right answers Not verified. It can also accept a
  true statement from the notes that does not answer the question. Read the lines shown.
- A number that only a picture reading vouches for is not labelled Supported, as the readers can
  guess a value that is not printed (the height of an unlabelled bar). Real numbers in scans and
  screenshots show Not verified too. This is not airtight: it covers figures and the words up to
  "twelve", a number printed on a line that shares a word with the question or answer counts as
  printed, and some older notes do not record which text came from a picture.
- A bare "Yes" or "No" is always Not verified, as comparing words cannot check it.
- A follow-up such as "What is the second one?" that was not turned into a full question is
  Not verified. A follow-up turned into the wrong question is not caught; check "Read as".
- Lines and arrows in diagrams are not read: in testing, models reversed and invented them,
  even when two agreed. Labels and other text in pictures are read.
- Tables are used only when all their words are in the PDF's own text.
- Text in pictures is used only where two models agree, so small or blurred print is often
  left out. Pages where much was left out say so; check the page itself.
- A page not listed as "to check" is not proven right: two models can misread the same words,
  and table rows and the file's own text are not flagged. A corrected line is trusted as typed.
- A follow-up such as "what about the second one?" is first rewritten as a full question,
  using the last three questions. The rewrite is shown above the answer as "Read as"; if it
  misread what you meant, ask again in full, or press **New topic**.
- Documents must be PDF, Word (.docx) or PowerPoint (.pptx), all read by the converter (see
  Settings). Word and PowerPoint files also need [LibreOffice](https://www.libreoffice.org),
  which makes the PDF
  copy that cited pages are shown from. A Word file's pages are those of that copy, so they
  can differ slightly from Word's own; a PowerPoint "page" is a slide, hidden slides counted.
  They have been tried only on small made-up files and one real 18-slide deck.
- Find in notes does not find a phrase that is split across two passages.
- Words in pictures that could not be read are not searched, so a word not found is not proof
  that it is not there. Check the original pages.
- Sections can be wrongly named or placed, because they are taken from the file's own marks
  and layout. None were found in the three real lectures tried, so section filters have only
  been tried on made-up files.
- Notes added before kinds were recorded have some lines of unknown kind, which a kind filter
  leaves out. A notice says how many passages were left out.

## Setup

Tested on Windows with Python 3.13.

1. Install [Ollama](https://ollama.com), then download the two models:

        ollama pull nomic-embed-text
        ollama pull qwen3.5:4b

2. Get the converter (markdown-everything)
   and put its folder in `converter_path.txt` (see Settings). Install the Python packages:

        pip install -r requirements.txt

3. Start the app:

        python server.py

It opens in a window of its own (Microsoft Edge or Chrome without tabs or an address bar), and
closing that window stops the app. A file being added or a question being answered is finished
first; a download or transcription is stopped. A recording is ended without asking; the sound is
kept and offered for saving next time. If no window has opened two minutes after a start, the
app stops. With neither browser installed it opens in your
default browser and keeps running until you close the terminal. `--browser` asks for that on
purpose, and `--no-browser` opens nothing. Starting it a second time only opens another window.

The window keeps its own browser settings, apart from your everyday browser, so it asks again
about notifications and starts with the dark theme.

For a desktop shortcut on Windows with no terminal window, run `server.py` with `pythonw.exe`
(from the app's folder) and give the shortcut `icon.ico`. Messages then go to `data/app.log`.

Only your own computer can reach the page. Once you have added notes, opening the app starts
Ollama and loads the two models a question needs, so the first question does not wait for them.
It leaves this to the first question while the model is switched off, after exam mode removed the
models, or while Ollama holds another program's model. A model stays loaded for an hour after its
last use, and closing the app unloads it.

**Model on / off** at the top frees the graphics memory: off unloads the models at once, and the
app loads none until you turn it on again (the choice is remembered). Answers, quizzes,
flashcards and study guides then say the model is off. Find in notes and Important dates still
work. Files can still be added, except those with pictures that a model has to read.

**Battery saver** (shown on a laptop, on unless you turn it off) acts only while on battery: no
model is loaded as the app opens, a model is freed after 2 minutes without use instead of an hour,
new transcripts are not checked for misheard words until you plug in (the source says it is
waiting; opening "Pages to check" still checks at once), and the watched folder pauses. Everything you ask for works as usual; the first
question after a pause takes longer while the model loads.

### The converter

The **Converter** button controls the converter from the app:

- **Graphics card:** read scans and pictures on the graphics card (Windows, and the converter needs
  `onnxruntime-directml`). Files already added are not read again, and a watched folder that is
  already running keeps the old setting until you stop and start it.
- **Convert a file now:** make Markdown from a file without adding it to your sources.
- **Watched folder:** while on, convert every file put in a folder. It stops when the app closes.
  A folder with your own file called `To check.md` is refused, as the converter would replace it.

### Settings

| Setting | Effect |
|---|---|
| `STUDY_MODEL` | Use another answering model. Lighter models give more wrong answers. |
| `STUDY_VISION_MODEL` | First model that reads page pictures (default `qwen3.5:4b`); `off` skips pictures. |
| `STUDY_SECOND_READER` | Second, different picture reader (default `surya-test`). Text in pictures is kept only where both agree; `off`, or a model that is not installed, keeps only checked table rows. |
| `STUDY_TRANSCRIBE_MODEL` | Model that transcribes audio and video (default `large-v3-turbo`; also `small`, `large-v3`, or a model's folder). Which is most accurate on lectures is not yet measured. |
| `PDF_CONVERTER_DIR` or `converter_path.txt` | Folder of the separate PDF-to-Markdown converter, needed to add any file (`pdf_pipeline.py` for PDFs, `office.py` for Word and PowerPoint). Files already added keep working without it. |

## Command line

    python ingest.py "path\to\notes.pdf"     (or notes.docx, slides.pptx)
    python search.py "which policy removes the oldest item?"
    python answer.py "which policy removes the oldest item?"

### Checking a converter change

```
python evaluation/converter_check.py data/questions.json
```

Converts the files the questions are about again and compares with a saved baseline. Run it
once before updating the converter (that saves the baseline) and again after. `--converter
FOLDER` tries another copy of the converter without updating the one in use.

Without `--answers` no model is used: it checks that each question's expected words are still
on the right page, and that exact-word search still finds that page. With `--answers` it also
reads pictures and answers every question, which takes as long as `evaluate.py`. Without it,
values swapped between rows of a table pass, because it only checks that the number is somewhere
on the page, so use `--answers` for documents with tables. Word and
PowerPoint files need `--files FOLDER` with the originals. Questions about caption files are
left out, as the converter does not read them. It only says "Nothing got worse" when every
question was compared: after adding or editing questions, run it with `--save` on the converter
you trust. Use your own documents: made-up ones miss the
problems of real slides. It only notices what the questions ask about.

## Tests

    pip install -r requirements-test.txt
    python -m pytest tests

checks the answer and text-cleaning rules without a model. GitHub runs the same tests on Windows for every
pull request and every change to `main` (`.github/workflows/tests.yml`). Two tests that read real
Word and PowerPoint files are skipped there, as they need the converter and LibreOffice.

    python evaluate.py

scores search, answers and refusals against your own `data/questions.json`; the format is
described at the top of `evaluate.py`.

    python compare_readers.py qwen3.5:4b another-model --folder ocr_samples

compares models that read page pictures. Each page picture (`name.png`) needs an answer key
(`name.md`) typed out by hand. The script reports words missed and invented, missed or
invented numbers, table rows read correctly, diagram arrows that are right, reversed or made
up, and speed, and saves each model's output. `ocr_samples` holds one made-up page. Add your
own hard pages to `data/ocr_test` with `python compare_readers.py --add notes.pdf 8
table-notes-p8`, correct the drafted key, and use `--scan` to add a poor-scan copy. The
details are at the top of `compare_readers.py`.

On 11 pages from three lectures (tables, diagrams, a chart, text inside pictures and three
simulated scans), both `qwen3.5:4b` and a 0.6B reading model copied clean text and tables
almost perfectly, but got only 4 of 13 diagram arrows right, and on poor scans they misread
names and wrote text that is not on the page. The larger `qwen3.5:9b` did no better: it
reversed every arrow on the role map, skipped the chart's labels, and also wrote text that is
not on a scanned page. It was slower and did not fit fully in 8 GB of video memory.

Keeping only the lines two different readers both wrote (`--agree qwen3.5:4b surya-test`)
removed all the made-up text, cutting invented words from 8% to 1% (the rest was real text
repeated), but it also dropped correct text: missed words rose from 9% to 14%, and 38% on
scans.

## Your data

Sources, search data, saved notes (`data/notes.json`) and saved questions (`data/history.json`)
are kept in `data/`, which Git ignores. The trash can under **Saved questions** deletes the saved
questions and their traces (`data/traces.json`); saved notes stay.

Ollama is shared with any other program on the computer that follows the convention in
`ollama_service.py`: it stays on while any of them uses it and is stopped by the last one to
finish. Run other commands that need it with `python with_ollama.py <command>`.

## Contributing

Read [NOTES.md](NOTES.md) first: it says what each file does and the decisions behind the app.
Update it in the same commit whenever you decide or change something.

[Run regression and performance comparisons against main](benchmarks/README.md)
