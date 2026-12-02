# Media: audio in the browser, PDF pages, page images

Every course plays audio and shows PDF pages the same way, with nothing to install: Python
writes a page, the browser plays it with its own controls, JavaScript drives it. The code is one
self-contained file, `core/coursechef/media.py` (standard library only; `pypdfium2` optional for
page images), which a course can also copy and run alone (`uv run --script media.py ...`).

## Commands

| Command | What it does |
| --- | --- |
| `study.py media play FILE --start 1:32 --end 95` | one file or a segment of it; `--end` omitted: to the end of the track |
| `study.py media play FILE --paused` | opens the page without starting the sound: tools run before the reply text, so a player that starts by itself is heard before the learner reads what it is for, and whether it starts is not decided the same way twice |
| `study.py media play A.mp3 B.mp3 C.mp3` | a numbered list (a dictation of N sentences, each its own file) |
| `study.py media play --list LIST.json` | a list with segments and labels: `[{file, start, end, label}]`, or one file per line |
| `--mode practice` (default) / `--mode listen` | practice: each item stops at its end and says so, speed and loop available; listen: straight through at normal speed, the next item starts by itself, nothing altered |
| `--bare` | only the player and the item numbers: no file names or titles (nothing on the page gives a dictation away) |
| `study.py media status` | whether the learner's browser loaded the page and started the sound |
| `study.py media pdf FILE --page N` | the course's PDF viewer (`media.pdf_viewer` in `course.yaml`), else the browser at that page, else the page as an image |
| `study.py media page-image FILE --page N --out PAGE.png` | one page as a PNG, to read it as an image (extra `pdf`) |
| `study.py audio play FILE --start S --end E --window` | the same browser player for one segment |

Times are seconds (`92.5`) or minutes and seconds (`1:32`, `1:02:03`). Formats: whatever the
browser plays (mp3, wav, ogg/opus, m4a, flac).

## The player page

- A player line: play/pause, a slider over **the segment**, the time within the segment
  (`0:03 / 0:10`) and a volume slider. Then buttons: back 5 s, forward 5 s, replay the item,
  previous/next (lists), slower/faster and a loop box (practice mode).
- The browser's own controls are off on purpose. They describe the whole file, so on a segment
  they show the file's length and a position the learner cannot move inside the segment: for a
  10 s segment of a 100 s track they read `0:20 / 1:40`. What they gave is put back by hand, so
  every number on the page is the segment's own: the sliders are native `<input type="range">`
  (focusable, arrow keys), the space bar plays and pauses, and the tab order is play, position,
  volume, then the rest.
- The volume outlives the page, which `media play` reloads for every new segment. It is kept in
  the browser's own storage, per machine; nothing is written to the course.
- It never stops silently: the end of an item, the end of the list and a file that cannot be
  played are written on the page.
- When the browser refuses to start sound by itself, the page says, large and highlighted, to
  press play.
- Every string comes from the course's `locale.yaml` (keys `audio.*`, `pdf.*`); alone,
  `media.py` speaks English.
- Nothing external: no scripts or styles from the internet. Names and labels are escaped (spaces,
  accents, quotes, any character a file name may hold).

## Confirmation: the local server

`media play` serves the page and the files from a small web server on `127.0.0.1` (a random
port, a random token in every address, only the listed files). The page reports `page_loaded`,
`playing`, `paused`, `item_end`, `ended` and `error`; the server writes them to
`media-status.json` in the course's scratch folder (outside the course). `media play` waits a
few seconds and answers with `state`:

| `state` | Meaning | What to tell the learner |
| --- | --- | --- |
| `playing` | the browser is playing it | nothing |
| `waiting_for_play` | the page is open, the browser did not start the sound | press play on the page |
| `error` | the browser could not play a file | the file is missing or its format is not supported |
| `not_confirmed` | no sign from the browser yet | ask whether a page opened; `media status` checks again |

A page that is already open reloads itself in the same tab for the next `media play`. The server
stops by itself 15 minutes after the page was closed. It answers only on this computer. If it
cannot start, the page is written as a local file instead (`player.html`, the same file each
time) and the answer says its start could not be confirmed. The server is the base for
recording later (the browser would send the audio to it); it does not record.

## PDF pages

1. A viewer named in `course.yaml` (`media: {pdf_viewer: [program, args...]}`, with `{file}` and
   `{page}` in the arguments; a viewer that can reuse its window takes that flag there).
2. Otherwise the browser, at the page: `file:///.../book.pdf#page=N`. `#page=N` is a request and
   not a guarantee: a browser's built-in viewer may ignore it and show the first page, and
   nothing here can see which page ended up on screen. So this route never reports a clean
   success: the result carries the page number and a note saying the page may have been ignored,
   and the session tells the learner which page to go to. Reporting success for something that
   was not verified only moves the detection to the learner, in the middle of a lesson.
3. If no browser opens: the page rendered to a PNG inside a local page (`pdf-page.html`, the same
   file each time). `media page-image` takes this route on purpose: it renders the page asked
   for, so it lands on it by construction. What it costs is reading on from there, which is why
   it is not the default for a book someone is reading through.

## Manual tests

The page HTML, playlists, escaping, the server's addresses and byte ranges, the events and the
viewer selection are covered by `uv run --extra dev -m pytest` (`tests/test_media.py`). What needs a real
browser, sound card or system is checked by hand on **Windows, macOS and Linux**, in **Chrome
or Edge, Firefox and Safari** (macOS), each as the default browser, before a release that touches
`media.py` or `audio.py`. Prepare an MP3 of at least 60 seconds and five short WAV or MP3 files,
in a folder **and** with file names that have spaces, accented letters and a character such as
O with a stroke; a scanned PDF of a few hundred pages. Write down system, browser, versions and
the result of each row.

| # | Check | Command or action | Expected |
| --- | --- | --- | --- |
| 1 | Segment | `media play "<file>" --start 10 --end 20` | a page opens; it plays from 10 s and stops at 20 s by itself, saying the segment ended; the command answers `playing` |
| 2 | Resume to the end | `media play "<file>" --start 1:32` | plays from 1:32 to the end of the track, then says it ended |
| 3 | Autoplay refused | the same in a browser that blocks sound until a click (Safari; Chrome on a first visit) | the page asks, large and highlighted, to press play; the command answers `waiting_for_play`; after pressing play, `media status` says `playing` |
| 4 | Controls | each button: pause/play, back 5 s, forward 5 s, replay, slower, faster, loop | each works; back and forward never leave the segment; speed changes without changing the pitch |
| 4b | The segment's own bar | row 1, then read the time and drag the slider | it reads `0:00 / 0:10`, not the file's length; the slider spans the segment only; dragging moves within it and does not jump back while dragging (keyboard too: focus it and use the arrows) |
| 4c | Volume | lower the volume, then run row 1 again | the page reloads and keeps the volume; it also survives the next item of a list |
| 4d | Keyboard | press the space bar with nothing focused; then tab through the page | it plays and pauses; the tab order is play, position, volume, then the other buttons |
| 5 | Never silent | let a segment end; then press the page's play button | the end is announced on the page; play starts again from the segment's start |
| 6 | Numbered list | `media play 1.mp3 2.mp3 3.mp3 4.mp3 5.mp3` | "Item 1 of 5"; each item stops at its end; next/previous move between items; after the last, "End of the list" |
| 7 | Listen through | the same with `--mode listen` | the items play one after another at normal speed, with no stop between them |
| 8 | Bare | `media play ... --bare` | no file names or titles anywhere on the page or in its tab title |
| 9 | Same tab | with the page open, run row 1 again with another segment | the open page reloads with the new segment; no new tab; the command says `reused_tab: true` |
| 10 | Odd names | a file whose name has spaces, accents, a slashed O, an apostrophe and `&` | plays; the title shows the name exactly |
| 11 | Missing or unplayable file | a `.txt` renamed to `.mp3` | the page says the item could not be played; the command answers `error` |
| 12 | Server closes | close the tab, wait 16 minutes, run `media status` | `server: false`; the next `media play` starts a new server |
| 13 | No server | `media play "<file>" --no-server` | the page opens as a local file and plays; the answer says `not_confirmed` |
| 14 | Linux: snap browsers | Ubuntu with Firefox or Chromium as a snap, rows 1 and 13 | row 1 works (it uses the local server); if row 13 shows "file not found", set `COURSECHEF_TMP` to a normal, non-hidden folder in your home and try again |
| 15 | PDF in the browser | `media pdf "<pdf>" --page 150` | the PDF opens in the browser at page 150 |
| 16 | PDF viewer | in `course.yaml`, `media: {pdf_viewer: ["<viewer>", "<its page flag>", "{page}", "{file}"]}`; run row 15 | the viewer opens at page 150; with its reuse flag, a second call reuses its window |
| 17 | Page image | `media page-image "<pdf>" --page 150 --out p.png` | a PNG of that page; without pypdfium2, a clear error naming it |
| 18 | Console fallback | `audio play "<file>" --start 5 --end 15` (extra `audio`) | plays 10 s in the terminal; Enter, r, b, n, l, s, f, q work; it says when the segment ended |

Report a failure with the system, the browser, the row, the command and its output.
