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
| 21 | #13 | issue |  |
| 22 | #33 | issue | #6, #9, #13 |
| 23 | #48 | plan+build |  |
| 24 | #16 | plan+build | #48 |
| 25 | #14 | issue | #13 |
| 26 | #11 | issue |  |
| 27 | #85 | issue |  |
| 28 | #12 | issue | #11 |
| 29 | #24 | issue |  |
| 30 | #15 | plan+build |  |
| 31 | #29 | plan+build |  |
| 32 | #32 | plan+build | #29, #9, #15 |
| 33 | #21 | issue | #16 |
| 34 | #68 | issue | #21 |
| 35 | #22 | issue | #16 |
| 36 | #23 | build |  |
| 37 | #51 | plan+build | #23 |
| 38 | #54 | plan+build | #23 |
| 39 | #55 | plan+build | #54 |
| 40 | #49 | issue |  |
| 41 | #17 | issue |  |
| 42 | #36 | issue |  |
| 43 | #37 | issue |  |
| 44 | #44 | issue |  |
| 45 | #52 | issue |  |
| 46 | #18 | plan+build | M1 |
| 47 | #30 | plan+build | #18 |
| 48 | #25 | plan+build | #18, #9, #15 |
| 49 | #31 | plan+build | #18 |
| 50 | #35 | plan+build | #18, #23 |
| 51 | #27 | plan+build | #18, #25 |
| 52 | #28 | plan+build | #27, #25 |
