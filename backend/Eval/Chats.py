import json
from pathlib import Path

import pandas as pd


# ============================================================
# SETTINGS
# ============================================================

INPUT_FILE = "study-export-16-participants-2026-11-26.json"
OUTPUT_FILE = "chat_timeline_analysis.xlsx"

EXCLUDED_CODES = [
    "KVT-23RR93",
    "KVT-YH6KEF",
]


# ============================================================
# LOAD DATA
# ============================================================

with open(INPUT_FILE, "r", encoding="utf-8") as file:
    data = json.load(file)

users = pd.DataFrame(data["users"])
conversations = pd.DataFrame(data["conversations"])
messages = pd.DataFrame(data["messages"])
submissions = pd.DataFrame(data["submissions"])


# ============================================================
# KEEP INCLUDED PARTICIPANTS
# ============================================================

users = users[
    ~users["code"].isin(EXCLUDED_CODES)
].copy()

participants = (
    users[["id", "code", "condition"]]
    .rename(columns={"id": "user_id"})
)


# ============================================================
# KEEP ONLY CHATS WRITTEN BY PARTICIPANTS
# ============================================================

chats = messages[
    (messages["role"] == "student") &
    (messages["kind"] == "chat")
].copy()


# ============================================================
# CONNECT CHATS TO CONVERSATIONS
# ============================================================

# messages already contains submission_id, so do not merge another
# submission_id from conversations.

conversation_map = conversations[
    ["id", "user_id", "lesson_id"]
].rename(columns={
    "id": "conversation_id"
})

chats = chats.merge(
    conversation_map,
    on="conversation_id",
    how="left"
)

chats = chats.merge(
    participants,
    on="user_id",
    how="inner"
)


# ============================================================
# ADD SUBMISSION TIME
# ============================================================

submission_times = submissions[
    ["id", "submitted_at"]
].rename(columns={
    "id": "submission_id",
    "submitted_at": "submission_time"
})

chats = chats.merge(
    submission_times,
    on="submission_id",
    how="left"
)

chats["message_time"] = pd.to_datetime(
    chats["created_at"],
    errors="coerce",
    utc=True
)

chats["submission_time"] = pd.to_datetime(
    chats["submission_time"],
    errors="coerce",
    utc=True
)


# ============================================================
# CLASSIFY BEFORE OR AFTER SUBMISSION
# ============================================================

def classify_phase(row):

    if pd.isna(row["message_time"]):
        return "unknown"

    if pd.isna(row["submission_time"]):
        return "unknown"

    if row["message_time"] < row["submission_time"]:
        return "before_submission"

    return "after_submission"


chats["phase"] = chats.apply(
    classify_phase,
    axis=1
)


# ============================================================
# EXTRACT THE TEXT WRITTEN BY THE PARTICIPANT
# ============================================================

def extract_text(value):

    if value is None:
        return ""

    if isinstance(value, float) and pd.isna(value):
        return ""

    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return value

    if isinstance(value, dict):
        return str(
            value.get("text")
            or value.get("content")
            or value.get("message")
            or value
        )

    return str(value)


chats["chat_text"] = chats["body_json"].apply(
    extract_text
)


# ============================================================
# SUMMARY PER PARTICIPANT
# ============================================================

chat_summary = (
    chats
    .groupby(["code", "condition", "phase"])
    .size()
    .unstack(fill_value=0)
    .reset_index()
)

# Add missing columns if no chats occurred in a phase.

for column in [
    "before_submission",
    "after_submission",
    "unknown"
]:
    if column not in chat_summary.columns:
        chat_summary[column] = 0

chat_summary["total_chats"] = (
    chat_summary["before_submission"]
    + chat_summary["after_submission"]
    + chat_summary["unknown"]
)

chat_summary = chat_summary[
    [
        "code",
        "condition",
        "before_submission",
        "after_submission",
        "unknown",
        "total_chats",
    ]
]


# ============================================================
# SUMMARY PER CONDITION
# ============================================================

condition_summary = (
    chats
    .groupby(["condition", "phase"])
    .size()
    .unstack(fill_value=0)
    .reset_index()
)

for column in [
    "before_submission",
    "after_submission",
    "unknown"
]:
    if column not in condition_summary.columns:
        condition_summary[column] = 0

condition_summary["total_chats"] = (
    condition_summary["before_submission"]
    + condition_summary["after_submission"]
    + condition_summary["unknown"]
)

chats["message_time"] = chats["message_time"].dt.tz_localize(None)
chats["submission_time"] = chats["submission_time"].dt.tz_localize(None)

# ============================================================
# ALL PARTICIPANT CHATS
# ============================================================

all_chats = chats[
    [
        "code",
        "condition",
        "lesson_id",
        "submission_id",
        "message_time",
        "submission_time",
        "phase",
        "chat_text",
    ]
].sort_values(
    ["code", "message_time"]
)


# ============================================================
# PRINT RESULTS
# ============================================================

print("\nCHAT COUNTS PER PARTICIPANT")
print(chat_summary.to_string(index=False))

print("\nCHAT COUNTS PER CONDITION")
print(condition_summary.to_string(index=False))


# ============================================================
# EXPORT RESULTS
# ============================================================

with pd.ExcelWriter(
    OUTPUT_FILE,
    engine="openpyxl",
    datetime_format="yyyy-mm-dd hh:mm:ss",
) as writer:

    chat_summary.to_excel(
        writer,
        sheet_name="Chat Summary",
        index=False
    )

    condition_summary.to_excel(
        writer,
        sheet_name="Condition Summary",
        index=False
    )

    all_chats.to_excel(
        writer,
        sheet_name="All Chats",
        index=False
    )

print(
    "\nExcel file created:",
    Path(OUTPUT_FILE).resolve()
)

print("\nCHAT PHASE COUNTS")
print(chats["phase"].value_counts())

print("\nFIRST 20 CHATS")
print(
    chats[
        [
            "code",
            "message_time",
            "submission_time",
            "phase"
        ]
    ].head(20)
)