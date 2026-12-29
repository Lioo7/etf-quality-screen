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
| 30 | #106 | plan+build |  |
| 31 | #12 | issue | #11 |
| 32 | #48 | plan+build |  |
| 33 | #16 | plan+build | #48 |
| 34 | #14 | issue | #13 |
| 35 | #85 | issue |  |
| 36 | #105 | issue |  |
| 37 | #24 | issue |  |
| 38 | #29 | plan+build |  |
| 39 | #32 | plan+build | #29, #9, #15 |
| 40 | #21 | issue | #16 |
| 41 | #68 | issue | #21 |
| 42 | #22 | issue | #16 |
| 43 | #23 | build |  |
| 44 | #51 | plan+build | #23 |
| 45 | #54 | plan+build | #23 |
| 46 | #55 | plan+build | #54 |
| 47 | #49 | issue |  |
| 48 | #17 | issue |  |
| 49 | #36 | issue |  |
| 50 | #37 | issue |  |
| 51 | #44 | issue |  |
| 52 | #52 | issue |  |
| 53 | #102 | issue |  |
| 54 | #18 | plan+build | M1 |
| 55 | #30 | plan+build | #18 |
| 56 | #25 | plan+build | #18, #9, #15 |
| 57 | #31 | plan+build | #18 |
| 58 | #35 | plan+build | #18, #23 |
| 59 | #27 | plan+build | #18, #25 |
| 60 | #28 | plan+build | #27, #25 |
| 61 | #95 | plan+build | #90 |
