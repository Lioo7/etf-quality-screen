# Work queue
Order and command for open issues. State (open/closed) comes from GitHub; closed rows
stay and are skipped. Every new issue gets a row here, placed by dependencies and
priority, in the same change that creates it. `/next` reads this file.
Commands: issue = /issue N · plan+build = /issue-plan N, approve, then /issue-build N ·
build = /issue-build N

| Order | Issue | Command | Depends on |
|---|---|---|---|
| 1 | #10 | issue |  |
| 2 | #4 | issue |  |
| 3 | #7 | build |  |
| 4 | #5 | build |  |
| 5 | #6 | plan+build | #5 |
| 6 | #46 | build | #6 |
| 7 | #53 | issue |  |
| 8 | #58 | plan+build |  |
| 9 | #61 | plan+build | #53 |
| 10 | #62 | plan+build | #58 |
| 11 | #20 | build | #6 |
| 12 | #67 | plan+build |  |
| 13 | #71 | plan+build |  |
| 14 | #45 | build |  |
| 15 | #74 | plan+build |  |
| 16 | #8 | plan+build |  |
| 17 | #47 | plan+build | #8 |
| 18 | #78 | plan+build |  |
| 19 | #9 | plan+build |  |
| 20 | #84 | plan+build |  |
| 21 | #89 | build |  |
| 22 | #90 | build | #84 |
| 23 | #91 | plan+build |  |
| 24 | #13 | issue |  |
| 25 | #15 | plan+build |  |
| 26 | #98 | plan+build |  |
| 27 | #33 | issue | #6, #9, #13 |
| 28 | #99 | issue | #33 |
| 29 | #11 | issue |  |
| 30 | #12 | issue | #11 |
| 31 | #48 | plan+build |  |
| 32 | #16 | plan+build | #48 |
| 33 | #14 | issue | #13 |
| 34 | #85 | issue |  |
| 35 | #24 | issue |  |
| 36 | #29 | plan+build |  |
| 37 | #32 | plan+build | #29, #9, #15 |
| 38 | #21 | issue | #16 |
| 39 | #68 | issue | #21 |
| 40 | #22 | issue | #16 |
| 41 | #23 | build |  |
| 42 | #51 | plan+build | #23 |
| 43 | #54 | plan+build | #23 |
| 44 | #55 | plan+build | #54 |
| 45 | #49 | issue |  |
| 46 | #17 | issue |  |
| 47 | #36 | issue |  |
| 48 | #37 | issue |  |
| 49 | #44 | issue |  |
| 50 | #52 | issue |  |
| 51 | #102 | issue |  |
| 52 | #18 | plan+build | M1 |
| 53 | #30 | plan+build | #18 |
| 54 | #25 | plan+build | #18, #9, #15 |
| 55 | #31 | plan+build | #18 |
| 56 | #35 | plan+build | #18, #23 |
| 57 | #27 | plan+build | #18, #25 |
| 58 | #28 | plan+build | #27, #25 |
| 59 | #95 | plan+build | #90 |
