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
| 35 | #105 | issue |  |
| 36 | #24 | issue |  |
| 37 | #29 | plan+build |  |
| 38 | #32 | plan+build | #29, #9, #15 |
| 39 | #21 | issue | #16 |
| 40 | #68 | issue | #21 |
| 41 | #22 | issue | #16 |
| 42 | #23 | build |  |
| 43 | #51 | plan+build | #23 |
| 44 | #54 | plan+build | #23 |
| 45 | #55 | plan+build | #54 |
| 46 | #49 | issue |  |
| 47 | #17 | issue |  |
| 48 | #36 | issue |  |
| 49 | #37 | issue |  |
| 50 | #44 | issue |  |
| 51 | #52 | issue |  |
| 52 | #102 | issue |  |
| 53 | #18 | plan+build | M1 |
| 54 | #30 | plan+build | #18 |
| 55 | #25 | plan+build | #18, #9, #15 |
| 56 | #31 | plan+build | #18 |
| 57 | #35 | plan+build | #18, #23 |
| 58 | #27 | plan+build | #18, #25 |
| 59 | #28 | plan+build | #27, #25 |
| 60 | #95 | plan+build | #90 |
