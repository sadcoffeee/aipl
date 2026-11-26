import json
import pandas as pd


# ============================================================
# LOAD JSON EXPORT
# ============================================================
# Reads the entire study export into memory.
# The export contains:
# users, submissions, evaluations, selfAssessments,
# feedback, llmCalls, conversations, messages, events
# ============================================================

with open("study-export-16-participants-2026-11-26.json", "r", encoding="utf-8") as f:
    data = json.load(f)


# ============================================================
# CONVERT JSON SECTIONS TO DATAFRAMES
# ============================================================
# Each top-level table becomes a Pandas DataFrame.
# This makes filtering, joining, and analysis much easier.
# ============================================================

users = pd.DataFrame(data["users"])
submissions = pd.DataFrame(data["submissions"])
assessments = pd.DataFrame(data["selfAssessments"])
evaluations = pd.DataFrame(data["evaluations"])
feedback = pd.DataFrame(data["feedback"])
llm_calls = pd.DataFrame(data["llmCalls"])
events = pd.DataFrame(data["events"])
messages = pd.DataFrame(data["messages"])


# ============================================================
# QUICK DATA INSPECTION
# ============================================================
# Prints number of rows and available columns
# so you understand what data exists.
# ============================================================

print("\n=== DATASET SIZES ===")
print(f"Users: {len(users)}")
print(f"Submissions: {len(submissions)}")
print(f"Assessments: {len(assessments)}")
print(f"Evaluations: {len(evaluations)}")
print(f"Feedback: {len(feedback)}")
print(f"LLM Calls: {len(llm_calls)}")
print(f"Events: {len(events)}")

print("\n=== SUBMISSION COLUMNS ===")
print(submissions.columns.tolist())

# ============================================================
# REMOVE TEST / INVALID PARTICIPANTS
# ============================================================
# Remove participants with the following codes:
# - KVT-23RR93
# - KVT-YH6KEF
#
# Also remove all data linked to those participants.
# ============================================================

excluded_codes = [
    "KVT-23RR93",
    "KVT-YH6KEF"
]

# Find affected user IDs
excluded_user_ids = users.loc[
    users["code"].isin(excluded_codes),
    "id"
].tolist()

print("\nRemoving participants:")
print(users[users["code"].isin(excluded_codes)][["code", "id"]])

# Remove users
users = users[~users["id"].isin(excluded_user_ids)]

# Remove submissions belonging to those users
submissions = submissions[
    ~submissions["user_id"].isin(excluded_user_ids)
]

# Get remaining submission IDs
remaining_submission_ids = set(submissions["id"])

# Remove linked data
assessments = assessments[
    assessments["submission_id"].isin(remaining_submission_ids)
]

evaluations = evaluations[
    evaluations["submission_id"].isin(remaining_submission_ids)
]

feedback = feedback[
    feedback["submission_id"].isin(remaining_submission_ids)
]

llm_calls = llm_calls[
    llm_calls["submission_id"].isin(remaining_submission_ids)
]

events = events[
    ~events["user_id"].isin(excluded_user_ids)
]

messages = messages[
    messages["submission_id"].isna()
    | messages["submission_id"].isin(remaining_submission_ids)
]

print("\nData after filtering:")
print(f"Users: {len(users)}")
print(f"Submissions: {len(submissions)}")

print("\n=== DATASET SIZES ===")
print(f"Users: {len(users)}")
print(f"Submissions: {len(submissions)}")
print(f"Assessments: {len(assessments)}")
print(f"Evaluations: {len(evaluations)}")
print(f"Feedback: {len(feedback)}")
print(f"LLM Calls: {len(llm_calls)}")
print(f"Events: {len(events)}")


# ============================================================
# RENAME ID COLUMNS
# ============================================================
# Many tables contain a column called "id".
# Renaming avoids Pandas creating confusing names
# like id_x, id_y, id_x_x during joins.
# ============================================================

users = users.rename(columns={"id": "user_pk"})
evaluations = evaluations.rename(columns={"id": "evaluation_id"})
assessments = assessments.rename(columns={"id": "assessment_id"})


# ============================================================
# BUILD MASTER DATASET
# ============================================================
# Creates a single table containing:
#
# Submission
# + Evaluation
# + Self Assessment
# + User Information
#
# Each row represents one submission attempt.
# ============================================================

master = submissions.merge(
    evaluations,
    left_on="id",
    right_on="submission_id",
    how="left"
)

master = master.merge(
    assessments,
    left_on="id",
    right_on="submission_id",
    how="left"
)

master = master.merge(
    users,
    left_on="user_id",
    right_on="user_pk",
    how="left"
)


# ============================================================
# INSPECT RESULTING MASTER DATASET
# ============================================================
# Verify merged columns and first few rows.
# ============================================================

print("\n=== MASTER DATASET COLUMNS ===")
print(master.columns.tolist())

print("\n=== MASTER DATASET SAMPLE ===")
print(master.head())


# ============================================================
# BASIC CLEANING
# ============================================================
# Convert duration from milliseconds to seconds.
# Easier to understand during analysis.
# ============================================================

master["duration_sec"] = master["duration_ms"] / 1000


# ============================================================
# SOLVE RATE BY CONDITION
# ============================================================
# Example:
#
# unrestricted   0.95
# restricted     0.90
#
# Means percentage of solved submissions.
# ============================================================

print("\n=== SOLVE RATE BY CONDITION ===")

solve_rate_condition = (
    master.groupby("condition")["solved"]
    .mean()
    .sort_values(ascending=False)
)

print(solve_rate_condition)


# ============================================================
# LESSON DIFFICULTY ANALYSIS
# ============================================================
# Shows:
# - submissions
# - average solve rate
#
# Lowest solve rate lessons appear first.
# ============================================================

print("\n=== LESSON DIFFICULTY ===")

lesson_stats = (
    master.groupby("lesson_id")
    .agg(
        submissions=("id", "count"),
        solve_rate=("solved", "mean")
    )
    .sort_values("solve_rate")
)

print(lesson_stats)


# ============================================================
# CONFIDENCE ANALYSIS
# ============================================================
# Answers:
# "When students say confidence = 5,
#  how often are they actually correct?"
# ============================================================

print("\n=== CONFIDENCE VS SUCCESS ===")

confidence_stats = (
    master.groupby("confidence")["solved"]
    .mean()
    .sort_index()
)

print(confidence_stats)


# ============================================================
# LESSON DURATION ANALYSIS
# ============================================================
# Identifies lessons that consume the most time.
# Long duration often indicates difficulty.
# ============================================================

print("\n=== LONGEST LESSONS ===")

duration_stats = (
    master.groupby("lesson_id")
    .duration_sec
    .mean()
    .sort_values(ascending=False)
)

print(duration_stats.head(20))


# ============================================================
# LLM MODEL STATISTICS
# ============================================================
# Compare latency and outcomes between models.
# ============================================================

print("\n=== LLM MODEL OVERVIEW ===")

model_stats = (
    llm_calls.groupby("model")
    .agg(
        calls=("id", "count"),
        avg_latency_ms=("latency_ms", "mean")
    )
)

print(model_stats)


# ============================================================
# LLM OUTCOME DISTRIBUTION
# ============================================================
# Example:
#
#                ok   leak   error
# qwen14b-awq    ...
# ministral      ...
# ============================================================

print("\n=== LLM OUTCOMES ===")

outcomes = pd.crosstab(
    llm_calls["model"],
    llm_calls["outcome"]
)

print(outcomes)


# ============================================================
# EVENT ANALYSIS
# ============================================================
# Shows counts of:
# lesson_opened
# lesson_closed
# hint_opened
# feedback_revisited
# ============================================================

print("\n=== EVENT COUNTS ===")

event_counts = events["type"].value_counts()

print(event_counts)


#participant per condition
print("\n=== PARTICIPANTS PER CONDITION ===")

participants = (
    master.groupby("condition")["user_id"]
    .nunique()
)

print(participants)
print("\n=== SOLVE RATE ===")

solve_rate = (
    master.groupby("condition")["solved"]
    .mean()
)

print(solve_rate * 100)

print("\n=== CONFIDENCE ===")

confidence = (
    master.groupby("condition")["confidence"]
    .mean()
)

print(confidence)

print("\n=== DURATION ===")

duration = (
    master.groupby("condition")["duration_sec"]
    .mean()
)

print(duration)

print("\n=== ATTEMPTS ===")

attempts = (
    master.groupby("condition")["attempt_no"]
    .mean()
)

print(attempts)

hint_events = events[
    events["type"] == "hint_opened"
]
hint_events = hint_events.merge(
    users,
    left_on="user_id",
    right_on="user_pk",
    how="left"
)

print("\n=== HINT USAGE ===")

print(
    hint_events.groupby("condition")
    .size()
)

feedback_revisits = events[
    events["type"] == "feedback_revisited"
]

feedback_revisits = feedback_revisits.merge(
    users,
    left_on="user_id",
    right_on="user_pk",
    how="left"
)

print(
    feedback_revisits.groupby("condition")
    .size()
)

submission_lookup = submissions[
    ["id", "user_id"]
]

llm_analysis = llm_calls.merge(
    submission_lookup,
    left_on="submission_id",
    right_on="id",
    how="left"
)

llm_analysis = llm_analysis.merge(
    users,
    left_on="user_id",
    right_on="user_pk",
    how="left"
)

print("\n=== LLM CALLS PER CONDITION ===")

print(
    llm_analysis.groupby("condition")
    .size()
)

lesson_comparison = (
    master.groupby(
        ["lesson_id", "condition"]
    )["solved"]
    .mean()
    .unstack()
)

print(lesson_comparison)

condition_summary = (
    master.groupby("condition")
    .agg(
        participants=("user_id", "nunique"),
        submissions=("id", "count"),
        solve_rate=("solved", "mean"),
        avg_confidence=("confidence", "mean"),
        avg_duration=("duration_sec", "mean"),
        avg_attempts=("attempt_no", "mean")
    )
)

print(condition_summary)
condition_summary.to_csv(
    "condition_summary.csv"
)