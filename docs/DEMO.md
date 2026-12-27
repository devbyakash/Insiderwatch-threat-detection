# Demo script

About 9 minutes. It uses a copy of your data, so you can repeat it and nothing real changes.

## Before the audience arrives

Open two PowerShell windows. In **both**, run:

```powershell
cd InsiderWatch
$env:INSIDERWATCH_DB = "data\demo.db"
$env:INSIDERWATCH_SIM_DIR = "sim_data_demo"
```

In the **first** window, make a fresh copy and start the server:

```powershell
Copy-Item data\insiderwatch_new.db data\demo.db -Force
Copy-Item sim_data_new\* (New-Item -ItemType Directory -Force sim_data_demo) -Force
venv\Scripts\python -m server
```

In the **second** window, start the simulator at a pretend 3 PM:

```powershell
venv\Scripts\python -m simulator live --start-at 15:00
```

Then:

1. Open http://127.0.0.1:8100 (dashboard) and log in with your usual password.
2. Open http://127.0.0.1:8101 (simulator) in another tab.
3. Wait a minute, until the simulator says computers are in use and nothing is waiting.
4. Open any alert once and wait for "Written by the AI". The first explanation is the slowest.

To repeat the demo, stop both windows with Ctrl+C and do this again.

## The demo

### 1. The idea (1 minute)

**Show:** Overview.

**Say:** "Computers send their activity here. The system learns what's normal for each person and
warns when something isn't. This company is simulated: 20 employees and 90 days."

### 2. Not everything is an attack (1 minute)

**Do:** Simulator, choose **EMP014**, press **Forgotten password**. On the dashboard, open Alerts
and set Level to **All levels** and Order to **Newest first**.

**Expect:** within about 30 seconds, a Low alert with 25 points.

**Say:** "Ten wrong passwords alone are only a small sign, so it stays Low."

### 3. A stolen account (2 minutes)

**Do:** Choose **EMP007**, press **Stolen account**. Open the new alert.

**Expect:** it starts Low and reaches High within about 30 seconds, usually with 75 points: wrong
passwords, a different computer and an unusual day. With few wrong passwords it can be Medium.

**Say:** "Signs add up. One is weak, three together are serious. The text on top is a summary, and the
reasons below are the evidence. The attack chain shows the order: wrong passwords, a login on another
computer, then sensitive files." With few wrong passwords there may be no chain. Press **It's real**.

### 4. A slow theft nobody would notice (2 minutes)

**Do:** Choose **EMP016**. Under **Build your own**, choose the example **Slow theft, twice a week**
and press Start.

**Expect:** a Medium alert within a few seconds, "Copying to USB more and more often".

**Say:** "Four files a day is nothing. Twice a week for a month is a pattern. No instant rule sees this."

### 5. What we learned from the test (2 minutes)

**Do:** Choose **EMP015**, press **Quiet insider**.

**Expect:** a Medium or High alert within about 30 seconds, "Far more copied to USB than usual".

**Say:** "Normal hour, usual drive, but far too many files. In our final test the system missed most of
these. We found out why, added one check, and tested again on companies it had never seen."

**Do:** Choose **EMP017**. Under **Build your own**, choose **Empty**, then set USB drive to their own,
10 files copied and 20% sensitive. Press Start and wait a minute.

**Expect:** no Medium or High alert.

**Say:** "It isn't perfect. A smaller copy with few sensitive files still gets through. Lower limits would
catch it, but would also flag more honest people."

### 6. The results (1 minute)

**Say:** "The final test caught 125 of 160 attacks, or 78%. With the new check, 155 of 160 on 20 new
companies, with about one false alarm every three days. On 10 of those, an older project caught 74 of 80 and
ours 78, and the older one gave almost 5 times as many false alarms. Later we added harder attacks and
four more checks. On 20 new companies they raised the result from 280 to 308 of 360. A later check, for packed files, raised packed thefts from 41 to 76 of 80, and a better weekend check raised weekend uploads from 52 to 71 of 80. A check for split uploads raised those from 60 to 73 of 80, a better check of short weekend visits raised those from 55 to 77 of 80, and a lower limit for USB copies raised thefts of unmarked files from 59 to 76 of 80. The last test caught 581 of 600 attacks. But on the CERT dataset, which other people made, it first caught only 42 of 70 insiders, and the older project 62. So we made it less strict, using half of that data. On the other half it caught all 38, with about one false alarm every 3 days. The older project caught 36, with about one every day. Real people are less regular, so we expect less than that in a real company."

## Questions you may get

| Question | Answer |
|---|---|
| Does the AI decide who is guilty? | No. Rules and a model give points. The AI only rewrites the reasons and sorts questions, and a person decides |
| What does the AI do in the question box? | It only works out what kind of question it is. The facts and the answer come from the database |
| Does data leave the PC? | No. The AI also runs on this PC |
| What if the AI is wrong? | Its numbers are checked. If a check fails, the fixed text is shown |
| Is this real data? | No, it's simulated. It was also tested on the CERT dataset, which others made: 92 of 99 insiders caught in release 5.2. But not in a real company |
| Can the system see the answers? | No. The answer key is in the simulator's folder, which the server never reads |

## On a weekend

`--start-at` makes today a working day, but the server still sees a Saturday or Sunday. Someone who copies
files or sends much then can also get "Files taken on a day they rarely work". The points above are surest on a weekday.

## If something goes wrong

| Problem | Do this |
|---|---|
| Simulator says the server can't be reached | Start the server. Waiting events are sent by themselves |
| A button is grey | That story doesn't fit this employee. Choose the one named above |
| No AI text | Continue. The template says the same thing |
| "No password has been set" | In the first window: `venv\Scripts\python -m server.manage password` |
