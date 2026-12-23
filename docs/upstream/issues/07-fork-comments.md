# Draft comments: pointing issues #5, #6, #7 to the public fork

Status: **posted** 2026-12-23 (#5 issuecomment-8004219589, #6 -8004220166, #7 -8004220705).
Fork: https://github.com/tangobravopapa80/plustek-ephoto-z300, branch `z300-improvements`
(upstream `23846c4` + our commits; default branch of the fork since 2026-12-23).

---

## Comment on #5 (AFE values)

In case it helps anyone with a Z300 other than the one the driver was recorded on: I've put a
generic version of this fix on a fork, branch
[`z300-improvements`](https://github.com/tangobravopapa80/plustek-ephoto-z300/tree/z300-improvements).
Instead of hard-coded values, the backend reads the six AFE words from the header of the
shading bank it has just read from flash, and writes them in the same order as the Windows driver
(registers 5, 6, 7, 2, 3, 4). If the header doesn't look valid it falls back to the current
built-in values, and `EPHOTO_AFE=builtin` forces them. `EPHOTO_DEBUG=1` logs which values were used.

Commits: [1165a58](https://github.com/tangobravopapa80/plustek-ephoto-z300/commit/1165a58a1f27842303a92e9dbeb772c40c1024f5),
[f5311d9](https://github.com/tangobravopapa80/plustek-ephoto-z300/commit/f5311d99b5564839964b38c4753d3182e40a7a63)
(changes only `sane/ephoto.c`).

Tested on my unit at 300 and 600 dpi: the values it reads match the ones the Windows driver writes
(bank 2 and bank 3 headers above), and practically no highlights are clipped (0.00 % of the photo's
pixels) at either resolution. It has only been tested on my scanner, so a check on yours (where the result
should be identical to today's) would be the important one. Happy to open a pull request if you
want it.

*Disclosure: the code and this text were prepared with an AI assistant (Claude by Anthropic). I ran
the tests on my own scanner, but please review the change on your side.*

---

## Comment on #6 (libadwaita 1.5 crash)

For anyone on Ubuntu 24.04 who runs into this: the fallback above is on a fork, branch
[`z300-improvements`](https://github.com/tangobravopapa80/plustek-ephoto-z300/tree/z300-improvements),
in commit [cc9c130](https://github.com/tangobravopapa80/plustek-ephoto-z300/commit/cc9c13089137256118a2665b7a2145f86bdae170)
(that commit also contains the auto-straighten feature from #7). Happy to open a pull request with just the fallback if you
prefer.

*Disclosure: prepared with an AI assistant (Claude by Anthropic), as in the issue above.*

---

## Comment on #7 (auto-straighten)

The implementation described above is now public on a fork, branch
[`z300-improvements`](https://github.com/tangobravopapa80/plustek-ephoto-z300/tree/z300-improvements),
commit [cc9c130](https://github.com/tangobravopapa80/plustek-ephoto-z300/commit/cc9c13089137256118a2665b7a2145f86bdae170)
(`app/filters.py`, `app/ephoto_scan.py`, `app/locale/de.po`; the same commit also has the
libadwaita 1.5 fallback from #6), in case you want to look at the code or someone wants to try it.
The limitations listed above still apply: it has not been tested on a larger set of photos or on
documents with white backgrounds.

*Disclosure: prepared with an AI assistant (Claude by Anthropic), as in the issue above.*
