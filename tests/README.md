# Automated regression tests

Run from the InfraCortex AI repository root using Python 3.12:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r webhook-receiver\requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

On Linux, use `python3.12 -m venv .venv`, then `.venv/bin/python -m pip install -r webhook-receiver/requirements.txt` and `.venv/bin/python -m unittest discover -s tests -v`.

| File | Test methods | Scope |
| --- | ---: | --- |
| `test_core.py` | 25 | Input/output validation, credential separation, database initialization, data minimization, quarantine and backlog metrics |
| `test_webhook.py` | 13 | Authentication, malformed alerts, size limits, mixed batches and legitimate requests |

The tests use synthetic fixtures, fake credentials, temporary SQLite databases and mocked inference/diagnostic calls. They do not require Docker, a running monitoring stack, actual credentials or an LLM. Flask is required for the webhook tests. A missing dependency causes the suite to fail visibly.

Core-only run (standard library, no Flask required):

```powershell
py -3.12 -m unittest discover -s tests -p test_core.py -v
```

## Verification status

All 25 core test methods passed against the final uploaded source archive in a separate Python 3.13 environment. The 13 webhook test methods were syntax-checked but not executed there because Flask was unavailable; run the full suite in the project's dependency environment to verify them. These tests consolidate and extend the previously documented manual checks; 38 test methods are not equivalent to the 51 historical validation checks. Several methods contain multiple assertions.

## Scope limitations

This suite does not verify real SSH restrictions, Docker runtime isolation, actual inference behavior, live Alertmanager delivery, model factual accuracy, dependency vulnerabilities or a complete clean deployment. Those require separate integration or security testing. Passing input/output checks does not establish immunity to prompt injection.
