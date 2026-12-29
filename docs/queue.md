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
| 34 | #23 | build |  |
| 35 | #54 | plan+build | #23 |
| 36 | #108 | plan+build | #54 |
| 37 | #14 | issue | #13 |
| 38 | #85 | issue |  |
| 39 | #105 | issue |  |
| 40 | #24 | issue |  |
| 41 | #29 | plan+build |  |
| 42 | #32 | plan+build | #29, #9, #15 |
| 43 | #21 | issue | #16 |
| 44 | #68 | issue | #21 |
| 45 | #22 | issue | #16 |
| 46 | #51 | plan+build | #23 |
| 47 | #55 | plan+build | #54 |
| 48 | #49 | issue |  |
| 49 | #17 | issue |  |
| 50 | #36 | issue |  |
| 51 | #37 | issue |  |
| 52 | #44 | issue |  |
| 53 | #52 | issue |  |
| 54 | #102 | issue |  |
| 55 | #18 | plan+build | M1 |
| 56 | #30 | plan+build | #18 |
| 57 | #25 | plan+build | #18, #9, #15 |
| 58 | #31 | plan+build | #18 |
| 59 | #35 | plan+build | #18, #23 |
| 60 | #27 | plan+build | #18, #25 |
| 61 | #28 | plan+build | #27, #25 |
| 62 | #95 | plan+build | #90 |
