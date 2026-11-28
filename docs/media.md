# Manual tests: browsers, sound devices and PDF pages

The deterministic parts of the media tools are covered by `python -m pytest`: the HTML of the
audio page (segment bounds, escaping of paths with spaces, accents and quotes, every control
present, nothing external), the console player's state machine, the PDF pages page and the
fallbacks. What needs a real browser, sound card or operating system is checked by hand, on
Windows, macOS and Linux, before a release that touches `core/studykit/audio.py` or
`core/studykit/pdf.py`.

Prepare once: `python core/study.py setup --extras pdf,audio`, an MP3 of at least 60 seconds
saved under a folder **and** a file name with spaces and accented letters, and a scanned PDF of
a few hundred pages. Run each line from the kit folder (inside a course, `python tools/study.py`)
in each browser you support (Chrome or Edge, Firefox, Safari on macOS) as the system's default
browser; write down the system, the browser, their versions and the result.

## Audio in the browser (`audio play ... --window`)

| # | Check | Command or action | Expected |
| --- | --- | --- | --- |
| 1 | Segment | `python core/study.py audio play "<file>" --start 10 --end 20 --window` | a page opens in the browser; it plays from 10 s and stops at 20 s by itself, and says the segment ended |
| 2 | Autoplay refused | the same, in a browser that blocks sound until a click (Safari, or Chrome on a first visit) | the page shows, large and highlighted, that play must be pressed; pressing it plays from 10 s |
| 3 | Visible controls | use each button: pause/play, replay the segment, back 5 s, forward 5 s, slower, faster | each one works; back and forward never leave the segment; the speed line changes and the pitch stays natural |
| 4 | Loop | tick "Repeat the segment" | at 20 s it starts again at 10 s, without a gap of silence longer than a moment |
| 5 | Nothing stops silently | let the segment end without loop; then press the browser's own play | the end is announced on the page; play starts again from 10 s, not from 20 s |
| 6 | Accents, spaces, quotes | a file whose name has spaces, accents, an apostrophe and `&` | the page opens and plays; its title shows the name exactly |
| 7 | Whole file | `python core/study.py audio play "<file>" --window` (no start or end) | plays from the start to the end of the file |
| 8 | Several pages | run row 1 twice with different segments | the second run replaces the page (one `player.html` in the scratch folder); no stale segment plays |
| 8b | Linux: snap browsers | on Ubuntu with Firefox or Chromium installed as a snap, run row 1 | the page opens and plays. If the browser says the file was not found (a snap browser cannot read the system temp folder or hidden folders in your home), the tools gave no error: note it, then set `STUDYKIT_TMP` to a normal, non-hidden folder in your home (for example `~/studykit-tmp`) and run row 1 again |
| 8c | macOS: Safari | with Safari as the default browser, run row 1 with the audio in your Documents or Downloads folder | the page in the temp folder loads and plays the audio from the other folder; if Safari refuses the local file, note its message |
| 9 | No browser | on a system without a default browser (or with it disabled) | Windows: the console player opens in a window of its own with the segment; elsewhere: the system player opens the file and the command says `os-default` |

## Audio in the console (`audio play` without `--window`)

| # | Check | Command | Expected |
| --- | --- | --- | --- |
| 10 | Segment and keys | `python core/study.py audio play "<file>" --start 5 --end 15` | plays exactly 10 s; Enter pauses, `r` replays, `b`/`n` move 5 s, `l` loops, `s`/`f` change speed (lower pitch is expected), `q` quits; the status line says when the segment ended |
| 11 | Console window | `python core/study.py audio play "<file>" --start 5 --end 15 --window --prefer console` (Windows) | a console window of its own opens with the same controls |
| 12 | No output device | disable every output device, run row 10 | a clear error ("no audio output device could be opened ..."), exit code 3, no traceback |
| 13 | Without the audio extra | in a Python without miniaudio, run row 10 | the system player opens the file and the command says `os-default` |

## PDF pages in the browser (`pdf show`)

| # | Check | Command | Expected |
| --- | --- | --- | --- |
| 14 | Pages as images | `python core/study.py pdf show "<scanned pdf>" 150 151` | a page with the two rendered pages, each labelled with its PDF page number, opens in the browser within a few seconds |
| 15 | Accents and spaces | the same with a PDF whose name has spaces and accents | the page opens; its title shows the name exactly |
| 16 | Without the pdf extra | in a Python without pypdfium2, run row 14 | the browser opens the PDF itself at page 150 (`#page=150`) |

Report a failure as an issue with the system, the browser, the row, the command and its output.
