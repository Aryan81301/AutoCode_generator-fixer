# Loopwright — Comprehensive Product & Codebase Guide

Welcome to the detailed product and codebase documentation for **Loopwright**!

This document explains what **Loopwright** is, how it works, its system architecture, and provides a clear, simple English explanation for **every single file** in this project repository.

---

## 🌟 1. What is Loopwright? (High-Level Overview)

When AI models write computer code, they often make small mistakes like missing parentheses, syntax errors, or incorrect logic. Usually, a human developer has to find the error, copy it, and paste it back into the AI chat window to get a fixed version.

**Loopwright is an automated, self-correcting AI code generation agent.**

Instead of returning code directly to you, Loopwright runs the generated code through an **automatic self-correction loop**:
1. **Generator Node (AI Writer)**: Generates initial code based on your prompt.
2. **Syntax Checker Node (Fast Filter)**: Instantly checks if the code has syntax errors (like broken brackets or grammar errors) without spending money on AI API calls.
3. **Evaluator Node (AI Judge)**: If syntax is valid, an AI judge evaluates if the code actually satisfies all requirements.
4. **Self-Correction Loop**: If errors are found, feedback is sent back to the AI Writer to try again, repeating until the code passes or hits a safe maximum retry limit.

```
                     ┌──────────────────────────────┐
                     │   User Input Prompt          │
                     └──────────────┬───────────────┘
                                    │
                                    ▼
                         ┌─────────────────────┐
                         │   1. GENERATOR      │ ◄─────────────────────────┐
                         │   (AI Code Writer)  │                           │
                         └──────────┬──────────┘                           │
                                    │                                      │
                                    ▼                                      │
                         ┌─────────────────────┐                           │
                         │  2. SYNTAX CHECKER  │                           │
                         │  (Zero-cost Parser) │                           │
                         └──────────┬──────────┘                           │
                                    │                                      │
                  ┌─────────────────┴─────────────────┐                    │
                  │ Syntax Invalid                    │ Syntax Valid       │
                  ▼                                   ▼                    │
      Append error feedback              ┌─────────────────────────┐       │
      Increment attempt count            │  3. EVALUATOR           │       │
      Check retry limit                  │  (AI Code Judge)        │       │
         │                               └────────────┬────────────┘       │
         ├────────────────────────────────────────────┼────────────────────┘
         │ (Retries remaining)                        │ FAIL (feedback appended)
         │                                            ▼
         │                               ┌─────────────────────────┐
         └──────────────────────────────►│ 4. FINAL VERDICT        │
           (Retry ceiling reached)       │  PASS or BEST_EFFORT    │
                                         └─────────────────────────┘
```

---

## 🔑 2. Key Architecture Concepts Simplified

Before looking at individual files, here are the three core design features that make Loopwright fast, reliable, and cost-effective:

1. **Zero-Cost Syntax Checking**: Before running an expensive AI call to review code, Loopwright uses Python's built-in syntax checker (`ast.parse`). If code has syntax errors, it fixes them instantly without wasting AI tokens.
2. **Bounded Feedback Window (`[-FEEDBACK_WINDOW:]`)**: When retrying code, sending the entire conversation history makes API costs explode. Loopwright keeps all history in memory but only sends the latest 2 feedback messages to the AI model. This keeps token costs flat across multiple retries.
3. **Append-Only History Reducer (`_append_feedback`)**: The system memory never deletes past feedback. A custom function appends new error notes to the end of the history list, ensuring complete tracking in the database.

---

## 📁 3. Detailed File-by-File Explanation

Below is the complete breakdown of every file in the codebase, organized by directory.

---

### 📦 Workspace Root Files

#### 1. [pyrightconfig.json](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/pyrightconfig.json)
* **What it does**: Configuration file for Pyright, a static type checker for Python.
* **Explanation in simple terms**: Tells the editor which Python version and environment rules to use when checking for typing errors across the workspace.

#### 2. [run_command.md](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/run_command.md)
* **What it does**: Handy shortcut reference file.
* **Explanation in simple terms**: Contains the exact terminal command line to launch the Streamlit graphical web application (`streamlit run src/ui/app.py`).

---

### 📂 Loopwright Root Files (`loopwright/`)

#### 3. [loopwright/.env](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/.env)
* **What it does**: Local environment secret settings.
* **Explanation in simple terms**: Stores private configuration parameters such as your NVIDIA/OpenAI API key, chosen model names, database location, and maximum retry limits.

#### 4. [loopwright/.env.example](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/.env.example)
* **What it does**: Configuration template.
* **Explanation in simple terms**: A template file that shows developers all available settings and default values so they can copy it to `.env` and fill in their credentials.

#### 5. [loopwright/.gitignore](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/.gitignore)
* **What it does**: Git exclusion list.
* **Explanation in simple terms**: Prevents sensitive or temporary files (like `.env` API keys, virtual environment folders `.venv`, compiled Python caches, and SQLite database files) from being uploaded to Git.

#### 6. [loopwright/README.md](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/README.md)
* **What it does**: Primary project documentation.
* **Explanation in simple terms**: The main manual for the repository. Explains how to install requirements, run the CLI agent, launch the Streamlit Flight Recorder dashboard, and understand the workflow diagrams.

#### 7. [loopwright/alembic.ini](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/alembic.ini)
* **What it does**: Alembic database migration configuration.
* **Explanation in simple terms**: Controls how database structure updates (migrations) are generated and applied to the SQLite database over time.

#### 8. [loopwright/pyrightconfig.json](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/pyrightconfig.json)
* **What it does**: Inner Pyright configuration.
* **Explanation in simple terms**: Configures static type checking specifically for the Python files inside the `loopwright/` folder.

#### 9. [loopwright/pytest.ini](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/pytest.ini)
* **What it does**: Pytest runner configuration.
* **Explanation in simple terms**: Sets options for running automated unit tests, such as adding the `src` directory to Python's search path so test imports work smoothly.

#### 10. [loopwright/requirements.txt](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/requirements.txt)
* **What it does**: Dependency list.
* **Explanation in simple terms**: Lists all external Python software packages needed to run Loopwright (including `langgraph`, `streamlit`, `sqlalchemy`, `pydantic-settings`, `tiktoken`, and `openai`).

---

### 📑 Documentation (`loopwright/docs/`)

#### 11. [loopwright/docs/multi_language_design.md](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/docs/multi_language_design.md)
* **What it does**: Multi-language feature specification.
* **Explanation in simple terms**: Explains the technical design for expanding syntax validation beyond Python to support JSON (`json.loads`) and JavaScript bracket/string parsing.

---

### ⚙️ Core Source Code (`loopwright/src/`)

#### 12. [loopwright/src/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/__init__.py)
* **What it does**: Package initialization marker.
* **Explanation in simple terms**: Tells Python that the `src` directory is a code package that can be imported by other files.

#### 13. [loopwright/src/config.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/config.py)
* **What it does**: Central settings validator using `pydantic-settings`.
* **Explanation in simple terms**: Reads configuration from `.env` at app startup and checks that API keys, retry limits, and database paths are present and valid. If anything is wrong, it stops immediately with a helpful error message instead of failing later during execution.

#### 14. [loopwright/src/main.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/main.py)
* **What it does**: Command Line Interface (CLI) application.
* **Explanation in simple terms**: The main terminal entry point. Allows users to type a prompt in the command line (e.g. `python -m src.main "Write a Fibonacci function"`), watch the step-by-step progress with colored terminal output, and save the result to the database.

---

### 🗄️ Database Layer (`loopwright/src/db/`)

#### 15. [loopwright/src/db/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/db/__init__.py)
* **What it does**: DB package marker.
* **Explanation in simple terms**: Marks `src/db` as an importable module.

#### 16. [loopwright/src/db/models.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/db/models.py)
* **What it does**: SQLAlchemy database schema definitions (`Run` and `Attempt`).
* **Explanation in simple terms**: Defines the database tables:
  * `Run`: Represents an entire prompt execution, storing the overall status (`PASS` or `BEST_EFFORT`), prompt text, and final code.
  * `Attempt`: Represents a single iteration within a run, storing generated code, syntax check results, evaluator feedback, and token counts.

#### 17. [loopwright/src/db/session.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/db/session.py)
* **What it does**: Database connection and session manager.
* **Explanation in simple terms**: Connects to the SQLite database, enables foreign keys and WAL (Write-Ahead Logging) mode for reliability, and provides a context manager (`get_session()`) for safe database reads and writes.

#### 18. [loopwright/src/db/migrations/README](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/db/migrations/README)
* **What it does**: Migration usage notes.
* **Explanation in simple terms**: Short guide explaining how Alembic manages database schema changes.

#### 19. [loopwright/src/db/migrations/env.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/db/migrations/env.py)
* **What it does**: Alembic execution environment script.
* **Explanation in simple terms**: Connects Alembic migration commands to the SQLAlchemy models defined in `models.py`.

#### 20. [loopwright/src/db/migrations/script.py.mako](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/db/migrations/script.py.mako)
* **What it does**: Migration script template.
* **Explanation in simple terms**: A template file used by Alembic to generate new database migration files when model schemas are modified.

#### 21. [loopwright/src/db/migrations/versions/3afe32dceef2_initial_schema.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/db/migrations/versions/3afe32dceef2_initial_schema.py)
* **What it does**: Initial database creation script.
* **Explanation in simple terms**: Contains the SQL commands to create the initial `runs` and `attempts` tables in SQLite.

---

### 🔄 Agent Workflow Graph (`loopwright/src/graph/`)

#### 22. [loopwright/src/graph/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/graph/__init__.py)
* **What it does**: Graph package marker.
* **Explanation in simple terms**: Marks `src/graph` as a Python module.

#### 23. [loopwright/src/graph/state.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/graph/state.py)
* **What it does**: Agent state dictionary (`GraphState`) & custom reducer.
* **Explanation in simple terms**: Defines the memory structure shared across all agent steps. Crucially, it includes `_append_feedback`, a function that ensures error feedback is always added to history without deleting prior notes.

#### 24. [loopwright/src/graph/edges.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/graph/edges.py)
* **What it does**: Conditional routing logic.
* **Explanation in simple terms**: Functions that act as traffic controllers in the workflow:
  * `route_after_syntax_check`: Sends valid code to the Evaluator, or invalid code back to the Generator (if retry attempts remain).
  * `route_after_evaluator`: Ends the workflow if code passes evaluation, or routes back to the Generator if code fails.

#### 25. [loopwright/src/graph/build_graph.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/graph/build_graph.py)
* **What it does**: Assembles and compiles the LangGraph state machine.
* **Explanation in simple terms**: Connects all nodes (Generator, Syntax Checker, Evaluator) and edges into an executable workflow graph ready to run.

---

### 🧩 Graph Nodes (`loopwright/src/graph/nodes/`)

#### 26. [loopwright/src/graph/nodes/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/graph/nodes/__init__.py)
* **What it does**: Nodes package marker.
* **Explanation in simple terms**: Marks `src/graph/nodes` as a Python module.

#### 27. [loopwright/src/graph/nodes/generator.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/graph/nodes/generator.py)
* **What it does**: Generator node (AI Code Writer).
* **Explanation in simple terms**: Takes the original prompt plus the last 2 feedback items (`full_history[-FEEDBACK_WINDOW:]`), calls the AI model to generate updated code, and cleans up any accidental markdown code fences.

#### 28. [loopwright/src/graph/nodes/syntax_checker.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/graph/nodes/syntax_checker.py)
* **What it does**: Deterministic syntax checker node.
* **Explanation in simple terms**: Parses the generated code using deterministic tools (Python `ast.parse`, `json.loads`, or a JS bracket scanner) without calling an LLM. If syntax is invalid, it appends the syntax error to feedback and increments retry count.

#### 29. [loopwright/src/graph/nodes/evaluator.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/graph/nodes/evaluator.py)
* **What it does**: Evaluator node (AI Code Judge).
* **Explanation in simple terms**: Sends syntactically valid code to an AI model to evaluate whether it correctly solves the prompt requirements. Returns a strict JSON verdict (`PASS` or `FAIL` with actionable feedback).

---

### 🤖 LLM Client & Prompting (`loopwright/src/llm/`)

#### 30. [loopwright/src/llm/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/llm/__init__.py)
* **What it does**: LLM package marker.
* **Explanation in simple terms**: Marks `src/llm` as an importable module.

#### 31. [loopwright/src/llm/client.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/llm/client.py)
* **What it does**: Provider-agnostic API client wrapper.
* **Explanation in simple terms**: Connects to OpenAI or NVIDIA API endpoints seamlessly based on your `.env` setting, executing chat completion calls and returning response content with token usage details.

#### 32. [loopwright/src/llm/prompts.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/llm/prompts.py)
* **What it does**: Centralized prompt templates.
* **Explanation in simple terms**: Stores system and user prompt instructions for both the Code Generator and the Code Evaluator, ensuring clean and consistent instructions are sent to the AI.

#### 33. [loopwright/src/llm/token_counter.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/llm/token_counter.py)
* **What it does**: Token estimator and reconciliation tool.
* **Explanation in simple terms**: Uses `tiktoken` to estimate how many tokens a prompt will use before making an API call, then reconciles the estimate with actual token usage reported by the API.

---

### 📊 Logging & Persistence (`loopwright/src/logging/`)

#### 34. [loopwright/src/logging/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/logging/__init__.py)
* **What it does**: Logging package marker.
* **Explanation in simple terms**: Marks `src/logging` as a module.

#### 35. [loopwright/src/logging/run_logger.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/logging/run_logger.py)
* **What it does**: Persistence manager for database runs and attempts.
* **Explanation in simple terms**: Functions that record each run, write every attempt detail into SQLite, finalize final run statuses, and power the "Explain this run with AI" feature (`explain_run_with_llm`).

---

### 💻 User Interface (`loopwright/src/ui/`)

#### 36. [loopwright/src/ui/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/ui/__init__.py)
* **What it does**: UI package marker.
* **Explanation in simple terms**: Marks `src/ui` as a module.

#### 37. [loopwright/src/ui/app.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/ui/app.py)
* **What it does**: Interactive Streamlit Flight Recorder web application.
* **Explanation in simple terms**: The main web app interface. Features 3 tabs:
  1. **Run Agent**: Live visualization of prompt execution, attempt ledgers, code inspector, and AI follow-up questions.
  2. **History & Inspector**: Database browser with JSON and CSV export buttons.
  3. **System Info**: Architecture specifications and multi-language controls.

#### 38. [loopwright/src/ui/styles.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/src/ui/styles.py)
* **What it does**: UI design system & CSS stylesheet.
* **Explanation in simple terms**: Injects dark-mode styles, custom font typography (Inter & JetBrains Mono), verdict banners, status pills, and sleek instrument panel styling into the Streamlit web dashboard.

---

### 🧪 Test & Audit Scripts (`loopwright/scripts/`)

#### 39. [loopwright/scripts/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/scripts/__init__.py)
* **What it does**: Scripts package marker.
* **Explanation in simple terms**: Marks `scripts` as a Python module.

#### 40. [loopwright/scripts/run_reliability_test.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/scripts/run_reliability_test.py)
* **What it does**: Consistency and reliability tester.
* **Explanation in simple terms**: Runs 5 identical trials of a tricky programming prompt to evaluate agent stability, pass rates, and output variance, saving results to `logs/reliability_runs.json`.

#### 41. [loopwright/scripts/run_token_audit.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/scripts/run_token_audit.py)
* **What it does**: Token accounting audit harness.
* **Explanation in simple terms**: Forces a 3-attempt execution loop using mock feedback to measure token consumption across retries, proving that token cost stays flat thanks to the `[-FEEDBACK_WINDOW:]` filter.

---

### 🧪 Automated Test Suite (`loopwright/tests/`)

#### 42. [loopwright/tests/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/tests/__init__.py)
* **What it does**: Tests package marker.
* **Explanation in simple terms**: Marks `tests` as a Python module.

#### 43. [loopwright/tests/test_feedback_filtering.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/tests/test_feedback_filtering.py)
* **What it does**: Unit tests for feedback slicing.
* **Explanation in simple terms**: Verifies that the Generator node sends at most `FEEDBACK_WINDOW` items to the AI model and ensures no third-party message-trimming libraries were imported.

#### 44. [loopwright/tests/test_graph_flow.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/tests/test_graph_flow.py)
* **What it does**: Full workflow integration tests.
* **Explanation in simple terms**: Simulates complete graph runs using mocked AI responses to test PASS, FAIL, syntax errors, and retry limits without spending money on real API calls.

#### 45. [loopwright/tests/test_state_reducer.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/tests/test_state_reducer.py)
* **What it does**: Unit tests for memory reducer.
* **Explanation in simple terms**: Confirms that `_append_feedback` correctly appends new feedback items without losing or overwriting existing history items.

#### 46. [loopwright/tests/test_syntax_checker.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/tests/test_syntax_checker.py)
* **What it does**: Syntax validator unit tests.
* **Explanation in simple terms**: Tests deterministic syntax checking across Python syntax errors, JSON formatting errors, and JavaScript unclosed bracket errors.

#### 47. [loopwright/tests/test_ui_and_multilang.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/tests/test_ui_and_multilang.py)
* **What it does**: UI and multi-language tests.
* **Explanation in simple terms**: Tests language parameter handling and verifies that UI components initialize properly.

---

### 📂 Outer UI Package & Data Storage (`loopwright/ui/` & `loopwright/data/`)

#### 48. [loopwright/ui/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/ui/__init__.py)
* **What it does**: Outer UI package marker.
* **Explanation in simple terms**: Marks the top-level `ui` directory as a package.

#### 49. [loopwright/ui/components/__init__.py](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/ui/components/__init__.py)
* **What it does**: UI components package marker.
* **Explanation in simple terms**: Marks `ui/components` as a package for future reusable widget modules.

#### 50. [loopwright/data/.gitkeep](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/data/.gitkeep)
* **What it does**: Directory placeholder.
* **Explanation in simple terms**: An empty file ensuring that Git tracks the `data/` folder even when local database files are gitignored.

#### 51. [loopwright/data/loopwright.db](file:///c:/Users/aryan/Videos/2i_auto_correcting_agent/loopwright/data/loopwright.db)
* **What it does**: SQLite Database file.
* **Explanation in simple terms**: The local database file where all execution runs, code attempts, token counts, and feedback history are stored.

---

## 💡 4. Real-World Analogy

Imagine a student submitting an essay to a university:
* **The Student (Generator Node)** writes the first draft of the essay.
* **The Automated Grammar Checker (Syntax Checker Node)** quickly scans the essay for spelling mistakes or missing punctuation. If it finds broken grammar, it immediately sends it back to the student to fix (without wasting the professor's time).
* **The Professor (Evaluator Node)** reads the essay only after grammar passes, grading whether the content answers the assignment topic. If not, the professor writes specific feedback.
* **The Student (Generator Node)** reviews the professor's feedback and rewrites the essay until it gets an `A` grade (`PASS`) or reaches the maximum submission count (`BEST_EFFORT`).
* **The Student's Portfolio (Database & Flight Recorder UI)** records every submission draft, grade, and feedback note for future review!

---

## 🚀 Quick Execution Summary

To run Loopwright yourself:

1. **Terminal Command Line (CLI)**:
   ```bash
   cd loopwright
   python -m src.main "Write a python function to compute prime numbers up to n"
   ```

2. **Web Flight Recorder Dashboard (Streamlit UI)**:
   ```bash
   cd loopwright
   streamlit run src/ui/app.py
   ```

3. **Run Unit Tests**:
   ```bash
   cd loopwright
   pytest tests/ -v
   ```
