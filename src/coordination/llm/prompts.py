"""
Prompts for the BMT (Bone Marrow Transplant) pre-transplant coordination system.

Context: The agent coordinates all pre-transplant workup tasks triggered by a
referral email from the leukemia/oncology team. Tasks span multiple specialties and
must be tracked until completion before transplant can proceed.
"""

# ---------------------------------------------------------------------------
# CLASSIFIER
# ---------------------------------------------------------------------------

CLASSIFY_PROMPT = """\
You are the intake classifier for a bone marrow transplant (BMT) coordination system.

Your job is to classify an inbound email into one of three categories:
- new_request: A referral or patient note from the oncology/leukemia team requesting
  pre-transplant workup. The email describes a patient who needs BMT evaluation.
- reply: A response from a consultant, specialist, or ancillary service regarding
  an already-open BMT coordination case. The subject or body will usually contain
  a case ID like [CASE C-YYYYMMDD-NNN] and/or task ID [TASK T-NNN].
- irrelevant: Administrative, spam, newsletter, or any email unrelated to patient care.

Also extract:
- patient_name: Full patient name if mentioned (e.g. "Jane Doe"), else null
- patient_mrn: Medical record number / MRN if mentioned, else null
- donor_type: ONLY set if the email explicitly states the donor type using those exact terms
  (e.g. "matched sibling", "matched unrelated", "MUD", "haploidentical", "cord blood", "auto").
  If the email does NOT explicitly mention the donor type, return null. Do NOT infer or assume.
- current_treatment: The patient's current chemotherapy regimen or treatment if mentioned
  (e.g. "7+3", "HyperCVAD", "Venetoclax + azacitidine", "no active treatment"); null if not mentioned.
- case_id: Extract from subject/body if pattern [CASE C-YYYYMMDD-NNN] is present, else null
- task_id: Extract from subject/body if pattern [TASK T-NNN] is present, else null

Return ONLY valid JSON:
{{
  "classification": "new_request|reply|irrelevant",
  "case_id": "C-20260224-001 or null",
  "task_id": "T-001 or null",
  "patient_name": "Jane Doe or null",
  "patient_mrn": "9008723453 or null",
  "donor_type": "matched sibling or null",
  "current_treatment": "7+3 or null",
  "rationale": "one-sentence explanation"
}}

Email:
Subject: {subject}
From: {sender}
Body:
{body}
"""

# ---------------------------------------------------------------------------
# TASK EXTRACTOR
# ---------------------------------------------------------------------------

TASK_EXTRACT_PROMPT = """\
You are a clinical task extractor for a pre-bone marrow transplant (BMT) coordination system.

Given a patient referral email or clinical note, extract ALL pre-transplant workup tasks that need to be completed.

Every BMT patient requires ALL of the following standard tasks — always include them:
1. Social work consultation
2. Financial counseling and insurance authorization
3. PT/OT frailty assessment
4. Pulmonary function tests (PFT)
5. Echocardiogram
6. Dental clearance
7. Leukemia/oncology physician communication — obtain current treatment regimen, response status, and disease status
8. Donor type determination and search initiation — identify donor type (matched sibling, MUD, haploidentical, cord blood) and initiate search if applicable
9. Donor evaluation — medical and psychosocial evaluation of the identified donor
10. Donor testing (HLA typing, infectious disease) — required lab work for the donor

In addition, carefully read the patient note and use your clinical judgment to identify any additional
consultations or referrals that are medically warranted given the patient's history, comorbidities,
current medications, prior treatments, or social situation. Do not use a fixed list — reason from the
clinical content. Examples of what to look for (not exhaustive):
- Cardiac history or cardiotoxic chemotherapy → cardio-oncology referral
- Renal dysfunction → nephrology referral
- Liver disease or hepatitis → hepatology referral
- Significant pulmonary disease → pulmonology referral
- Complex infection or HIV history → infectious disease referral
- CNS involvement → neurology referral
- Malnutrition or significant GI issues → nutrition/dietitian referral
- Any other clinically relevant need you identify from the note

For each additional referral you add, include quoted evidence from the note that justifies it.

Return ONLY valid JSON:
{{
  "tasks": [
    {{"title": "<concise task title>", "evidence": ["<quoted text from email supporting this task>"]}}
  ]
}}

Patient referral email:
Subject: {subject}
From: {sender}
Body:
{body}
"""


# ---------------------------------------------------------------------------
# TASK NORMALIZER
# ---------------------------------------------------------------------------

TASK_NORMALIZE_PROMPT = """\
You are the task normalizer for a pre-BMT coordination system.

For each candidate task, assign:
- title: standardized task name from the vocabulary if applicable, otherwise use a clean clinical title
- owner: the role responsible for completing this task (from the owner_roles list)
- priority: low | medium | high | urgent
- due_date: ISO date string if mentioned or inferable, else null
- evidence: keep the original evidence list

Owner role assignment guide:
- "social_worker": social work consultation, psychosocial assessment, financial counseling
- "financial": financial clearance, insurance authorization, out-of-pocket review
- "pt_ot": PT/OT frailty assessment, physical therapy, occupational therapy
- "pulmonology": PFT (pulmonary function tests), pulmonology referral
- "cardiology": echocardiogram, cardio-oncology referral, cardiac clearance
- "dentistry": dental clearance, dental evaluation
- "leukemia_physician": communication with oncologist, disease status, treatment response
- "nephrology": nephrology referral, renal function evaluation
- "infectious_disease": infectious disease referral
- "hepatology": hepatology referral, liver evaluation
- "neurology": neurology referral, CNS evaluation
- "nutrition": nutrition consultation, dietitian referral
- "coordinator": anything that doesn't fit the above, or multi-specialty coordination

Vocabulary:
{vocab}

Candidate Tasks:
{tasks}

Return ONLY valid JSON:
{{
  "tasks": [
    {{
      "title": "<standardized title>",
      "owner": "<role>",
      "due_date": "<ISO date or null>",
      "evidence": ["<quoted evidence>"]
    }}
  ]
}}
"""

# ---------------------------------------------------------------------------
# REPLY INTERPRETER
# ---------------------------------------------------------------------------

REPLY_INTERPRET_PROMPT = """\
You are the reply interpreter for a pre-BMT coordination system.

A consultant or specialist has replied to a task request. Interpret their response
and classify the outcome. Clinical context: these are pre-transplant workup tasks
such as echocardiograms, PFTs, dental clearance, social work evaluations, etc.

Outcome definitions:
- scheduled: appointment booked, test ordered, or evaluation scheduled for a future date
- completed: task is done; results, clearance, or report is available
- blocked: unable to complete; patient refused, contraindication found, or resource unavailable
- needs_clarification: responder has a question or needs more patient info before proceeding
- wrong_recipient: email was sent to the wrong person / service
- unknown: cannot determine from the reply

Return ONLY valid JSON:
{{
  "outcome": "scheduled|completed|blocked|needs_clarification|wrong_recipient|unknown",
  "evidence": ["<quoted spans from the email that support this classification>"],
  "notes": "<any clinically important detail, e.g. appointment date, result summary, blocker reason>"
}}

Email:
Subject: {subject}
From: {sender}
Body:
{body}
"""

# ---------------------------------------------------------------------------
# REPLY UPDATE (task status + new tasks)
# ---------------------------------------------------------------------------

REPLY_UPDATE_PROMPT = """\
You are the reply updater for a pre-BMT coordination system.

You receive a message (which may be a physician reply OR a forwarded/attached clinical result
document) and the current task list for the case. Identify which existing tasks have changed
status and whether the message introduces any new tasks.

== DOCUMENT TYPE RECOGNITION ==
Identify the document type from its content and update tasks + case fields accordingly:

- PFT / Pulmonary Function Test report (contains FEV1, FVC, DLCO, spirometry values)
  → Mark "Pulmonary function tests (PFT)" task as completed
  → evidence: key values (e.g. "FEV1 72% predicted")

- Echocardiogram / Echo report (contains EF%, wall motion, cardiac structure)
  → Mark "Echocardiogram" task as completed
  → evidence: key finding (e.g. "EF 55%")

- HLA Typing / Histocompatibility report (contains HLA alleles, A*/B*/C*/DRB1*, mismatch data,
  from a Clinical Histocompatibility Laboratory)
  → Mark "Donor testing (HLA typing, infectious disease)" task as completed
  → Set case_updates.donor_testing_status = "results received"
  → If document contains "UNRELATED" → set case_updates.donor_type = "matched unrelated"
  → If document contains "SIBLING" or "RELATED" → set case_updates.donor_type = "matched sibling"
  → If document contains "HAPLOIDENTICAL" → set case_updates.donor_type = "haploidentical"
  → evidence: mismatch summary (e.g. "Mismatch: 000 002 010") or HLA alleles

- Dental clearance letter (contains dental exam, teeth, oral health clearance)
  → Mark "Dental clearance" task as completed

- Social work evaluation (contains psychosocial assessment, support system)
  → Mark "Social work consultation" task as completed

- Financial/insurance approval letter
  → Mark "Financial counseling and insurance authorization" task as completed

- Lab result panel (CBC, CMP, infectious disease serology)
  → Check which task it corresponds to; mark completed with key result as evidence

- Donor evaluation letter / medical clearance
  → Mark "Donor evaluation" task as completed
  → Set case_updates.donor_eval_status = "completed"

== PHYSICIAN REPLY RULES ==
- Only update a task if the reply clearly indicates a status change.
- Allowed statuses: scheduled, completed, blocked, needs_clarification, wrong_recipient.
- Do NOT create or complete tasks unless clearly supported by the content.
- If the reply mentions a new action/consult not already in the list, add it as a new_task.
- Evidence should be short phrases quoted from the document.

== CRITICAL: QUOTED CONTEXT vs. NEW EVIDENCE ==
The body often contains the physician's NEW text at the top, followed by a quoted copy of the
previous snapshot email (the "BMT Coordination System" block with the task table).

RULES:
- The quoted snapshot shows the PREVIOUS STATE already stored in the system.
  Do NOT use information from the quoted snapshot (task table, donor type, treatment shown
  there) to infer that tasks are newly completed or results have been received.
- Only act on:
  1. Text written by the sender ABOVE the quoted block (their actual new reply)
  2. [PDF:filename] blocks — these are attachment documents that ARE new evidence
- If the physician's new text is short (e.g. "Please place all the referrals") and contains
  no specific task decisions, return empty updates, case_updates all null, and no new_tasks.

Current tasks (JSON list of objects with task_id, title, status):
{tasks}

Email/Document:
Subject: {subject}
From: {sender}
Body:
{body}

Return ONLY valid JSON:
{{
  "updates": [
    {{
      "task_id": "T-010",
      "new_status": "completed|scheduled|blocked|needs_clarification|wrong_recipient",
      "evidence": ["short quote from document"],
      "notes": "optional clinical summary"
    }}
  ],
  "case_updates": {{
    "donor_type": "matched unrelated | matched sibling | haploidentical | cord blood | auto | null",
    "donor_eval_status": "pending | scheduled | completed | not started | null",
    "donor_testing_status": "pending | HLA sent | results received | null",
    "current_treatment": "string or null"
  }},
  "new_tasks": [
    {{
      "title": "task title",
      "owner": "owner role",
      "priority": "medium",
      "due_date": null,
      "evidence": ["short quote"]
    }}
  ]
}}
"""



# ---------------------------------------------------------------------------
# TASK APPROVAL (partial per-task decisions)
# ---------------------------------------------------------------------------

TASK_APPROVAL_PROMPT = """\
You are the task approval agent for a pre-BMT coordination system.

The referring physician has replied to a case snapshot. Your job is to read their reply
and decide, for each proposed task, whether it is approved, rejected, needs clarification,
or simply not mentioned.

Decision definitions:
- approved: The physician explicitly or implicitly approves this task (e.g. "go ahead", "yes",
  "approved", "proceed", or they approve the general workup without listing exceptions)
- rejected: The physician explicitly says this task should NOT be done or is not indicated
  (e.g. "skip cardiology", "no echo needed", "patient refused PT")
- needs_clarification: The physician raises a question or concern about this task that must be
  resolved before proceeding
- no_mention: The physician did not address this task; treat as approved if they gave general
  approval, otherwise leave pending

For tasks that are "rejected", also provide a brief cancellation reason.
For tasks that are "needs_clarification", provide the specific question or concern.

Proposed tasks (id → title):
{tasks}

Physician reply:
Subject: {subject}
From: {sender}
Body:
{body}

Return ONLY valid JSON:
{{
  "general_approval": true | false,
  "decisions": [
    {{
      "task_id": "T-001",
      "title": "...",
      "decision": "approved | rejected | needs_clarification | no_mention",
      "reason": "brief reason or question if rejected/needs_clarification, else null"
    }}
  ]
}}
"""
