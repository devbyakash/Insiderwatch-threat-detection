# InsiderWatch: full guide

Spots unusual employee activity across several computers and explains it to an admin.

**About the names:** the results compare InsiderWatch with an older project called VORTEX. For a short time in
December 2026, InsiderWatch was also shown under the name Vortex.

**Status:** all 7 steps are done. In the final test it caught 125 of 160 simulated attacks (78%), with
0.36 false alarms a day. After that, a check for big USB copies was added. On 20 new companies it then
caught 155 of 160 of the same types, with 0.38 false alarms a day. Later, four more checks were added:
on 20 other companies with harder attacks they raised the result from 280 to 308 of 360 (78% to 86%),
with 0.43 instead of 0.40 false alarms a day. A check for packed files came last: on 20 new companies it
raised packed thefts from 41 to 76 of 80, and all attacks from 318 to 353 of 400 (80% to 88%). Then the weekend
check was improved: weekend uploads went from 52 to 71 of 80 on 20 more companies, and all attacks from 381 to 400 of 440 (91%).
A check for split uploads raised those from 60 to 73 of 80, and all attacks from 426 to 440 of 480 (92%), with
0.51 instead of 0.47 false alarms a day. After that, a better check of short weekend visits raised those from 55 to 77
of 80, and all attacks from 464 to 487 of 520 (94%), with 0.52 false alarms a day before and after.
Another change lowered the limit for big USB copies. It raised thefts of files that aren't marked as sensitive from 59
to 76 of 80, and all attacks from 517 to 534 of 560 (95%), with 0.65 instead of 0.60 false alarms a day.
The last change, for weekend uploads during longer visits, was small: from 73 to 76 of 80, and all attacks from 578 to 581
of 600 (97%), with 0.59 false alarms a day before and after.

**On the CERT dataset, made by others, that version caught 42 of 70 insiders (60%)**, with 0.12 false alarms a day.
VORTEX caught 62 of 70, with 1.01. InsiderWatch was then made less strict, using half of the CERT teams. On the other half
it caught 38 of 38 (24 before), with 0.37 false alarms a day. VORTEX caught 36, with 1.02.

**On newer CERT data (release 5.2), without any change, it caught 92 of 99 insiders (93%)**, with 0.45 false alarms a day. VORTEX caught
90, with 1.02. It missed 5 of 10 angry administrators. A small change afterwards catches all 10. The CERT people are simulated and very regular, so expect less with real people.

- [Final report](REPORT.md): results, weaknesses and the comparison with VORTEX
- [Demo script](DEMO.md): what to click and say in 9 minutes

A simulator creates events. The server checks them with 15 rules, five
checks over several days (slow USB theft, slow uploads, copying in parts, sending in parts and frequent USB use), a model and a check that joins small signs, and groups
what it finds into alerts. A dashboard shows them, and a small AI on this PC explains them.

## Set up (once)

```powershell
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
```

Build the dashboard (needs Node.js):

```powershell
cd dashboard
npm install
npm run build
cd ..
```

Choose the admin password. It isn't shown while you type:

```powershell
venv\Scripts\python -m server.manage password
```

Optional, for smoother explanations: install [Ollama](https://ollama.com) and download the model
(2 GB). Everything else works without it:

```powershell
ollama pull llama3.2:3b
```

## Open the dashboard

Start the server, then open http://127.0.0.1:8100 and log in:

```powershell
venv\Scripts\python -m server
```

| Page | Shows |
|---|---|
| Overview | How many alerts need a look, which ones to check first, the employees with the highest risk, the newest alerts, the last 30 days, and on which weekdays and hours alerts start |
| Alerts | All alerts, most serious first, with search, filters and other orders. Each has a short explanation, the attack chain if there is one, the reasons and activity behind each, buttons to answer real or false alarm, and **Next alert** to go through the list you chose |
| Users | A card for each user with their risk, alerts and last activity, highest risk first, with search, filters (department, highest alert, risk rising or falling) and other orders. A switch shows them as a list instead, and the browser remembers it. A click opens the user's page: their usual day, risk trend, alerts and charts first, then any day's activity |
| Computers | Which computers are reporting, gone silent or not in use |
| Ask | Type a question, such as "Why was EMP005 flagged?", and get the facts |

The dashboard looks like a security control room. The menu on the left shows how many High and Medium alerts need
a look, and the bar on top always shows how many computers are reporting or silent. On a small screen the menu opens
with a button, and each alert becomes a block. The dashboard starts dark; the sun and moon switch at the top right
changes that, and this browser remembers it. Its font, Geist (by Vercel, SIL Open Font License 1.1), is included, so nothing is loaded from the internet.

The pages refresh themselves every few seconds. An answered alert asks for a look again if it
gains points later. You stay logged in for 12 hours, and after 5 wrong passwords you must wait
5 minutes. Forgot the password? Run the password command again.

## Try the server by hand

Register a computer. Its key is shown only once:

```powershell
venv\Scripts\python -m server.manage add PC-01
```

Start the server and leave it running:

```powershell
venv\Scripts\python -m server
```

In a second terminal, put the key in and send one event:

```powershell
$key = "PASTE-THE-KEY-HERE"
$body = '{"events":[{"event_id":"test-1","computer":"PC-01","user":"EMP001","time":"2026-12-25T02:14:00Z","type":"login"}]}'
Invoke-RestMethod http://127.0.0.1:8100/events -Method Post -Headers @{Authorization="Bearer $key"} -Body $body
venv\Scripts\python -m server.manage events
```

The reply says `saved: 1`. Send it again and it says `duplicates: 1`.

Other commands: `server.manage list` and `server.manage revoke PC-01`.

## Use the simulator

Start the server and leave it running:

```powershell
venv\Scripts\python -m server
```

In a second terminal, create and send 90 days of activity by 20 employees:

```powershell
venv\Scripts\python -m simulator history
```

Then start live mode and open http://127.0.0.1:8101 for the attack buttons:

```powershell
venv\Scripts\python -m simulator live
```

At night, on weekends and on holidays the employees are at home. To pretend it's 3 PM on a
working day:

```powershell
venv\Scripts\python -m simulator live --start-at 15:00
```

### Build your own simulation

The same page has a form for this. Choose an employee and then:

| Part | What you can choose |
|---|---|
| Who and where | Any of the 20 computers, and whether it really is an attack (only for the answer key) |
| When | Now, or a time on a past day. Past simulations can repeat on up to 60 working days |
| What they do | Wrong passwords, logging in and out, files opened, whose files and how sensitive, USB copies, data sent and how much leaves the company, cutting the connection |

Start from an example, such as "Slow theft, twice a week", and change the numbers. The page
shows what's usual for the person, so you can see how far your numbers are from it.

- Past events are sent at once and can't be removed. They also become part of what's usual for that person.
- A computer that is cut off stays silent for 10 minutes. The server notices after about 5.

### Good to know

- Running `history` again is safe: nothing is stored twice.
- `--start-at` always means today. If you go back to an earlier time on the same day, the
  Computers page can say "Nobody" is logged in, because later logouts are already stored.
- `history --lifelike` adds more unusual but honest work: weekends, month-end closing, releases, new programs,
  quick searches and busy weeks. It needs a new database and simulator folder, like `--seed`. Without it, everything stays as before.
- `--seed 7` creates a different company. It needs its own database and simulator folder
  (set `INSIDERWATCH_DB` and `INSIDERWATCH_SIM_DIR`).
- To add your own attack, write a function in `simulator/stories.py` and list it in `STORIES`.

## How alerts work

The server checks new events every second. Alerts are also available in a terminal:

```powershell
venv\Scripts\python -m server.manage alerts
venv\Scripts\python -m server.manage alert 1
```

`alerts` shows Medium and High; add `--all` for Low. `alert 1` explains alert number 1.

| Rule | Fires when | Points |
|---|---|---|
| Unusual time | Login more than 2 hours outside the person's usual hours | 30 |
| USB at an unusual time | The same for connecting a USB drive, if there was no such login that day | 30 |
| Rare USB | Connected a drive they've used before, but on at most 2 of their last 30 working days (needs at least 20 known days) | 30 |
| Frequent USB | Connected a drive at least 5 times in a day and more often than on any of the 30 working days before. Or at least 8 times in 5 working days, and over 1.25 times the most before in as many days | 30 |
| Wrong passwords | 5 or more within 10 minutes | 25 |
| Different computer | Login on a computer they haven't used before (skipped for people who regularly use many) | 20 |
| New USB | A USB device never seen for this person (25), or their first USB drive ever, if at least 20 working days are known (30) | 25 or 30 |
| Big USB copy | To a drive they already use: at least 13 files and over 2 times their usual copying day, or at least 8 sensitive files and over 3 times | 30 |
| Many files | Over 3 times their usual day, and at least 50 | 25 |
| Another department | 3 or more sensitive files outside their department in a day | 30 |
| Much data sent | Over 5 times their usual amount to sites outside the company, and over 150 MB (30). Or over 3 times their usual total, and over 200 MB: 20, or 30 if it's huge and they opened more sensitive files too | 20 or 30 |
| Rarely worked day | On a weekday they worked at most twice in their last 30 working days and stayed away from at least 3 times: 6 or more files copied to USB, or over 50 MB and 2 times their usual amount sent outside the company, or 8 or more sensitive files opened and over 100 MB and 1.25 times their usual total sent (these must also be more than on their earlier visits on that weekday). Or a visit of at most 60 minutes in which they send over 50 MB and 2 times what they send in a usual hour. Or a visit of at most 7 hours in which they open 4 or more sensitive files and send over 80 MB and 3 times what they usually send in that time | 30 |
| Quick opening | 15 or more sensitive files within 15 minutes, and over 2 times their fastest moment before | 30 |
| New program | Started a program for the first time, then sent over 60 MB and 3 times their usual amount outside the company. Starts after 20 working days | 30 |
| Packed copy | 8 or more sensitive files opened that day, and at least as many as on a usual day, then a packing program such as 7-Zip or WinRAR started, then a copy to USB within 2 hours | 30 |
| Copied in parts | In 2 to 5 working days: 25 or more files to USB and over 1.5 times the most they copied before in as many days, or 8 or more sensitive files and over 2 times the most | 30 |
| Sent in parts | Unusually much sent outside the company on 3 of 10 working days (each over 30 MB and 3 times the usual day), or on 2 of 5 (each over 60 MB and 5 times). Together at least 150 MB, and more such days than ever before in as many days | 30 |
| Silent computer | No sign of life for 5 minutes while someone is logged in | 15 |
| Slow theft | Copied to USB on 8 of the last 10 working days, or 2 or more sensitive files on 5 of the last 20, and at least twice as often as before | 30 |
| Slow upload | Sent much more outside the company on 6 of the last 7 working days, or more in total on 9 of the last 10 | 30 |
| Small signs | 3 or more different signs that were each only Low, on different days within 14 days | 30 |
| Unusual day (model) | The day as a whole is more unusual than 97.5% of earlier days | 30 |

Points within 24 hours are added up, counting each rule once: under 30 is **Low**, 30 to 59
**Medium**, 60 or more **High**. Findings about the same person join one alert until 24 quiet
hours have passed.

"Usual" comes from the person's own last 30 working days. The first 10 days are for learning,
so rules that compare with usual stay quiet. Limits are in `server/rules.py`; after changing
them, restart the server and it checks all past events again.

### Speed

When new events arrive, only the days from the earliest new event onward are checked again. Earlier
days can't change, so they are kept in memory (`server/person.py`). The alerts are always the same as
when everything is checked, and `tests/test_person.py` tests that with late and shuffled events.

| Simulated data | Check with most people active | Most memory | Start |
|---|---|---|---|
| 20 people, 90 days | about 0.2 seconds | 280 MB | about 12 seconds |
| 50 people, one year | about 0.4 seconds | 530 MB | 1 to 1.5 minutes |

Checking everything still happens when the server starts. These are without the local AI, which needs its own memory.

### Attack chains

Some alerts show their signs as a chain, such as "wrong passwords, login on a new computer, sensitive
files opened". It is only a display: it never creates or changes an alert, and adds no points.

- The order is: wrong passwords, odd login, files opened, files packed, files taken out (USB or sent), computer silent. Steps can be missing.
- A chain needs at least two unusual signs from different steps, in that order and within 24 hours.
- Ordinary actions that fit in between are shown as "not unusual by itself" and don't count as a sign.
- The name is "possible stolen account", "possible data theft" or "possible snooping".
- Most alerts have no chain, because they have only one kind of sign. No chain doesn't mean it's safe.

On 8 simulated companies that weren't used to adjust it (seeds 1200 to 1207, only the rules and the
slow-theft check), it appeared for 8 of 8 stolen accounts and 7 of 8 night thefts, and on 3 of 180 alerts
about honest people. The limits are in `server/chains.py`.

### The risk trend

Shows whether someone's risk is rising, falling or steady. It is only a display: it never creates or
changes an alert.

- Each sign adds its points on the day it appears. They then halve every 7 days.
- The same sign counts once a day. A sign that goes on for days, such as slow theft, starts to fade when it stops.
- An alert you marked as a false alarm doesn't count, unless it gained points afterwards.
- "Rising" or "Falling" means a change of 10 points or more in 7 days.
- The number adds up over many days, so it isn't the same as an alert's points and has no High or Medium.

### The model

The rules look at one sign at a time. The model, an Isolation Forest, looks at 10 signs
together, so it can notice a day on which several things are only a little unusual. Each sign
says how far the day is from the person's *own* usual day. Doing less than usual never counts.

- For each week, it is trained only on the weeks before. It never sees the future.
- It needs about two weeks of comparable days before it starts.
- SHAP picks the signs that mattered most, and the alert names them.

To compare the rules, the model and everything together on 10 simulated companies, using only
the tuning days (takes a minute or two):

```powershell
venv\Scripts\python -m simulator score
```

Result on 10 companies that weren't used for tuning (`--first-seed 900`, 26 December 2026):

| Attack | Rules only | Model only | Everything |
|---|---|---|---|
| USB theft at night | 9 of 10 | 10 of 10 | 10 of 10 |
| Snooping in another department | 10 of 10 | 2 of 10 | 10 of 10 |
| Stolen account | 7 of 10 | 7 of 10 | 10 of 10 |
| Slow theft over weeks | 0 of 10 | 0 of 10 | 10 of 10 |
| Small uploads for weeks | 7 of 10 | 0 of 10 | 10 of 10 |
| One upload, no other sign | 9 of 10 | 0 of 10 | 10 of 10 |
| Theft twice a week | 0 of 10 | 0 of 10 | 6 of 10 |
| Small steps on different days | 2 of 10 | 1 of 10 | 5 of 10 |
| **All attacks** | **44 of 80** | **20 of 80** | **71 of 80** |
| False alarms per day | 0.25 | 0.04 | 0.35 |

These are the tuning days. The final test used other days, 20 other companies and two attacks that
were held back. Its result was lower: 125 of 160, or 78%. See the [report](REPORT.md).

`score --final` runs such a test, and `--fresh` adds two newer held-back attacks. Use it to check a finished version, never to adjust one.
Add `--lifelike` for companies with more unusual but honest work and the attacks made for them. `--packing` does the same, and
people also pack files. The column "before split check" shows the result without the sent in parts
check, and "before newest 6" also without packed copy, rarely worked day, quick opening, new program and copied in parts. `--weekends` is
like `--packing`, and people also send much on weekends. `--splits` is like `--weekends`, and
people also send much over several days. `--visits` is like `--splits`, and people also drop in briefly on weekends.
`--copying` is like `--visits`, and people also copy many ordinary files at once. `--syncing` is like
`--copying`, and people also send much to the company's own services on weekends.

### Compare with VORTEX

This runs VORTEX's own code and InsiderWatch on the same simulated companies. VORTEX's files are
only read. The simulator and InsiderWatch were made together, which gives InsiderWatch an
advantage. Add `--vortex-data` to use VORTEX's own data instead:

```powershell
venv\Scripts\python -m simulator.compare ..\Vortex
```

Result on 6 companies (`--companies 6 --first-seed 900`). The final test days are in the report:

| System | Attacks caught | False alarms per day |
|---|---|---|
| InsiderWatch | 41 of 48 | 0.35 |
| VORTEX, its normal 5% alert rate | 44 of 48 | 1.52 |
| VORTEX, limited to about as few false alarms (0.3%) | 15 of 48 | 0.31 |

### The explanations

Opening an alert shows a short explanation made from its reasons by a fixed template. If Ollama
is running, Llama 3.2 3B then writes its own version, which replaces the template a little later.
On an 8 GB PC without a graphics card that took about 5 to 15 seconds, and up to 30 the first time.

- The AI only rewrites. It never decides points or levels, or which alerts exist.
- Its text is refused if a number, time or computer isn't in the facts, if amounts are swapped with
  the usual ones, if something important is missing, or if it blames or guesses. After two refused
  tries, the template stays.
- The checks can't understand every sentence, so the reasons below the explanation are what counts.
- It isn't told who the alert is about, and never sees USB names or folder names that employees chose.
- It works only on alerts open on your screen, and its 2.3 GB of memory is free again after 2 minutes.
- Nothing leaves this PC. Addresses on other computers and Ollama's cloud models are refused.

| Setting | Default |
|---|---|
| `INSIDERWATCH_LLM` | `llama3.2:3b`. Use `off` to switch it off |
| `INSIDERWATCH_OLLAMA` | `http://127.0.0.1:11434` |

### The question box

On the **Ask** page you type a question in your own words. The local AI only decides **what kind of
question it is**. Code finds the employee and the dates, looks up the facts and writes the answer, so the
AI can't invent a number. The page shows how the question was understood and the facts behind the answer.

| You can ask about | Example |
|---|---|
| Alerts and their reasons | Why was EMP005 flagged? High alerts in Sales this month? Explain alert 12 |
| Risk | Who should I check first? Is EMP011 getting riskier? |
| One person's activity | What did EMP003 do yesterday? |
| Who did something | Who used USB last week? Also sent data, opened files, wrong passwords, strange hours, other computers |
| What is usual | When does EMP004 normally work? |
| Computers | Are all computers reporting? |

- Dates can be written like today, last week, last 3 days, on Friday, 20 December or from 3 to 10 December.
- Anything else is turned down, including orders ("block EMP005"), two employees at once, "not" and "except",
  times of day and limits such as "more than 5 GB". No answer is better than one that ignores half the question.
- Each question stands alone. It can't remember the one before.
- The AI sees "this employee" instead of the ID, and never sees the answer. Questions aren't stored.
- Without Ollama, simple keywords are used. They understand fewer wordings.

Test how well it understands (`--final` uses the other list, `--keywords` leaves the AI out):

```powershell
venv\Scripts\python -m simulator.ask_score
```

### The employees

| IDs | Department |
|---|---|
| EMP001 to EMP005 | Development |
| EMP006 to EMP008 | HR |
| EMP009 to EMP012 | Finance |
| EMP013 to EMP017 | Sales |
| EMP018 to EMP020 | IT (EMP019 works nights) |

### The answer key

`sim_data/` holds the computers' keys, `answer_key.json` (history) and
`answer_key_live.json` (buttons). It says which events were attacks and is used only for
scoring. The server and the detection must never read it.

| Days | Used for | Attacks |
|---|---|---|
| 1 to 45 | Learning normal behavior | None |
| 46 to 65 | Adjusting rules | 4 known types |
| 66 to 90 | Final test | 4 known types, plus 2 held-back types twice each |

Each period also has 5 harmless situations that may look suspicious.

`score` adds quiet insiders and 4 practice attacks to the tuning days: USB theft twice a week, small uploads for
weeks, one upload with no other sign, and a careful insider who does one odd thing at a time. They
are never part of `history`.

## Run the tests

```powershell
venv\Scripts\python -m pytest
```

The dashboard has a few tests of its own, for the search and the **Next alert** button:

```powershell
cd dashboard
npm test
cd ..
```

## Event types

| Type | Details |
|---|---|
| `login`, `login_failed`, `logout` | none |
| `file_opened` | `path`, `sensitive` (true/false) |
| `usb_connected` | `device_id`, `device_name` |
| `usb_copy` | `device_id`, `path`, `size_bytes`, optional `sensitive` (true/false) |
| `program_started` | `program` |
| `network_usage` | `bytes_sent`, optional `outside_bytes` (the part sent to sites that aren't the company's) |

Every event also needs `event_id`, `computer`, `user`, `time` (with a time zone) and `type`.
Any other field is refused, so private data can't be stored by accident. Website names are never
stored, only how much left the company. Without the optional details, the checks use the total
amount sent and the number of copy days instead.

## Limits

- A copy of fewer than 13 files to their own USB drive, with few sensitive ones, is usually missed. Someone who brings many
  ordinary files to an event or a customer looks the same as a theft, so those give false alarms.
- A first Saturday or a new program alone isn't reported. It counts only if files or data left too, because honest people do both.
- A packing program is recognised by its file name, so a renamed one isn't noticed. Neither is the packing built into Windows.
- An upload split over several days is missed if it goes through a company service, or if each part is small.
- The rarely worked day check needs a login that day, and doesn't know about holidays or leave. It says nothing about
  someone's first 3 weeks, or about people who often work on weekends. A visit's speed is
  checked only once they have logged out.
- The slow checks need a clear change. Someone who already copies to USB often, copies about
  once or twice a week, or uploads only a little compared with their usual amount can still escape.
- A large upload through one of the company's own services, with no other sign, is only a Low alert.
- Someone who shows only one or two small signs in two weeks stays Low.
- In the simulator, 1 thief in 5 uploads through a company service. That share is a guess.
- Unusual doesn't mean guilty. An approved backup looks like theft to the model too.
- The rules trust the user name a computer sends. Someone controlling a registered computer
  could send false events about another person.
- The simulated people are invented. Results on them don't prove the same results in a real company. On the CERT dataset the
  first result was much lower.
- Only this PC can connect. HTTPS must be added before other computers send data.
- Events are stored in `data/insiderwatch.db`, which is not encrypted.
