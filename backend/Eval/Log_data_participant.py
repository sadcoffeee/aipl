import json
import pandas as pd


# ============================================================
# LOAD DATA
# ============================================================

with open(
    "study-export-16-participants-2026-11-26.json",
    "r",
    encoding="utf-8"
) as f:
    data = json.load(f)


# ============================================================
# CREATE DATAFRAMES
# ============================================================

users = pd.DataFrame(data["users"])
submissions = pd.DataFrame(data["submissions"])
assessments = pd.DataFrame(data["selfAssessments"])
evaluations = pd.DataFrame(data["evaluations"])
llm_calls = pd.DataFrame(data["llmCalls"])
events = pd.DataFrame(data["events"])
messages = pd.DataFrame(data["messages"])


# ============================================================
# REMOVE PARTICIPANTS
# ============================================================

excluded_codes = [
    "KVT-23RR93",
    "KVT-YH6KEF"
]

excluded_user_ids = users.loc[
    users["code"].isin(excluded_codes),
    "id"
].tolist()

users = users[
    ~users["id"].isin(excluded_user_ids)
]

submissions = submissions[
    ~submissions["user_id"].isin(excluded_user_ids)
]

submission_ids = set(submissions["id"])

assessments = assessments[
    assessments["submission_id"].isin(submission_ids)
]

evaluations = evaluations[
    evaluations["submission_id"].isin(submission_ids)
]

llm_calls = llm_calls[
    llm_calls["submission_id"].isin(submission_ids)
]

events = events[
    ~events["user_id"].isin(excluded_user_ids)
]

messages = messages[
    messages["submission_id"].isna()
    | messages["submission_id"].isin(submission_ids)
]


# ============================================================
# RENAME IDS
# ============================================================

users = users.rename(columns={"id": "user_pk"})
evaluations = evaluations.rename(columns={"id": "evaluation_id"})
assessments = assessments.rename(columns={"id": "assessment_id"})


# ============================================================
# CREATE MASTER TABLE
# ============================================================

master = (
    submissions
    .merge(
        evaluations,
        left_on="id",
        right_on="submission_id",
        how="left"
    )
    .merge(
        assessments,
        left_on="id",
        right_on="submission_id",
        how="left"
    )
)

master["duration_sec"] = master["duration_ms"] / 1000
master["submitted_at"] = pd.to_datetime(
    master["submitted_at"]
)


# ============================================================
# PARTICIPANT ANALYSIS
# ============================================================

participant_rows = []

for _, user in users.iterrows():

    user_id = user["user_pk"]

    user_subs = submissions[
        submissions["user_id"] == user_id
    ]

    submission_ids = set(user_subs["id"])

    user_eval = evaluations[
        evaluations["submission_id"].isin(submission_ids)
    ]

    user_assess = assessments[
        assessments["submission_id"].isin(submission_ids)
    ]

    user_events = events[
        events["user_id"] == user_id
    ]

    user_llm = llm_calls[
        llm_calls["submission_id"].isin(submission_ids)
    ]

    user_messages = messages[
        messages["submission_id"].isin(submission_ids)
    ]

    participant_rows.append({

        "participant_code": user.get("code"),
        "condition": user.get("condition"),

        "submissions": len(user_subs),

        "evaluated": len(user_eval),

        "solved":
            (user_eval["solved"] == 1).sum(),

        "failed":
            (user_eval["solved"] == 0).sum(),

        "solve_rate":
            user_eval["solved"].mean(),

        "avg_confidence":
            user_assess["confidence"].mean(),

        "avg_duration_sec":
            user_subs["duration_ms"].mean() / 1000,

        "total_duration_sec":
            user_subs["duration_ms"].sum() / 1000,

        "hints_opened":
            (user_events["type"] == "hint_opened").sum(),

        "feedback_revisits":
            (user_events["type"] == "feedback_revisited").sum(),

        "lessons_opened":
            (user_events["type"] == "lesson_opened").sum(),

        "lessons_closed":
            (user_events["type"] == "lesson_closed").sum(),

        "llm_calls":
            len(user_llm),

        "avg_llm_latency_ms":
            user_llm["latency_ms"].mean(),

        "llm_leaks":
            (user_llm["outcome"] == "leak").sum(),

        "llm_errors":
            (user_llm["outcome"] == "error").sum(),

        "student_messages":
            (user_messages["role"] == "student").sum(),

        "assistant_messages":
            (user_messages["role"] == "assistant").sum()
    })

participant_df = pd.DataFrame(
    participant_rows
).sort_values(
    "solve_rate",
    ascending=False
)


# ============================================================
# LEARNING OVER TIME
# ============================================================

progress_rows = []

for _, user in users.iterrows():

    user_id = user["user_pk"]

    df = master[
        master["user_id"] == user_id
    ].sort_values(
        "submitted_at"
    )

    if len(df) < 6:
        continue

    first = df.head(3)
    last = df.tail(3)

    progress_rows.append({

        "participant_code":
            user["code"],

        "condition":
            user["condition"],

        "first_solve_rate":
            first["solved"].mean(),

        "last_solve_rate":
            last["solved"].mean(),

        "solve_rate_change":
            last["solved"].mean()
            - first["solved"].mean(),

        "first_confidence":
            first["confidence"].mean(),

        "last_confidence":
            last["confidence"].mean(),

        "confidence_change":
            last["confidence"].mean()
            - first["confidence"].mean(),

        "first_duration_sec":
            first["duration_sec"].mean(),

        "last_duration_sec":
            last["duration_sec"].mean(),

        "duration_change":
            last["duration_sec"].mean()
            - first["duration_sec"].mean()
    })

progress_df = pd.DataFrame(progress_rows)


# ============================================================
# HINT ANALYSIS
# ============================================================

hint_events = events[
    events["type"] == "hint_opened"
].copy()

if len(hint_events) > 0:

    hint_events["hint_id"] = hint_events[
        "payload_json"
    ].apply(
        lambda x: (
            json.loads(x).get("hintId")
            if pd.notna(x)
            else None
        )
    )

    hint_summary = (
        hint_events["hint_id"]
        .value_counts()
        .reset_index()
    )

    hint_summary.columns = [
        "hint_id",
        "times_used"
    ]

else:

    hint_summary = pd.DataFrame(
        columns=[
            "hint_id",
            "times_used"
        ]
    )


# ============================================================
# CHAT VS SUCCESS
# ============================================================

chat_rows = []

for _, user in users.iterrows():

    user_id = user["user_pk"]

    submission_ids = set(
        submissions[
            submissions["user_id"] == user_id
        ]["id"]
    )

    user_llm = llm_calls[
        llm_calls["submission_id"]
        .isin(submission_ids)
    ]

    user_eval = evaluations[
        evaluations["submission_id"]
        .isin(submission_ids)
    ]

    chat_rows.append({

        "participant_code":
            user["code"],

        "condition":
            user["condition"],

        "llm_calls":
            len(user_llm),

        "avg_latency_ms":
            user_llm["latency_ms"].mean(),

        "solve_rate":
            user_eval["solved"].mean()
    })

chat_df = pd.DataFrame(chat_rows)

correlation = (
    chat_df["llm_calls"]
    .corr(
        chat_df["solve_rate"]
    )
)

chat_df["chat_success_correlation"] = (
    correlation
)


# ============================================================
# EXPORT TO ONE EXCEL WORKBOOK
# ============================================================

with pd.ExcelWriter(
    "study_analysis.xlsx",
    engine="openpyxl"
) as writer:

    participant_df.to_excel(
        writer,
        sheet_name="Participant Overview",
        index=False
    )

    progress_df.to_excel(
        writer,
        sheet_name="Learning Progress",
        index=False
    )

    hint_summary.to_excel(
        writer,
        sheet_name="Hint Analysis",
        index=False
    )

    chat_df.to_excel(
        writer,
        sheet_name="Chat vs Success",
        index=False
    )

print("Created: study_analysis.xlsx")

# ============================================================
# EXPORT SEPARATE FILES (OPTION B)
# ============================================================

participant_df.to_excel(
    "participant_analysis.xlsx",
    index=False
)

progress_df.to_excel(
    "participant_progress.xlsx",
    index=False
)

hint_summary.to_excel(
    "hint_analysis.xlsx",
    index=False
)

chat_df.to_excel(
    "chat_analysis.xlsx",
    index=False
)


# ============================================================
# EXPORT COMBINED WORKBOOK (OPTION A)
# ============================================================

with pd.ExcelWriter(
    "study_analysis.xlsx",
    engine="openpyxl"
) as writer:

    participant_df.to_excel(
        writer,
        sheet_name="Participant Overview",
        index=False
    )

    progress_df.to_excel(
        writer,
        sheet_name="Learning Progress",
        index=False
    )

    hint_summary.to_excel(
        writer,
        sheet_name="Hint Analysis",
        index=False
    )

    chat_df.to_excel(
        writer,
        sheet_name="Chat vs Success",
        index=False
    )

    participant_df.sort_values(
        "solve_rate",
        ascending=False
    ).to_excel(
        "top_performers.xlsx",
        index=False
    )

    participant_df.sort_values(
        "solve_rate",
        ascending=True
    ).to_excel(
        "struggling_participants.xlsx",
        index=False
    )
