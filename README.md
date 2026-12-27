# InsiderWatch

**Insider threat detection that runs on one PC**

InsiderWatch collects activity from several computers, finds behaviour that is unusual for each person, and explains it to an admin in plain words.
Everything stays on the admin's PC, including the AI.

It is a learning project. A simulator plays the employees, so no real people are involved.

## Features

- **Detection:** instant rules, checks over several days, and a model that compares each day with the person's own past
- **Alerts:** related signs are joined into one alert with points: Low, Medium or High
- **Attack chains:** shows the steps of a possible theft or stolen account in order
- **Dashboard:** a security control room with alerts, users, risk trends and computers
- **Plain explanations:** a small AI on the PC words each alert, and its numbers are checked
- **Question box:** ask things like "Why was EMP005 flagged?"
- **Simulator:** 20 pretend employees, attack buttons, and a form to build your own attack

## How it works

1. Each computer sends its events to the server with its own key: logins, files, USB drives, programs and data sent.
2. The server learns what is usual for each person.
3. New events are checked every second, and unusual ones become alerts.
4. The admin checks each alert and answers: real or false alarm.

The AI never decides what is an alert. It only words the facts, and everything else works without it.

## Results

| Tested on | Attacks or insiders caught | False alarms a day, for 20 people |
|---|---|---|
| Own simulator, first final test | 125 of 160 (78%) | 0.36 |
| Own simulator, after improvements, on new companies | 581 of 600 (97%) | 0.59 |
| CERT 5.2, a public dataset made by others | 92 of 99 (93%) | 0.45 |

All of this is simulated data. Real people are less regular, so expect lower numbers. The [report](docs/REPORT.md) has every test and weakness.

## Get started

You need Python 3.12+ and Node.js 20.19+. The commands are for Windows PowerShell, in the project folder.

**1. Install**

```powershell
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
cd dashboard
npm install
npm run build
cd ..
```

**2. Choose the admin password**

```powershell
venv\Scripts\python -m server.manage password
```

**3. Start the server**, then open http://127.0.0.1:8100

```powershell
venv\Scripts\python -m server
```

**4. Start the simulator** in a second terminal, then open http://127.0.0.1:8101

```powershell
venv\Scripts\python -m simulator history
venv\Scripts\python -m simulator live --start-at 15:00
```

Choose an employee, click an attack, and watch the alert appear in the dashboard.

**5. AI explanations (optional)**

Install [Ollama](https://ollama.com), then run `ollama pull llama3.2:3b` (about 2 GB). A PC with 8 GB of memory is enough.

## More

- [Full guide](docs/GUIDE.md): every rule, setting and command
- [Report](docs/REPORT.md): all test results
- [Demo script](docs/DEMO.md): what to show in 9 minutes

## Built with

Python, FastAPI, SQLite, scikit-learn, SHAP, React and Ollama

## Limits

- It has only been tested with simulated activity. There is no program yet that collects events from real computers.
- The server listens only on its own PC. Don't put it on the internet as it is.
- An alert is a reason to ask, not proof.
