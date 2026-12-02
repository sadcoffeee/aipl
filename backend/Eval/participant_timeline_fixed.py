import json
import re
from pathlib import Path

import pandas as pd


# ============================================================
# SETTINGS
# ============================================================

INPUT_FILE = "study-export-16-participants-2026-11-26.json"
OUTPUT_FILE = "participant_detailed_timelines.xlsx"

EXCLUDED_CODES = [
    "KVT-23RR93",
    "KVT-YH6KEF",
]

# The export timestamps are treated as UTC and converted to Danish local time.
LOCAL_TIMEZONE = "Europe/Copenhagen"


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def extract_content(value):
    """Extract readable text from JSON strings, dictionaries, or plain text."""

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
        parts = []

        # Prefer meaningful text fields over dumping the entire JSON object.
        for key in ("text", "content", "summary", "notes", "message"):
            item = value.get(key)
            if item is not None and item != "":
                parts.append(str(item))

        # Some structured feedback stores text inside a list of points.
        points = value.get("points")
        if isinstance(points, list):
            for point in points:
                if isinstance(point, dict):
                    point_text = point.get("text") or point.get("content")
                    if point_text:
                        parts.append(str(point_text))
                elif point:
                    parts.append(str(point))

        if parts:
            return "\n".join(parts)

        return json.dumps(value, ensure_ascii=False, default=str)

    if isinstance(value, list):
        return "\n".join(
            extract_content(item) for item in value if item is not None
        )

    return str(value)


def first_available_text(row, possible_columns):
    """Return the first non-empty value from the available columns in a row."""

    for column in possible_columns:
        if column in row.index:
            text = extract_content(row[column])
            if text:
                return text
    return ""


def to_local_time(series):
    """Convert UTC timestamps to Danish local time and remove timezone metadata."""

    return (
        pd.to_datetime(series, errors="coerce", utc=True)
        .dt.tz_convert(LOCAL_TIMEZONE)
        .dt.tz_localize(None)
    )


def safe_sheet_name(name, used_names):
    """Create a valid, unique Excel worksheet name (maximum 31 characters)."""

    cleaned = re.sub(r"[\[\]:*?/\\]", "_", str(name))
    cleaned = cleaned[:31] or "Participant"

    candidate = cleaned
    counter = 1

    while candidate in used_names:
        suffix = f"_{counter}"
        candidate = cleaned[: 31 - len(suffix)] + suffix
        counter += 1

    used_names.add(candidate)
    return candidate


# ============================================================
# LOAD DATA
# ============================================================

with open(INPUT_FILE, "r", encoding="utf-8") as file:
    data = json.load(file)

users = pd.DataFrame(data["users"])
submissions = pd.DataFrame(data["submissions"])
feedback = pd.DataFrame(data["feedback"])
conversations = pd.DataFrame(data["conversations"])
messages = pd.DataFrame(data["messages"])


# ============================================================
# FILTER PARTICIPANTS
# ============================================================

# Keep BOTH conditions. The original script filtered to unrestricted users
# near the beginning, which meant the later restricted export could not work.

users = users[
    ~users["code"].isin(EXCLUDED_CODES)
].copy()

# Keep only the columns needed to identify each participant.
participant_lookup = (
    users[["id", "code", "condition"]]
    .rename(columns={"id": "user_id"})
    .drop_duplicates(subset=["user_id"])
)


# ============================================================
# CONVERSATION LOOKUP
# ============================================================

conversation_columns = [
    column
    for column in ["id", "user_id", "lesson_id", "submission_id"]
    if column in conversations.columns
]

conversation_map = conversations[conversation_columns].copy()
conversation_map = conversation_map.rename(
    columns={
        "id": "conversation_id",
        "lesson_id": "conversation_lesson_id",
    }
)


# ============================================================
# 1. MESSAGE EVENTS
# ============================================================

message_events = messages.copy()

message_events["content"] = message_events["body_json"].apply(
    extract_content
)

message_events = message_events.merge(
    conversation_map,
    on="conversation_id",
    how="left",
)

message_events = message_events.merge(
    participant_lookup,
    on="user_id",
    how="inner",
)

# Use the conversation lesson ID for messages.
message_events["lesson_id"] = message_events[
    "conversation_lesson_id"
]

message_events["timestamp"] = to_local_time(
    message_events["created_at"]
)

message_events["event_type"] = message_events.get(
    "kind", pd.Series("message", index=message_events.index)
).fillna("message")

message_events["event_type"] = (
    message_events["event_type"].astype(str)
    .replace({"": "message"})
)

if "role" not in message_events.columns:
    message_events["role"] = ""

message_events["role"] = message_events["role"].fillna("")

message_events["submission_id"] = message_events.get(
    "submission_id", pd.Series(index=message_events.index, dtype="object")
)

message_events["phase"] = ""


# ============================================================
# 2. SUBMISSION EVENTS
# ============================================================

# Connect each submission to the participant through the conversation data.
submission_participants = (
    conversation_map[
        ["submission_id", "user_id", "conversation_lesson_id"]
    ]
    .dropna(subset=["submission_id"])
    .drop_duplicates(subset=["submission_id"])
    .rename(columns={"user_id": "conversation_user_id"})
)

submission_events = submissions.merge(
    submission_participants,
    left_on="id",
    right_on="submission_id",
    how="left",
)

submission_events["user_id"] = submission_events["conversation_user_id"]

submission_events = submission_events.merge(
    participant_lookup,
    on="user_id",
    how="inner",
)

# Prefer the lesson ID stored directly on the submission.
if "lesson_id" not in submission_events.columns:
    submission_events["lesson_id"] = submission_events[
        "conversation_lesson_id"
    ]
else:
    submission_events["lesson_id"] = submission_events[
        "lesson_id"
    ].fillna(submission_events["conversation_lesson_id"])

submission_events["timestamp"] = to_local_time(
    submission_events["submitted_at"]
)

submission_events["event_type"] = "submission"
submission_events["role"] = "participant"
submission_events["content"] = "Participant submitted the exercise."
submission_events["phase"] = "submission"
submission_events["submission_id"] = submission_events["id"]


# ============================================================
# 3. FEEDBACK EVENTS
# ============================================================

submission_lookup = submissions[
    [
        column
        for column in ["id", "lesson_id", "submitted_at"]
        if column in submissions.columns
    ]
].rename(
    columns={
        "id": "submission_id",
        "lesson_id": "submission_lesson_id",
        "submitted_at": "submission_timestamp",
    }
)

feedback_events = feedback.merge(
    submission_lookup,
    on="submission_id",
    how="left",
)

feedback_events = feedback_events.merge(
    submission_participants,
    on="submission_id",
    how="left",
)

# Resolve participant and lesson from the linked conversation/submission.
feedback_events["user_id"] = feedback_events["conversation_user_id"]

feedback_events = feedback_events.merge(
    participant_lookup,
    on="user_id",
    how="inner",
)

feedback_events["lesson_id"] = feedback_events.get(
    "submission_lesson_id",
    feedback_events.get("conversation_lesson_id"),
)

if "conversation_lesson_id" in feedback_events.columns:
    feedback_events["lesson_id"] = feedback_events[
        "lesson_id"
    ].fillna(feedback_events["conversation_lesson_id"])

feedback_events["timestamp"] = to_local_time(
    feedback_events["created_at"]
)

feedback_text_columns = [
    "body_json",
    "content",
    "text",
    "feedback",
    "message",
]

feedback_events["content"] = feedback_events.apply(
    lambda row: first_available_text(row, feedback_text_columns),
    axis=1,
)

feedback_events.loc[
    feedback_events["content"] == "", "content"
] = "Feedback submitted."

feedback_events["event_type"] = "feedback"
feedback_events["role"] = "system"
feedback_events["phase"] = "feedback"


# ============================================================
# 4. CLASSIFY MESSAGE TIMING RELATIVE TO SUBMISSION/FEEDBACK
# ============================================================

# Find the submission and first feedback time for each submission.
submission_times = submissions[
    ["id", "submitted_at"]
].rename(
    columns={
        "id": "submission_id",
        "submitted_at": "submission_time_utc",
    }
)

feedback_times = feedback[
    ["submission_id", "created_at"]
].copy()

feedback_times = (
    feedback_times.groupby("submission_id", as_index=False)["created_at"]
    .min()
    .rename(columns={"created_at": "feedback_time_utc"})
)

message_events = message_events.merge(
    submission_times,
    on="submission_id",
    how="left",
)

message_events = message_events.merge(
    feedback_times,
    on="submission_id",
    how="left",
)

message_events["submission_time"] = to_local_time(
    message_events["submission_time_utc"]
)

message_events["feedback_time"] = to_local_time(
    message_events["feedback_time_utc"]
)


def classify_message_phase(row):
    message_time = row["timestamp"]
    submission_time = row["submission_time"]

    if pd.isna(submission_time):
        return "no_linked_submission"

    if pd.isna(message_time):
        return "unknown"

    if message_time < submission_time:
        return "before_submission"

    return "after_submission"


message_events["phase"] = message_events.apply(
    classify_message_phase,
    axis=1,
)

# ============================================================
# CHAT SUMMARY
# ============================================================

print("\n=== OVERALL CHAT COUNTS ===")
print(
    message_events["phase"]
    .value_counts()
)

print("\n=== CHAT COUNTS PER PARTICIPANT ===")
participant_chat_counts = (
    message_events
    .groupby(["code", "phase"])
    .size()
    .unstack(fill_value=0)
)

print(participant_chat_counts)

# ============================================================
# 5. COMBINE ALL EVENTS INTO ONE CHRONOLOGICAL TIMELINE
# ============================================================

output_columns = [
    "code",
    "condition",
    "lesson_id",
    "timestamp",
    "event_type",
    "role",
    "content",
    "submission_id",
    "phase",
]

message_timeline = message_events.reindex(columns=output_columns)
submission_timeline = submission_events.reindex(columns=output_columns)
feedback_timeline = feedback_events.reindex(columns=output_columns)

timeline = pd.concat(
    [
        message_timeline,
        submission_timeline,
        feedback_timeline,
    ],
    ignore_index=True,
)

timeline["timestamp"] = pd.to_datetime(
    timeline["timestamp"],
    errors="coerce",
)

timeline = timeline.dropna(subset=["code"]).sort_values(
    ["code", "timestamp", "event_type"],
    na_position="last",
).reset_index(drop=True)


# ============================================================
# 6. PARTICIPANT SUMMARY
# ============================================================

participant_summary = (
    timeline.groupby(["code", "condition", "event_type"])
    .size()
    .unstack(fill_value=0)
    .reset_index()
)

# Ensure the main event columns are present even if an event type is absent.
for column in ["message", "submission", "feedback"]:
    if column not in participant_summary.columns:
        participant_summary[column] = 0


# ============================================================
# 7. EXPORT TO EXCEL
# ============================================================

used_sheet_names = set()

with pd.ExcelWriter(
    OUTPUT_FILE,
    engine="openpyxl",
    datetime_format="yyyy-mm-dd hh:mm:ss",
) as writer:

    # All participants in one chronological overview.
    timeline.to_excel(
        writer,
        sheet_name="All Participants",
        index=False,
    )

    # Participant-level event counts.
    participant_summary.to_excel(
        writer,
        sheet_name="Participant Summary",
        index=False,
    )

    # Separate sheets for each condition.
    timeline[
        timeline["condition"] == "restricted"
    ].to_excel(
        writer,
        sheet_name="Restricted",
        index=False,
    )

    timeline[
        timeline["condition"] == "unrestricted"
    ].to_excel(
        writer,
        sheet_name="Unrestricted",
        index=False,
    )

    # One detailed chronological sheet per participant.
    for code in sorted(timeline["code"].dropna().unique()):
        participant_timeline = timeline[
            timeline["code"] == code
        ].sort_values("timestamp")

        sheet_name = safe_sheet_name(
            f"P_{code}",
            used_sheet_names,
        )

        participant_timeline.to_excel(
            writer,
            sheet_name=sheet_name,
            index=False,
        )

    # Basic formatting for readability.
    for worksheet in writer.sheets.values():
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions

        for column_cells in worksheet.columns:
            column_letter = column_cells[0].column_letter
            header = str(column_cells[0].value or "")

            if header == "content":
                worksheet.column_dimensions[column_letter].width = 65
            elif header in ("timestamp",):
                worksheet.column_dimensions[column_letter].width = 22
            else:
                max_length = max(
                    (len(str(cell.value or "")) for cell in column_cells[:100]),
                    default=10,
                )
                worksheet.column_dimensions[column_letter].width = min(
                    max(max_length + 2, 12),
                    30,
                )

print(f"Timeline successfully exported to: {Path(OUTPUT_FILE).resolve()}")
print(f"Participants included: {timeline['code'].nunique()}")
print(f"Total timeline events: {len(timeline)}")
print("\nEvents by type:")
print(timeline["event_type"].value_counts(dropna=False))
