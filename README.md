# BMT Pre-Transplant Coordination — Email-Native AI Agent

![BMT Coordination System](data/Cover.jpg)

An AI-powered coordination agent for bone marrow transplant (BMT) pre-transplant workup. It monitors an institutional email inbox via Microsoft Graph, classifies inbound messages using a local LLM (MedGemma), auto-generates and tracks tasks across specialties, and persists state as rich HTML snapshot emails — **no database required**.

---

## How It Works

```
Referral email received
        │
        ▼
  [Classifier LLM]  ──→  new_request / reply / irrelevant
        │
  ┌─────┴──────────────────────────────────────┐
  │ new_request                                 │
  ▼                                             │
[Task Extractor LLM]                            │
  → generates standard + patient-specific tasks │
  → all tasks start as PROPOSED                 │
        │                                       │
        ▼                                       │
[Snapshot email sent to physician]              │
  → physician replies: "go ahead" or edits      │
        │                                       │
        ▼                                       │
[Task Approval LLM]        ◄────────────────────┘
  → approves / rejects / clarifies each task        reply
        │
        ▼
[Outbound emails sent to each specialty service]
        │
        ▼
[Replies from consultants / attached PDFs]
        │
        ▼
[Reply Updater LLM]
  → marks tasks scheduled / completed / blocked
  → parses attached clinical documents (PFT, echo, HLA, dental, …)
  → updates case fields (donor type, donor eval status, …)
        │
        ▼
[Snapshot email published]
  → HTML table of all tasks + results
  → stored as the case's new revision
```

---

## Key Features

| Feature | Detail |
|---|---|
| **Email-native state** | Case state is stored as HTML snapshot emails; no external database |
| **Local LLM** | Uses a llama.cpp-compatible server (default: MedGemma 27B Q8) |
| **Standard workup tasks** | Auto-generates the full set of pre-BMT tasks for every referral |
| **Patient-specific tasks** | LLM reads clinical notes and adds specialty referrals from comorbidities |
| **Document parsing** | Extracts results from forwarded PDFs: PFTs, echos, HLA reports, dental letters |
| **Donor tracking** | Tracks donor type, donor eval status, and donor HLA testing status |
| **Heuristic fallback** | Conservative fallback logic when LLM endpoint is unavailable |
| **Webhook + worker** | Separate webhook receiver and background worker process |

---

## Project Structure

```
bmt_coordination/
├── src/coordination/
│   ├── processor.py        # Core event loop: classify → extract → approve → update
│   ├── models.py           # Case, Task, Event, Snapshot dataclasses
│   ├── worker.py           # Background worker; polls webhook queue
│   ├── state_manager.py    # Load/persist case state from snapshot emails
│   ├── state_machine.py    # Task state transition rules
│   ├── llm/
│   │   └── prompts.py      # All LLM prompts (classifier, extractor, normalizer, …)
│   ├── agents/             # Specialist email agents per role
│   ├── email/              # Microsoft Graph email send/receive helpers
│   ├── storage/            # HTML snapshot templates, local file caches
│   └── webhook/            # FastAPI webhook subscription server
├── config/
│   ├── example.env         # Environment variable template
│   ├── owners.json         # Role → email address mapping
│   └── task_vocab.json     # Canonical task title vocabulary
└── data/
    ├── seen.json            # Deduplication log of processed message IDs
    └── seq.json             # Case/task ID sequence counters
```

---

## Task States

Tasks progress through the following states:

```
PROPOSED → (physician approval) → REQUESTED → SCHEDULED → COMPLETED
                                                         ↘ BLOCKED
                                                         ↘ NEEDS_CLARIFICATION
                                                         ↘ WRONG_RECIPIENT
                                                         ↘ CANCELLED
```

---

## Case Fields Tracked

| Field | Example Values |
|---|---|
| `patient_name` | Jane Doe |
| `patient_mrn` | 9008723453 |
| `donor_type` | matched sibling, MUD, haploidentical, cord blood, auto |
| `donor_eval_status` | not started, pending, scheduled, completed |
| `donor_testing_status` | pending, HLA sent, results received |
| `current_treatment` | 7+3 induction, R-CHOP, Venetoclax + azacitidine |

---

## Standard Workup Tasks (Auto-Generated)

Every new referral automatically creates:

1. Social work consultation
2. Financial counseling and insurance authorization
3. PT/OT frailty assessment
4. Pulmonary function tests (PFT)
5. Echocardiogram
6. Dental clearance
7. Leukemia/oncology physician communication
8. Donor type determination and search initiation
9. Donor evaluation (medical and psychosocial)
10. Donor testing (HLA typing, infectious disease)

Additional tasks are generated by the LLM from the clinical content of the referral note (e.g. cardio-oncology, nephrology, hepatology).

---

## Quick Start

### 1. Install

```bash
pip install -e .
```

### 2. Configure

```bash
cp config/example.env .env
# Edit .env with your Microsoft Graph credentials and LLM endpoint
```

Key variables:

| Variable | Description |
|---|---|
| `GRAPH_TENANT_ID` | Azure AD tenant ID |
| `GRAPH_CLIENT_ID` | App registration client ID |
| `GRAPH_CLIENT_SECRET` | App registration secret |
| `GRAPH_USER_ID` | Mailbox user ID or UPN |
| `LLM_ENDPOINT` | llama.cpp server URL (e.g. `http://127.0.0.1:8080/v1/chat/completions`) |
| `LLM_MODEL` | Model name string (e.g. `google/medgemma-27b-it`) |
| `COORDINATOR_ADDRESS` | The agent's email address |
| `DATA_DIR` | Path to local data directory |

### 3. Start the LLM server

```bash
llama-server --model /path/to/medgemma-27b-it-Q8_0.gguf --port 8080
```

### 4. Run the webhook server

```bash
coord-webhook
```

### 5. Run the worker

```bash
coord-worker
```

---

## LLM Prompts

The system uses five LLM calls per case lifecycle:

| Prompt | Purpose |
|---|---|
| **Classifier** | Routes email: `new_request`, `reply`, or `irrelevant` |
| **Task Extractor** | Generates full workup task list from referral note |
| **Task Normalizer** | Standardizes titles, assigns owners, priorities, due dates |
| **Reply Updater** | Interprets consultant replies and forwarded documents |
| **Task Approver** | Reads physician reply and approves/rejects proposed tasks |

All prompts are in [`src/coordination/llm/prompts.py`](src/coordination/llm/prompts.py).

---

## Notes

- The worker is **conservative by default** — it will not advance task state without explicit evidence in the reply.
- Quoted snapshot content in reply threads is intentionally ignored to avoid re-processing stale state.
- If no LLM endpoint is reachable, heuristic fallbacks handle classification and task extraction.
- State is versioned by `revision` number on each `Case` snapshot.
