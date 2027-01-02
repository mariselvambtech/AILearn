# How to Run the WebAI Automation Project

To run the WebAI Automation project successfully, you need to run **three separate servers** simultaneously, plus the **client script**. You will need a total of four terminal windows.

> 🖥️ **No-terminal alternative (Dashboard):** Instead of running client scripts from a terminal, you can start the **Web UI Dashboard** (see Section 5 below) and drive run/import/monitor flows entirely from your browser at `http://localhost:8080`.

---

## 1. Start the API Server (Terminal 1)
This server handles the database, REST API endpoints, and execution logging.

1. Open Terminal 1
2. Navigate to the `webai_api_server` directory:
   ```bash
   cd webai_api_server
   ```
3. Activate the virtual environment:
   ```bash
   .\venv\Scripts\Activate.ps1
   # or on Command Prompt / Bash:
   # venv\Scripts\activate
   ```
4. Start the server:
   ```bash
   python run.py
   ```
   *(Note: This runs on **Port 8000**)*

---

## 2. Start the AI Server (Terminal 2)
This server handles the WebSockets and AI communication/logic for guided automations.

1. Open Terminal 2
2. Navigate to the `webai_local_server` directory:
   ```bash
   cd webai_local_server
   ```
3. Activate the virtual environment:
   ```bash
   .\.venv\Scripts\Activate.ps1
   # or on Command Prompt / Bash:
   # .venv\Scripts\activate
   ```
4. Start the server:
   ```bash
   python -m webai_local_server.local_webai_server_guided
   ```
   *(Note: This runs on **Port 8765**)*

---

## 3. Start the Ollama Server (Terminal 3)
This runs the local LLM used by the AI server.

1. Open Terminal 3
2. Start the Ollama server:
   ```bash
   ollama serve
   ```
   *(Note: This runs on **Port 11434**. If you get a "bind: Only one usage of each socket address" error, it means Ollama is already running in the background and you can skip this step!)*

---

## 4. Run the Client Script (Terminal 4)
Once all three servers are running, you can run the actual automation client scripts.

1. Open Terminal 4
2. Navigate to the `webai_playwright_python` directory:
   ```bash
   cd webai_playwright_python
   ```
3. Activate the virtual environment:
   ```bash
   .\.venv\Scripts\Activate.ps1
   # or on Command Prompt / Bash:
   # .venv\Scripts\activate
   ```
4. Run your desired script. For example, to run an automation from the database:
   ```bash
   python run_from_database.py
   ```

### Available Client Scripts:
- `record_then_run.py`: Opens an interactive browser to record steps, saves them locally, and prompts to automatically upload/import the recording into the SQL Database.
- `import_to_database.py`: Imports a previously recorded `recorded_steps.json` into the API Server and MSSQL Database.
- `run_from_database.py`: Fetches and runs a previously recorded automation from the database using its Automation ID.
- `run_from_task_txt_guided.py`: Runs a guided AI automation based on a natural language task description.

### Running Event Bus & Plugin Tests:
To verify the WebRecorder Event Bus pub/sub architecture and DataExtractionPlugin isolation:
```bash
python test_event_bus_core.py
# or using pytest:
pytest test_event_bus_core.py
```

---

## 5. (Optional) Start the Web UI Dashboard (Terminal 5)
The dashboard replaces the terminal for run/import/monitor flows — a browser-based front end for `run_from_database.py` and `import_to_database.py`.

1. Open Terminal 5
2. Navigate to the `webai_local_server` directory:
   ```bash
   cd webai_local_server
   ```
3. Activate the virtual environment:
   ```bash
   .\.venv\Scripts\Activate.ps1
   # or on Command Prompt / Bash:
   # .venv\Scripts\activate
   ```
4. Start the dashboard server:
   ```bash
   python -m webai_dashboard.dashboard_server
   ```
   *(Note: This runs on **Port 8080**. Open `http://localhost:8080` in your browser, log in with your API username/password, and you can run automations, import `recorded_steps.json` files, watch execution status live, and view logs — no terminal needed for those flows.)*
> The dashboard still requires the **API Server (8000)** and **AI Server (8765)** to be running. Ollama (11434) is only needed for freeform (non-recorded) tasks.


## 6. (Optional) Graphify update and mermaid diagram update
1. Update the AST Knowledge Graph
In this project workspace, graphify is installed in the webai_playwright_python virtual environment. Run:

powershell
.\webai_playwright_python\.venv\Scripts\graphify.exe update .
(Alternatively, if you activate that virtual environment first, you can run graphify update . directly):

powershell
.\webai_playwright_python\.venv\Scripts\Activate.ps1
graphify update .
2. Regenerate Mermaid Diagrams
Right after updating the graph, run the companion script to update the Mermaid diagram (

MERMAID_GRAPH.md
) and the interactive HTML viewer (

mermaid_viewer.html
):

powershell
python scripts/graphify_to_mermaid.py
Combined One-Liner (PowerShell)
powershell
.\webai_playwright_python\.venv\Scripts\graphify.exe update . ; python scripts/graphify_to_mermaid.py



$env:TOKEN="local_dummy_token"
$env:WEBSOCKET_PROTOCOL="ws"
$env:WEBSOCKET_HOST="localhost:8765"


## 7. Run a Pure Autonomous Freeform TaskNote: 

Guided mode (replaying pre-recorded steps with existing locators) intentionally bypasses the LLM. To test the visual LLM, run the blank-slate autonomous runner (run_autonomous.py), which captures live page screenshots and sends them to the model.   

1. Set your task prompt in webai_playwright_python/generated_task.txt (or create one):PlaintextOpen https://en.wikipedia.org and search for "Artificial Intelligence"

2. In Terminal , run the autonomous client:PowerShell cd webai_playwright_python
.\.venv\Scripts\Activate.ps1
python run_autonomous.py


To make your local machine appear in the Target dropdown on webai-dashboard-brain-ugx5v2g5dq-el.a.run.app (instead of only Cloud Run (Built-in) — Linux Container), run the remote worker agent from your repository root:

cd D:\AI\AILearn\WEBAI_AUTOMATION
.\webai_playwright_python\.venv\Scripts\Activate.ps1
python worker\webai_worker.py