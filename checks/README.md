# The weekly source check

Every Monday a [GitHub Action](../.github/workflows/source-check.yml) asks the publisher of each source two questions: is its data newer than our copy, and does its license page still say what it said when we took the data? The results are in [status.csv](status.csv), and earlier ones in the history of that file.

**It never downloads the data.** It asks for the headers of a file, or for the last change and number of rows that a service names, and it reads license pages. It reads each site's robots.txt first and keeps to it, asks one site one thing at a time with a pause, and leaves a site alone for the rest of the run when it is turned away. It says who it is: `RoadCommons-check/1.0 (+https://roadcommons.org/)`.

| `data` says | Meaning |
|---|---|
| Nothing newer | The publisher names a day, and it is not after our copy |
| Newer than our copy | The publisher names a later day |
| Changed since our copy | It names no day, but the number of rows or the file's mark is another one than in an earlier week |
| No change seen, the publisher names no date | The same as in earlier weeks |
| Reachable, gives nothing to compare | It answers, but names neither a day nor a number |
| No answer | Two weeks in a row or more, since the day in `since` |
| Not reached yet, or empty | The first try had no answer |
| Not checked automatically | A person downloads this file, its name changes each day, or the site does not want programs |

`license_page` says "Same words", or "Page changed, to be read again". The second is no verdict on the license: a page can be rebuilt and say the same. A person then reads it.

| File | What it is |
|---|---|
| [sources.json](sources.json) | what is asked: addresses, and the phrases looked for on license pages |
| [check.py](check.py) | the program, one file |
| [state.json](state.json) | what it remembers from week to week |

Something wrong, or do you run one of these sites and want to be asked differently? [Open an issue](https://github.com/brad-richardson/road-commons/issues).
