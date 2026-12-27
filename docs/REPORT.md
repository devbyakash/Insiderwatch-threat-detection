# InsiderWatch: final report

27 December 2026

**About the names:** the results compare InsiderWatch with an older project called VORTEX. For a short time in
December 2026, InsiderWatch was also shown under the name Vortex.

## In short

InsiderWatch watches activity from several computers, finds behaviour that is unusual for each
person, and explains it to an admin. Everything runs on one PC, for free, without the internet.

In the final test it caught **125 of 160 attacks (78%)** with **0.36 false alarms a day** for 20
employees, about one every three days. It caught 119 of 120 attacks of five types, but only 6 of 40
of the sixth, the "quiet insider". That was its main weakness.

A check for unusually large USB copies was added afterwards. On 20 other companies, the new version
caught 155 of 160 of the same attack types (97%), including 39 of 40 quiet insiders, with 0.38 false alarms
a day. The 78% stays the result of the final test, because the quiet insider was no longer a surprise.

Four more checks followed: files taken on a day off, quick opening, new programs and copying in parts. On
20 new, more lifelike companies with harder attacks they raised the result from 280 to 308 of 360
(78% to 86%), with 0.43 instead of 0.40 false alarms a day.

Next came a check for packed files. On 20 other new companies it raised packed thefts from 41 to
76 of 80, and all attacks from 318 to 353 of 400 (80% to 88%), with 0.45 instead of 0.43 false alarms a day.

After that, the day off check was improved. On 20 more new companies, weekend uploads went from 52 to 71 of 80, and
all attacks from 381 to 400 of 440 (87% to 91%), with 0.46 instead of 0.44 false alarms a day.

Another check finds uploads split over several days. On 20 more new companies it raised them from 60 to 73 of 80, and
all attacks from 426 to 440 of 480 (89% to 92%), with 0.51 instead of 0.47 false alarms a day.

Another change finds short weekend visits. On 20 more new companies it raised them from 55 to 77 of 80, and all attacks
from 464 to 487 of 520 (89% to 94%), with 0.52 false alarms a day before and after.

Another change finds copies of files that aren't marked as sensitive. On 20 more new companies it raised them from 59 to
76 of 80, and all attacks from 517 to 534 of 560 (92% to 95%), with 0.65 instead of 0.60 false alarms a day.

The last change, for weekend uploads during longer visits, was small. On 20 more new companies it raised them from 73 to 76
of 80, and all attacks from 578 to 581 of 600 (96% to 97%), with 0.59 false alarms a day before and after.

All people and attacks were simulated. These results don't prove the same results in a real company.

**On data made by others the result is much lower.** On the CERT dataset of Carnegie Mellon University, the same version
caught 42 of 70 insiders (60%), with 0.12 false alarms a day for 20 people. VORTEX caught 62 of 70 with 1.01. This is the
fairest test of a version that wasn't changed for the data.

**Then InsiderWatch was made less strict,** with at most 1 false alarm a day for 20 people as the limit. It was adjusted on half of
the CERT teams. On the other half it caught 38 of 38 insiders (24 before), with 0.37 false alarms a day. VORTEX caught 36,
with 1.02. That isn't 100% accuracy: see [what to keep in mind](#less-strict-with-at-most-1-false-alarm-a-day).

**The same version was then tested on newer CERT data (release 5.2), without any change.** It caught 92 of 99 insiders (93%), with 0.45
false alarms a day. VORTEX caught 90, with 1.02. So both catch about the same, and InsiderWatch gives less than half of the false alarms.
It missed 5 of 10 angry administrators. A first USB drive ever now counts more, which catches all 10 with as many false alarms.

## How it works

| Part | What it does |
|---|---|
| Computers (simulated) | Send events: logins, files opened, USB use, programs, data sent |
| Rules | 15 instant checks (8 during the final test), such as a login at an unusual time or a new USB drive |
| Checks over several days | Look for USB copying or uploads that go on for weeks, much copied in parts, and drives connected more often than usual |
| Model | An Isolation Forest that compares a whole day with the person's own past |
| Small signs | Joins different small signs within two weeks |
| Alerts | Add up points within 24 hours: Low, Medium (30) or High (60) |
| Explanation | A template, which a small local AI may rewrite. Its text is checked before it's shown |
| Dashboard | Shows alerts, reasons, each person's timeline and the computers |

## How the final test was done

- 20 new simulated companies (seeds 1000 to 1019), each with 20 employees and 90 days.
- Only days 66 to 90 counted. Adjustments were made with days 46 to 65 of other companies.
- Two attack types were held back: "Upload before leaving" and "Quiet insider".
- The detection code was fixed first, the test ran once, and nothing was changed before these results were written down.
- "Caught" means a Medium or High alert that includes the attack.

## Results

| Attack | Rules only | Everything | High |
|---|---|---|---|
| USB theft at night | 18 of 20 | 20 of 20 | 18 |
| Snooping in another department | 20 of 20 | 20 of 20 | 4 |
| Stolen account | 14 of 20 | 19 of 20 | 13 |
| Slow theft over weeks | 0 of 20 | 20 of 20 | 0 |
| Upload before leaving (held back) | 40 of 40 | 40 of 40 | 4 |
| **Quiet insider (held back)** | **0 of 40** | **6 of 40** | 0 |
| **All** | **92 of 160** | **125 of 160** | 39 |

With this many attacks, the true rate for attacks like these is probably between 71% and 84%.

### Why the quiet insider is missed

This person takes 12 to 45 sensitive files in one go, during office hours, on the USB drive they
always use. In 30 of the 40 cases nothing was found at all, and in 4 only a Low alert.

At that time, no check looked at one unusually large copy to someone's own drive. The slow checks need many days,
and one sign isn't enough for the model. Even the 6 catches flatter the result: in 5 of them
the same person had also done a slow theft, and that raised the alert.

### False alarms

There were 181 in 500 simulated days, 16 of them High.

| Cause | Share |
|---|---|
| Ordinary work, mostly a day with far more data sent than usual | 56% |
| Harmless situations made to look suspicious | 44% |

Approved backups were always flagged, and helping another team nearly always (18 of 20). In the logs
they look the same as theft or snooping. A person has to decide.

## After the final test: a check for big USB copies

**The check:** in one day, someone copies over 3 times as many files as on their usual copying day to a
drive they already use, and at least 25 files or 8 sensitive ones. It gives 30 points, so Medium.

It was adjusted only on the tuning days of 8 older companies. Then the code was fixed and tested once
on 20 new companies (seeds 1100 to 1119), with and without the check. Two variations of the attack were
written before the check and held back.

| Attack | Without the check | With it |
|---|---|---|
| Quiet insider | 12 of 40 | **39 of 40** |
| The other five types of the final test | 116 of 120 | 116 of 120 |
| **Same types as the final test** | **128 of 160** | **155 of 160** |
| New: big copy split over 2 to 4 days | 19 of 40 | 37 of 40 |
| New: big copy, few files marked sensitive | 8 of 40 | 30 of 40 |
| **All** | **155 of 240** | **222 of 240** |
| False alarms per day | 0.36 | 0.38 |

- This is a fairer test than repeating the old one, but not a perfect one. The same author wrote the
  check and the variations, and knew about both.
- Ordinary people in the simulator rarely copy many files. Where people often do, expect more false alarms.
- Copies of fewer than 25 files with few sensitive ones still get through. (Later the limit was lowered to 13, see below.)

## Four more checks

First the simulator got more honest work, so that the test is fair: weekends, month-end closing, releases,
new programs, quick searches and busy weeks. Four practice attacks and three held-back ones were written
before the checks. Then each idea was tried alone on the tuning days of 16 companies:

| Idea | Result while adjusting | Decision |
|---|---|---|
| Any first Saturday or Sunday gives a few points | 2 more attacks, 13 more false alarms | Not used |
| Files taken on a day off | 15 attacks fewer without it | Kept |
| Much copied to USB in 2 to 5 days | 11 fewer without it | Kept |
| Many sensitive files within 15 minutes | 15 fewer without it | Kept |
| A new program, then much data sent outside | 13 fewer without it | Kept |
| Compare sent data with the busiest day | Fewer false alarms, but missed attacks | Not used |
| Add up data sent over 2 to 4 days | Nothing extra beside the others | Not used |

The code was then fixed and tested once, on 40 new companies.

**20 lifelike companies (seeds 1400 to 1419):**

| Attack | Before | With the four checks |
|---|---|---|
| Held back: upload on a weekend | 20 of 40 | 31 of 40 |
| Held back: quick collection, packed and copied | 15 of 40 | 26 of 40 |
| Held back: upload in parts | 26 of 40 | 26 of 40 |
| Big copy split over 2 to 4 days | 36 of 40 | 40 of 40 |
| Big copy, few files marked sensitive | 26 of 40 | 28 of 40 |
| The other types | 157 of 160 | 157 of 160 |
| **All** | **280 of 360 (78%)** | **308 of 360 (86%)** |
| High alerts among them | 63 | 109 |
| False alarms per day | 0.40 | 0.43 |

**20 companies of the earlier kind (seeds 1420 to 1439):** 220 of 240 before and 225 of 240 with them (92% and 94%).
False alarms went from 0.39 to 0.41 a day.

- An upload in parts got no better. Quickly packed files were still missed in about 1 of 3 cases, which led to the next check.
- The same author wrote the attacks and the checks, and chose how often honest people work on weekends or
  try programs. In a real company the gain and the false alarms can both differ.
- An upload after starting a new program can count twice, as "new program" and as "far more data sent". That
  makes some alerts High sooner.
- This 78% is a different test from the final test's 78%. They are equal by chance.

## A check for packed files

A package hides how many files it holds, so three copied files can be a hundred. **The check:** someone opens at
least 8 sensitive files in a day, and no fewer than usual, then starts a packing program, then copies something to
USB within 2 hours. It gives 30 points, so Medium.

Honest packing was added to the simulator first, with a practice attack and a new held-back one. While adjusting
on 14 companies, it caught 28 of 28 practice attacks instead of 9, with no extra false alarms. Without the condition about
sensitive files there were 13 more. Then it was tested once on 20 new companies (seeds 1500 to 1519):

| | Without it | With it |
|---|---|---|
| Collected quickly, packed, copied | 31 of 40 | **40 of 40** |
| Collected in the morning, packed and copied later (held back) | 10 of 40 | **36 of 40** |
| All other types | 277 of 320 | 277 of 320 |
| **All** | **318 of 400 (80%)** | **353 of 400 (88%)** |
| False alarms per day | 0.43 | 0.45 |

- The first type was known from the test before, so only the second is new. Even that was written by the
  same author, who knew about both.
- Packing programs are recognised by file name. A renamed one, or the packing built into Windows, isn't noticed.
- How often honest people pack files is a guess.

## Better detection of weekend uploads

The day off check missed weekend uploads for three reasons: one earlier visit on that weekday switched it off for six
weeks, some uploads went through a company service, and some were just under the limit. Now:

- A day counts as rare if they worked that weekday at most twice in 30 working days and stayed away at least 3 times.
- They must take more than on their earlier visits on that weekday.
- 8 or more sensitive files opened and much data sent also counts, even if little of it left the company.

Honest weekend uploads were added to the simulator first, and a new attack was held back. It was adjusted on 14 companies
and tested on 20 new ones (seeds 1600 to 1619), with the old version on the same companies:

| | Old check | Improved |
|---|---|---|
| Weekend upload | 29 of 40 | **38 of 40** |
| Short weekend visit, few files opened (held back) | 23 of 40 | **33 of 40** |
| All other types | 329 of 360 | 329 of 360 |
| **All** | **381 of 440 (87%)** | **400 of 440 (91%)** |
| False alarms per day | 0.44 | 0.46 |

- "Weekend upload" was used for adjusting, so only the short visit is new.
- After the first run, a look at the real pages showed a mistake: in someone's first weeks, ordinary Fridays were called
  rare. It was fixed and the test repeated on the same companies. The results were the same.

## A check for split uploads

An earlier idea, adding up the data and comparing it with the most sent before, found nothing extra: one big day in the
past was enough to hide a theft. **The check** counts unusually high days instead: 3 within 10 working days, or 2 clearly
high ones within 5, together at least 150 MB outside the company, and more such days than ever before in as many days.

Honest uploads over several days were added to the simulator first, and an attack with gaps between the parts was held back.
It was adjusted on 14 companies and tested once on 20 new ones (seeds 1700 to 1719):

| | Without it | With it |
|---|---|---|
| Upload in parts, on following days | 34 of 40 | **37 of 40** |
| Upload in parts, with gaps (held back) | 26 of 40 | **36 of 40** |
| All other types | 366 of 400 | 367 of 400 |
| **All** | **426 of 480 (89%)** | **440 of 480 (92%)** |
| False alarms per day | 0.47 | 0.51 |

- It costs more false alarms than the checks before it. Honest projects sent to a customer look the same.
- Uploads through a company service were tried too. That caught 3 or 4 more practice attacks but gave 10 to 28 more
  false alarms, so it isn't used.

## Better detection of short weekend visits

Most missed visits sent their data through a company service, so little seemed to leave the company, and the amount was
normal for a whole day. But it was sent in under an hour. So on a day someone rarely works, a visit of at most 60 minutes
now counts if they send over 50 MB and more than 2 times what they send in one of their usual hours.

Honest short visits were added to the simulator first, some of them with a file sent to a customer, and a new attack was
held back. It was adjusted on 14 companies and tested once on 20 new ones (seeds 1800 to 1819), with the old version on the
same companies:

| | Before | Now |
|---|---|---|
| Short weekend visit | 27 of 40 | **37 of 40** |
| Two short visits, a week apart (held back) | 28 of 40 | **40 of 40** |
| Weekend upload | 37 of 40 | 38 of 40 |
| All other types | 372 of 400 | 372 of 400 |
| **All** | **464 of 520 (89%)** | **487 of 520 (94%)** |
| False alarms in 500 days | 258 | 262 |

- "Short weekend visit" was used for adjusting, so only the two visits are new.
- How often honest people drop in and send much is a guess: about 1 in 80 free weekend days, and a quarter of those send
  a larger file. In a company where that is common, there will be more false alarms.

## Better detection of files that aren't marked

The big copy check needed 25 files, or 8 sensitive ones, and most missed thefts had 12 to 25 ordinary files. Now 13 files are
enough, if that's over 2 times the person's usual copying day. The limit for sensitive files didn't change. The check for
copies over several days now skips only days that were reported already, not the whole period around them.

Honest big copies, for an event or a customer, were added to the simulator first, and a new attack was held back. It was
adjusted on 14 companies and tested once on 20 new ones (seeds 1900 to 1919), with the old version on the same companies:

| | Before | Now |
|---|---|---|
| Big copy, few files marked sensitive | 33 of 40 | **39 of 40** |
| Ordinary files copied in 2 or 3 rounds on one day (held back) | 26 of 40 | **37 of 40** |
| All other types | 458 of 480 | 458 of 480 |
| **All** | **517 of 560 (92%)** | **534 of 560 (95%)** |
| False alarms per day | 0.60 | 0.65 |

- The false alarms are honest big copies. The files alone don't show the difference, so an admin has to decide.
- While adjusting, the days with many attacks made the cost look smaller than it was, because honest copies often fell
  into an alert that was there anyway. So the limit was chosen again with the quiet first weeks included.
- Both attacks take 12 files or more, close to the limit of 13. A thief who takes 10 is still missed.
- How often honest people copy many files is a guess: about once in 170 working days for someone with a USB drive.

## Weekend uploads during longer visits

The practice companies had almost no misses left, so 7 missed weekend uploads were studied in 30 companies from finished
tests. Everyone had stayed 1 to 3 hours and sent an amount that is normal for a whole day, but 3 to 5 times faster than
usual. Only visits up to 60 minutes were checked for speed. Now a visit of up to 7 hours also counts, if they open 4 or more
sensitive files and send over 80 MB and more than 3 times what they usually send in that time.

Honest weekend days with much sent to the company's own services were added to the simulator first, and a new attack was held
back. The limits were chosen on 16 practice companies and those 30 finished ones, then tested once on 20 new ones (seeds
2000 to 2019), with the old version on the same companies:

| | Before | Now |
|---|---|---|
| Weekend upload | 35 of 40 | **38 of 40** |
| Weekend shift with an upload in two parts (held back) | 38 of 40 | 38 of 40 |
| All other types | 505 of 520 | 505 of 520 |
| **All** | **578 of 600 (96%)** | **581 of 600 (97%)** |
| False alarms in 500 days | 295 | 295 |

- The gain is 3 attacks, so it could partly be luck. The held-back attack didn't improve.
- Of the 4 weekend uploads still missed, 2 were by people who had worked on that weekday 3 times in the last weeks, 1 person
  opened only 3 sensitive files, and 1 wasn't fast enough.
- In the practice companies the check did give a few more false alarms: 175 instead of 171 in 320 days.

## Compared with VORTEX

This was measured with the final test. VORTEX's own code ran on the first 10 of these companies (80 attacks):

| System | Caught | Quiet insider | False alarms per day |
|---|---|---|---|
| InsiderWatch | 61 of 80 | 2 of 20 | 0.36 |
| VORTEX, its normal 5% alert rate | **78 of 80** | **20 of 20** | 2.06 |
| VORTEX, top 2% | 61 of 80 | 19 of 20 | 1.18 |
| VORTEX, top 0.3% | 32 of 80 | 6 of 20 | 0.35 |

- VORTEX at its normal setting catches more, but gives almost 6 times as many false alarms.
- When both catch 61, InsiderWatch gives about a third of the false alarms.
- With equally few false alarms, InsiderWatch catches almost twice as many.
- VORTEX was clearly better at the quiet insider, because it notices the amount copied.

With the USB check, but before the four newest ones, on 10 new companies (seeds 1100 to 1109):

| System | Caught | Quiet insider | False alarms per day |
|---|---|---|---|
| InsiderWatch | 78 of 80 | 19 of 20 | 0.38 |
| VORTEX, its normal 5% alert rate | 74 of 80 | 20 of 20 | 1.83 |
| VORTEX, top 0.5% | 37 of 80 | 10 of 20 | 0.37 |

With the four newest checks, on 10 harder companies (seeds 1400 to 1409, every held-back attack):

| System | Caught | False alarms per day |
|---|---|---|
| InsiderWatch | 158 of 180 | 0.47 |
| VORTEX, its normal 5% alert rate | **168 of 180** | 1.82 |
| VORTEX, top 3% | 159 of 180 | 1.41 |
| VORTEX, top 1% | 121 of 180 | 0.50 |

VORTEX at its normal setting catches more of these harder attacks, mostly quickly packed files (20 of 20, InsiderWatch
12), uploads in parts (19 and 15) and weekend uploads (20 and 16). InsiderWatch is better at stolen accounts
(9 of 10, VORTEX 4) and snooping (10 and 6).

With the packed files check, on 10 more companies (seeds 1500 to 1509):

| System | Caught | False alarms per day |
|---|---|---|
| InsiderWatch | 175 of 200 | 0.46 |
| VORTEX, its normal 5% alert rate | **190 of 200** | 1.79 |
| VORTEX, top 3% | 174 of 200 | 1.30 |
| VORTEX, top 1% | 117 of 200 | 0.55 |

Both caught all 40 packed thefts. VORTEX stays ahead at weekend uploads (20 of 20, InsiderWatch 12) and uploads in
parts (19 and 13).

With the improved weekend check, on 10 more companies (seeds 1600 to 1609):

| System | Caught | False alarms per day |
|---|---|---|
| InsiderWatch | 201 of 220 | 0.49 |
| VORTEX, its normal 5% alert rate | **210 of 220** | 1.74 |
| VORTEX, top 3% | 195 of 220 | 1.29 |
| VORTEX, top 1% | 134 of 220 | 0.54 |

At weekend uploads, InsiderWatch caught 35 of 40 and VORTEX all 40. VORTEX's largest lead is now uploads in parts (19 of 20,
InsiderWatch 11). InsiderWatch leads at snooping (9 of 10, VORTEX 4).

With the split upload check, on 10 more companies (seeds 1700 to 1709):

| System | Caught | False alarms per day |
|---|---|---|
| InsiderWatch | 221 of 240 | 0.54 |
| VORTEX, its normal 5% alert rate | **228 of 240** | 1.86 |
| VORTEX, top 3% | 211 of 240 | 1.35 |
| VORTEX, top 1% | 150 of 240 | 0.52 |

At split uploads they are now almost equal: InsiderWatch 37 of 40, VORTEX 38. VORTEX's largest lead is short weekend visits
(20 of 20, InsiderWatch 15). InsiderWatch leads at snooping (10 of 10, VORTEX 4).

With the better check of short visits, on 10 more companies (seeds 1800 to 1809):

| System | Caught | False alarms per day |
|---|---|---|
| InsiderWatch | 244 of 260 | 0.50 |
| VORTEX, its normal 5% alert rate | **245 of 260** | 1.80 |
| VORTEX, top 3% | 224 of 260 | 1.28 |
| VORTEX, top 1% | 156 of 260 | 0.60 |

At weekend attacks they are now almost equal: InsiderWatch 57 of 60, VORTEX all 60. VORTEX's largest lead is copies of files
that aren't marked as sensitive (20 of 20, InsiderWatch 14). InsiderWatch leads at snooping (9 of 10, VORTEX 5) and at
files packed first and copied later (20 of 20, VORTEX 16).

With the lower limit for USB copies, on 10 more companies (seeds 1900 to 1909):

| System | Caught | False alarms per day |
|---|---|---|
| InsiderWatch | **266 of 280** | 0.59 |
| VORTEX, its normal 5% alert rate | 259 of 280 | 1.72 |
| VORTEX, top 3% | 231 of 280 | 1.21 |
| VORTEX, top 1% | 170 of 280 | 0.56 |

At files that aren't marked they are now almost equal: InsiderWatch 39 of 40, VORTEX 38. It's the first of the last
five comparisons in which InsiderWatch caught more in total, but 7 attacks is a small difference. VORTEX's
largest lead is weekend uploads (19 of 20, InsiderWatch 16). InsiderWatch leads at snooping (10 of 10, VORTEX 6).

With the check of longer weekend visits, on 10 more companies (seeds 2000 to 2009):

| System | Caught | False alarms per day |
|---|---|---|
| InsiderWatch | **293 of 300** | 0.58 |
| VORTEX, its normal 5% alert rate | 289 of 300 | 1.80 |
| VORTEX, top 3% | 265 of 300 | 1.32 |
| VORTEX, top 1% | 189 of 300 | 0.52 |

At these weekend uploads InsiderWatch caught 39 of 40 and VORTEX all 40. The totals differ by only 4 attacks. InsiderWatch
leads at snooping (10 of 10, VORTEX 5). VORTEX no longer has a lead of more than 2 attacks at any type.

The comparison isn't perfectly even. The simulator was made together with InsiderWatch, which helps
InsiderWatch. VORTEX learns from the same days it scores, which InsiderWatch never does.

## Test on the CERT dataset

All tests above use a simulator made together with InsiderWatch. The CERT Insider Threat dataset, release 4.2, was made by
Carnegie Mellon University. It's simulated too, but other people made both the employees and the attacks: 1,000 users over
17 months, 70 of them insiders. **No check or limit was changed for this first test.** How the data was converted was decided before the
first result, and is described in `simulator/cert.py`. The users were divided at random into 50 teams of 20.

An attack is caught if a Medium or High alert contains one of its own events:

| | InsiderWatch | VORTEX, normal setting | VORTEX, top 3% | VORTEX, top 0.3% |
|---|---|---|---|---|
| Night work, first USB drive, upload to WikiLeaks | 14 of 30 | **27 of 30** | 22 of 30 | 3 of 30 |
| Looks for a new job, then takes data by USB | 20 of 30 | **27 of 30** | 21 of 30 | 10 of 30 |
| Angry administrator uses the boss's account | 8 of 10 | 8 of 10 | 6 of 10 | 0 of 10 |
| **All** | **42 of 70** | **62 of 70** | 49 of 70 | 13 of 70 |
| Flagged in time (see below) | 61 of 70 | 68 of 70 | 61 of 70 | 33 of 70 |
| False alarms per day, 20 people | **0.12** | 1.01 | 0.71 | 0.14 |

- **VORTEX catches more, InsiderWatch gives far fewer false alarms.** With about as many false alarms as InsiderWatch, VORTEX
  catches 13. As many random flags as VORTEX's caught 33, with 2.87 false alarms a day.
- **"Flagged in time" was added after the first result.** The answers list only the nights with an upload, but most of the
  WikiLeaks insiders had come in at night with a drive a few days earlier, and InsiderWatch often reported that night. This
  measure counts any Medium or High alert about the person from 14 days before the listed start until the end. It's easier,
  also by chance: the random flags reach 70 of 70. So the strict count is the main result.
- **Why insiders were missed:** a night login alone gave 20 points, which is Low. And many who left with data copied more
  than usual, but not enough for the limits. The rules alone caught none of the 10 administrators; the model found 8.
- **What the data can't show:** how much was uploaded to websites, and which files are sensitive. So several of InsiderWatch's
  checks had nothing to work with. Web visits, such as job sites and WikiLeaks, were left out for both systems.
- The attacks are far more frequent than in a real company. The dataset's makers say so too.

### Less strict, with at most 1 false alarm a day

Missing an insider is worse than a false alarm, so InsiderWatch may now use more false alarms. The 25 teams with an even
number were for practice, and the other 25 for one test at the end. The changes:

| Check | Change |
|---|---|
| Login at an unusual time | 30 points instead of 20, so it's Medium by itself |
| USB drive used at an unusual time | New. For someone who was still logged in, so there was no new login |
| USB drive used, which they rarely do | New. A known drive, used on at most 2 of their last 30 working days |
| USB drive connected more often than usual | New. More often than on any earlier day, or than in any earlier five days |
| Unusual day (model) | The most unusual 2.5% of days instead of 1.5%, always with 30 points |

On the practice half it caught 31 of 32 (18 before), with 0.38 false alarms a day (0.11 before). Up to 0.5 false alarms a day
caught nobody extra there, so it stopped here. The final half, once:

| | New version | Before | VORTEX, normal setting | VORTEX, top 1% |
|---|---|---|---|---|
| Night work, first USB drive, upload to WikiLeaks | **14 of 14** | 7 of 14 | **14 of 14** | 7 of 14 |
| Looks for a new job, then takes data by USB | **19 of 19** | 14 of 19 | 17 of 19 | 7 of 19 |
| Angry administrator uses the boss's account | **5 of 5** | 3 of 5 | **5 of 5** | 1 of 5 |
| **All** | **38 of 38** | 24 of 38 | 36 of 38 | 15 of 38 |
| False alarms per day, 20 people | 0.37 | 0.12 | 1.02 | 0.33 |

On 20 new simulated companies (seeds 2100 to 2119) the changes made almost no difference: 573 of 600 attacks (572 before), with 0.69
false alarms a day (0.61 before). False alarms that are High went from 0.05 to 0.12 a day there.

**Don't read 38 of 38 as "it finds every insider":**

- **The final half wasn't completely new.** Nothing was adjusted on it, but the reasons for misses had been looked at in all 50
  teams before, and the ideas came from that.
- **The CERT people are simulated and very regular.** A drive connected more often than ever before is almost always an insider there. Real
  people vary more, so expect more false alarms and more misses.
- There are only three kinds of attack, and the same kinds are in both halves.

### Unchanged, on release 5.2

Release 5.2 has 2,000 users and 99 insiders, and one kind of insider that 4.2 doesn't have. **Neither system was changed for it.**
Only the conversion was, because the files have more columns, and its rules were written before the first result. All 100 teams
count, once:

| | InsiderWatch | VORTEX, normal setting | VORTEX, top 1% |
|---|---|---|---|
| Night work, first USB drive, upload to WikiLeaks | **29 of 29** | 28 of 29 | 19 of 29 |
| Looks for a new job, then takes data by USB | **28 of 30** | 25 of 30 | 12 of 30 |
| Angry administrator uses the boss's account | 5 of 10 | **8 of 10** | 1 of 10 |
| Searches colleagues' computers, sends files home (new) | **30 of 30** | 29 of 30 | 23 of 30 |
| **All** | **92 of 99** | 90 of 99 | 55 of 99 |
| Flagged in time | 97 of 99 | 94 of 99 | 70 of 99 |
| False alarms per day, 20 people | **0.45** | 1.02 | 0.38 |

- **Both catch about the same number.** A difference of 2 can be luck: InsiderWatch caught 7 that VORTEX missed, and VORTEX 5 that
  InsiderWatch missed. The clear difference is that InsiderWatch gives less than half of the false alarms.
- As many random flags as VORTEX's caught 54, with 2.94 false alarms a day.
- **Why 5 administrators were missed:** the only sign from the rules was a first USB drive, which gives 25 points, just below Medium.
  They use hundreds of computers, so another computer isn't unusual for them.
- **Most false alarms** are an unusual day (47%) or a login at an unusual time (26%) alone.
- The data is made by the same people as 4.2, and three of the four kinds of insider are the same. So this shows that the
  changes also work on new CERT data, not that they work in a real company.

### A first USB drive counts more

The 5 missed administrators had never used a USB drive before, and that gave only 25 points. A known drive that someone rarely uses
already gave 30. So a new drive now gives 30 points instead of 25 if the person never used any drive before and at least 20
working days are known. Practice was on the CERT 5.2 teams with an even number and seeds 100 to 115. The other half and 20 new
companies (seeds 2200 to 2219) were for one test at the end:

| | Before | After |
|---|---|---|
| Angry administrators, practice half | 3 of 5 | 5 of 5 |
| **Angry administrators, final half** | **2 of 5** | **5 of 5** |
| All insiders, final half | 43 of 46 | 46 of 46 |
| False alarms per day, final half | 0.45 | 0.45 |
| Attacks on the 20 new companies | 272 of 280 | 272 of 280 |
| False alarms per day there | 0.55 | 0.56 |
| of these, High | 0.07 | 0.08 |

- Giving every new drive 30 points caught no more administrators on the practice half and gave a few more false alarms in the
  simulator, so only the first drive counts more.
- **All of CERT 5.2 together would now be 97 of 99, but 92 of 99 stays the result of the fair test.** The change was made because of
  the misses there, and the reasons had been looked at in all teams, also those of the final half.
- It only helps if the administrator never used a USB drive. One who often does would still look normal to this check.

Source: Lindauer, B., Insider Threat Test Dataset, Carnegie Mellon University, doi 10.1184/R1/12841247, CC BY 4.0.

## The local AI

Llama 3.2 3B ran on an 8 GB PC without a graphics card. An explanation took about 5 to 15 seconds, and
up to 30 the first time. In the last trial, 7 of 9 kinds of alert passed the checks. The other two, both
about slow USB theft, kept the template. The AI's text is often close to the template, so it adds only a little.

### The question box

The admin can type a question. The AI only chooses what kind of question it is; code looks up the facts and writes the answer.
The prompt was adjusted on 51 questions. Then 115 others, written before the first try, were asked once:

| | Local AI | Keywords only |
|---|---|---|
| Questions it should answer, understood | **81 of 89** | 61 of 89 |
| Misunderstood | 6 | 1 |
| Turned down by mistake | 2 | 27 |
| Questions it can't answer, turned down | 21 of 26 | 23 of 26 |

- An answer usually took about 3 seconds, and longer when the model still has to load.
- **About 1 in 15 answerable questions got the answer to a different question,** for example alerts instead of wrong passwords.
  The numbers shown are still right for what was understood, so the page always says how it understood the question.
- One of the 5 that should have been turned down used "except". That is now always refused. This was changed after the test,
  so the table still shows the earlier result.
- The same person wrote the system and both lists. Other people's wordings will probably be understood less often.

## What to keep in mind

- **Everything is simulated,** also the CERT dataset. Real people are messier. Expect more false alarms at first.
- **"Upload before leaving" wasn't completely new.** A similar practice attack was used while
  adjusting, and it was tried once in live mode before this test. "Quiet insider" is the more honest surprise.
- **Seeds 1000 to 1019, 1100 to 1119, 1400 to 1439, 1500 to 1519, 1600 to 1619, 1700 to 1719, 1800 to 1819, 1900 to 1919, 2000 to 2019, 2100 to 2119 and 2200 to 2219 are used up, and so are all teams of CERT 4.2 and 5.2.** If the detection changes again, test it on other
  companies, and on an attack type it wasn't changed for.
- **Not ready for a real office.** It needs HTTPS, an encrypted database, a real program that collects
  the events, and employees who have been told about the monitoring.

## What to improve first

1. Reduce "far more data sent" on ordinary days, the largest source of false alarms in the simulator.
2. Try it on real activity from a few volunteers.

## Run it again

```powershell
venv\Scripts\python -m simulator score --final --fresh --companies 20 --first-seed 1100
venv\Scripts\python -m simulator score --final --fresh --lifelike --companies 20 --first-seed 1400
venv\Scripts\python -m simulator score --final --fresh --packing --companies 20 --first-seed 1500
venv\Scripts\python -m simulator score --final --fresh --weekends --companies 20 --first-seed 1600
venv\Scripts\python -m simulator score --final --fresh --splits --companies 20 --first-seed 1700
venv\Scripts\python -m simulator score --final --fresh --visits --companies 20 --first-seed 1800
venv\Scripts\python -m simulator score --final --fresh --copying --companies 20 --first-seed 1900
venv\Scripts\python -m simulator score --final --fresh --syncing --companies 20 --first-seed 2000
venv\Scripts\python -m simulator.compare ..\Vortex --final --companies 10 --first-seed 1100
venv\Scripts\python -m simulator.compare ..\Vortex --final --lifelike --companies 10 --first-seed 1400
venv\Scripts\python -m simulator.compare ..\Vortex --final --packing --companies 10 --first-seed 1500
venv\Scripts\python -m simulator.compare ..\Vortex --final --weekends --companies 10 --first-seed 1600
venv\Scripts\python -m simulator.compare ..\Vortex --final --splits --companies 10 --first-seed 1700
venv\Scripts\python -m simulator.compare ..\Vortex --final --visits --companies 10 --first-seed 1800
venv\Scripts\python -m simulator.compare ..\Vortex --final --copying --companies 10 --first-seed 1900
venv\Scripts\python -m simulator.compare ..\Vortex --final --syncing --companies 10 --first-seed 2000
venv\Scripts\python -m simulator score --final --fresh --syncing --companies 20 --first-seed 2100
# Needs r4.2.tar.bz2 and answers.tar.bz2 from the CERT dataset, unpacked into one folder
venv\Scripts\python -m simulator.cert convert ..\CERT-dataset
venv\Scripts\python -m simulator.cert score ..\CERT-dataset --vortex ..\Vortex
venv\Scripts\python -m simulator.cert score ..\CERT-dataset --half final --vortex ..\Vortex
# The same with r5.2.tar.bz2
venv\Scripts\python -m simulator.cert convert ..\CERT-dataset --release 5.2
venv\Scripts\python -m simulator.cert score ..\CERT-dataset --release 5.2 --vortex ..\Vortex
```

Each takes a few minutes, except the CERT tests (about 40 for 4.2 and 75 for 5.2). The columns "before split check" and "before newest 6" show the result without
the newest checks, so today's code gives other numbers than the older files. The first CERT result is in `docs/cert_check.json`,
the final half in `docs/cert_final_half.json`, release 5.2 in `docs/cert_5_2.json` (before the first USB drive counted more; that change is in `docs/first_usb_check.json`) and the companies tested with it in `docs/recall_check.json` (before this change in
`docs/cert_final_half_before.json` and `docs/recall_check_before.json`). Every
single simulator result is in `docs/shift_check.json`
(before this change in `docs/shift_check_before.json`), `docs/copy_check.json`
(before this change in `docs/copy_check_before.json`), `docs/visit_check.json`
(before this change in `docs/visit_check_before.json`), `docs/split_check.json`, `docs/weekend_check.json`
(the old check in `docs/weekend_check_before.json`), `docs/packed_check.json`,
`docs/newest_checks.json` (lifelike) and `docs/newest_checks_plain.json`, those of the USB check
in `docs/retest.json`, and those of the final test in `docs/final_test.json`. Each has a fingerprint of the detection code that produced it. The code was
later reorganised to be faster, which changes the fingerprint but not the alerts. The final test can't be repeated exactly with today's code, because that now includes the newer checks.
