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
| 24 | #95 | plan+build | #90 |
| 25 | #13 | issue |  |
| 26 | #15 | plan+build |  |
| 27 | #33 | issue | #6, #9, #13 |
| 28 | #48 | plan+build |  |
| 29 | #16 | plan+build | #48 |
| 30 | #14 | issue | #13 |
| 31 | #11 | issue |  |
| 32 | #85 | issue |  |
| 33 | #12 | issue | #11 |
| 34 | #24 | issue |  |
| 35 | #29 | plan+build |  |
| 36 | #32 | plan+build | #29, #9, #15 |
| 37 | #21 | issue | #16 |
| 38 | #68 | issue | #21 |
| 39 | #22 | issue | #16 |
| 40 | #23 | build |  |
| 41 | #51 | plan+build | #23 |
| 42 | #54 | plan+build | #23 |
| 43 | #55 | plan+build | #54 |
| 44 | #49 | issue |  |
| 45 | #17 | issue |  |
| 46 | #36 | issue |  |
| 47 | #37 | issue |  |
| 48 | #44 | issue |  |
| 49 | #52 | issue |  |
| 50 | #18 | plan+build | M1 |
| 51 | #30 | plan+build | #18 |
| 52 | #25 | plan+build | #18, #9, #15 |
| 53 | #31 | plan+build | #18 |
| 54 | #35 | plan+build | #18, #23 |
| 55 | #27 | plan+build | #18, #25 |
| 56 | #28 | plan+build | #27, #25 |
