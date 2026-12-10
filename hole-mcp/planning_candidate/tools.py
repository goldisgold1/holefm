"""2026-10-18 owner-requested planning operations, fixed and named (no dynamic dispatch).

Self outcome/input goals and War Map notes run in the private Self worker through the app's own
saveWorkspaceRecord (planning_candidate/self_planning.mjs). Marketing OKR definitions run in the
private Marketing worker through core.goals.set_okrs. The linked task owner sync reads the Self
Company assignment in the Self worker, then changes only the Marketing task owner through
core.work_planning.apply. Every writer requires a current revision, request ID and reason, keeps a
retry receipt and history, and performs no provider refresh, publication, Calendar or credential change.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import sys
import time

from hole_mcp.security import Fault

ID = {"type": "string", "minLength": 1, "maxLength": 160, "pattern": r"^[A-Za-z0-9_.:@-]+$"}
WP = {"type": "string", "pattern": r"^wp_[a-f0-9]{24}$"}
DATE = {"type": "string", "format": "date", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
NDATE = {"anyOf": [DATE, {"type": "null"}]}
REV = {"type": "string", "pattern": r"^[0-9a-f]{64}$"}
REQ = {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{1,120}$"}
REASON = {"type": "string", "minLength": 1, "maxLength": 500}
EDIT = {"expected_revision": REV, "request_id": REQ, "reason": REASON}
IDS = {"type": "array", "items": ID, "maxItems": 64, "uniqueItems": True}
TXT = lambda n: {"type": "string", "maxLength": n}
GOAL_FIELDS = {
    "title": {"type": "string", "minLength": 1, "maxLength": 300}, "notes": TXT(10000),
    "status": {"enum": ["Backlog", "Active", "Scheduled", "Doing", "Paused"]},
    "target": {"type": "number"}, "baseline": {"anyOf": [{"type": "number"}, {"type": "null"}]},
    "metric_id": {"anyOf": [ID, {"type": "null"}]},
    "metric_window": {"enum": ["current_month", "goal_period", "latest"]},
    "metric_direction": {"enum": ["higher_better", "lower_better"]},
    "start_date": NDATE, "end_date": NDATE, "completion_criteria": {"type": "string", "minLength": 1, "maxLength": 2000},
    "review_date": NDATE, "strategy": TXT(10000), "key_actions": TXT(10000), "constraints": TXT(10000),
    "input_goal_ids": IDS, "goal_id": ID, "metric_ids": IDS, "project_ids": IDS, "task_ids": IDS,
    "progress_mode": {"enum": ["average_completion", "sum_completion", "lowest_completion"]},
    "weight": {"anyOf": [{"type": "number"}, {"type": "null"}]},
}


def obj(properties, required=(), **extra):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False, **extra}


GOAL_TYPE = {"enum": ["outcome", "input"]}
LIMIT_P = {"type": "integer", "minimum": 1, "maximum": 50}
OFFSET_P = {"type": "integer", "minimum": 0, "maximum": 10000}
PAID_MODEL = {"type": "string", "pattern": r"^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*){1,4}$", "maxLength": 160}
PAID_INPUT = {"type": "object", "maxProperties": 40}
BUDGET_KEY = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.:-]{2,119}$"}
PAID_CAP_MICROS = 30_000_000
PAID_LEDGER = "/var/lib/hole-mcp/production-workflow/paid-ledger.sqlite"
PATCH = obj(GOAL_FIELDS, minProperties=1)
SECTION = obj({"heading": {"type": "string", "minLength": 1, "maxLength": 160, "pattern": r"^[^\n]+$"},
               "body": TXT(10000)}, ["heading", "body"])
KR_PATCH = obj({"kr_id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{1,40}$"},
                "metric": {"type": "string", "pattern": r"^[a-z_]{1,40}$"},
                "target": {"type": "number", "minimum": 0}}, ["kr_id"], minProperties=2)
MONTH = {"type": "string", "pattern": r"^\d{4}-(0[1-9]|1[0-2])$"}
TEST_ID = {"type": "string", "pattern": r"^camp_[0-9]{1,8}$"}
DECIDED_BY = {"enum": ["autopilot", "Vincent", "Elle"]}   # v273 (H22-fix, release4-1202): who decided this Test change
DECIDED_NOTE = (" v273 (H22-fix): decided_by is required. Vincent or Elle: owner_instruction carries that person's own words"
                " (kept on the receipt). autopilot: accepted only when the autopilot's own last run (state/autoloop.json; read it"
                " with marketing_autopilot) planned exactly this change on this Test within 2 h, else not_the_machines_plan (409)."
                " A bot never decides a Test by itself.")
PLAN_MAX_AGE_S = 7200   # v273 (H22-fix): an autopilot plan row older than this is not the machine's current plan
_N = {"type": "number", "minimum": 0}
_PCT = {"type": "number", "minimum": 0, "maximum": 100}
_SPLIT = {"type": "object", "maxProperties": 16, "additionalProperties": _PCT}
QROW = obj({"n": {"type": "integer", "minimum": 1, "maximum": 40}, "post_id": TXT(120), "reel_url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 300},
            "published_at": TXT(40), "note": TXT(300), "caption": TXT(300), "rv_id": TXT(60), "ec_id": TXT(60),
            **{k: _N for k in ("views", "reach", "profile_visits", "link_clicks", "follows", "likes", "comments", "shares", "saves",
                               "avg_watch_seconds", "read_age_hours", "replays", "non_follower_reach")},
            **{k: _PCT for k in ("us_pct", "three_second_watch_pct", "skip_pct")},
            "geo": _SPLIT, "age": _SPLIT, "gender": _SPLIT}, minProperties=1)
CLUSTER_ID = {"type": "string", "pattern": r"^[A-Za-z0-9._-]{1,80}$"}
CONTENT_ID = {"type": "string", "pattern": r"^[A-Za-z0-9:._-]{1,120}$"}
CARD_ID = {"type": "string", "pattern": r"^(ICP|POS|BC)-[0-9]{1,4}$"}
PAGE_ID = {"type": "string", "pattern": r"^[A-Za-z0-9_-]{1,80}$"}
REEL_TAG = obj({"normalized_cluster_id": CLUSTER_ID, "performance_tag": TXT(60), "fit_grade": TXT(60),
                "us_fit_score": {"type": "number", "minimum": 0, "maximum": 100}, "selection_bucket": TXT(60), "operator_note": TXT(1000),
                **{k: TXT(1000) for k in ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff",
                                          "position_translation", "guardrail")}}, minProperties=1)
NUM0 = {"type": "number", "minimum": 0, "maximum": 100000000}
USR_LIB_NOTE = ' USR rule (owner 2026-10-19): a USR thesis controls only Outfit, Background and Presentation; language, music and CTA come from the source Reel. Every Reel DNA (EC) gets its own USR (its outfit + background, shared by all its RVs), filled every time a Reel is made and before first frame or storyboard work. During Qualification and later stages, iterate a thesis through a new package version (marketing_usr_package_save new_version=true), never by editing a produced one.'
USR_FAM = {"type": "string", "pattern": r"^[a-z][a-z0-9_]{1,39}$"}
WORDS_V212 = ("owner_instruction = the owner's (Vincent's) OWN words, quoted verbatim from his message (with time); never written, paraphrased or inferred by a bot. No bot may call this on its own initiative; an empty instruction is refused.")
PROVIDERS_V213 = ['mock', 'wavespeed_nano_banana', 'wavespeed_gpt_image', 'openai_gpt_image', 'google_nano_banana']
WORDS_V213 = ("owner_instruction = the owner's (Vincent's) OWN words, quoted verbatim from his message (with time); never written,"
              " paraphrased or inferred by a bot. No bot may call this on its own initiative; an empty instruction is refused.")
OWNER_NOTE = (" Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique"
              " request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected.")


@dataclass(frozen=True)
class Tool:
    name: str
    domain: str
    scope: str
    schema: dict
    description: str
    read_only: bool = False
    destructive: bool = False
    member_scoped: bool = True
    worker_only: bool = False


TOOLS = (
    Tool("self_goal_edit_context", "self", "self.tasks.write",
         obj({"goal_type": GOAL_TYPE, "goal_id": ID}, ["goal_type"]),
         "Read one Self outcome or input goal (or the creation contract when goal_id is omitted): current values, revision, relations,"
         " assignees, native history, metric options and money meanings (cumulative business profit after expenses vs revenue,"
         " Platform NET and monthly profit). Reports other members' workspaces that hold a goal with the same ID. Creates nothing.", True),
    Tool("self_goal_create", "self", "self.tasks.write",
         obj({"goal_type": GOAL_TYPE, "fields": PATCH, **EDIT}, ["goal_type", "fields", "expected_revision", "request_id", "reason"]),
         "Create one personal Self outcome goal (title, target, completion_criteria) or input goal (title, goal_id) through the app's"
         " own record service, with optional metric, dates and existing relations. expected_revision is self_goal_edit_context's"
         " creation_revision." + OWNER_NOTE),
    Tool("self_goal_update", "self", "self.tasks.write",
         obj({"goal_type": GOAL_TYPE, "goal_id": ID, "patch": PATCH, **EDIT}, ["goal_type", "goal_id", "patch", "expected_revision", "request_id", "reason"]),
         "Edit named fields of one personal Self outcome/input goal through the app's own record service. Unmentioned fields,"
         " relations, assignees, rewards and history are preserved; end_date sets the native Plan until; dates that are not a native"
         " month/quarter become custom dates. Completing a goal and shared Company goals stay in the app. Returns owner, goal ID,"
         " changed fields and the saved revision." + OWNER_NOTE, destructive=True),
    Tool("self_war_note_context", "self", "self.tasks.write",
         obj({"start_date": DATE, "end_date": DATE}, ["start_date"]),
         "Read the Self War Map month/quarter notes covering a date range with their revisions, plus the Marketing week (Monday–Sunday,"
         " New York) and Self planning-period boundaries. Self has no weekly note: a mismatch is reported, never silently changed.", True),
    Tool("self_war_note_save", "self", "self.tasks.write",
         {**obj({"period_type": {"enum": ["month", "quarter"]}, "period_key": DATE, "text": TXT(20000), "section": SECTION, **EDIT},
                ["period_type", "period_key", "expected_revision", "request_id", "reason"]),
          "oneOf": [{"required": ["text"]}, {"required": ["section"]}]},
         "Save the agreed plan into one explicit native Self War Map note (period_key = the native month/quarter start from"
         " self_war_note_context). section {heading, body} adds or replaces only that labelled section; text replaces the whole note."
         " Updates the existing note in place (no duplicate note), creates no task and changes no Calendar. Returns note ID, period,"
         " owner and saved revision." + OWNER_NOTE, destructive=True),
    Tool("self_company_owner_sync_context", "self", "self.tasks.write", obj({"task_id": WP}, ["task_id"]),
         "Owner's own workspace only: read the Company assignment of the Self task linked to one Marketing Weekly task (assigned"
         " member, device, whether the shared copy has reached the member's Self) and its revision. Creates nothing.",
         True, member_scoped=False),
    Tool("self_company_delivery_sync", "self", "self.tasks.write",
         obj({"task_id": WP, "preview": {"type": "boolean"}, "expected_revision": REV, "request_id": REQ, "reason": REASON}, []),
         "Deliver pending Company events (shared/assigned tasks) into a member's Self workspace with the app's own Company pull —"
         " the same sync their Self runs when opened — then read the task back (present, assigned to them, shown in their War Map)."
         " Pass member for a member's workspace. preview:true shows pending events, the read-back and the revision without applying."
         " Colliding local edits become native Company conflicts; nothing is overwritten or duplicated. No Calendar change."),
    Tool("self_task_time_block", "self", "self.tasks.write",
         obj({"task_id": ID, "start": {"type": "string", "maxLength": 40}, "end": {"type": "string", "maxLength": 40}, "clear": {"type": "boolean"},
              "preview": {"type": "boolean"}, "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["task_id"]),
         "Attach, move or clear the Calendar time block of an EXISTING Self task — never a second task or event. Personal task: sets"
         " its own start/end, and the Self app creates or moves the one Calendar event linked to it. Company task: the assignee's"
         " native work block (pass member for the assignee), reusing their existing block. Marketing War Map-only tasks are refused"
         " (their Marketing policy keeps them off Calendar). start/end are ISO date-times with a UTC offset. preview:true returns"
         " the current block and revision without saving."),
    Tool("self_task_calendar_policy_sync", "gateway", "self.tasks.write",
         obj({"task_id": ID, "preview": {"type": "boolean"}, "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["task_id"]),
         "Owner's workspace: apply the linked Marketing task's Calendar policy to this existing Self task now (the step the Self"
         " app runs when it next syncs Marketing). If Marketing says native_calendar, the Self task stops being War Map only and"
         " can take a time block; ID, dates, status, completion and links are unchanged. preview:true shows both policies and"
         " the Self revision.", member_scoped=False),
    Tool("self_task_calendar_policy_apply", "self", "self.tasks.write",
         obj({"task_id": ID, "marketing_policy": {"enum": ["native_calendar", "war_map_only", "default"]}, "preview": {"type": "boolean"},
              "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["task_id"]),
         "Private worker step of self_task_calendar_policy_sync.", worker_only=True, member_scoped=False),
    # ---- Release 47: metrics, fitness and meals (the app's own logObservation / fitness formula / meal estimate) ----
    Tool("self_metric_context", "self", "self.tasks.write", obj({"date": DATE}, ["date"]),
         "Read every Self metric for one day: its current value and source, whether it can be logged by hand (formula, Accounting and"
         " Marketing-synced metrics cannot), the day's revision and the app's fitness summary for that day. Creates nothing.", True),
    Tool("self_metric_log", "self", "self.tasks.write",
         obj({"date": DATE, "entries": {"type": "array", "minItems": 1, "maxItems": 20, "items": obj({"metric_id": ID,
              "value": {"anyOf": [{"type": "number"}, {"type": "boolean"}, {"type": "string", "maxLength": 2000}]}}, ["metric_id", "value"])},
              **EDIT}, ["date", "entries", "expected_revision", "request_id", "reason"]),
         "Log manual values for any Self metrics on one day through the app's own logger (one value per metric per day: a new log corrects"
         " that day's entry, never a duplicate). Fitness inputs make the app recalculate BMR, NEAT, deficit and ratios itself; its own"
         " evidence/reward rules run as in the app. Formula, Accounting and Marketing-synced metrics are refused. expected_revision comes"
         " from self_metric_context." + OWNER_NOTE),
    Tool("self_fitness_log", "self", "self.tasks.write",
         obj({"date": DATE, "inputs": obj({"body_weight_kg": {"type": "number", "minimum": 20, "maximum": 400}, "fitness_steps": {"type": "number", "minimum": 0, "maximum": 200000},
              "calories_intake": {"type": "number", "minimum": 0, "maximum": 20000}, "calories_burned": {"type": "number", "minimum": 0, "maximum": 20000},
              "protein_grams": {"type": "number", "minimum": 0, "maximum": 2000}, "body_fat_percent": {"type": "number", "minimum": 0, "maximum": 100},
              "waist_circumference_cm": {"type": "number", "minimum": 20, "maximum": 300}, "shoulder_width_cm": {"type": "number", "minimum": 10, "maximum": 300},
              "workout_done": {"type": "boolean"}, "jkd_boxing": {"type": "number", "minimum": 0, "maximum": 1440}}, minProperties=1), **EDIT},
             ["date", "inputs", "expected_revision", "request_id", "reason"]),
         "Log the day's Fitness tracker inputs (weight, steps, calories eaten/burned, protein, body fat, waist, shoulder width, workout done,"
         " JKD & Boxing) in one call; each corrects that day's entry. The app then recalculates BMR, NEAT, calorie deficit and the V-taper ratio"
         " itself (never written directly). Returns the recalculated summary. expected_revision comes from self_metric_context." + OWNER_NOTE),
    Tool("self_metric_definition_context", "self", "self.tasks.write", obj({"metric_id": ID}, []),
         "Read one metric definition and its revision (or, without metric_id, the creation revision and editable fields).", True),
    Tool("self_metric_definition_save", "self", "self.tasks.write",
         obj({"metric_id": ID, "fields": obj({"title": {"type": "string", "minLength": 1, "maxLength": 120}, "unit": {"type": "string", "maxLength": 40},
              "value_type": {"enum": ["number", "currency", "duration_minutes", "percent", "boolean", "text"]},
              "direction": {"enum": ["higher_better", "lower_better", "target_range"]},
              "aggregation": {"enum": ["sum", "average", "count_true", "percent_true", "min", "max", "last"]},
              "input_frequency": {"enum": ["daily", "weekly", "monthly"]}, "status": {"enum": ["Active", "Paused"]},
              "show_in_today_output": {"type": "boolean"}}, minProperties=1), **EDIT}, ["fields", "expected_revision", "request_id", "reason"]),
         "Create a personal Self metric (omit metric_id) or edit a manual metric's name, unit, type, direction, aggregation or frequency;"
         " Paused archives it. Formula, Accounting and synced metrics are managed by their source and refused." + OWNER_NOTE),
    Tool("self_fitness_summary", "self", "self.tasks.write", obj({"start_date": DATE, "end_date": DATE}, ["start_date"]),
         "Read the Fitness tracker for a day or up to 31 days: inputs, the app-calculated BMR/NEAT/deficit/ratios, Meal Logs (with"
         " revisions) and the fitness profile (with its revision).", True),
    Tool("self_fitness_profile_update", "self", "self.tasks.write",
         obj({"patch": obj({"height_cm": {"type": "number"}, "age": {"type": "number"}, "sex": {"enum": ["male", "female"]},
              "neat_step_multiplier": {"type": "number"}, "base_neat": {"type": "number"}, "thermic_food_ratio": {"type": "number"},
              "target_deficit": {"type": "number"}, "notifications_enabled": {"type": "boolean"},
              "calorie_reminder_time": {"type": "string", "pattern": r"^([01]\d|2[0-3]):[0-5]\d$"}, "workout_reminder_time": {"type": "string", "pattern": r"^([01]\d|2[0-3]):[0-5]\d$"}},
              minProperties=1), **EDIT}, ["patch", "expected_revision", "request_id", "reason"]),
         "Update the Fitness profile (height, age, sex, NEAT multiplier, base NEAT, thermic ratio, target deficit, reminders). The app"
         " recalculates today's fitness values itself. expected_revision is the profile revision from self_fitness_summary." + OWNER_NOTE),
    Tool("self_meal_log", "self", "self.tasks.write",
         obj({"action": {"enum": ["create", "update", "archive"]}, "meal_id": ID, "date": DATE,
              "meal": obj({"title": {"type": "string", "minLength": 1, "maxLength": 200}, "description": {"type": "string", "maxLength": 4000},
                           "calories": {"type": "number", "minimum": 0}, "protein_grams": {"type": "number", "minimum": 0},
                           "carbs_grams": {"type": "number", "minimum": 0}, "fat_grams": {"type": "number", "minimum": 0},
                           "confidence": {"type": "number", "minimum": 0, "maximum": 100}, "status": {"enum": ["Estimated", "Confirmed", "Ignored"]}}),
              **EDIT}, ["action", "expected_revision", "request_id", "reason"]),
         "Add a meal to Meal Logs (date, title, calories and optional macros) the way the app's meal estimate does it, so the day's calories"
         " and protein totals rise by the meal; edit a meal (totals move by the difference) or archive it (its amounts come off the day). Never"
         " hard-deletes. expected_revision: the day's meals_revision (create) or the meal's revision (update/archive) from self_fitness_summary." + OWNER_NOTE,
         destructive=True),
    # ---- Release 48: generic Self database rows ----
    Tool("self_database_rows", "self", "self.tasks.write",
         obj({"database_id": {"type": "string", "pattern": r"^db_[A-Za-z0-9_]{1,60}$"}, "limit": LIMIT_P, "offset": OFFSET_P, "include_archived": {"type": "boolean"}}, ["database_id"]),
         "Read the rows of one named Self workspace database (e.g. db_resistance, db_recovery, db_standards, db_time_sessions, db_projects)"
         " with its columns, each row's revision and whether it is writable here or has a dedicated tool. Use self_workspace_index for database ids.", True),
    Tool("self_database_row_save", "self", "self.tasks.write",
         obj({"database_id": {"type": "string", "pattern": r"^db_[A-Za-z0-9_]{1,60}$"}, "row_id": ID, "values": {"type": "object", "maxProperties": 60},
              "archive": {"type": "boolean"}, **EDIT}, ["database_id", "expected_revision", "request_id", "reason"]),
         "Add a row (omit row_id), update named columns of a row, or archive it (archive:true; never deleted) in a Self workspace database,"
         " checked against that database's columns and saved by the app's own record service (required fields, relations and its native"
         " follow-ups apply). Calculated columns, Company sharing and databases with dedicated tools (tasks, goals, notes, metrics, meals,"
         " fitness, floors, time labels, events) are refused. expected_revision: the row's revision, or the database's creation_revision for"
         " a new row, from self_database_rows." + OWNER_NOTE, destructive=True),
    # ---- Release 48: sleep, habits, morning routine, time report ----
    Tool("self_sleep_log_context", "self", "self.tasks.write", obj({"date": DATE}, ["date"]),
         "Read the Self sleep tracker for a wake date (that night, the last 14 nights and 7-day averages) with the night's revision.", True),
    Tool("self_sleep_log", "self", "self.tasks.write",
         obj({"date": DATE, "bedtime": {"type": "string", "maxLength": 40}, "wake_time": {"type": "string", "maxLength": 40},
              "awake_minutes": {"type": "integer", "minimum": 0}, "sleep_score": {"type": "integer", "minimum": 0, "maximum": 100},
              "rem_minutes": {"type": "integer", "minimum": 0}, "deep_minutes": {"type": "integer", "minimum": 0}, "awakenings": {"type": "integer", "minimum": 0},
              "notes": TXT(2000), **EDIT}, ["date", "bedtime", "wake_time", "expected_revision", "request_id", "reason"]),
         "Add or correct one night in the Self sleep tracker through the app (one entry per wake date; it also updates the Sleep hours"
         " metric as the app does). bedtime/wake_time are ISO date-times with a UTC offset." + OWNER_NOTE),
    Tool("self_habit_context", "self", "self.tasks.write", obj({"start_date": DATE, "end_date": DATE}, ["start_date"]),
         "Read Self habits and their check-ins for a date range, with revisions (and the revision to use for a day not yet logged).", True),
    Tool("self_habit_log", "self", "self.tasks.write",
         obj({"habit_id": ID, "date": DATE, "value": {"anyOf": [{"type": "boolean"}, {"type": "number"}]}, "skipped": {"type": "boolean"}, **EDIT},
             ["habit_id", "date", "value", "expected_revision", "request_id", "reason"]),
         "Tick, untick or set a habit for one day through the app's habit logger (one check-in per habit per day; linked metrics update as in"
         " the app)." + OWNER_NOTE),
    Tool("self_habit_save", "self", "self.tasks.write",
         obj({"habit_id": ID, "fields": obj({"title": {"type": "string", "minLength": 1, "maxLength": 200},
              "valueType": {"enum": ["boolean", "count", "duration", "quantity", "range"]},
              "scheduleType": {"enum": ["daily", "weekdays", "weekly_quota", "interval", "custom"]},
              "weekdays": {"type": "array", "items": {"type": "integer", "minimum": 0, "maximum": 6}, "maxItems": 7},
              "weeklyQuota": {"type": "integer", "minimum": 1}, "intervalDays": {"type": "integer", "minimum": 1},
              "minimum": {"type": "number"}, "target": {"type": "number"}, "ceiling": {"type": "number"}, "metricId": ID, "goalId": ID, "projectId": ID,
              "contributesToFloor": {"type": "boolean"}, "recoveryBehavior": {"enum": ["required", "optional", "skip"]}, "active": {"type": "boolean"}}, minProperties=1),
              **EDIT}, ["fields", "expected_revision", "request_id", "reason"]),
         "Create a habit (omit habit_id; expected_revision = creation_revision from self_habits) or edit one; active:false archives it."
         " Validated by the app's habit schema." + OWNER_NOTE),
    Tool("self_morning_routine", "self", "self.tasks.write", obj({"date": DATE}, ["date"]),
         "Read the morning routine checklist and check states for a day, with its revision (read only).", True),
    Tool("self_morning_check", "self", "self.tasks.write",
         obj({"item_id": ID, "date": DATE, "completed": {"type": "boolean"}, **EDIT}, ["item_id", "date", "completed", "expected_revision", "request_id", "reason"]),
         "Check or uncheck one morning routine item for a day through the app (its XP/coin rules apply as in the app)." + OWNER_NOTE),
    # ---- Release 49: Marketing qualification read (the Tests page's manual Insights entry) ----
    Tool("marketing_qualification_read_context", "marketing", "marketing.tasks.write", obj({"test_id": TEST_ID}, ["test_id"]),
         "Read one Reel Test's structured qualification read (each Reel's views, reach, organic US %, watch time, shares, follows,"
         " audience splits), the gate it produces, the owner call, the fields Zernio fills vs the ones typed from Instagram Insights,"
         " and the revision for marketing_qualification_read_save. No provider refresh.", True),
    Tool("marketing_qualification_read_save", "marketing", "marketing.tasks.write",
         {**obj({"test_id": TEST_ID, "row": QROW, "match_n": {"type": "integer", "minimum": 1, "maximum": 40},
                 "remove_n": {"type": "integer", "minimum": 1, "maximum": 40}, **EDIT}, ["test_id", "expected_revision", "request_id", "reason"]),
          "oneOf": [{"required": ["row"]}, {"required": ["remove_n"]}]},
         "Record the manual Insights read for one Reel of a Test, exactly like the Tests page form: add a Reel, or edit one (found by"
         " match_n, else n, post_id or reel_url; fields sent empty are cleared, others kept). remove_n marks that Reel removed from the"
         " read (the row and every earlier read stay in the Test's read history; nothing is deleted). The app re-scores the gate."
         " Zernio-filled numbers can be corrected here; no provider is called." + OWNER_NOTE, destructive=True),
    Tool("marketing_qualification_decision", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "value": {"anyOf": [{"enum": ["QUALIFY", "V2", "REPLACE", "PASS", "FAIL"]}, {"type": "null"}]},
              "basis": TXT(500), "decided_by": DECIDED_BY, "owner_instruction": TXT(400), **EDIT},
             ["test_id", "value", "decided_by", "expected_revision", "request_id", "reason"]),
         "Record the owner's call on a Reel Test (qualification: QUALIFY, V2 or REPLACE; later stages: PASS or FAIL; null clears it),"
         " as the Tests page buttons do. Stage A is judged on Attention, USR (qualified EC = strong + USR >= 30%) and its 3,000 reach floor; PVR is evidence only until Stage B (owner 2026-10-26), so A_PASS_PENDING_PVR is retired. Qualification has no reach floor: a Reel under 100 views is LOW_VIEWS and does not count. A passing Qualification read is never qualified automatically: QUALIFY is the owner's call 72 h after the last Reel. It overrides the KPI score in the gate; the readings are unchanged. Owner-only." + DECIDED_NOTE + OWNER_NOTE,
         destructive=True),
    # ---- Release 50: Strategy Clusters, ICP/Position cards, link pages (owner-approved grants 2026-10-18) ----
    Tool("marketing_cluster_edit_context", "marketing", "marketing.tasks.write",
         obj({"cluster_id": CLUSTER_ID, "content_id": CONTENT_ID, "limit": LIMIT_P, "offset": OFFSET_P}, []),
         "Read Strategy Clusters for editing: without arguments the cluster list; with cluster_id that cluster's saved source Reels"
         " (paged) and the cluster revision for adding a Reel; with content_id one source Reel and its revision for tagging. v210:"
         " every source Reel row has used / used_by (EC ids) / use_count / uses_remaining (an EC card or a published Reel's"
         " lineage names it, incl. qualification ECs) and each cluster a source_use summary {total, judged, unscored, used,"
         " unused_ready}.", True),
    Tool("marketing_cluster_reel_tag", "marketing", "marketing.tasks.write",
         obj({"content_id": CONTENT_ID, "patch": REEL_TAG, **EDIT}, ["content_id", "patch", "expected_revision", "request_id", "reason"]),
         "Tag or re-tag one saved source Reel through the app's cluster service: move it to another cluster (normalized_cluster_id),"
         " set its performance tag, fit grade, US-fit score, selection bucket, operator note or its H/S/T/A/Q/P breakdown. Saved as an"
         " operator override; the source evidence snapshot is never changed and nothing is deleted." + OWNER_NOTE, destructive=True),
    Tool("marketing_production_factory_update", "marketing", "marketing.tasks.write",
         obj({"profile_id": ID,
              "patch": obj({"weekly_reel_target": {"type": "integer", "minimum": 0, "maximum": 100},
                            "cluster_allocations": {"type": "array", "maxItems": 3, "items": obj({"cluster_id": CLUSTER_ID, "weekly_reels": {"type": "integer", "minimum": 0, "maximum": 100},
                              "requested_state": {"enum": ["active", "paused", "retirement_requested"]}, "note": TXT(500)},
                             ["cluster_id", "weekly_reels"])}},
                           [], minProperties=1),
              "owner_instruction": TXT(300), **EDIT}, ["profile_id", "patch", "expected_revision", "request_id", "reason"]),
         "v210 (owner): set one account's Production plan: cluster_allocations (up to 3 clusters, weekly_reels each, requested_state"
         " active/paused/retirement_requested, note) and/or weekly_reel_target, through the dashboard's own Production factory"
         " service. expected_revision = the account's plan_revision from marketing_production_factory (stale -> refused). Every"
         " cluster must exist and be active (not MERGED/FROZEN/ARCHIVED) and be confirmed for Production on that account (a"
         " protected Production cluster); active allocations cannot exceed weekly_reel_target. When the weekly target changes"
         " and fresh ECs + variants no longer add up, the split is derived from the Test design (fresh ECs = ceil(target / RVs per"
         " EC)). Protected fields (protected_production, test_ids, measured_metrics, test_results, stage_transitions) and each"
         " cluster's protected flag are never touched. Idempotent per request_id; every save adds a plan history entry."
         + OWNER_NOTE),
    Tool("marketing_production_owner_override", "marketing", "marketing.tasks.write",
         obj({"profile_id": ID, "cluster_id": CLUSTER_ID, "format": TXT(200), "owner_instruction": TXT(1000), "request_id": REQ,
              "reason": REASON}, ["profile_id", "cluster_id", "owner_instruction", "request_id", "reason"]),
         "v212 OWNER OVERRIDE (grant): make one ACTIVE Strategy Cluster confirmed Production on one account WITHOUT a Stage A"
         " PASS. Creates a clean protected Production Test named '... · Production (owner override)' whose provenance is"
         " owner_override (production_source_evidence_result OWNER_OVERRIDE + the stored quote); no Stage A result, gate or"
         " A_PASS is written. Afterwards marketing_production_factory shows the cluster with owner_override true,"
         " marketing_production_factory_update accepts it and ECs can be assigned to the new Test (EC stage must be"
         " production). format is optional when the account already has a Test/Qualification for that cluster (its format is"
         " used). Refused for MERGED/FROZEN/ARCHIVED clusters and for clusters already in Production. Idempotent per request_id;"
         " a second grant while one is active returns it. Undo: marketing_production_owner_override_revoke. " + WORDS_V212 + OWNER_NOTE,
         destructive=True),
    Tool("marketing_production_owner_override_revoke", "marketing", "marketing.tasks.write",
         obj({"override_id": TXT(80), "profile_id": ID, "cluster_id": CLUSTER_ID, "owner_instruction": TXT(1000), "request_id": REQ,
              "reason": REASON}, ["owner_instruction", "request_id", "reason"]),
         "v212 OWNER OVERRIDE (revoke): end an active owner Production override (override_id, or profile_id + cluster_id)."
         " Its Production Test turns off (protected_production false, active false), the cluster's Production plan allocation"
         " is dropped (plan history entry) and the cluster is no longer confirmed Production. The audit stays. " + WORDS_V212 + OWNER_NOTE,
         destructive=True),
    Tool("marketing_usr_package_unbind", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "package_id": ID, "version": {"type": "integer", "minimum": 1}, "owner_instruction": TXT(1000),
              "request_id": REQ, "reason": REASON}, ["test_id", "package_id", "version", "owner_instruction", "request_id", "reason"]),
         "v212 (owner): remove one Test version's USR package binding (the row marketing_usr_packages lists under bindings)."
         " Package versions, assets and frozen produced outputs stay; refused while the Test's own usr_package still points at"
         " it or the USR workflow holds produced outputs/jobs for that Test. Logged in state/usr_unbind_log.jsonl. " + WORDS_V212 + OWNER_NOTE,
         destructive=True),
    Tool("marketing_usr_mappings_clear", "marketing", "marketing.tasks.write",
         obj({"package_id": ID, "version": {"type": "integer", "minimum": 1}, "expected_revision": {"type": "integer", "minimum": 0},
              "clear_ec_ids": {"type": "array", "maxItems": 50, "items": ID}, "owner_instruction": TXT(1000), "request_id": REQ,
              "reason": REASON}, ["package_id", "version", "expected_revision", "owner_instruction", "request_id", "reason"]),
         "v212 (owner): clear ALL EC mappings of one USR package version (mappings[version] -> {}) with one library history"
         " event listing the cleared ECs and their picks. expected_revision = the library revision (marketing_usr_library)."
         " A produced/frozen version is refused. clear_ec_ids (optional): EC cards whose usr_package still points at this"
         " version get usr_package cleared; their stage, cluster and Test assignment stay. " + WORDS_V212 + OWNER_NOTE,
         destructive=True),
    Tool("marketing_usr_frame_audit", "marketing", "marketing.tasks.write",
         obj({"action": {"enum": ["start", "skip"]}, "ec_id": ID, "job_id": TXT(120), "test_id": TEST_ID,
              "frame_path": {"type": "string", "maxLength": 400, "pattern": r"^/[A-Za-z0-9_./ -]+$"},
              "dry_run": {"type": "boolean"}, "skip_reason": TXT(500), "request_id": REQ, "reason": REASON},
             ["action", "ec_id", "request_id", "reason"]),
         "v215 USR first-frame audit (Producer step BEFORE Kling, every Reel, once marketing_usr_frame_config enabled=true)."
         " Motion, script, timing and source choice are never changed; only the first frame's outfit, background and US cues"
         " (US flag, US street signs, storefronts, plates). action=start (frame_path optional): 1) the server takes the SOURCE"
         " Reel's own first frame and the Grok Analyst scores it (score_save attempt=0); 2) >= 75 = KEEP the source outfit +"
         " background and only add small US cues; under 75 = VAULT package (outfit/background of the best vault winner by real"
         " 48h US%) on about 4 of every 5 Reels per account, DISCOVERY (an outfit/background idea not yet in the vault) on every"
         " 5th (config discovery_every); no source score in time = keep, flagged usr_source_unscored; 3) ONE image edit makes the"
         " ref pic: her identity photo + the source first frame -> face swap AND the changes together (v229 provider order,"
         " Vincent 2026-10-29 06:52 ICT \"Higgsfield-first with WaveSpeed fallback\": HIGGSFIELD FIRST - the Grok Producer makes"
         " it on its user-Higgsfield connector from the bridge_higgsfield_jobs step=first_frame row (Nano Banana 2.1; GPT Image"
         " 2.5 only when picked) and attaches it (status awaiting_image_generation); the server never calls Higgsfield. WAVESPEED"
         " = the fallback: when Higgsfield fails (auth, low credits, an error; attach failed=true) or gives no image within"
         " higgsfield_wait_min, the server makes the same edit ONCE on its WaveSpeed key (Nano Banana 2.1 -> GPT Image 2.5),"
         " recorded on the audit (higgsfield_failures, flag usr_frame_higgsfield_fallback); nsfw never falls back. Swaps (source"
         " < 75) follow the same order. Neutral face, source pose/crop/lighting); 4) the Analyst scores it (>= 75"
         " pass; under 75 redo, max 2 redos; then the best frame goes on flagged usr_frame_flagged). frame_path = a frame with her"
         " already swapped in (job folder incl. /home/reels/.dot-bridge/work/<job>/output|work, or /var/lib/reel-sources): that"
         " frame is edited alone instead. Poll marketing_usr_frame_status(ec_id); when status is pass/flagged use ref_pic:"
         " bridge_grok_kling_upload(path=ref_pic) -> image_1 of Kling 4.0 Omni, and pass ec_id to bridge_grok_kling."
         " action=skip: the image model is unavailable -> flag usr_frame_skipped and go on with the normal first frame (Kling is"
         " never blocked). Audit off -> status off, change nothing in the job. dry_run=true returns both branches (source >= 75"
         " and under 75) with the edit prompt, nothing written. Idempotent per ec_id + job_id."),
    Tool("marketing_usr_frame_status", "marketing", "marketing.tasks.write",
         obj({"ec_id": ID, "audit_id": TXT(40), "job_id": TXT(120)}),
         "v215: one EC's USR first-frame audit (status queued_source | awaiting_source_score | awaiting_image_generation (v229:"
         " Higgsfield first) | queued_generation (WaveSpeed: the fallback) | generating | awaiting_score | pass | flagged | skipped;"
         " source_frame = attempt 0 with its score and a 15-minute image link; the mode keep/vault/discovery/swap with the changes;"
         " every attempt with provider (higgsfield / wavespeed_*; fallback_from + higgsfield_failure on a fallback)/score/feedback"
         " and an image link, edit_provider, higgsfield_failures, ref_pic path, next"
         " step), or with no ec_id/audit_id: enabled, config, image providers (which key each needs), frames waiting for the"
         " Analyst's score. Read only.", True),
    Tool("marketing_usr_frame_score_save", "marketing", "marketing.tasks.write",
         obj({"audit_id": TXT(40), "attempt": {"type": "integer", "minimum": 0, "maximum": 10},
              "score": {"type": "integer", "minimum": 0, "maximum": 100},
              "must_keep_missing": {"type": "array", "maxItems": 12, "items": TXT(80)},
              "breakdown": obj({"cultural_specificity": {"type": "integer", "minimum": 0, "maximum": 25},
                                "western_aesthetic": {"type": "integer", "minimum": 0, "maximum": 15},
                                "persona": {"type": "integer", "minimum": 0, "maximum": 10}}),
              "feedback": TXT(1000), "request_id": REQ, "reason": REASON}, ["audit_id", "attempt", "feedback", "request_id", "reason"]),
         "v215 (Grok Analyst, the only scorer): the US-fit score of one USR first frame with the existing us-culture-rubric,"
         " still-frame axes only (cultural_specificity 0-25, western_aesthetic 0-15, persona 0-10, rescaled to 0-100), or score"
         " 0-100 directly. Look at the image first (marketing_usr_frame_status(audit_id) gives the links). attempt=0 = the"
         " SOURCE Reel's own first frame (judge its outfit + background): >= 75 keeps them (US cues only), under 75 the server"
         " applies a vault/discovery package. attempt 1-3 = the ref pic: >= 75 passes; under 75 your feedback (what is not"
         " American enough / what to fix) drives the redo, max 2 redos, then the best-scoring frame goes on flagged."
         " request_id must start with grok-analyst- (e.g. grok-analyst-ufs-<audit_id>-a<attempt>). One score per attempt."
         " v220 swap first frames (source < 75, made on Higgsfield): also check every MUST KEEP object of the Reel brief"
         " (marketing_usr_frame_status -> must_keep) is in the frame; list the missing ones in must_keep_missing (any missing ="
         " fail, like < 75). A fail gets one retry on the same library pick, then the next pick."),
    Tool("marketing_usr_vault", "marketing", "marketing.tasks.write",
         obj({"view": {"enum": ["vault", "winners", "remakes", "lessons", "lessons_dry_run"]}, "cluster": CLUSTER_ID, "ec_id": ID,
              "limit": {"type": "integer", "minimum": 1, "maximum": 200}}, ["view"]),
         "v213 USR frame vault (state/usr_library.json frame_vault): every source frame and ref pic made for a Reel, linked to"
         " its EC/Test/source/package with tags (outfit, background, US cues), Analyst score, chosen flag and the 48h US% reads"
         " (>= 50% US = winner, like De2nBsFDReD 61%). remakes = Reels whose 48h US% is under the guide's USR line (30%) queued"
         " for a remake with the best vault frame/package (queue only). lessons = current USR lessons (keep/candidate/retired);"
         " lessons_dry_run = what the weekly update would change (min sample 3 Reels). Read only.", True),
    Tool("marketing_usr_lessons_update", "marketing", "marketing.tasks.write",
         obj({"overrides": {"type": "array", "maxItems": 20, "items": obj({"lesson_id": TXT(120), "status": {"enum": ["keep", "candidate", "retired"]}},
                                                                            ["lesson_id", "status"])},
              "owner_instruction": TXT(1000), "request_id": REQ, "reason": REASON}, ["request_id", "reason"]),
         "v213 weekly USR lessons update (Grok Analyst, Routine C Mondays; a server backstop runs it if missed 7 days): ranks"
         " every first-frame detail by USR lift from our 48h reads (vault frames + USR evidence Reels) and US-heavy market"
         " Reels, keeps the top 5 per family, retires weak ones (lift <= -5 pts or mean under 30%; history kept). A detail is"
         " never ranked or retired on fewer than 3 Reels. The Producer's audit always reads the latest lessons. Routine runs:"
         " request_id grok-analyst-... . overrides (force keep/candidate/retired) are the OWNER's call: owner_instruction ="
         " the owner's own words, verbatim; refused when empty."),
    Tool("marketing_usr_market_reel_flag", "marketing", "marketing.tasks.write",
         obj({"content_id": {"type": "string", "minLength": 5, "maxLength": 200, "pattern": r"^[A-Za-z0-9_:./?=&%-]+$"},
              "us_signal": obj({"us_comment_share": {"type": "integer", "minimum": 0, "maximum": 100}, "us_creator": {"type": "boolean"},
                                "evidence": TXT(1000)}, ["evidence"]),
              "tags": obj({"outfit": {"type": "array", "maxItems": 8, "items": TXT(120)},
                           "background": {"type": "array", "maxItems": 8, "items": TXT(120)},
                           "us_cues": {"type": "array", "maxItems": 8, "items": TXT(120)}}),
              "note": TXT(500), "request_id": REQ, "reason": REASON}, ["content_id", "us_signal", "tags", "request_id", "reason"]),
         "v213 (Grok Analyst, during source/market reads): flag a market Reel whose audience is clearly American (US-heavy"
         " comments: us_comment_share >= 50, or a US creator) with the first-frame details it shows (outfit, background, US"
         " cues). It feeds the weekly USR lessons as market evidence. request_id must start with grok-analyst-."),
    Tool("marketing_usr_frame_config", "marketing", "marketing.tasks.write",
         obj({"patch": obj({"enabled": {"type": "boolean"}, "provider": {"enum": PROVIDERS_V213},
                            "fallback_provider": {"enum": PROVIDERS_V213 + [""]}, "face_ref": {"type": "string", "maxLength": 300, "pattern": r"^/[A-Za-z0-9_./-]+$"},
                            "identity_ref": {"type": "string", "maxLength": 300, "pattern": r"^/[A-Za-z0-9_./-]+$"},
                            "discovery_every": {"type": "integer", "minimum": 2, "maximum": 20},
                            "score_wait_min": {"type": "integer", "minimum": 5, "maximum": 240}, "analyst_cards": {"type": "boolean"},
                            "swap_first_frame": {"type": "boolean"}, "swap_image_model": {"enum": ["nano_banana_2_1", "gpt_image_2_5"]},
                            "swap_max_picks": {"type": "integer", "minimum": 1, "maximum": 5},
                            "provider_order": {"type": "array", "minItems": 1, "maxItems": 2, "items": {"enum": ["higgsfield", "wavespeed"]}},
                            "higgsfield_wait_min": {"type": "integer", "minimum": 10, "maximum": 240}}),
              "owner_instruction": TXT(1000), "request_id": REQ, "reason": REASON}, ["patch", "owner_instruction", "request_id", "reason"]),
         "v213 OWNER: the USR first-frame audit switch. enabled=true makes the audit a required Producer step before every Kling"
         " video call (the bridge refuses a Kling video call for an EC without a resolved audit); false = the Producer works"
         " exactly as before. v229 provider_order (default [\"higgsfield\", \"wavespeed\"]): Higgsfield first on the Grok"
         " Producer's connector, the server's WaveSpeed key once as the fallback (failure or no image within higgsfield_wait_min,"
         " default 30); [\"wavespeed\", \"higgsfield\"] reverses it. provider / fallback_provider = the WaveSpeed step's models:"
         " wavespeed_nano_banana (default), wavespeed_gpt_image (backup), mock,"
         " openai_gpt_image (needs OPENAI_API_KEY), google_nano_banana (needs GEMINI_API_KEY). v215: discovery_every (default 5"
         " = discovery on 1 of every 5 under-75 Reels per account, vault on the rest); identity_ref (image 1 of the one edit,"
         " default /var/lib/story-images/refs/identity.jpg). The 75 gate, keep-original 75, 2 redos, 50% winner and 30% remake"
         " lines are rule values (a release changes them). " + WORDS_V213 + OWNER_NOTE, destructive=True),
    # ---- v220 (task_v220): Reel brief, look library, swap first frame, Genjutsu Lite variants, plain test labels ----
    Tool("marketing_reel_brief", "marketing", "marketing.tasks.write",
         obj({"content_id": {'type': 'string', 'minLength': 5, 'maxLength': 200, 'pattern': r'^[A-Za-z0-9_:./?=&%-]+$'}}, ["content_id"]),
         "v220: the Reel brief of one source / winning Reel (ig:SHORTCODE, shortcode or URL): MUST KEEP (key objects with"
         " bounding box + timestamp and a 15-minute crop link, setting, props, motion, framing) and CAN CHANGE (outfit,"
         " background style). The Analyst watches each source ONCE; every copy and variant reuses it. status missing = how to"
         " make it. Read only.", True),
    Tool("marketing_reel_brief_save", "marketing", "marketing.tasks.write",
         obj({"content_id": {'type': 'string', 'minLength': 5, 'maxLength': 200, 'pattern': r'^[A-Za-z0-9_:./?=&%-]+$'},
              "brief": obj({"summary": TXT(800), "pose": TXT(300), "duration_s": {"type": "number", "minimum": 0, "maximum": 600},
                            "must_keep": obj({"objects": {"type": "array", "maxItems": 12, "items": obj({
                                                 "name": TXT(80), "why": TXT(300), "at": {"type": "number", "minimum": 0, "maximum": 600},
                                                 "until": {"type": "number", "minimum": 0, "maximum": 600},
                                                 "bbox": {"type": "array", "minItems": 4, "maxItems": 4, "items": {'type': 'number', 'minimum': 0, 'maximum': 1}}}, ["name"])},
                                              "setting": TXT(600), "props": {"type": "array", "maxItems": 12, "items": TXT(120)},
                                              "motion": TXT(600), "framing": TXT(400), "other": {"type": "array", "maxItems": 10, "items": TXT(200)}}),
                            "can_change": obj({"outfit": TXT(400), "background_style": TXT(400),
                                               "other": {"type": "array", "maxItems": 10, "items": TXT(200)}}),
                            "frames_seen": {"type": "array", "minItems": 3, "maxItems": 40, "items": obj({"at": {"type": "number", "minimum": 0, "maximum": 600}, "seen": TXT(300)}, ["at", "seen"])},
                            "transcript": {"type": "array", "maxItems": 80, "items": obj({"start": {"type": "number"}, "end": {"type": "number"}, "text": TXT(400)})}},
                           ["must_keep", "can_change", "frames_seen"]),
              "replace": {"type": "boolean"}, "request_id": REQ, "reason": REASON}, ["content_id", "brief", "request_id", "reason"]),
         "v220 (Grok Analyst; request_id grok-analyst-...): after WATCHING the Reel once (marketing_reel_media_link: look and"
         " listen), save its brief: must_keep {objects [{name, why, at (s), bbox [x, y, w, h] as 0-1 shares of the frame}],"
         " setting, props, motion, framing} = what the Reel relies on and a swap must keep; can_change {outfit,"
         " background_style} = what a swap may change; frames_seen (>= 3) + transcript. The server cuts each object with a"
         " bbox + time out of the source (crop = an image ref of the swap first frame). Once per source: a second save returns"
         " the stored brief (cached) unless replace=true with a reason. " + 'Vincent 2026-10-28 ICT: 19:44 "if its under 75 it swap out using wan 3.0 or kling if needed , the model are multimodal" / 19:49 "for variants u dont need to u only swap out her oufits while keepign the oriignal one" / 19:56 "identity + oufit + background + specific objects if the video does incluede the objects" / 20:06 "yes build it".'),
    Tool("marketing_look_library", "marketing", "marketing.tasks.write",
         obj({"family": {"enum": ["outfit", "background"]}, "include_retired": {"type": "boolean"}, "links": {"type": "boolean"}}),
         "v220 look library (state/look_library.json): outfits and backgrounds, each with its image, plain tag (e.g. 'Miami"
         " balcony night', 'red mini dress') and USR record (tests, uses, 48h reads, wins at 50%+ US, avg USR). Listed in the"
         " picker's order: untested first, then avg USR, then wins (the swap first frame and the outfit variants take the"
         " first ready entry). links=true adds 15-minute image links. Read only.", True),
    Tool("marketing_look_library_save", "marketing", "marketing.tasks.write",
         obj({"action": {"enum": ["add", "edit", "retire", "activate"]}, "family": {"enum": ["outfit", "background"]},
              "tag": TXT(80), "description": TXT(600), "image_path": {'type': 'string', 'maxLength': 400, 'pattern': r'^/[A-Za-z0-9_./ -]+$'}, "image_url": {'type': 'string', 'maxLength': 2000, 'pattern': r'^https://\S+$'},
              "entry_id": {'type': 'string', 'pattern': r'^LK-[0-9a-f]{6,16}$'}, "dry_run": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["action", "request_id", "reason"]),
         "v220: add (family + tag + image_path on the server or an https image_url; the server fetches and checks the image"
         " within ~1 min), edit (tag / description / image), retire or activate a look-library entry. Retired entries are"
         " never picked; history is kept. Producer, Analyst, Strategist or COS. dry_run=true = check only."),
    Tool("marketing_outfit_variant_prep", "marketing", "marketing.tasks.write",
         obj({"job_id": {'type': 'string', 'pattern': r'^job-[0-9]{8}-[a-z0-9-]{1,80}$'}, "ec_id": ID, "video_path": {'type': 'string', 'maxLength': 400, 'pattern': r'^/[A-Za-z0-9_./ -]+$'}, "content_id": {'type': 'string', 'minLength': 5, 'maxLength': 200, 'pattern': r'^[A-Za-z0-9_:./?=&%-]+$'},
              "outfit_id": {'type': 'string', 'pattern': r'^LK-[0-9a-f]{6,16}$'}, "count": {"type": "integer", "minimum": 1, "maximum": 3}, "winner_note": TXT(500),
              "dry_run": {"type": "boolean"}, "request_id": REQ, "reason": REASON}, ["job_id", "ec_id", "request_id", "reason"]),
         "v220 Genjutsu Lite outfit variants of a WINNING Reel (Grok Producer / COS; request_id grok-producer-... or"
         " grok-chief-...): ONLY her outfit changes, the original Reel stays (no new first frame). Give the winning Reel as"
         " video_path (its file: the job folder or /var/lib/reel-sources) or content_id (the posted winner). The EC needs a 48h"
         " read at 50%+ US, else winner_note (who called it a winner). Outfits come from the look library (untested first;"
         " outfit_id forces one). The server preps each variant (signed links: winning Reel + identity + outfit image, the"
         " Genjutsu Lite params) as a step=variant row of bridge_higgsfield_jobs(job_id) inside the claimed grok job; you"
         " generate on your Higgsfield connector and bridge_higgsfield_attach(step=variant). No generation here, no credits."),
    Tool("marketing_test_labels", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID}),
         "v224 readable test names: 'account · idea · date' (e.g. 'IG8 · C5 Direct Everyday Address (Qualification) · Oct 20')"
         " + a plain status ('Reading at 48h', 'Won - making variants', 'Parked', ...) per Test; change = the v220 swap /"
         " variable change. Use the name + status everywhere you show a Test (cards, prints, reports); the Test ID (camp_00XX)"
         " is the internal id only (tool calls, a trailing '(camp_0010)' if needed). Read only.", True),
    # ---- v224 (task_v224): competitor ICP + POS read, market desire bank, cluster desire tag, 30-day model check ----
    Tool("marketing_competitor_reads", "marketing", "marketing.tasks.write",
         obj({"handle": {'type': 'string', 'pattern': r'^@?[A-Za-z0-9_.]{1,60}$'}}, []),
         "v224 every competitor we hold material on (research list + creators with analysed Reels): analysed_reels,"
         " processable (3+ analysed Reels), read = missing / current / stale (the dossier refreshed since the read), due ="
         " processable and no current read, core_desire, desire_group, confidence; counts. handle = that one competitor's"
         " full stored read. Grok Analyst: work the due list (oldest stale / missing first). Read only.", True),
    Tool("marketing_competitor_read_prep", "marketing", "marketing.tasks.write",
         obj({"handle": {'type': 'string', 'pattern': r'^@?[A-Za-z0-9_.]{1,60}$'}}, ["handle"]),
         "v224 the Analyst's inputs for one competitor's ICP + POS read (server prep only, no model): card / bio, research"
         " row, profile grid paths, up to 20 of her analysed Reels (recent + outliers first: hook, what happens, persona_tags,"
         " source_position, cluster, views, contact sheet), the cluster catalog, the bank's existing desire groups and the"
         " dossier fingerprint to pass back on save. Read only.", True),
    Tool("marketing_competitor_read_save", "marketing", "marketing.tasks.write",
         obj({"handle": {'type': 'string', 'pattern': r'^@?[A-Za-z0-9_.]{1,60}$'}, "fingerprint": {'type': 'string', 'pattern': r'^[0-9a-f]{16}$'},
              "read": obj({"core_desire": TXT(220), "desire_group": TXT(60),
                           "pos": obj({"remembered_for": TXT(300), "bio": TXT(300), "grid": TXT(300), "persona": TXT(300)}, ["remembered_for"]),
                           "evidence_reel_ids": {"type": "array", "minItems": 2, "maxItems": 12, "items": {'type': 'string', 'pattern': r'^(ig:)?[A-Za-z0-9_-]{5,40}$'}},
                           "confidence": {"enum": ["low", "medium", "high"]}},
                          ["core_desire", "desire_group", "pos", "evidence_reel_ids", "confidence"]),
              "request_id": REQ, "reason": REASON}, ["handle", "fingerprint", "read", "request_id", "reason"]),
         "v224 (Grok Analyst only; request_id grok-analyst-...): save one competitor's account-level read after LOOKING at"
         " her grid / bio and her Reels (marketing_competitor_read_prep, marketing_competitor_dossier): core_desire = ONE line,"
         " the fantasy / desire she sells; desire_group = the bank group (reuse an existing group name for the same desire);"
         " pos = what she is remembered for (remembered_for + bio / grid / persona); evidence_reel_ids = 2+ of her analysed"
         " Reels; confidence. fingerprint = the prep's; a changed dossier is refused (prep again). A new save replaces the"
         " old read (history kept). Reel traits are cluster traits; low US% is a USR package, never ICP. " + 'Vincent 2026-10-28 22:04 ICT "Idk u decide lets close all the loops" (COS decided, task_v224).'),
    Tool("marketing_market_pack", "marketing", "marketing.tasks.write",
         obj({"handle": {'type': 'string', 'pattern': r'^@?[A-Za-z0-9_.]{1,60}$'}}, ["handle"]),
         "v253 (Market bot) one WATCHED creator's fresh pack from what hole.fm scrapes now: her numbers (followers + series, usual"
         " views, Reels per week), bio, link, profile grid (newest posts' thumbnails, pinned first), the 10 newest Reels + the 5 biggest"
         " outliers with their labels and transcripts, the fingerprint to pass back on save, ready / feed_stale. Read only.", True),
    Tool("marketing_market_view", "marketing", "marketing.tasks.write",
         obj({}, []),
         "v253 (Market bot) the market record: cards by creator, memos by week, workshop options by desire, the bet ledger and its"
         " score (Stage A pass share of backed Tests vs the rest, 3+ judged each side), what you owe now (due), and the trends summary."
         " Read only.", True),
    Tool("marketing_market_card_save", "marketing", "marketing.tasks.write",
         {'type': 'object', 'properties': {'handle': {'type': 'string', 'pattern': '^@?[A-Za-z0-9_.]{1,60}$'}, 'fingerprint': {'type': 'string', 'pattern': '^[0-9a-f]{16}$'}, 'card': {'type': 'object', 'properties': {'core_desire': {'type': 'string', 'maxLength': 220}, 'desire_group': {'type': 'string', 'maxLength': 60}, 'format': {'type': 'string', 'maxLength': 120}, 'style': {'type': 'string', 'maxLength': 200}, 'job': {'type': 'string', 'maxLength': 200}, 'role': {'type': 'string', 'maxLength': 200}, 'voice': {'type': 'string', 'maxLength': 200}, 'pillars': {'type': 'string', 'maxLength': 300}, 'extra': {'type': 'string', 'maxLength': 200}, 'not': {'type': 'string', 'maxLength': 200}, 'remembered_for': {'type': 'string', 'maxLength': 300}, 'proof': {'type': 'string', 'maxLength': 300}, 'bio': {'type': 'string', 'maxLength': 300}, 'market': {'type': 'string', 'maxLength': 200}, 'context': {'type': 'string', 'maxLength': 200}, 'desire': {'type': 'string', 'maxLength': 200}, 'wanted_role': {'type': 'string', 'maxLength': 200}, 'triggers': {'type': 'string', 'maxLength': 300}, 'link_type': {'type': 'string', 'maxLength': 120}, 'platform': {'type': 'string', 'maxLength': 120}, 'cta': {'type': 'string', 'maxLength': 200}, 'persona': {'type': 'object', 'properties': {'value': {'anyOf': [{'enum': ['alt_performance', 'anime', 'city_lifestyle', 'cooking_host', 'cosplay', 'everyday', 'fashion_sporty', 'fitness', 'glamour', 'goth_alt', 'hobby_host', 'occupation', 'quirky_conversational', 'sports_entertainment', 'travel_beach', 'unclear']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'cites': {'type': 'array', 'maxItems': 12, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['id'], 'properties': {'id': {'type': 'string', 'pattern': '^(reel:[A-Za-z0-9_-]{5,40}#\\d{1,3}|(grid|pin):[A-Za-z0-9_-]{5,40}|bio)$'}, 'note': {'type': 'string', 'maxLength': 200}}}}, 'candidates': {'type': 'array', 'maxItems': 3, 'items': {'anyOf': [{'enum': ['alt_performance', 'anime', 'city_lifestyle', 'cooking_host', 'cosplay', 'everyday', 'fashion_sporty', 'fitness', 'glamour', 'goth_alt', 'hobby_host', 'occupation', 'quirky_conversational', 'sports_entertainment', 'travel_beach', 'unclear']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}}, 'proposed': {'type': 'object', 'properties': {'label': {'type': 'string', 'maxLength': 80}, 'definition': {'type': 'string', 'maxLength': 400}, 'must_see': {'type': 'array', 'maxItems': 5, 'items': {'type': 'string', 'maxLength': 200}}, 'never': {'type': 'array', 'maxItems': 5, 'items': {'type': 'string', 'maxLength': 200}}}, 'required': ['label', 'definition'], 'additionalProperties': False}}, 'required': ['value'], 'additionalProperties': False}, 'face_body': {'type': 'object', 'properties': {'face': {'type': 'object', 'properties': {'value': {'anyOf': [{'enum': ['balanced', 'cant_tell', 'defined', 'soft']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'cites': {'type': 'array', 'maxItems': 12, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['id'], 'properties': {'id': {'type': 'string', 'pattern': '^(reel:[A-Za-z0-9_-]{5,40}#\\d{1,3}|(grid|pin):[A-Za-z0-9_-]{5,40}|bio)$'}, 'note': {'type': 'string', 'maxLength': 200}}}}}, 'required': ['value'], 'additionalProperties': False}, 'build': {'type': 'object', 'properties': {'value': {'anyOf': [{'enum': ['athletic', 'cant_tell', 'curvy', 'petite', 'plus', 'slim']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'cites': {'type': 'array', 'maxItems': 12, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['id'], 'properties': {'id': {'type': 'string', 'pattern': '^(reel:[A-Za-z0-9_-]{5,40}#\\d{1,3}|(grid|pin):[A-Za-z0-9_-]{5,40}|bio)$'}, 'note': {'type': 'string', 'maxLength': 200}}}}}, 'required': ['value'], 'additionalProperties': False}, 'chest': {'type': 'object', 'properties': {'value': {'anyOf': [{'enum': ['cant_tell', 'large', 'medium', 'small']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'cites': {'type': 'array', 'maxItems': 12, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['id'], 'properties': {'id': {'type': 'string', 'pattern': '^(reel:[A-Za-z0-9_-]{5,40}#\\d{1,3}|(grid|pin):[A-Za-z0-9_-]{5,40}|bio)$'}, 'note': {'type': 'string', 'maxLength': 200}}}}}, 'required': ['value'], 'additionalProperties': False}, 'hair': {'type': 'object', 'properties': {'colour': {'anyOf': [{'enum': ['black', 'blonde', 'cant_tell', 'dark_brown', 'dyed_other', 'light_brown', 'red']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'length': {'anyOf': [{'enum': ['cant_tell', 'long', 'short', 'shoulder']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'cites': {'type': 'array', 'maxItems': 12, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['id'], 'properties': {'id': {'type': 'string', 'pattern': '^(reel:[A-Za-z0-9_-]{5,40}#\\d{1,3}|(grid|pin):[A-Za-z0-9_-]{5,40}|bio)$'}, 'note': {'type': 'string', 'maxLength': 200}}}}}, 'required': ['colour', 'length'], 'additionalProperties': False}}, 'required': ['face', 'build', 'chest', 'hair'], 'additionalProperties': False}, 'outside_patterns': {'type': 'array', 'maxItems': 3, 'items': {'type': 'object', 'properties': {'name': {'type': 'string', 'maxLength': 80}, 'reels': {'type': 'array', 'minItems': 2, 'maxItems': 12, 'items': {'type': 'string', 'pattern': '^[A-Za-z0-9_-]{5,40}$'}}}, 'required': ['name', 'reels'], 'additionalProperties': False}}, 'confidence': {'enum': ['low', 'medium', 'high']}, 'reel_side': {'type': 'object', 'properties': {'outfit': {'type': 'object', 'properties': {'value': {'type': 'string', 'maxLength': 160}, 'cites': {'type': 'array', 'minItems': 3, 'maxItems': 12, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['id'], 'properties': {'id': {'type': 'string', 'pattern': '^reel:[A-Za-z0-9_-]{5,40}#\\d{1,3}$'}, 'note': {'type': 'string', 'maxLength': 200}}}}}, 'required': ['value', 'cites'], 'additionalProperties': False}}, 'required': ['outfit'], 'additionalProperties': False}, 'profile_side': {'type': 'object', 'properties': {'bio_cta': {'type': 'object', 'properties': {'quote': {'type': 'string', 'maxLength': 200}, 'cites': {'type': 'array', 'maxItems': 1, 'items': {'enum': ['bio']}}}, 'required': ['quote'], 'additionalProperties': False}, 'link': {'type': 'object', 'properties': {'type': {'type': 'string', 'maxLength': 60}, 'host': {'type': 'string', 'pattern': '^[a-z0-9.-]{0,120}$'}}, 'required': ['type'], 'additionalProperties': False}, 'pins': {'type': 'array', 'maxItems': 6, 'items': {'type': 'object', 'properties': {'code': {'type': 'string', 'pattern': '^[A-Za-z0-9_-]{5,40}$'}, 'shows': {'type': 'string', 'maxLength': 200}}, 'required': ['code'], 'additionalProperties': False}}, 'highlights': {'type': 'array', 'maxItems': 6, 'items': {'type': 'object', 'properties': {'title': {'type': 'string', 'maxLength': 60}, 'shows': {'type': 'string', 'maxLength': 200}}, 'required': ['title'], 'additionalProperties': False}}, 'grid': {'type': 'object', 'properties': {'shows': {'type': 'string', 'maxLength': 200}, 'cites': {'type': 'array', 'maxItems': 12, 'items': {'type': 'string', 'pattern': '^grid:[A-Za-z0-9_-]{5,40}$'}}}, 'required': ['shows'], 'additionalProperties': False}, 'stories': {'type': 'object', 'properties': {'seen': {'const': False}}, 'required': [], 'additionalProperties': False}}, 'required': [], 'additionalProperties': False}}, 'required': ['core_desire', 'desire_group', 'remembered_for', 'role', 'persona', 'face_body', 'confidence'], 'additionalProperties': False}, 'request_id': {'type': 'string', 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, 'reason': {'type': 'string', 'minLength': 1, 'maxLength': 500}}, 'required': ['handle', 'fingerprint', 'card', 'request_id', 'reason'], 'additionalProperties': False},
         "v266 card v3 (Market bot only; request_id market-...): save ONE competitor card after reading her pack as ONE batch, profile"
         " first (marketing_market_pack: profile = bio, link host, highlight titles, pinned posts, grid of any post type), then her Reels."
         " v2 blocks as before (persona + cites, face_body, outside_patterns; the cluster block is server-filled). v3 halves: reel_side ="
         " {outfit: {value (plain words), cites: 3+ reel:<code>#<frame>}}; profile_side = bio_cta {quote found in her bio}, link"
         " {type, host}, pins (her pinned codes only), highlights (her titles only), grid {shows, cites grid:<code>}, stories {seen:"
         " false} (Stories are never viewed). clarity is counted by hole.fm (never send it). Her profile visits / link taps are never"
         " written. Ethnicity, nationality and age are never read or written. A changed pack (fingerprint) or the same pack twice is refused."),
    Tool("marketing_market_labels_save", "marketing", "marketing.tasks.write",
         {"type": "object", "properties": {
             "handle": {"type": "string", "pattern": "^@?[A-Za-z0-9_.]{1,60}$"},
             "fingerprint": {"type": "string", "pattern": "^[0-9a-f]{16}$"},
             "labels": {"type": "object", "maxProperties": 11},
             "request_id": {"type": "string", "pattern": "^market-labels-[A-Za-z0-9_.:-]{1,100}$"},
             "reason": {"type": "string", "minLength": 1, "maxLength": 500}},
          "required": ["handle", "fingerprint", "labels", "request_id", "reason"], "additionalProperties": False},
         "marketbot-1202 (Market bot only; request_id market-labels-...): save ONE creator's labels (verticals, look_family, age_band,"
         " face, build, chest, hair_colour, hair_length, persona, positioning, differs) from her dossier (marketing_market_pack)."
         " Codebook values only, each with evidence {reel, at_s, saw} / {grid, saw} / {bio}; persona and positioning need 20+ labelled"
         " Reels of hers cited in rests_on, else not_enough_data. Refused with the reason when a rule breaks; changes since her last"
         " labels are flagged. Skill market-labels."),
    Tool("marketing_reel_verdict_save", "marketing", "marketing.tasks.write",
         obj({"item": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{1,120}$"},
              "verdict": {"type": "string", "enum": ["PASS", "FAIL", "FIX", "UNSURE"]},
              "lines": {"type": "array", "items": {"type": "string", "pattern": "^[A-Z][A-Z_]{1,30}$"}, "maxItems": 12},
              "seconds": TXT(20), "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
              "saw": TXT(600), "request_id": REQ, "reason": REASON},
             ["item", "verdict", "lines", "seconds", "confidence", "request_id", "reason"]),
         "checklist-1203 (Reviewer only; request_id reviewer-...): record the Reel Inspector's verdict on ONE Reel (its RV id, or the"
         " answer-key file name in a test) by the shared CHECKLIST.md: PASS (lines [] or [\"OK\"]), FAIL / FIX / UNSURE with the"
         " checklist line ids, the second(s), confidence and what you saw. Shadow: recorded and scored against Elle's decisions, never"
         " posts or blocks anything. Refused with the reason when a part breaks the checklist format."),
    Tool("marketing_market_memo_save", "marketing", "marketing.tasks.write",
         obj({"memo": obj({"changed": TXT(1200), "why": TXT(1200), "drop": TXT(300), "crowding": TXT(600),
                           "bets": {"type": "array", "minItems": 1, "maxItems": 3, "items": obj({"kind": {"enum": ["cluster", "desire", "format"]},
                                    "target": TXT(80), "why": TXT(300), "n": {"type": "integer", "minimum": 1, "maximum": 100000}}, ["kind", "target", "n"])},
                           "creators_to_add": {"type": "array", "maxItems": 10, "items": TXT(60)}}, ["bets"]),
              "request_id": REQ, "reason": REASON}, ["memo", "request_id", "reason"]),
         "v253 (Market bot only; request_id market-...): this ISO week's market memo: what changed, why, 1-3 bets (cluster / desire /"
         " format + target + the sample n), one thing to drop, crowding, creators to add (people add them). Refused on a stale feed."
         " A second save the same week revises it; the bet ledger keeps one row per week + target."),
    Tool("marketing_market_desire_merge", "marketing", "marketing.tasks.write",
         obj({"target": TXT(80), "action": {"enum": ["merge", "new", "apart"]}, "into": TXT(80), "why": TXT(400), "differs_from": TXT(80),
              "request_id": REQ, "reason": REASON}, ["target", "action", "why", "request_id", "reason"]),
         "v253 (the MERGER = the Market bot's main agent only; request_id market-merge-...): answer one pending desire or one"
         " near-duplicate pair (marketing_market_view due). merge = target into an existing group (every card moves); new = a pending"
         " desire is truly different (30+ chars why; differs_from when it is close to a group); apart = two real groups that look alike"
         " differ (30+ chars why). Logged with the reason; the bank still changes only on Vincent's approval."),
    Tool("marketing_label_queue", "marketing", "marketing.tasks.write",
         obj({"batch": TXT(120)}, []),
         "labeller-1202 (Labeller only): the open label batch: its Reels (link, local video, length, caption, audio name), the"
         " format, desire, place, hook and sound lists, and the SOP name (label-reel). Read only.", True),
    Tool("marketing_label_save", "marketing", "marketing.tasks.write",
         obj({"code": TXT(40), "label": {"type": "object", "maxProperties": 24}, "model": TXT(60),
              "request_id": REQ, "reason": REASON}, ["code", "label", "request_id", "reason"]),
         "labeller-1202 (Labeller only; request_id labeller-...): save one Reel's label: ONE format and ONE desire from the closed"
         " lists, each with evidence \"<second>s: ...\", place, what_happens, words, language, us_cues, hook, sound_type, with_man."
         " Refused without evidence, off the lists (desire new needs desire_new name + differs), or with a vertical / cluster_guess:"
         " the vertical is computed by code (format x desire)."),
    Tool("marketing_story_pick_queue", "marketing", "marketing.tasks.write",
         obj({"account": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{1,80}$"}}, []),
         "storycar-1203 (Story Picker, on the Story Maker): per Story account its empty slots in the next 14 days (1 CTA selfie, 1"
         " scenery / daily life, 1 selfie a day), Elle's open overrules, and per slot type the eligible Story ideas (newest first,"
         " with what they show). SOP skill 'story-picker'. Read only.", True),
    Tool("marketing_story_pick_save", "marketing", "marketing.tasks.write",
         obj({"account": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{1,80}$"},
              "day": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
              "slot": {"type": "string", "enum": ["cta_selfie", "scenery_daily", "selfie"]},
              "item": {"type": "string", "pattern": r"^[a-z0-9._]{1,30}:[0-9]{1,30}$"},
              "why": TXT(300), "request_id": REQ, "reason": REASON},
             ["account", "day", "slot", "item", "request_id", "reason"]),
         "storycar-1203 (Story Picker only; request_id storypicker-...): fill ONE empty Story slot (account, ICT day inside the next"
         " 14 days, slot) with one Story idea (item = story_inspo id) and why it fits her and the day. Refused with the reason when"
         " the slot is taken, the day is outside the window, the idea does not fit the slot's type (scenery = a picture), its"
         " creator is paused / removed / skipped, or the idea is on the same account within 14 days. A pick leaves only by Elle's"
         " overrule; refill overruled slots first."),
    Tool("marketing_market_options_save", "marketing", "marketing.tasks.write",
         {'type': 'object', 'properties': {'desire': {'type': 'string', 'maxLength': 80}, 'step': {'enum': ['face', 'persona', 'position', 'brand']}, 'options': {'type': 'array', 'minItems': 1, 'maxItems': 3, 'items': {'type': 'object', 'maxProperties': 14, 'additionalProperties': {'type': 'string', 'maxLength': 400}, 'properties': {'persona_code': {'anyOf': [{'enum': ['alt_performance', 'anime', 'city_lifestyle', 'cooking_host', 'cosplay', 'everyday', 'fashion_sporty', 'fitness', 'glamour', 'goth_alt', 'hobby_host', 'occupation', 'quirky_conversational', 'sports_entertainment', 'travel_beach', 'unclear']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'face_code': {'anyOf': [{'enum': ['balanced', 'cant_tell', 'defined', 'soft']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'build_code': {'anyOf': [{'enum': ['athletic', 'cant_tell', 'curvy', 'petite', 'plus', 'slim']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'chest_code': {'anyOf': [{'enum': ['cant_tell', 'large', 'medium', 'small']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}}}}, 'request_id': {'type': 'string', 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, 'reason': {'type': 'string', 'minLength': 1, 'maxLength': 500}}, 'required': ['desire', 'step', 'options', 'request_id', 'reason'], 'additionalProperties': False},
         "v265 (Market bot only; request_id market-...): 1-3 options for one workshop step of one desire (the bank key), using only"
         " that step's fields (+ why). Step persona: persona_code; step face: face_code, build_code, chest_code: codebook keys next to the"
         " free text (required once card v2 is live). age_look is refused. People pick with Use this on the positioning workshop."),
    Tool("marketing_positioning_codebook", "marketing", "marketing.tasks.write",
         {'type': 'object', 'properties': {}, 'required': [], 'additionalProperties': False},
         "v265 (poscards-1122) the positioning codebook: every persona and face / body value (definition, must see, never, examples,"
         " state fixed / provisional), banned words, the rule numbers, and the live cluster bank (id, name, DNA, live / provisional)."
         " The single source every card, option, second read and gold read is checked against. Read only.", True),
    Tool("marketing_codebook_second_read_save", "marketing", "marketing.tasks.write",
         {'type': 'object', 'properties': {'id': {'type': 'string', 'pattern': '^[a-z_]{4,20}:[A-Za-z0-9_.:-]{1,130}$'}, 'answers': {'type': 'array', 'minItems': 1, 'maxItems': 20, 'items': {'type': 'object', 'properties': {'handle': {'type': 'string', 'pattern': '^@?[A-Za-z0-9_.]{1,60}$'}, 'value': {'type': 'string', 'pattern': "^[A-Za-z0-9_ /&'-]{2,60}$"}, 'same_as': {'type': 'string', 'pattern': '^(N?C[0-9]{1,3}|none)$'}}, 'required': [], 'additionalProperties': False}}, 'request_id': {'type': 'string', 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, 'reason': {'type': 'string', 'minLength': 1, 'maxLength': 500}}, 'required': ['id', 'answers', 'request_id', 'reason'], 'additionalProperties': False},
         "v265 (the second blind reader = an Analyst worker, never the proposer; request_id second-...): answer one pending second read"
         " from the wake row codebook:second:<id>. A value proposal: answers = [{handle, value}] one per creator; the blind pass uses only"
         " current codebook values, the shown pass may also give the proposed key. A cluster group (id cluster:<key>): answers ="
         " [{same_as: an existing cluster id or none}]. hole.fm then merges, adds (provisional 30 days) or waits."),
    Tool("marketing_gold_pack", "marketing", "marketing.tasks.write",
         {'type': 'object', 'properties': {'handle': {'type': 'string', 'pattern': '^@?[A-Za-z0-9_.]{1,60}$'}}, 'required': ['handle'], 'additionalProperties': False},
         "v265 (Market bot) one gold-set creator's BLIND pack for the monthly gold check (due item market:gold:<month>:<handle>):"
         " her fresh pack without her card, her gold row or any old read. Read only.", True),
    Tool("marketing_gold_read_save", "marketing", "marketing.tasks.write",
         {'type': 'object', 'properties': {'handle': {'type': 'string', 'pattern': '^@?[A-Za-z0-9_.]{1,60}$'}, 'card': {'type': 'object', 'properties': {'persona': {'type': 'object', 'properties': {'value': {'anyOf': [{'enum': ['alt_performance', 'anime', 'city_lifestyle', 'cooking_host', 'cosplay', 'everyday', 'fashion_sporty', 'fitness', 'glamour', 'goth_alt', 'hobby_host', 'occupation', 'quirky_conversational', 'sports_entertainment', 'travel_beach', 'unclear']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'cites': {'type': 'array', 'maxItems': 12, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['id'], 'properties': {'id': {'type': 'string', 'pattern': '^(reel:[A-Za-z0-9_-]{5,40}#\\d{1,3}|(grid|pin):[A-Za-z0-9_-]{5,40}|bio)$'}, 'note': {'type': 'string', 'maxLength': 200}}}}}, 'required': ['value'], 'additionalProperties': False}, 'face': {'anyOf': [{'enum': ['balanced', 'cant_tell', 'defined', 'soft']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'build': {'anyOf': [{'enum': ['athletic', 'cant_tell', 'curvy', 'petite', 'plus', 'slim']}, {'type': 'string', 'pattern': '^[a-z0-9_]{2,40}$'}]}, 'clusters': {'type': 'array', 'maxItems': 3, 'items': {'type': 'string', 'pattern': '^N?C[0-9]{1,3}$'}}}, 'required': ['persona', 'face', 'build'], 'additionalProperties': False}, 'request_id': {'type': 'string', 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, 'reason': {'type': 'string', 'minLength': 1, 'maxLength': 500}}, 'required': ['handle', 'card', 'request_id', 'reason'], 'additionalProperties': False},
         "v265 (Market bot; request_id gold-...): save the BLIND read of one sampled gold creator: persona {value, cites}, face, build"
         " (codebook keys, unclear / cant_tell allowed), up to 3 cluster ids. Stored in the gold file for this month (never on her card);"
         " the month's agreement (persona, face + build, cluster) is recomputed on each save."),
    Tool("marketing_pattern_batch", "marketing", "marketing.tasks.write",
         {'type': 'object', 'properties': {'week': {'type': 'string', 'pattern': '^\\d{4}-W\\d{2}$'}, 'part': {'type': 'integer', 'minimum': 1, 'maximum': 4}}, 'required': [], 'additionalProperties': False},
         "v266 (Reader A, upbank-1125) the weekly pattern batch: the week's parts (file name in state/reel_facts, request id, Reels,"
         " saved or not), the pattern table (bank + watch + resting patterns with their structure) and, with part, that part's card"
         " (what to do + the answer shape). Read the part FILE whole before answering; frames sit beside it. Read only.", True),
    Tool("marketing_pattern_batch_save", "marketing", "marketing.tasks.write",
         {'type': 'object', 'properties': {'result': {'type': 'object', 'properties': {'week': {'type': 'string', 'pattern': '^\\d{4}-W\\d{2}$'}, 'part': {'type': 'integer', 'minimum': 1, 'maximum': 4}, 'patterns': {'type': 'array', 'maxItems': 20, 'items': {'type': 'object', 'properties': {'ref': {'type': 'string', 'pattern': '^new:\\d{1,2}$'}, 'name': {'type': 'string', 'maxLength': 80}, 'situation': {'type': 'string', 'maxLength': 300}, 'central_action': {'type': 'string', 'maxLength': 300}, 'hook': {'type': 'string', 'maxLength': 300}, 'format': {'type': 'string', 'pattern': '^[a-z_]{3,40}$'}, 'payoff': {'type': 'string', 'maxLength': 300}, 'differs_from': {'type': 'string', 'maxLength': 400}}, 'required': ['ref', 'name', 'situation', 'central_action', 'hook', 'format', 'payoff'], 'additionalProperties': False}}, 'reels': {'type': 'array', 'minItems': 1, 'maxItems': 80, 'items': {'type': 'object', 'properties': {'code': {'type': 'string', 'pattern': '^[A-Za-z0-9_-]{5,40}$'}, 'pattern': {'type': 'string', 'pattern': '^(N?C\\d{1,3}|new:\\d{1,2}|none|unavailable)$'}, 'fit': {'type': 'integer', 'minimum': 0, 'maximum': 100}, 'us': {'type': 'object', 'properties': {'language': {'type': 'integer', 'minimum': 0, 'maximum': 30}, 'cultural_specificity': {'type': 'integer', 'minimum': 0, 'maximum': 25}, 'non_primitive_hook': {'type': 'integer', 'minimum': 0, 'maximum': 20}}, 'required': ['language', 'cultural_specificity', 'non_primitive_hook'], 'additionalProperties': False}, 'note': {'type': 'string', 'maxLength': 400}}, 'required': ['code', 'pattern', 'fit', 'us'], 'additionalProperties': False}}, 'pairs': {'type': 'array', 'maxItems': 40, 'items': {'type': 'object', 'properties': {'a': {'type': 'string', 'pattern': '^N?C\\d{1,3}$'}, 'b': {'type': 'string', 'pattern': '^N?C\\d{1,3}$'}, 'same': {'type': 'boolean'}, 'why': {'type': 'string', 'maxLength': 400}}, 'required': ['a', 'b', 'same', 'why'], 'additionalProperties': False}}}, 'required': ['week', 'part', 'reels'], 'additionalProperties': False}, 'reader': {'type': 'string', 'pattern': '^(analyst|analyst worker [1-9])$'}, 'request_id': {'type': 'string', 'pattern': '^pattern-\\d{4}-W\\d{2}-p[1-4]$'}, 'reason': {'type': 'string', 'minLength': 1, 'maxLength': 500}}, 'required': ['result', 'reader', 'request_id', 'reason'], 'additionalProperties': False},
         "v266 (the Analyst or an Analyst Worker; reader analyst / analyst worker N; request_id = the part's pattern-<week>-p<k>):"
         " ONE save per part. Every Reel of the part gets exactly one row: an existing pattern id, new:<n> defined in patterns (all five"
         " fields), none (one-off) or unavailable (deleted). Every pair listed in the file is answered (same true/false + why). Checked"
         " whole: a missing Reel, an unknown id or a near-duplicate new pattern (name it, or differs_from 30+ characters) refuses the"
         " whole save and writes nothing. The same request id again returns the first answer."),
    Tool("marketing_desire_bank", "marketing", "marketing.tasks.write",
         obj({}, []),
         "v224 the competitor desire GROUPS (v225: the evidence the fixed bank is built from; the bank itself = marketing_desire_pos),"
         " read-only for the Strategist and Vincent: competitor core desires grouped (label,"
         " count = bank strength, creators, each desire + what she is remembered for, evidence Reels, stale reads,"
         " linked_clusters = clusters tagged with the desire, market_clusters = where her evidence Reels sit), plus"
         " cluster_desires (each cluster's tagged desire + bank strength). Read only.", True),
    Tool("marketing_cluster_desire_save", "marketing", "marketing.tasks.write",
         obj({"cluster_id": {'type': 'string', 'pattern': r'^N?C[0-9]{1,3}$'}, "desire_group": TXT(60), "note": TXT(400), "request_id": REQ, "reason": REASON},
             ["cluster_id", "desire_group", "request_id", "reason"]),
         "v224 name, v225 meaning (Grok Analyst only; request_id grok-analyst-...): PROPOSE a catalog cluster's desire tag ="
         " desire_group must be a desire key of the FIXED bank (marketing_desire_pos; same as marketing_cluster_tags_propose"
         " with desire only); the Strategist confirms (marketing_cluster_tags_confirm). Stored as a tag (history kept); the"
         " next-cluster pick shows it with the bank strength. Never picks or confirms a cluster: the next-cluster pick stays"
         " Vincent's (marketing_next_cluster_confirm)."),
    Tool("marketing_model_check", "marketing", "marketing.tasks.write",
         obj({}, []),
         "v225 model check (replaces v224's rule): the model (ICP / POS) is suspected only when POS-01 failed AND POS-02"
         " failed AND 30+ days of cluster testing AND 3+ distinct clusters tested, each 3,000+ reach. Early warning: low"
         " attention across all clusters and both POS sets. Returns suspected, early_warning, conditions (4, met / not met),"
         " days, clusters (reach, attention, US%, PVR, Stage A pass, POS) and a plain status. When suspected, Next steps shows"
         " MODEL_SUSPECTED for Vincent only; no automatic action, no bot edits ICP / POS / Brand Core / the model. Read only.", True),
    # ---- v225 (task_v225): fixed desire bank, cluster desire + POS tags, POS sets, model rule, decision cards ----
    Tool("marketing_desire_pos", "marketing", "marketing.tasks.write",
         obj({}, []),
         "v225 the Desire / POS / Model view (same as the dashboard Positioning & ICP -> Desire / POS / Model, #desire): the"
         " FIXED desire bank (approved list / pending proposal, each desire's status validated / testing / weak / untested,"
         " competitors + competitor reach, confirmed + proposed clusters, roll-up of attention / USR / PVR), POS-01 (active) and"
         " POS-02 (none / draft / submitted / approved / rejected) with members, passing clusters and PVR, the model check with"
         " its 4 conditions met / not met + early warning, every cluster's desire + POS tags, the next-cluster pick with both"
         " tags, brief_items (decisions for Vincent's brief) and the open decision cards. Read only.", True),
    Tool("marketing_desire_bank_propose", "marketing", "marketing.tasks.write",
         obj({"desires": {"type": "array", "minItems": 3, "maxItems": 6,
                          "items": obj({"label": TXT(80), "description": TXT(300),
                                        "source_groups": {"type": "array", "minItems": 1, "maxItems": 12, "items": TXT(60)}},
                                       ["label", "description", "source_groups"])},
              "request_id": REQ, "reason": REASON}, ["desires", "request_id", "reason"]),
         "v225 (Grok Analyst only; request_id grok-analyst-...): propose the FIXED desire bank for ICP-01 = 3-6 core desires,"
         " each built from 1+ competitor desire groups (marketing_desire_bank keys; one group -> one desire). It goes to"
         " Vincent as a decision card; the approved list stays in force until he approves a new one. " + 'Vincent 2026-10-28 22:36 ICT "Lets hardwire these new stuff with claude if needed for both the dashboard and our grokbot systems" (model agreed 22:05-22:32 ICT, task_v225).'),
    Tool("marketing_desire_bank_decide", "marketing", "marketing.tasks.write",
         obj({"decision": {'enum': ['approve', 'reject']}, "version": {'type': 'integer', 'minimum': 1, 'maximum': 10000}, "owner_words": TXT(1000), "note": TXT(400),
              "request_id": REQ, "reason": REASON}, ["decision", "version", "owner_words", "request_id", "reason"]),
         "v225 (Chief of Staff grok-chief-... or operator; never another bot): record VINCENT's decision on the proposed desire"
         " bank list, only with his own words (owner_words, verbatim with the time). approve = the fixed bank in force (a"
         " dropped desire stays visible as retired); reject = the old list stays. Closes the decision card."),
    Tool("marketing_cluster_tags_propose", "marketing", "marketing.tasks.write",
         obj({"cluster_id": {'type': 'string', 'pattern': r'^N?C[0-9]{1,3}$'}, "desire": {'type': 'string', 'pattern': r'^[A-Za-z0-9_ ./&-]{3,80}$'}, "pos": {'enum': ['POS-01', 'POS-02']}, "note": TXT(400),
              "request_id": REQ, "reason": REASON}, ["cluster_id", "request_id", "reason"]),
         "v225 (Grok Analyst only; request_id grok-analyst-...): propose a catalog cluster's TWO tags: desire = one desire key of"
         " the fixed bank (approved list, or the pending proposal) and / or pos = POS-01 / POS-02 (which POS set it belongs"
         " to). Only the Strategist's confirm makes a tag count. Never picks a cluster (marketing_next_cluster_confirm)."),
    Tool("marketing_cluster_tags_confirm", "marketing", "marketing.tasks.write",
         obj({"cluster_id": {'type': 'string', 'pattern': r'^N?C[0-9]{1,3}$'}, "desire": {'type': 'string', 'pattern': r'^[A-Za-z0-9_ ./&-]{3,80}$'}, "pos": {'enum': ['POS-01', 'POS-02']}, "request_id": REQ,
              "reason": REASON}, ["cluster_id", "request_id", "reason"]),
         "v225 (Grok Strategist only; request_id grok-strategist-...): confirm a cluster's desire tag (APPROVED bank only; a"
         " desire other than the Analyst's proposal needs the reason) and / or POS fit (POS-02 only once Vincent approved the"
         " POS-02 set). Confirmed tags drive desire / POS status and the next-cluster filter; the pick stays Vincent's."),
    Tool("marketing_pos02_draft_save", "marketing", "marketing.tasks.write",
         obj({"clusters": {"type": "array", "minItems": 2, "maxItems": 6, "items": {'type': 'string', 'pattern': r'^N?C[0-9]{1,3}$'}},
              "hypothesis": TXT(500), "bio": TXT(300), "grid": TXT(300), "stories": TXT(300), "submit": {"type": "boolean"},
              "request_id": REQ, "reason": REASON}, ["clusters", "hypothesis", "request_id", "reason"]),
         "v225 (Grok Strategist only; request_id grok-strategist-...): draft POS-02 = a NEW SET of 2-6 clusters that together"
         " say who she is (hypothesis) + bio / grid / Stories to match. submit=true sends it to Vincent (decision card) and is"
         " refused while POS-01 is not failed: the active POS stays fixed while its clusters test. Never edits the Position,"
         " Brand Core or ICP."),
    Tool("marketing_pos02_decide", "marketing", "marketing.tasks.write",
         obj({"decision": {'enum': ['approve', 'reject']}, "version": {'type': 'integer', 'minimum': 1, 'maximum': 10000}, "owner_words": TXT(1000), "note": TXT(400),
              "request_id": REQ, "reason": REASON}, ["decision", "version", "owner_words", "request_id", "reason"]),
         "v225 (Chief of Staff grok-chief-... or operator; never another bot): record VINCENT's decision on the submitted POS-02"
         " draft with his own words (owner_words, verbatim). approve = a hypothesis to test: its clusters get the POS-02 tag"
         " and each runs normal Stage A; Position / Brand Core text untouched. Closes the decision card."),
    Tool("marketing_model_flag_answer", "marketing", "marketing.tasks.write",
         obj({"answer": TXT(500), "owner_words": TXT(1000), "request_id": REQ, "reason": REASON},
             ["answer", "owner_words", "request_id", "reason"]),
         "v225 (Chief of Staff grok-chief-... or operator): record VINCENT's answer to the model-suspected flag with his own"
         " words; refused when the model is not suspected. Records only (closes the card): no bot edits ICP / POS / Brand Core"
         " / the model; any change he asks for is its own owner-worded step."),
    # ---- v227 (task_v227): the System map (Vincent's approved 11-section flowchart, live status per node + arrow) ----
    Tool("marketing_system_map", "marketing", "marketing.tasks.write",
         obj({"section": {"type": "string", "pattern": r'^S(1[01]|[1-9])$'}, "problems_only": {"type": "boolean"}}, []),
         "v227 the System map = Vincent's approved flowchart (Vincent 2026-10-28 23:04 ICT \"Ok good now implement what is"
         " necessary so this work\"), same as the dashboard tab System map (#systemmap): 11 sections (1 productivity, 2 market"
         " intel, 3 accounts, 4 cluster pick, 5 Reel factory, 6 publish, 7 Analyst reads, 8 Stage A, 9 Stage B, 10 production ->"
         " money, 11 people + system); every node and arrow with a live status (working / broken / hold = kept off on purpose /"
         " vincent = needs Vincent or Elle; waiting = works, its input has not arrived), the evidence (data, timer, tool, skill,"
         " routine check-in), the owner, counts, and the open cards the map keeps for each problem (they close by themselves"
         " when the node works). Rebuilt every 5 min. section = one section (S1-S11); problems_only = only non-working nodes"
         " and arrows. Read only: use it to find your part of the map and what is broken.", True),
    # ---- v230 (task_v230): Problems list (CEO / COO) + edge-case-only triage + ops summary (Vincent 2026-10-29 07:05 ICT) ----
    Tool("problems_log", "marketing", "marketing.tasks.write",
         obj({"title": TXT(240), "owner": {"enum": ["ceo", "coo"]}, "raised_by": {"enum": ['Chief of Staff', 'Strategist', 'Producer', 'Image Producer', 'Story Maker', 'Publisher', 'Analyst', 'Growth', 'Warmup', 'Rosie']},
              "kind": {"enum": ["blocker", "physical", "decision", "signing", "spend", "lock", "other"]}, "details": TXT(2000),
              "options": {"type": "array", "items": TXT(160), "maxItems": 4}, "recommendation": TXT(400),
              "severity": {"enum": ["low", "normal", "high", "critical"]}, "due": NDATE,
              "test_id": {"type": "string", "maxLength": 80}, "profile_id": {"type": "string", "maxLength": 80},
              "ec_id": {"type": "string", "maxLength": 80}, "request_id": REQ, "reason": REASON},
             ["title", "owner", "raised_by", "kind", "request_id", "reason"]),
         "Log ONE problem a person must handle (policy AP-v230.1 edge cases only: blocker, physical/login/phone, signing,"
         " spend over caps, lock -> coo + ALERT FOR ELLE, Brand Core, fans, switches/rules/caps/mappings, Test calls the rules"
         " don't cover). owner ceo=Vincent, coo=Elle. Repeats merge into the open item (never twice). It gets its own card ="
         " Self to-do + War Map + Calendar. Give evidence, 2-4 options, a recommendation. Anything else: do it yourself."),
    Tool("problems_update", "marketing", "marketing.tasks.write",
         obj({"problem_id": {"type": "string", "pattern": r'^PB-[0-9A-F]{10}$'},
              "action": {"enum": ["solve", "reopen", "reassign", "snooze", "bump"]}, "note": TXT(1000),
              "owner": {"enum": ["ceo", "coo"]}, "until": NDATE, "bot": {"enum": ['Chief of Staff', 'Strategist', 'Producer', 'Image Producer', 'Story Maker', 'Publisher', 'Analyst', 'Growth', 'Warmup', 'Rosie']}, "request_id": REQ, "reason": REASON},
             ["problem_id", "action", "request_id", "reason"]),
         "solve (note = what solved it + the hole.fm record id; checks it off on the list, card, Self, War Map, Calendar) /"
         " reopen / reassign ceo<->coo / snooze until a date / bump once with fresh evidence after a 72 h re-check card."
         " Never record the owner's words: only his own Inbox answer counts."),
    Tool("problems_summary", "marketing", "marketing.tasks.write",
         obj({"view": {"enum": ["all", "ceo", "coo"]}}, []),
         "The Problems lists: CEO (Vincent) and COO (Elle), open, parked and solved in 2 days, with age, asker, options and"
         " linked card / Self / Calendar ids. Same data as ops_summary.inbox.", True),
    Tool("ops_summary", "marketing", "marketing.tasks.write",
         obj({"view": {"enum": ["all", "ceo", "coo", "wakes"]}, "since": {"type": "string", "maxLength": 40}}, []),
         "One cached read (<=60 s old) of the dashboard overview: counts, next production, Production timeline rows (cluster,"
         " account, Reels, prepare / post / read dates; est. = estimate), Test timeline, the CEO/COO inbox, owner answers"
         " for agents (answered), auto-handled counts, v235 inbox_counts (per owner: unanswered, blockers, sent back for rewrite) and producer_picks (5 newest source picks; read only). Read it at the start of a run; no second read needed. view=wakes:"
         " bot wake log (configured, last wake, items, stuck, today/cap).", True),
    Tool("ops_update", "marketing", "marketing.tasks.write",
         obj({"action": {"enum": ["production", "routine", "answer_requested", "solve", "reopen", "reassign", "snooze", "bump", "wake_ack"]},
              "wake_id": {"type": "string", "pattern": r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'},
              "item_ids": {"type": "array", "items": {"type": "string", "pattern": r'^wi_[0-9a-f]{14}$'}, "minItems": 1, "maxItems": 50},
              "ack_state": {"enum": ["acked", "done", "failed", "skipped"]},
              "test_id": {"type": "string", "pattern": r'^camp_[0-9]{1,8}$'},
              "status": {"enum": ["planned", "preparing", "posted", "read", "blocked"]}, "note": TXT(1000),
              "problem_id": {"type": "string", "pattern": r'^PB-[0-9A-F]{10}$'}, "owner": {"enum": ["ceo", "coo"]}, "until": NDATE,
              "bot": {"type": "string", "maxLength": 40}, "routine": TXT(80),
              "times_ict": {"type": "array", "items": {"type": "string", "pattern": r'^([01][0-9]|2[0-3]):[0-5][0-9]$'}, "maxItems": 8},
              "every_min": {"type": "integer", "minimum": 5, "maximum": 1440}, "paused": {"type": "boolean"},
              "request_id": REQ, "reason": REASON},
             ["action", "request_id", "reason"]),
         "production: your status/note on a Production row (test_id). routine: record a routine's real schedule in ICT"
         " (bot, routine, times_ict or every_min, paused). answer_requested: flag a problem as waiting on its owner."
         " solve/reopen/reassign/snooze/bump: same as problems_update. wake_ack: after a hole.fm wake, report each item"
         " (wake_id, item_ids, ack_state, bot = you)."),
    Tool("marketing_cluster_reel_add", "marketing", "marketing.tasks.write",
         obj({"cluster_id": CLUSTER_ID, "reel": obj({"url": {"type": "string", "pattern": r"^https://(www\.)?instagram\.com/([A-Za-z0-9._]{1,40}/)?(reel|reels|p|tv)/[A-Za-z0-9_-]+([/?#]\S*)?$", "maxLength": 300},
              "handle": {"type": "string", "pattern": r"^@?[A-Za-z0-9._]{1,40}$"}, "summary": TXT(1000), "views": _N, "likes": _N, "comments": _N,
              "duration_seconds": _N}, ["url"]), **EDIT}, ["cluster_id", "reel", "expected_revision", "request_id", "reason"]),
         "Add a source Reel to a Strategy Cluster (or move an already saved Reel there) through the app's cluster service. A new Reel"
         " is marked operator-added and UNSCORED with analysis pending; nothing is scraped or downloaded. expected_revision is the"
         " cluster revision from marketing_cluster_edit_context." + OWNER_NOTE),
    Tool("marketing_positioning_card_context", "marketing", "marketing.tasks.write", obj({"card_id": CARD_ID}, []),
         "Read ICP, Position (POS) and Brand Core (BC) cards for editing: without card_id the card list and the active ICP/POS/BC;"
         " with card_id the card, its editable fields (and which are core), lock rules and revision.", True),
    Tool("marketing_positioning_card_save", "marketing", "marketing.tasks.write",
         obj({"card_id": CARD_ID, "fields": {"type": "object", "minProperties": 1, "maxProperties": 30}, "name": TXT(120), "note": TXT(500), **EDIT},
             ["card_id", "fields", "expected_revision", "request_id", "reason"]),
         "Edit named fields of one ICP, Position or Brand Core card through the app's card service, with its rules: drafts and"
         " unlocked cards take any field; a locked ICP takes only non-core refinements with a note (logged); a locked Position or"
         " Brand Core is refused (start POS-02/BC-02 in the app). Never locks, creates versions or drops drafts." + OWNER_NOTE, destructive=True),
    Tool("marketing_link_page_context", "marketing", "marketing.tasks.write", obj({"page_id": PAGE_ID}, []),
         "Read the link pages (scarlettroses.com bridge): without page_id each page's account, name, enabled state and addresses; with"
         " page_id its name, handle, bio and links with the page revision. Secrets are never returned.", True),
    Tool("marketing_funnel_test_start", "marketing", "marketing.tasks.write",
         obj({"page_id": PAGE_ID, "patch": obj({"name": TXT(120), "handle": TXT(60), "bio": TXT(500),
              "links": {"type": "array", "minItems": 1, "maxItems": 20, "items": obj({"id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{1,40}$"},
                        "title": TXT(120), "destination_url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 600}, "visible": {"type": "boolean"}}, ["id"])}},
              minProperties=1), "hypothesis": {"type": "string", "minLength": 1, "maxLength": 300},
              "owner_instruction": TXT(500), **EDIT}, ["page_id", "patch", "hypothesis", "expected_revision", "request_id", "reason"]),
         "Funnel test (people only; Vincent 2026-10-26: funnel work stays human): ONE one-variable funnel test: one change on"
         " one link page (a link's title or destination, or the bio / name / handle), saved live exactly as"
         " marketing_link_page_update does, then recorded with a snapshot. After its window (72 h) the click rate is compared"
         " with the same days before and the result goes to Vincent and Elle; nothing is rolled back by itself. One test at a"
         " time. Bot calls (request_id grok-...) are always refused: Growth raises funnel ideas with marketing_autopilot_raise."
         " Results: marketing_autopilot funnel_tests." + OWNER_NOTE, destructive=True),
    Tool("marketing_link_page_update", "marketing", "marketing.tasks.write",
         obj({"page_id": PAGE_ID, "patch": obj({"name": TXT(120), "handle": TXT(60), "bio": TXT(500),
              "links": {"type": "array", "minItems": 1, "maxItems": 20, "items": obj({"id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{1,40}$"},
                        "title": TXT(120), "destination_url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 600}, "visible": {"type": "boolean"}}, ["id"])}},
              minProperties=1), "preview": {"type": "boolean"}, **EDIT}, ["page_id", "patch", "expected_revision", "request_id", "reason"]),
         "LIVE PAGE: update one link page's name, handle, bio or links (edit a link by id, add one with a new id, hide one with"
         " visible:false; links are never deleted). Saved through the bridge's own revisioned config, so the public page changes"
         " immediately. Enabling/disabling pages, domains, routes and protection settings are never touched. preview:true shows the"
         " exact before/after without saving." + OWNER_NOTE, destructive=True),
    Tool("marketing_link_page_assign", "marketing", "marketing.tasks.write",
         obj({"page_id": PAGE_ID, "account_id": ID, "preview": {"type": "boolean"}, **EDIT},
             ["page_id", "account_id", "expected_revision", "request_id", "reason"]),
         "LIVE PAGE: point an existing link page (bridge link) at another account, e.g. a Facebook / Snapchat bonus channel"
         " (marketing_bonus_channels lists them). Only the page's account changes: its look, photos, buttons, address and"
         " protection stay as they are. expected_revision is the page revision from marketing_link_page_context; preview:true"
         " shows the change without saving." + OWNER_NOTE, destructive=True),
    Tool("marketing_link_page_create", "marketing", "marketing.tasks.write",
         obj({"new_page_id": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9-]{2,47}$"}, "account_id": ID, "name": TXT(120),
              "handle": TXT(60), "bio": TXT(500), "destination_url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 600},
              "link_title": TXT(120), "path": {"type": "string", "pattern": r"^/?[a-z0-9][a-z0-9-]{1,47}$"}, "template_page_id": PAGE_ID,
              "enabled": {"type": "boolean"}, "allow_shared_destination": {"type": "boolean"}, "preview": {"type": "boolean"},
              "request_id": REQ, "reason": REASON},
             ["new_page_id", "account_id", "name", "destination_url", "request_id", "reason"]),
         "LIVE PAGE: create a new link page (bridge link) for one account on the shared domain (scarlettroses.com/<path>, default"
         " path = new_page_id). Its look, photos and protection (crawler blocking, human check, geo/IP rules) are copied from"
         " template_page_id (default: the first live page); name, handle, bio and the main button (link_title + destination_url,"
         " the account's own Stacked link) are yours. Each account needs its OWN Stacked link: a destination already used by"
         " another page is refused unless allow_shared_destination (it would mix the accounts' numbers). enabled defaults to"
         " true (live at once). preview:true shows the page and address without saving." + OWNER_NOTE, destructive=True),
    Tool("marketing_link_page_duplicate", "marketing", "marketing.tasks.write",
         obj({"source_page_id": PAGE_ID, "new_page_id": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9-]{2,47}$"}, "account_id": ID,
              "destination_url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 600}, "name": TXT(120), "handle": TXT(60),
              "bio": TXT(500), "path": {"type": "string", "pattern": r"^/?[a-z0-9][a-z0-9-]{1,47}$"}, "enabled": {"type": "boolean"},
              "allow_shared_destination": {"type": "boolean"}, "preview": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["source_page_id", "new_page_id", "account_id", "destination_url", "request_id", "reason"]),
         "LIVE PAGE: duplicate an existing link page for another account (e.g. an IG page for its Facebook or Snapchat bonus"
         " account): everything is copied (look, photos, bio, buttons, protection), then the copy gets its own id, account,"
         " address (scarlettroses.com/<path>, default new_page_id) and the account's own Stacked link as the main button's"
         " destination (destination_url). name / handle / bio override the copy when given. A destination already used by"
         " another page is refused unless allow_shared_destination. enabled defaults to true. preview:true shows the copy"
         " without saving." + OWNER_NOTE, destructive=True),
    Tool("marketing_stacked_link_create", "marketing", "marketing.tasks.write",
         obj({"account_id": ID, "name": {"type": "string", "minLength": 1, "maxLength": 120, "pattern": r"^\S.*$"},
              "wait_seconds": {"type": "integer", "minimum": 0, "maximum": 40}, "owner_instruction": TXT(500), "request_id": REQ, "reason": REASON},
             ["account_id", "request_id", "reason"]),
         "LIVE STACKED: create a NEW Stacked tracking link for one account (owner 2026-10-22: each Facebook / Snapchat bonus"
         " bridge page gets its own link, so its numbers never mix with its IG account's). name defaults to 'FB @handle' /"
         " 'Snap @handle' / 'IG @handle' (else the account label); a name already on Stacked or on another account is"
         " refused. Same destination as the account's IG link (bonus accounts), else the usual membership page. The server"
         " creates it through the Stacked API within seconds; this call waits up to wait_seconds (default 25) and returns"
         " url (https://www.stacked.com/l/<code>: use it as destination_url in marketing_link_page_duplicate / _update),"
         " long_url, code and status (created / queued / failed / unknown). On created the name is added to the account's"
         " stacked_link_ids (recorded:true). status queued: read it with marketing_stacked_links (request_id). A failed or"
         " unknown request is never retried by itself; ask again with a new request_id after reading its error. A repeated"
         " request_id replays its saved result." + OWNER_NOTE, destructive=True),
    Tool("marketing_stacked_links", "marketing", "marketing.tasks.write",
         obj({"request_id": REQ, "account_id": ID, "limit": LIMIT_P, "view": {"type": "string", "enum": ["requests", "accounts"]}}, []),
         "view accounts: every account (Instagram, Facebook, Snapchat) with the Stacked link names mapped to it, the link"
         " codes its live bio page points to (https://www.stacked.com/l/<code>) and the mapping issues. Otherwise:"
         " New Stacked tracking link requests (marketing_stacked_link_create), newest first: account, name, status, url"
         " (https://www.stacked.com/l/<code>), long_url, code, destination, error, recorded (saved on the account). request_id"
         " = that one request; account_id = that account's requests. Read only.", True),
    Tool("marketing_bonus_channels", "marketing", "marketing.tasks.write",
         obj({"window": {"type": "string", "enum": ["month", "7", "30"]}}, []),
         "Bonus channels (owner 2026-10-21): Facebook and Snapchat accounts that repost the IG Reels for free US traffic (one"
         " Facebook + one Snapchat per IG account; the Publisher bot posts them with marketing_bonus_post, the same ECs with any number of variants). Never"
         " tested, never part of a test read, and they keep running when their IG account is retired. Per bonus account: bridge"
         " visits and link clicks, Stacked arrivals, subs, net revenue, $/click, click->sub %, what is missing (bridge page,"
         " Stacked link); totals per platform; bonus share of all subs and revenue; IG accounts still missing a Facebook or"
         " Snapchat (open_slots). window: month (default), 7 or 30 days. Read only.", True),
    Tool("marketing_bonus_account_save", "marketing", "marketing.tasks.write",
         obj({"account_id": ID, "ig_account_id": ID, "platform": {"type": "string", "enum": ["facebook", "snapchat"]},
              "label": TXT(120), "handle": TXT(60), "stacked_link_ids": {"type": "array", "items": TXT(120), "maxItems": 10},
              "archived": {"type": "boolean"}, "request_id": REQ, "reason": REASON}, ["request_id", "reason"]),
         "Add or edit a Facebook / Snapchat bonus account. New: ig_account_id (the IG account it mirrors), platform, label,"
         " optional handle and stacked_link_ids (the exact Stacked link names, its own). Edit: account_id plus the fields to"
         " change (ig_account_id re-points it to another IG account; archived true/false). One active Facebook and one active"
         " Snapchat per IG account. Then give it a bridge page with marketing_link_page_duplicate (copy its IG account's page)."
         " Bonus accounts never get tests or reads.", destructive=True),
    # ---- Release 51: Accounting (the app's AccountingService: double entry, reverse instead of delete) ----
    Tool("self_accounting_edit_context", "self", "self.tasks.write",
         obj({"book_id": ID, "month": MONTH, "entry_id": ID, "limit": LIMIT_P, "offset": OFFSET_P}, []),
         "Read Self Accounting for a book and month (default: Business book, this month): books, accounts with balances, categories,"
         " income/expense/profit summary, budgets and budget goals, and recent entries with their double-entry lines and revisions; or one"
         " entry (entry_id) with its reversals. creation_revision is for self_accounting_entry_add (self_accounting_dashboard is the summary view). Amounts are minor units.", True),
    Tool("self_accounting_entry_add", "self", "self.tasks.write",
         obj({"book_id": ID, "kind": {"enum": ["income", "expense", "refund", "transfer", "exchange", "owner_transfer"]},
              "account_id": ID, "category_id": ID, "amount": {"type": "string", "pattern": r"^\d{1,13}(\.\d{1,4})?$"},
              "fee_amount": {"type": "string", "pattern": r"^\d{1,13}(\.\d{1,4})?$"}, "source_account_id": ID, "destination_account_id": ID,
              "destination_amount": {"type": "string", "pattern": r"^\d{1,13}(\.\d{1,4})?$"}, "occurred_at": {"type": "string", "maxLength": 40},
              "description": {"type": "string", "minLength": 1, "maxLength": 500}, "source_rate_to_base": {"type": "string", "maxLength": 40},
              "destination_rate_to_base": {"type": "string", "maxLength": 40}, "rate_as_of": {"type": "string", "maxLength": 40},
              "status": {"enum": ["posted", "draft"]}, **EDIT},
             ["book_id", "kind", "amount", "occurred_at", "description", "expected_revision", "request_id", "reason"]),
         "Add one income, expense, refund, transfer, exchange or owner transfer to a Self Accounting book through the app's own"
         " posting service (balanced double-entry lines, category and account checks, FX rate, fee). income/expense/refund need"
         " account_id + category_id; transfers need source_account_id + destination_account_id. The app then refreshes its"
         " Accounting-synced metrics. Amounts are decimal strings in the account currency." + OWNER_NOTE),
    Tool("self_accounting_entry_reverse", "self", "self.tasks.write",
         obj({"entry_id": ID, "description": {"type": "string", "maxLength": 500}, **EDIT}, ["entry_id", "expected_revision", "request_id", "reason"]),
         "Reverse one posted Accounting entry through the app (a mirror entry is posted and the original is marked reversed); entries"
         " are never deleted. expected_revision is the entry revision from self_accounting_edit_context." + OWNER_NOTE, destructive=True),
    Tool("self_accounting_draft_post", "self", "self.tasks.write",
         obj({"entry_id": ID, **EDIT}, ["entry_id", "expected_revision", "request_id", "reason"]),
         "Post one saved draft Accounting entry (e.g. one made with self_accounting_entry_add status=draft) through the app's own"
         " posting service, exactly as the app's Post draft button does; the app then refreshes its Accounting-synced metrics."
         " expected_revision is the entry revision from self_accounting_edit_context (entry_id)." + OWNER_NOTE),
    Tool("self_execution_context", "self", "self.tasks.write", obj({"date": DATE}, ["date"]),
         "Read one day's execution state with the revisions for the execution writes: identity votes (state + revision each),"
         " time entries (manual and timer, revision each) plus time_entry_creation_revision, whether the day is closed, and the"
         " performance week." , True),
    Tool("self_identity_vote_log", "self", "self.tasks.write",
         obj({"definition_id": ID, "date": DATE, "completed": {"type": "boolean"}, **EDIT}, ["definition_id", "date", "completed", "expected_revision", "request_id", "reason"]),
         "Cast (completed=true) or clear an identity vote for a day exactly as the Execution page does. expected_revision is that"
         " vote's revision from self_execution_context." + OWNER_NOTE),
    Tool("self_time_entry_save", "self", "self.tasks.write",
         obj({"entry_id": ID, "title": {"type": "string", "minLength": 1, "maxLength": 300}, "started_at": {"type": "string", "maxLength": 40},
              "ended_at": {"type": "string", "maxLength": 40}, "label_id": ID, "task_id": ID, "description": {"type": "string", "maxLength": 4000}, **EDIT},
             ["expected_revision", "request_id", "reason"]),
         "Log focus time by hand, or fix a time entry, through Time tracking's own save: without entry_id a new manual entry (title,"
         " started_at, ended_at as ISO times with offset; expected_revision = time_entry_creation_revision for that day); with"
         " entry_id the entry is edited (manual) or its times/label corrected (timer entry; a running timer is refused)." + OWNER_NOTE),
    Tool("self_day_close", "self", "self.tasks.write", obj({"date": DATE, **EDIT}, ["date", "expected_revision", "request_id", "reason"]),
         "Close a day (shutdown) through the app's own close-day: the app checks whether the day can close and, if so, records it"
         " and applies its completion rewards; otherwise it returns what still blocks it. expected_revision is day.revision from"
         " self_execution_context." + OWNER_NOTE),
    Tool("self_week_end", "self", "self.tasks.write", obj({"date": DATE, **EDIT}, ["date", "expected_revision", "request_id", "reason"]),
         "End the current performance week through the app's own End week: it archives the week's results and starts the next"
         " week from the following day. expected_revision is performance_week.revision from self_execution_context." + OWNER_NOTE, destructive=True),
    # ---- Release 52: rewards / level, pages, doctrine ----
    Tool("self_progression", "self", "self.tasks.write", obj({"date": DATE, "reward_id": ID}, []),
         "Read Self progression for a day: level, XP, Coins, HP and the monthly Market lock, floors, the reward catalog (each with"
         " claimed count and claim_revision), recent reward events and the app's weekly performance reviews. Floors, levels and"
         " reviews are computed and closed by the app (read only).", True),
    Tool("self_reward_claim", "self", "self.tasks.write", obj({"reward_id": ID, **EDIT}, ["reward_id", "expected_revision", "request_id", "reason"]),
         "Claim one reward from the Self reward Market through the app's progression API (it checks level, area and goal"
         " requirements, financial locks, Coins and the monthly Market lock, then spends the Coins). expected_revision is the"
         " reward's claim_revision from self_progression." + OWNER_NOTE, destructive=True),
    Tool("self_page_edit_context", "self", "self.tasks.write", obj({"page_id": ID}, ["page_id"]),
         "Read one Self workspace page with its blocks, the revision for self_page_append, edit_revision for self_page_edit and"
         " pages_revision for self_page_create.", True),
    Tool("self_page_append", "self", "self.tasks.write",
         obj({"page_id": ID, "blocks": {"type": "array", "minItems": 1, "maxItems": 30, "items": obj({"type": {"enum": ["text", "heading", "bulleted_list", "numbered_list", "quote", "todo", "callout", "divider"]},
              "text": TXT(10000), "checked": {"type": "boolean"}}, ["type"])}, **EDIT}, ["page_id", "blocks", "expected_revision", "request_id", "reason"]),
         "Append blocks (text, heading, list items, quote, to-do, callout, divider) to the end of one Self document page through the"
         " app's block service (with its revision history). Existing blocks are never changed or removed; database and dashboard"
         " pages are refused." + OWNER_NOTE),
    Tool("self_page_edit", "self", "self.tasks.write",
         obj({"page_id": ID, "page": obj({"title": TXT(300), "icon": TXT(40), "favorite": {"type": "boolean"}}),
              "update_blocks": {"type": "array", "maxItems": 30, "items": obj({"block_id": ID, "text": TXT(10000), "checked": {"type": "boolean"},
                                "type": {"enum": ["text", "heading", "bulleted_list", "numbered_list", "quote", "todo", "callout", "divider"]}}, ["block_id"])},
              "archive_block_ids": {"type": "array", "items": ID, "maxItems": 30},
              "move": {"type": "array", "maxItems": 30, "items": obj({"block_id": ID, "sort_order": {"type": "integer", "minimum": 0, "maximum": 100000}}, ["block_id", "sort_order"])},
              **EDIT}, ["page_id", "expected_revision", "request_id", "reason"]),
         "Edit one Self page through the app's page and block services (with revision history): rename it, change its icon or"
         " favorite, change blocks' text / to-do state / type, reorder blocks, or archive blocks (recoverable in the app's trash)."
         " Block changes only on document pages. expected_revision is edit_revision from self_page_edit_context." + OWNER_NOTE, destructive=True),
    Tool("self_page_create", "self", "self.tasks.write",
         obj({"title": TXT(300), "icon": TXT(40), "parent_id": ID, **EDIT}, ["title", "expected_revision", "request_id", "reason"]),
         "Create a new Self document page (optionally under a parent page) through the app's page service; add content with"
         " self_page_append. expected_revision is pages_revision from self_page_edit_context." + OWNER_NOTE),
    Tool("self_resistance_context", "self", "self.tasks.write", obj({}, []),
         "Read the HUD resistance state: the resistance types, active Input Goals with their metrics, the running focus timer and"
         " open resistance encounters, with the revision for the self_resistance_* writes.", True),
    Tool("self_resistance_defeat", "self", "self.tasks.write",
         obj({"resistance_type": {"type": "string", "pattern": "^[a-z_]{2,40}$"}, "thought": TXT(2000), "what_needs_done": TXT(2000),
              "input_goal_id": ID, "metric_ids": {"type": "array", "items": ID, "maxItems": 20}, "two_minute_action": TXT(2000),
              "target_minutes": {"type": "integer", "minimum": 1, "maximum": 600}, **EDIT},
             ["resistance_type", "thought", "what_needs_done", "input_goal_id", "two_minute_action", "expected_revision", "request_id", "reason"]),
         "Log a resistance encounter exactly as the HUD's Defeat Resistance does: name the thought and type, what needs doing,"
         " the Input Goal (and its metrics) and a two-minute action. Like the HUD, this STARTS (or resumes) a focus timer for"
         " that action; it refuses to switch Area during GOD MODE. Resolve it later with self_resistance_resolve." + OWNER_NOTE),
    Tool("self_resistance_felt", "self", "self.tasks.write", obj({**EDIT}, ["expected_revision", "request_id", "reason"]),
         "Log resistance felt during the running focus session, as the HUD's mid-session button does (needs a running timer)." + OWNER_NOTE),
    Tool("self_resistance_resolve", "self", "self.tasks.write",
         obj({"resistance_id": ID, "outcome": {"enum": ["overcome", "failed"]}, **EDIT}, ["resistance_id", "outcome", "expected_revision", "request_id", "reason"]),
         "Close a HUD resistance encounter: overcome (the original focus session must still be running; counts identity"
         " evidence as the HUD does) or failed (gave up)." + OWNER_NOTE),
    Tool("self_morning_resistance", "self", "self.tasks.write",
         obj({"item_id": ID, "date": DATE, "thought": TXT(2000), **EDIT}, ["item_id", "date", "thought", "expected_revision", "request_id", "reason"]),
         "Log resistance on an unfinished morning routine item, as the Morning page does. expected_revision is the routine"
         " revision from self_morning_routine." + OWNER_NOTE),
    Tool("self_loop_stats", "self", "self.tasks.write", obj({"weeks": {"type": "integer", "minimum": 1, "maximum": 12}}, []),
         "The Self and Company loop numbers for the weekly digest: resistance this period (by type with overcome rate, peak hour),"
         " identity-vote completion rate, Company tasks done and done on time (on-time rate), late open Company tasks, and"
         " personal tasks done. Read only.", True),
    Tool("self_doctrine", "self", "self.tasks.write", obj({"query": TXT(200), "doc_id": ID}, []),
         "Read the Self doctrine documents: the list, one document (doc_id), or a full-text search (query).", True),
    # ---- Release 59: the Reel database (Marketing Reel Workspace: EC → RV → output → published post → Test + stats) ----
    Tool("marketing_reel_db", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "profile_id": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{1,120}$"},
              "status": {"enum": ["all", "approved", "produced", "published", "unpublished"]}, "ec_id": ID, "limit": LIMIT_P, "offset": OFFSET_P}, []),
         "Read the Reel database: one row per Reel (EC × RV) with its stage, origin (Direct Copy / Reference-led / Remix / Original),"
         " Strategy Cluster, Test assignments, finished-output link and QA, the published post URL and time, whether it is linked"
         " into its Test, and its latest Zernio stats (views, reach, likes, comments, shares, saves, follows) matched by post URL."
         " Includes each EC's revision for the Reel write tools. No provider refresh.", True),
    Tool("marketing_reel_assign_test", "marketing", "marketing.tasks.write",
         obj({"ec_id": ID, "test_id": TEST_ID, "expected_revision": {"type": "integer", "minimum": 0}, "request_id": REQ, "reason": REASON},
             ["ec_id", "test_id", "expected_revision", "request_id", "reason"]),
         "Assign an EC (and its Reels) to a Reel Test through the Reel Workspace's own assignment, as the dashboard does: it pins"
         " the creative version and fills stage, cluster, format and account from the Test. expected_revision is the EC revision"
         " from marketing_reel_db." + OWNER_NOTE),
    Tool("marketing_test_new_version", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "patch": {"type": "object", "maxProperties": 40}, "owner_approved": {"type": "boolean"},
              "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["test_id", "expected_revision", "request_id", "reason"]),
         "Open the next version of a Test (V2 retest or a USR repair; no PVR repair since v221, Vincent 2026-10-28) through the dashboard's own New version action;"
         " it keeps the Test's design and evidence. patch holds the fields the new version changes. owner_approved=true only on"
         " the owner's exact instruction (the app asks for owner review on some changes). expected_revision is the revision from"
         " marketing_test_detail." + OWNER_NOTE),
    Tool("marketing_test_activate", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "owner_approved": {"type": "boolean"}, "expected_revision": REV, "request_id": REQ, "reason": REASON},
             ["test_id", "expected_revision", "request_id", "reason"]),
         "Make this Test the active Test (the dashboard's Activate): the business state points at it without inventing missing"
         " parent values. owner_approved=true only on the owner's exact instruction." + OWNER_NOTE),
    Tool("marketing_test_start_production", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "decided_by": DECIDED_BY, "owner_instruction": TXT(400), "expected_revision": REV, "request_id": REQ,
              "reason": REASON}, ["test_id", "decided_by", "expected_revision", "request_id", "reason"]),
         "Start Production from a passed Stage A Test (the dashboard's Start production): the Test must be the active Test;"
         " the app creates the Production Test and makes it active. The app refuses if Stage A has not passed." + DECIDED_NOTE + OWNER_NOTE),
    Tool("marketing_test_failed_set", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "failed": {"type": "boolean"}, "failure_reason": {"type": "string", "maxLength": 500},
              "decided_by": DECIDED_BY, "owner_instruction": TXT(400),
              "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["test_id", "failed", "decided_by", "expected_revision", "request_id", "reason"]),
         "Mark a Test failed with a reason, or undo it (failed=false), as the owner does on the dashboard; a failed Test leaves"
         " Today and shows under the Failed filter. Evidence is kept." + DECIDED_NOTE + OWNER_NOTE),
    Tool("marketing_funnel_manual_save", "marketing", "marketing.tasks.write",
         obj({"profile_id": ID, "link_clicks": NUM0, "subs": NUM0, "card_clicks": NUM0, "fanvue_clicks": NUM0, "revenue": NUM0, "cost": NUM0,
              "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["profile_id", "expected_revision", "request_id", "reason"]),
         "Save an account's manual funnel numbers (link clicks, subscribers, card / Fanvue clicks, revenue, cost) through the Funnel"
         " page's own save: the latest numbers are replaced for the given keys and a dated point is added to the account's funnel"
         " trend. expected_revision is from marketing_funnel_manual_context." + OWNER_NOTE),
    Tool("marketing_funnel_manual_context", "marketing", "marketing.tasks.write", obj({"profile_id": ID}, ["profile_id"]),
         "Read one account's saved funnel numbers and their revision for marketing_funnel_manual_save.", True),
    Tool("marketing_research_creators_stage", "marketing", "marketing.tasks.write",
         obj({"handles": {"type": "array", "items": {"type": "string", "maxLength": 200}, "minItems": 1, "maxItems": 50},
              "reel_count": {"type": "integer", "minimum": 1, "maximum": 100}, "cooldown_days": {"type": "integer", "minimum": 0, "maximum": 365},
              "schedule_mode": {"enum": ["manual", "scheduled"]}, "scheduled_for": {"type": "string", "maxLength": 40},
              "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["handles", "expected_revision", "request_id", "reason"]),
         "Stage competitor creators (Instagram handles or profile URLs) in the Market research workspace with their Reel count,"
         " cooldown and manual/scheduled mode, as the Market page does. It never scrapes or analyzes. expected_revision is from"
         " marketing_research_staging_context." + OWNER_NOTE),
    Tool("marketing_research_creator_update", "marketing", "marketing.tasks.write",
         obj({"handle": {"type": "string", "maxLength": 200}, "patch": obj({"reel_count": {"type": "integer", "minimum": 1, "maximum": 100},
              "cooldown_days": {"type": "integer", "minimum": 0, "maximum": 365}, "schedule_mode": {"enum": ["manual", "scheduled"]},
              "scheduled_for": {"type": "string", "maxLength": 40}, "notes": {"type": "string", "maxLength": 1000}}),
              "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["handle", "patch", "expected_revision", "request_id", "reason"]),
         "Change one staged research creator's Reel count, cooldown, schedule or notes." + OWNER_NOTE),
    Tool("marketing_research_creator_remove", "marketing", "marketing.tasks.write",
         obj({"handle": {"type": "string", "maxLength": 200}, "expected_revision": REV, "request_id": REQ, "reason": REASON},
             ["handle", "expected_revision", "request_id", "reason"]),
         "Remove one creator from the research staging list (saved dossiers and scraped Reels are kept)." + OWNER_NOTE, destructive=True),
    Tool("marketing_research_staging_context", "marketing", "marketing.tasks.write", obj({}, []),
         "Read the research staging list (handles, Reel counts, cooldowns, schedules, status) and its revision for the research"
         " staging writes.", True),
    Tool("marketing_positioning_pair_context", "marketing", "marketing.tasks.write", obj({"icp": CARD_ID, "pos": CARD_ID}, ["icp", "pos"]),
         "Read one ICP x Position pair (draft fields, lock state) with the pair fields and its revision for"
         " marketing_positioning_pair_save.", True),
    Tool("marketing_positioning_pair_save", "marketing", "marketing.tasks.write",
         obj({"icp": CARD_ID, "pos": CARD_ID, "fields": {"type": "object", "minProperties": 1, "maxProperties": 20}, "expected_revision": REV,
              "request_id": REQ, "reason": REASON}, ["icp", "pos", "fields", "expected_revision", "request_id", "reason"]),
         "Save draft fields of one ICP x Position pair through the app's pair save, as the ICP & Position page does. Both cards"
         " must exist (an ICP and a Position); a locked pair is refused. It never locks the pair: locking stays with the owner"
         " in the app." + OWNER_NOTE),
    Tool("marketing_test_learning", "marketing", "marketing.tasks.write", obj({"profile_id": ID}, []),
         "The test learning loop: every Test's result (stage, Cluster, format, USR thesis package, account, Reels read, summed "
         "reach, reach-weighted organic US %, profile-visit rate, average watch, decision) with what the team recorded it "
         "taught, and a scorecard by Cluster, format, Cluster x format, USR thesis and account. Use it to propose the next "
         "Test from evidence; small samples are labelled.", True),
    Tool("marketing_test_learning_note", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "learned": TXT(1000), "tags": {"type": "array", "items": TXT(40), "maxItems": 8},
              "request_id": REQ, "reason": REASON}, ["test_id", "learned", "request_id", "reason"]),
         "Record what one Test taught (e.g. \"talking-head hooks under 2 s held USR on C2\"), so the next Test starts from it. "
         "Appends; earlier notes are kept. Agency owner only; a retried request_id replays."),
    Tool("marketing_usr_library", "marketing", "marketing.tasks.write",
         obj({"package_id": ID, "from_version": {"type": "integer", "minimum": 1}, "to_version": {"type": "integer", "minimum": 1}}, []),
         "Read the USR thesis libraries. No package_id: every thesis with its ready outfit/background counts and mapped ECs per"
         " version. package_id: that thesis's families (outfits, backgrounds, presentation RV jobs, custom families) with each"
         " asset's status, its per-version EC mappings (frozen once produced) and the library revision for writes."
         " package_id + from_version + to_version: the version diff (which ECs and families changed, which were held constant)."
         + USR_LIB_NOTE, True),
    Tool("marketing_usr_library_item_save", "marketing", "marketing.tasks.write",
         obj({"package_id": ID, "family": USR_FAM, "item": {"type": "object", "maxProperties": 20}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["package_id", "family", "item", "expected_revision", "request_id", "reason"]),
         "Add an asset to a USR thesis family (no item.id) or edit one (item.id), as the USR page does. item: label,"
         " description, image_url (https), asset_ref, asset_hash, setting_type (backgrounds), garment_notes (outfits),"
         " universe_version, tags, notes, us_cues [{cue, evidence, expected_visibility, actual_visibility, frame_ref}],"
         " locale_conflicts, status candidate|approved|qa_passed|excluded. An asset used by a produced version keeps its"
         " content (only status, notes, tags and cues can change). expected_revision is the library revision from"
         " marketing_usr_library." + USR_LIB_NOTE + OWNER_NOTE),
    Tool("marketing_usr_library_item_archive", "marketing", "marketing.tasks.write",
         obj({"package_id": ID, "family": USR_FAM, "item_id": ID, "archived": {"type": "boolean"}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["package_id", "family", "item_id", "archived", "expected_revision", "request_id", "reason"]),
         "Archive or restore a USR thesis asset; nothing is deleted and frozen mappings keep their record." + OWNER_NOTE),
    Tool("marketing_usr_library_family_add", "marketing", "marketing.tasks.write",
         obj({"package_id": ID, "key": USR_FAM, "label": {"type": "string", "minLength": 1, "maxLength": 80}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["package_id", "key", "label", "expected_revision", "request_id", "reason"]),
         "Add a custom controllable family to a USR thesis (e.g. hair, props). Never add language, music or CTA: those come"
         " from the source Reel." + OWNER_NOTE),
    Tool("marketing_usr_ec_map", "marketing", "marketing.tasks.write",
         obj({"package_id": ID, "version": {"type": "integer", "minimum": 1}, "ec_id": ID,
              "selections": {"type": "object", "maxProperties": 12, "additionalProperties": ID}, "note": {"type": "string", "maxLength": 500},
              "job_id": {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,159}$"}, "reel_id": {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,159}$"},
              "stage": {"enum": ["qualification", "stage_a", "stage_b", "c1", "c2", "usr_repair", "production"]},
              "expected_revision": {"type": "integer", "minimum": 0}, "request_id": REQ, "reason": REASON},
             ["package_id", "version", "ec_id", "selections", "expected_revision", "request_id", "reason"]),
         "Fill one Reel DNA's (EC's) own USR for a thesis version: selections {family: item_id}, outfit and background"
         " required and each approved or QA-passed (optional presentation or custom families). Do this before first frame"
         " and storyboard work; all RVs of the EC share it. A produced (frozen) version cannot be remapped: fork the next"
         " version and map there, then read the diff with marketing_usr_library. Pass job_id (the bridge job), reel_id (the"
         " Reel Workspace card) and stage so the Reels Factory HUD can link this USR to its job and Reel; a remap keeps"
         " earlier links unless new ones are given." + USR_LIB_NOTE + OWNER_NOTE),
    Tool("marketing_usr_packages", "marketing", "marketing.tasks.write", obj({"limit": LIMIT_P, "offset": OFFSET_P}, []),
         "Read the shared USR thesis packages (every version with its revision, spec and frozen state) and which Test each is"
         " bound to, for marketing_usr_package_save / _bind and the Carousel test posts.", True),
    Tool("marketing_usr_package_save", "marketing", "marketing.tasks.write",
         obj({"package_id": ID, "spec": {"type": "object", "maxProperties": 12}, "expected_revision": {"type": "integer", "minimum": 0},
              "new_version": {"type": "boolean"}, "request_id": REQ, "reason": REASON}, ["spec", "request_id", "reason"]),
         "Create a shared USR thesis package (no package_id), edit its draft (package_id + expected_revision), or fork a new"
         " version (new_version=true) through the USR workflow's own save. spec: thesis, brand_core, strategy_cluster, format,"
         " stage, families, constants, permitted_changes, ec_assignments, status draft|reviewed. A produced version is frozen."
         " This is not a spend approval." + OWNER_NOTE),
    Tool("marketing_usr_package_bind", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "package_id": ID, "version": {"type": "integer", "minimum": 1}, "request_id": REQ, "reason": REASON},
             ["test_id", "package_id", "version", "request_id", "reason"]),
         "Bind one exact USR package version to a Reel Test through the USR workflow's own bind (the binding is immutable for"
         " that Test version; the package stage must match the Test)." + OWNER_NOTE),
    Tool("marketing_usr_positive_library", "marketing", "marketing.tasks.write",
         obj({"cluster": TXT(80), "format": TXT(80), "include_other_clusters": {"type": "boolean"}}, []),
         "Read the POSITIVE USR library: Cluster x USR-thesis combinations whose Reels measured USR strictly above 30% with"
         " verified reached-audience US geography, actual publication time, a declared read age, valid tracking and known"
         " Outfit + Background. Filter by cluster/format. Each combination lists its Reels, Tests, accounts, stages, total"
         " reach, reach-weighted USR, a 95% lower bound (so a tiny reach never looks proven), repeated-success strength and"
         " recency, and ALL SIX elements of every Reel: Outfit, Background, Presentation (the adjustable thesis controls) and"
         " Language, Music/Audio, CTA (locked to the source Reel). Correlation, not cause: a high USR may also come from the"
         " source's language, audio or CTA, so never credit Outfit/Background/Presentation alone. include_other_clusters"
         " adds other clusters' combinations marked experimental (transfer not shown). This >30% library rule is separate"
         " from the >=30% Test pass rules, which it never changes. Library eligibility never approves a Test, launches,"
         " spends or publishes.", True),
    Tool("marketing_usr_evidence", "marketing", "marketing.tasks.write",
         obj({"cluster": TXT(80), "format": TXT(80), "stage": TXT(40), "test_id": TXT(80), "positive": {"type": "boolean"},
              "limit": {"type": "integer", "minimum": 1, "maximum": 40}, "offset": OFFSET_P}, []),
         "Read the COMPLETE USR result history (every Reel's result, failures and unknowns included, newest first): context"
         " (account, Test, V1/V2, stage, cluster, format, EC/RV, package version, source Reel), the current reading (USR,"
         " reach, read age, geography basis), the last readings, flags (corrected, no longer eligible, removed), all six"
         " elements and the exact reasons it is or is not in the positive library. Use this to diagnose; recommend only"
         " from marketing_usr_positive_library.", True),
    Tool("marketing_usr_evidence_record", "marketing", "marketing.tasks.write",
         obj({"record": {"type": "object", "maxProperties": 20}, "request_id": REQ, "reason": REASON}, ["record", "request_id", "reason"]),
         "Record one measurement of one Reel (any stage) in the USR result history. record: profile_id, reel_url, reading"
         " {captured_at, us_pct (omit when unknown: never 0), reach (accounts reached, never views), views, read_age_hours,"
         " geo_basis unknown|views|owner_hand_reading, geo, source}, optional test_id, stage, test_version, ec_id, rv_id,"
         " package {id, version}, published_at, post_ref, elements {outfit, background, presentation, language, music, cta}"
         " (language/music/cta need a source_ref to the source Reel). Context and the six elements are read from the stores"
         " first (lineage, Test, thesis mapping, EC card); unknown stays unknown. The same reading again changes nothing; a"
         " new reading of the same Reel is added to its history (no duplicate entries); same read time with new numbers is"
         " a correction. It never changes Tests, scoring, lineage or assets." + OWNER_NOTE),
    Tool("marketing_usr_evidence_review", "marketing", "marketing.tasks.write",
         obj({"profile_id": ID, "reel_url": {"type": "string", "pattern": r"^https://[^\s]{8,400}$"}, "basis_verified": {"type": "boolean"},
              "removed": {"type": "boolean"}, "note": TXT(800), "owner_instruction": TXT(800), "request_id": REQ, "reason": REASON},
             ["profile_id", "reel_url", "request_id", "reason"]),
         "Review one Reel's USR evidence. basis_verified=true confirms its US geography was read from the reached audience"
         " (accounts reached): the OWNER's call only, so pass owner_instruction with the owner's own words; never set it on"
         " your own judgement. removed=true flags a deleted post (it leaves the positive library and stays in history)."
         + OWNER_NOTE),
    Tool("marketing_usr_version_fork", "marketing", "marketing.tasks.write",
         obj({"package_id": ID, "why": {"type": "string", "minLength": 3, "maxLength": 1000},
              "changed_families": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"enum": ["outfit", "background", "presentation"]}},
              "expected_revision": {"type": "integer", "minimum": 0}, "request_id": REQ, "reason": REASON},
             ["package_id", "why", "changed_families", "request_id", "reason"]),
         "Create the next version of a USR thesis when it changes: records the predecessor, the reason (why), the changed"
         " families (only Outfit, Background, Presentation) and the held constants (the rest, plus Language, Music/Audio and"
         " CTA, which stay locked to the source Reel). Produced versions and their per-EC mappings stay frozen; map the new"
         " version's ECs with marketing_usr_ec_map. Not a spend or Test approval; a matched USR repair stays within the"
         " existing repair rules (no automatic second repair)." + OWNER_NOTE),
    Tool("marketing_imported_posts", "marketing", "marketing.tasks.write", obj({"profile_id": ID}, []),
         "Read imported published posts: Instagram Reels exactly matched to Zernio but without EC/RV lineage, with their"
         " reported metrics (value, source, who, when, previous value) and the separate Zernio metric snapshot.", True),
    Tool("marketing_imported_post_save", "marketing", "marketing.tasks.write",
         obj({"record": {"type": "object", "maxProperties": 12}, "geo_basis": {"enum": ["unknown", "owner_hand_reading", "views"]},
              "read_age_hours": {"type": "number", "minimum": 0, "maximum": 2000}, "request_id": REQ, "reason": REASON},
             ["record", "request_id", "reason"]),
         "Record reported metrics for a published post that is in My Reels but has no EC/RV (no invented EC/RV/Test, no"
         " re-scoring). record: instagram_url, provider_account_id and provider_post_id (Zernio ids; the post must match"
         " My Reels exactly on Instagram code AND Zernio post id), status (live), metrics {usr_pct, profile_visits, views,"
         " reach} (leave a metric out when not supplied: blank, never 0; views are not reach), source (where the numbers"
         " come from), measured_at, note. Idempotent per Zernio account + post: the same values change nothing; a new value"
         " keeps the previous one in history. Zernio's own metrics are stored separately. A reported USR is also added to"
         " the USR result history with the given geo_basis (default unknown); only the owner review can confirm a"
         " reached-audience basis." + OWNER_NOTE),
    Tool("marketing_reel_observations", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "post": TXT(80), "flagged": {"type": "boolean"}, "limit": LIMIT_P}, []),
         "Read the stored OBSERVED variables of our own Reels (analyzed once per video file): literal Hook with timestamps,"
         " S/T/A/Q, actual Payoff, Outfit, setting/background, language/voice, captions, music, CTA, pacing, crop, edit,"
         " five-part Format, value drop, loop seam, identity consistency, Format/Persona/suspected-mechanism tags, the comparison"
         " with the planned Episode Card and the source Reel, and flags: UNDECLARED_CHANGE (differs from the plan and not"
         " declared - the playbook treats the window as invalid) and SOURCE_FIDELITY_BREAK (a direct copy whose story differs"
         " from the source). evidence_basis says video+audio (Gemini) or frames+transcript (local). AI drafts until the owner"
         " confirms. Use this to write Test takeaways; never re-analyze to answer a question.", True),
    Tool("marketing_reel_observe_estimate", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "force": {"type": "boolean"}}, ["test_id"]),
         "Before asking the owner: what a variables run for one Test would do and cost. One Reel per EC (RVs share the master),"
         " only Qualification / Stage A / Stage B Tests (force for others), Qualification + Stage A read locally (Codex/Claude on"
         " dense ffmpeg frames + local transcript, no API cost), Stage B by Gemini video (~US$0.06 per EC). Lists Reels that"
         " still need an EC mapping. Changes nothing.", True),
    Tool("marketing_attention_gate_set", "marketing", "marketing.tasks.write",
         obj({"strong_ecs": {"type": "integer", "minimum": 1, "maximum": 12}, "owner_instruction": TXT(300),
              "request_id": REQ, "reason": REASON}, ["strong_ecs", "owner_instruction", "request_id", "reason"]),
         "v187 (owner's call): how many strong ECs the Attention gate needs for a Test to pass Attention (Stage A, V2,"
         " repairs, Stage B, C2). A setting in Test design (stage_a.strong_ecs_for_attention); Tests created from now on copy"
         " it, and designed Tests that carry no value use the current one. Vincent 2026-10-26: \"Yes, attention gate at 1"
         " strong EC\". Pass owner_instruction with the owner's own words. Returns the saved Test design.", False),
    Tool("story_runway_status", "marketing", "marketing.tasks.write", obj({}, []),
         "Story runway (v194): per Story account (Instagram Stage B+ and every active Facebook account) how many days of"
         " Stories are left = (finished Story images this account has not used + Stories already scheduled for it) / 3 per"
         " New York day; target 14 days or more. Also per account the CTA count (1 CTA Story a day, with that account's own"
         " bridge link) and the Highlight count, min_days_left over all accounts, the Story masters (total / CTA /"
         " Highlight / from image jobs), image jobs still running, the inspiration library counts (handles, CTA- and"
         " Highlight-labelled items) and the Stories hold. Snapshot refreshed every 2 minutes (snapshot_age_s). Read only.", True),
    Tool("story_handles_request", "marketing", "marketing.tasks.write",
         obj({"note": TXT(400), "request_id": REQ, "reason": REASON}, ["request_id", "reason"]),
         "Story Maker: ask Elle (COO) for more Instagram inspiration handles. Puts one card on Conquer for Elle (owner coo)"
         " with the days left in the Story runway, the CTA days and the library counts, within 2 minutes. Use it when"
         " story_runway_status shows fewer than 14 days and the library has too few unused CTA / Highlight items to fill"
         " the gap. One request per New York day: a second call the same day adds its note to the same card request.", False),
    Tool("marketing_source_filter_queue", "marketing", "marketing.tasks.write",
         obj({"cluster": {"type": "string", "pattern": r"^([Cc]|[Nn][Cc])[0-9]{1,3}$"},
              "source_for": {"type": "string", "pattern": r"^([Cc]|[Nn][Cc])[0-9]{1,3}$"},
              "status": {"enum": ["reviewed", "unreviewed", "all"]},
              "max_age_days": {"type": "integer", "minimum": 0, "maximum": 3650},
              "handle": {"type": "string", "minLength": 1, "maxLength": 120},
              "sort": {"enum": ["newest", "fit"]},
              "limit": {"type": "integer", "minimum": 1, "maximum": 200}, "offset": {"type": "integer", "minimum": 0, "maximum": 10000}}, []),
         "Analyst: the source filter queue (v201: ONE scraped pool for every cluster, waiting for your video read before"
         " the Strategist may add them to a cluster; judge_clusters = the clusters you score in one read, judge_pattern_keys"
         " = new-pattern keys already used). Per item: id, handle, url, cluster (where your read routed it),"
         " post_date + age_days from the REAL post date (scraped created_at, else the Instagram shortcode; never the scrape"
         " date), fit_score + fit_basis (v201: your Grok read in the item's cluster; video_fit has every cluster's fit,"
         " US, ICP, positioning and quoted reasons; null = waiting for your read), rerouted, superseded_fit (old v199"
         " Codex/Claude read, comparison only), priority (the"
         " metadata pre-score from creator history, views and recency: a review order only, never a verdict), review_status"
         " (unreviewed / reviewed_rejected / reviewed_recommended / reviewed_accepted / expired_unreviewed), checks,"
         " rejected_reason, views, multiplier, media on disk. queue_age_label_wrong marks items whose 'N days old' reason"
         " in the queue is wrong. Filters: cluster, source_for (only handles assigned as that cluster's Production"
         " sources), status reviewed / unreviewed / all, max_age_days (default 90, the v201 age limit; 0 = any age), handle, sort newest"
         " (default) or fit, limit (default 50, max 200) / offset. Save reads with marketing_reel_analysis_save. Read only.", True),
    Tool("fb_weekly_folder_set", "marketing", "marketing.tasks.write",
         obj({"week": {"type": "string", "pattern": r"^(\d{4}-W\d{2}|this|next)$"},
              "drive_folder": {"type": "string", "minLength": 10, "maxLength": 400,
                               "pattern": r"^(https://drive\.google\.com/\S+|[A-Za-z0-9_-]{10,80})$"},
              "request_id": REQ, "reason": REASON}, ["week", "drive_folder", "request_id", "reason"]),
         "FB Reels feed Mode 2 (v197): Elle (COO) assigns ONE Google Drive folder of videos for a week (ISO week like"
         " 2026-W45 = New York Monday-Sunday, or this / next). Its videos are pulled to the server, repurposed + metadata"
         " cleaned as a distinct copy per Facebook bonus account, and mixed evenly with Mode 1 (every live IG Reel"
         " recycled) inside the 3-a-day per-account cap, never the same video twice on one account. A second call for the"
         " same week replaces the folder. drive_folder = the folder URL (https://drive.google.com/drive/folders/<id>) or"
         " its id. Everything stays HELD (nothing pulled or posted) until Vincent gives the FB go-ahead.", False),
    Tool("fb_weekly_folder_clear", "marketing", "marketing.tasks.write",
         obj({"week": {"type": "string", "pattern": r"^(\d{4}-W\d{2}|this|next)$"}, "request_id": REQ, "reason": REASON},
             ["week", "request_id", "reason"]),
         "FB Reels feed Mode 2 (v197): remove the weekly Drive folder of one week (Mode 1 recycled IG Reels fill its slots).", False),
    Tool("fb_weekly_folder_list", "marketing", "marketing.tasks.write", obj({}, []),
         "FB Reels feed Mode 2 (v197): the weekly Drive folders (this week, next week and later; the last past weeks),"
         " who set each (tool, dashboard or Elle's Conquer card), how many videos were pulled, and whether Mode 2 is on."
         " Read only.", True),
    Tool("fb_feed_status", "marketing", "marketing.tasks.write",
         obj({"week": {"type": "string", "pattern": r"^(\d{4}-W\d{2}|this|next)$"}}, []),
         "FB Reels feed (v197): the Facebook bonus-channel queue for this and next week (or one week): per FB account"
         " the slots (New York day, slot 1-3, time, source mode mode1 = recycled IG Reel / mode2 = Elle's weekly folder,"
         " label, status planned / ready / uploaded / failed), counts per mode, Mode 1 backlog, plus the flags (mode1_on,"
         " mode2_on, fb_go = Vincent's FB go-ahead), the blockers (Drive login, FB AdsPower logins, held) and the IG Reels"
         " skipped (removed / policy / failed QA). Snapshot refreshed every 10 minutes (snapshot_at). Read only.", True),
    Tool("fb_feed_mode_set", "marketing", "marketing.tasks.write",
         obj({"mode": {"enum": ["mode1", "mode2"]}, "on": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["mode", "on", "request_id", "reason"]),
         "FB Reels feed (v197): turn one source mode on or off. mode1 = recycle every IG Reel that went live (any stage)"
         " onto the Facebook bonus accounts; mode2 = mix in Elle's weekly Drive folder. Both are on by default. This does"
         " NOT start posting: FB stays held until Vincent's go-ahead (not settable here).", False),
    Tool("story_inspo_add_handle", "marketing", "marketing.tasks.write",
         obj({"handle": {"type": "string", "minLength": 1, "maxLength": 120},
              "note": TXT(400), "recurring_hours": {"enum": [0, 12, 24, 48, 72]},
              "scrape_now": {"type": "boolean"},
              "include": {"type": "array", "minItems": 1, "maxItems": 2, "uniqueItems": True, "items": {"enum": ["stories", "highlights"]}},
              "max_highlights": {"type": "integer", "minimum": 0, "maximum": 20},
              "request_id": REQ, "reason": REASON}, ["handle", "request_id", "reason"]),
         "Story Maker: add an Instagram inspiration handle (username, @handle or profile URL) to the Story inspiration"
         " library. By default it also queues a scrape now (scrape_now false = only add). recurring_hours (0 = off, 12, 24,"
         " 48, 72) re-scrapes it on a timer; Stories expire after 24 h, so 24 keeps the library fresh. The server scrapes"
         " with the burner account only, paced like a person (a run takes minutes; follow it in story_inspo_list"
         " requests). Public accounts only; it never follows, logs in or messages anyone.", False),
    Tool("story_inspo_scrape", "marketing", "marketing.tasks.write",
         obj({"handle": {"type": "string", "minLength": 1, "maxLength": 120},
              "include": {"type": "array", "minItems": 1, "maxItems": 2, "uniqueItems": True, "items": {"enum": ["stories", "highlights"]}},
              "max_highlights": {"type": "integer", "minimum": 0, "maximum": 20},
              "request_id": REQ, "reason": REASON}, ["handle", "request_id", "reason"]),
         "Story Maker: queue a scrape of one library handle's current Stories and its Highlights (default both, up to 8"
         " highlights; max 20). The server timer runs it within a few minutes, at most 3 handles a run with minutes"
         " between them, and downloads the media into the library (items already saved are not downloaded again). A"
         " queued request for the same handle is merged. If Instagram asks the burner to sign in (login_required) the"
         " scraper stops and the library shows scraper.blocked: report it to Elle; nobody logs in automatically.", False),
    Tool("story_inspo_list", "marketing", "marketing.tasks.write",
         obj({"handle": {"type": "string", "minLength": 1, "maxLength": 120},
              "source": {"enum": ["story", "highlight"]}, "label": {"enum": ["cta", "highlight"]},
              "unlabeled": {"type": "boolean"}, "with_links": {"type": "boolean"},
              "limit": {"type": "integer", "minimum": 1, "maximum": 50}, "offset": {"type": "integer", "minimum": 0, "maximum": 10000}}, []),
         "Story inspiration library: handles (status, last scrape result), recent scrape requests, scraper state"
         " (blocked = the burner needs a person; cooldown_until = Instagram asked to slow down), counts, and items newest"
         " first (id, handle, image/video, taken_at, was_story, highlights, size, detected music / link sticker box /"
         " mentions / alt text, labels). Filter by handle, source, label or unlabeled. with_links true adds a 15-minute"
         " media_url (and cover_url for videos) per item so you can look at it before labelling. The Producer's weekly"
         " Stories job reads the same library from /var/lib/story-inspo/index.json. Read only.", True),
    Tool("story_inspo_label", "marketing", "marketing.tasks.write",
         obj({"item_id": {"type": "string", "minLength": 3, "maxLength": 80, "pattern": r"^[a-z0-9._]{1,30}:[0-9]{1,30}$"},
              "cta": {"type": "boolean"},
              "cta_box": obj({"x": {"type": "number", "minimum": 0, "maximum": 1}, "y": {"type": "number", "minimum": 0, "maximum": 1},
                              "w": {"type": "number", "minimum": 0.05, "maximum": 1}, "h": {"type": "number", "minimum": 0.03, "maximum": 1}},
                             ["x", "y", "w", "h"]),
              "highlight": {"type": "boolean"},
              "themes": {"type": "array", "minItems": 1, "maxItems": 3, "uniqueItems": True,
                         "items": {"enum": ["scenery", "event", "hobby", "casual_selfie", "food", "other"]}},
              "notes": TXT(600), "format": TXT(60), "overlay_text": TXT(400), "music": TXT(200),
              "clear": {"type": "array", "maxItems": 6, "uniqueItems": True,
                        "items": {"enum": ["cta", "highlight", "notes", "format", "overlay_text", "music"]}},
              "request_id": REQ, "reason": REASON}, ["item_id", "request_id", "reason"]),
         "Story Maker: label one library item (look at it first with story_inspo_list with_links). An item can take one or"
         " both labels. cta true = a selfie with clear empty space for the link sticker; cta_box (required with it) is"
         " that empty area as x, y, w, h fractions (0-1) of the frame from the top-left, never over the face, body or"
         " outfit. highlight true + themes (1-3 of scenery, event, hobby, casual_selfie, food, other) = good Highlight"
         " material. Also notes, format (e.g. selfie photo, mirror video, text-on-photo, boomerang), overlay_text (the"
         " text on it, as written) and music (song / artist, if any). Leave a field out to keep it; clear removes one;"
         " cta false / highlight false removes that label. Previous labels are kept in history.", False),
    Tool("warmup_handles_list", "marketing", "marketing.tasks.write", obj({}, []),
         "Warm-up bot: the pre-written Instagram handle list used on warm-up Day 2 (24-48 h). Each account visits them in its"
         " own random order per session. Read only.", True),
    Tool("warmup_handles_set", "marketing", "marketing.tasks.write",
         obj({"handles": {"type": "array", "minItems": 1, "maxItems": 300, "items": {"type": "string", "minLength": 1, "maxLength": 200}},
              "mode": {"enum": ["replace", "add", "remove"]}, "note": TXT(200), "request_id": REQ, "reason": REASON},
             ["handles", "request_id", "reason"]),
         "Warm-up bot (Vincent / Elle): set the Day 2 handle list. Handles as username, @handle, instagram.com/<handle> or"
         " instagram://user?username=<handle>. mode replace (default), add or remove. At most 300.", False),
    Tool("warmup_status", "marketing", "marketing.tasks.write",
         obj({"account": {'type': 'string', 'minLength': 1, 'maxLength': 120, 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}}, []),
         "Warm-up bot status per Instagram account (or one account): the 48 h clock (the Fresh cooldown start if the account"
         " has one, else the first live session), day 1 (Miami, US signal) / day 2 (handle list) / done, sessions and actions"
         " done vs today's caps (likes, follows, Reels; comments / DMs / story replies are always 0), next session, queued"
         " sessions, skipped sessions, alerts, Pixel phone user, blockers (no device_user mapping, held OFF, stopped after an"
         " alert), live (v217: the hold is per account; live_accounts) and quiet (the active quiet windows)."
         " missing_device_user lists the accounts Vincent / Elle must map. Read only.", True),
    Tool("warmup_run_step", "marketing", "marketing.tasks.write",
         obj({"account": {'type': 'string', 'minLength': 1, 'maxLength': 120, 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, "dry_run": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["account", "request_id", "reason"]),
         "Warm-up bot: queue ONE warm-up session for the Pixel executor (the PC runs it inside the account's own logged-in"
         " Instagram app; it never logs in). dry_run defaults to TRUE: the phone only searches / opens / watches and takes"
         " screenshots, with no like and no follow. A live session (dry_run false) is refused while that account is held"
         " (v217: the hold is per account, warmup_live_set), in quiet hours (01:00-07:00 Miami; 13:00-19:00 ICT until"
         " Nov 1), after an account alert that day, when today's sessions are used up, or without a device_user."
         " Follow it with warmup_status.", False),
    Tool("warmup_device_user_set", "marketing", "marketing.tasks.write",
         obj({"account": {'type': 'string', 'minLength': 1, 'maxLength': 120, 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, "device_user": {"type": "integer", "minimum": 0, "maximum": 999},
              "owner_words": TXT(1000), "dry_run": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["account", "device_user", "owner_words", "request_id", "reason"]),
         "v217 warm-up: set the Pixel phone user (Android user id) of one Instagram account. Operator / COS only (bots:"
         " request_id grok-chief-...). owner_words = Vincent's own words, verbatim with time. One account per phone user"
         " (a clash is refused). Wins over the accounts.json mapping. dry_run true = check only.", False),
    Tool("warmup_live_set", "marketing", "marketing.tasks.write",
         obj({"account": {'type': 'string', 'minLength': 1, 'maxLength': 120, 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, "live": {"type": "boolean"},
              "owner_words": TXT(1000), "dry_run": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["account", "live", "owner_words", "request_id", "reason"]),
         "v217 warm-up: lift (live true) or put back (live false) the warm-up hold for ONE account. Operator / COS only (bots:"
         " request_id grok-chief-...), only on Vincent's own words (owner_words, verbatim). Needs a phone user. Lifting"
         " enrolls the account: the timer queues its sessions; caps, quiet hours and the battery floor still apply. Other"
         " accounts are not touched. dry_run true = check only.", False),
    Tool("warmup_day2_handles_set", "marketing", "marketing.tasks.write",
         obj({"handles": {"type": "array", "minItems": 1, "maxItems": 300, "items": {"type": "string", "minLength": 1, "maxLength": 200}},
              "mode": {"enum": ["replace", "add", "remove"]}, "note": TXT(200), "owner_words": TXT(1000),
              "dry_run": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["handles", "owner_words", "request_id", "reason"]),
         "v217 warm-up: set the Day 2 handle list (same list as warmup_handles_set). COS / Strategist (request_id"
         " grok-chief-... / grok-strategist-...) or operator. owner_words = Vincent's words that asked for these handles."
         " Real handles only, never invented. mode replace (default), add or remove; at most 300. dry_run true = preview.", False),
    Tool("qual_bank_list", "marketing", "marketing.tasks.write",
         obj({"status": {"enum": ["active", "pending_media", "inactive", "media_missing"]}}, []),
         "Qualification bank: banked high-USR Reels from any stage (USR >= 30 %, 100+ views, read >= 48 h, traceable US"
         " geography, valid lineage, clean account) with their own media copy, uses per account, recent build requests and"
         " batches, and the criterion settings. Qualification recycles these at zero credits. Since v228 (Vincent 2026-10-28 23:12 ICT) a Reel is banked AUTOMATICALLY when its 48 h read meets this rule (no hand-add): counts, newest and last_sync (reads_waiting = 48 h reads whose numbers pass but whose USR evidence is missing or unverified: record it with marketing_usr_evidence_record). Read only.", True),
    Tool("qual_bank_add", "marketing", "marketing.tasks.write",
         obj({"profile_id": {'type': 'string', 'minLength': 1, 'maxLength': 120, 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, "reel_url": {"type": "string", "minLength": 20, "maxLength": 300,
              "pattern": r"^https://www[.]instagram[.]com/reel/[A-Za-z0-9_-]{5,40}/?([?#]\S*)?$"},
              "owner_instruction": TXT(400), "note": TXT(400), "request_id": REQ, "reason": REASON},
             ["profile_id", "reel_url", "request_id", "reason"]),
         "Qualification bank: add one posted Reel by hand (rarely needed since v228: a passing 48 h read is banked automatically; it needs a USR reading in hole.fm). USR >= 30 %, 100+ views and a"
         " 48 h+ read are required; traceable-geography / lineage gaps can be waived only with owner_instruction (Vincent's"
         " own words), which is recorded. The server copies the media within minutes (status pending_media -> active). A share"
         " link's ?igsh= (or any ?/#) tail is accepted and dropped: the bank keeps the plain Reel URL.", False),
    Tool("qual_batch_build", "marketing", "marketing.tasks.write",
         obj({"account": {'type': 'string', 'minLength': 1, 'maxLength': 120, 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, "dry_run": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["account", "request_id", "reason"]),
         "Qualification bank: build the qualification batch for one account from banked Reels, ZERO credits (no generation,"
         " no bridge / Kling job): picks per the Test design (3 ECs x 2 versions; a version 2 can be a second distinct"
         " repurpose of the same banked Reel), highest USR and least used first, never an item the account posted itself or"
         " already got. dry_run defaults to TRUE (the plan only). dry_run false queues it: the server repurposes each at 100 %"
         " (maximum) + meta_clean (fails on any metadata left), one unique copy per account, and puts a 'Qualification batch"
         " ready' card on the Publisher's board. Nothing is posted.", False),
    Tool("reel_archive_queue_list", "marketing", "marketing.tasks.write", obj({}, []),
         "Feed hygiene: Reels to archive on the Pixel (D-rule: at the FINAL 48 h read only, US share < 30 % and another"
         " country dominates; any stage), with the read evidence and country split, plus archives done and the feed setting"
         " (IG Reels post with shareToFeed false by default). Archive only, never delete. Read only.", True),
    Tool("reel_archive_run", "marketing", "marketing.tasks.write",
         obj({"account": {'type': 'string', 'minLength': 1, 'maxLength': 120, 'pattern': '^[A-Za-z0-9_.:-]{1,120}$'}, "dry_run": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["account", "request_id", "reason"]),
         "Feed hygiene: queue one Pixel archive session for an account (a few Reels, human pacing, inside its own logged-in"
         " IG app; never logs in). dry_run defaults to TRUE (opens the Reel menu, screenshots, archives nothing). Live runs"
         " are refused while archive runs are held OFF. Every archive is logged with the Reel, read evidence and screenshot.", False),
    Tool("marketing_reel_media_link", "marketing", "marketing.tasks.write",
         obj({"content_id": {"type": "string", "minLength": 5, "maxLength": 200, "pattern": r"^[A-Za-z0-9_:./?=&%-]+$"}}, ["content_id"]),
         "A short-lived (15 min) signed https link to one Reel's video file that is already on the server, so the Analyst"
         " can download and watch it: content_id = ig:SHORTCODE, the shortcode, or the Instagram Reel URL. Looks in the"
         " research cache first (competitors/<handle>/videos, state/research/cache), then the source-filter downloads"
         " (/var/lib/reel-sources), our own Reels (reel_observation_media) and usr_media. not_found = the video is not"
         " downloaded yet (v199: source-fetch downloads every pending filter-queue Reel, any age, best priority first)."
         " Read only; changes nothing.", True),
    Tool("marketing_reel_analysis_save", "marketing", "marketing.tasks.write",
         obj({"content_id": {"type": "string", "minLength": 5, "maxLength": 200, "pattern": r"^[A-Za-z0-9_:./?=&%-]+$"},
              "kind": {"enum": ["source_filter", "observation", "ec_source"]},
              "test_id": TEST_ID, "ec_id": ID, "rv_id": ID, "duration_seconds": {"type": "number", "minimum": 0, "maximum": 600},
              "cluster_fit": {"type": "object", "maxProperties": 40,
                              "additionalProperties": {"type": "integer", "minimum": 0, "maximum": 100}},
              "suggested_cluster": ID, "confidence": {"type": "number", "minimum": 0, "maximum": 1},
              "brand_she_is_not": obj({"pass": {"type": "boolean"},
                                       "violations": {"type": "array", "maxItems": 12, "items": obj({"item": TXT(200), "at": TXT(40)}, ["item"])}},
                                      ["pass"]),
              "us_rubric": obj({"score": {"type": "integer", "minimum": 0, "maximum": 100},
                                "breakdown": {"type": "object", "maxProperties": 12,
                                              "additionalProperties": {"type": "integer", "minimum": 0, "maximum": 100}},
                                "note": TXT(400)}, []),
              "icp_fit": obj({"pass": {"type": "boolean"}, "why": TXT(400)}, ["pass", "why"]),
              "positioning_fit": obj({"pass": {"type": "boolean"}, "why": TXT(400)}, ["pass", "why"]),
              "cluster_reasons": {"type": "array", "maxItems": 16, "items": obj({"cluster": TXT(8), "kind": {"enum": ["seen", "heard"]},
                                                                                "at": TXT(20), "quote": TXT(300), "why": TXT(300)},
                                                                               ["cluster", "quote"])},
              "actions": {"type": "array", "maxItems": 16, "items": obj({"at": TXT(20), "who": TXT(20), "does": TXT(240)}, ["does"])},
              "on_screen_text": {"type": "array", "maxItems": 10, "items": obj({"at": TXT(20), "text": TXT(240)}, ["text"])},
              "new_pattern": obj({"key": TXT(80), "premise": TXT(400)}, ["key"]),
              "hook_structure": {"type": "object", "maxProperties": 30, "additionalProperties": {"type": "object", "properties": {"value": TXT(600), "status": {"enum": ["observed", "not_shown", "n/a"]}, "evidence": {"type": "array", "maxItems": 4, "items": TXT(200)}}, "additionalProperties": False}},
              "format_tags": {"type": "array", "maxItems": 10, "items": TXT(40)},
              "comparison": obj({"vs_plan": {"type": "object", "maxProperties": 40, "additionalProperties": {"type": "object", "properties": {"verdict": {"enum": ["same", "changed", "not_shown", "no_reference"]}, "note": TXT(300)}, "additionalProperties": False}}, "vs_source": {"type": "object", "maxProperties": 40, "additionalProperties": {"type": "object", "properties": {"verdict": {"enum": ["same", "changed", "not_shown", "no_reference"]}, "note": TXT(300)}, "additionalProperties": False}}}),
              "what_happened": TXT(400), "uncertainties": {"type": "array", "maxItems": 8, "items": TXT(200)},
              "frames": {"type": "array", "maxItems": 40, "items": obj({"at": TXT(20), "seen": TXT(300)}, ["seen"])},
              "transcript": {"type": "array", "maxItems": 80, "items": obj({"start": {"type": "number", "minimum": 0, "maximum": 600},
                                                                            "end": {"type": "number", "minimum": 0, "maximum": 600},
                                                                            "text": TXT(300)}, ["text"])},
              "transcription_status": {"enum": ["completed", "no_speech"]},
              "request_id": {"type": "string", "pattern": r"^grok-analyst-[A-Za-z0-9_.:-]{1,100}$"}, "reason": REASON},
             ["content_id", "kind", "request_id", "reason"]),
         "The Analyst bot saves its own video read of ONE Reel (watched with marketing_reel_media_link). kind source_filter"
         " (v201, Vincent 2026-10-26: the Grok Analyst is the ONLY video reader of source Reels; one read per Reel decides"
         " it): cluster_fit 0-100 for EVERY cluster in marketing_source_filter_queue judge_clusters (missing one = refused),"
         " cluster_reasons [{cluster, kind seen|heard, at, quote, why}] quoting what you saw or heard, us_rubric.breakdown"
         " language 0-30 + cultural_specificity 0-25 + non_primitive_hook 0-20 (the server rescales /75 -> 0-100; no look,"
         " no persona, no penalties; score optional), icp_fit {pass, why} (ICP-01 core desire: he is wanted and chosen, her"
         " interest is unmistakable, someone reacts or the viewer is invited), positioning_fit {pass, why} (POS-01: an"
         " everyday encounter she clearly leads or welcomes; cluster guardrails win), frames [{at, seen}] + transcript"
         " [{start, end, text}] (or transcription_status no_speech) - required, actions [{at, who, does}],"
         " on_screen_text, what_happened, and when NO cluster reaches 60 but the premise repeats: new_pattern {key,"
         " premise} (reuse a key from judge_pattern_keys). No 'She is NOT' check (brand_she_is_not is ignored). The"
         " filter queue then decides: pass = ICP + positioning + US >= 75 + fit >= 60 in the best cluster (rerouted"
         " there) -> recommended to the Strategist; rejected only when no cluster reaches 60 or ICP / positioning / US"
         " fail. kind observation = our own posted Reel (hook_structure fields hook, situation, trigger, central_action,"
         " viewer_question, payoff, pacing, captions, music, cta, loop_seam ... each value/status/evidence, plus"
         " comparison vs_plan / vs_source; test_id, ec_id, rv_id); kind ec_source = an EC's competitor source Reel"
         " (hook_structure, ec_id). Saved as an AI draft (model grok-analyst (video)). Never makes a Reel usable: only"
         " the Strategist's marketing_cluster_reel_add does. request_id must start with grok-analyst-.", False),
    Tool("marketing_reel_observe_request", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "approved_usd": {"type": "number", "minimum": 0, "maximum": 30}, "owner_instruction": TXT(300),
              "force": {"type": "boolean"}, "request_id": REQ, "reason": REASON},
             ["test_id", "request_id", "reason"]),
         "v186: with reel_observation.backend grok (now) the run is an Analyst card (no owner approval, no cost; owner_instruction"
         " and approved_usd optional). Otherwise: queue an owner-approved variables run for one Test. Ask the owner first with marketing_reel_observe_estimate; pass"
         " the amount they approved and their own words. Refused above the approval or the US$30 per-task cap, and when"
         " the Test already has a queued run. The host runner analyzes it within minutes; read the result with"
         " marketing_reel_observations." + OWNER_NOTE),
    Tool("marketing_reel_observation_confirm", "marketing", "marketing.tasks.write",
         obj({"post": TXT(80), "corrections": {"type": "object", "maxProperties": 30}, "note": TXT(400),
              "request_id": REQ, "reason": REASON}, ["post", "request_id", "reason"]),
         "The owner checked one Reel's observed variables (playbook: AI drafts, the operator verifies). corrections ="
         " {field: corrected value}; the old value is kept in the record's review history." + OWNER_NOTE),
    Tool("marketing_cluster_evidence", "marketing", "marketing.tasks.write", obj({}, []),
         "Each Strategy Cluster's current evidence level next to the level its evidence now supports (UNPROVEN, PROMISING,"
         " MARKET VALIDATED from source Reels across independent creators; TESTING / CORE / ARCHIVED from OUR content Tests),"
         " why, the owned Tests, and what is missing (primary role, seven-criteria assessment). Account qualification Tests"
         " only inform the US direction. Proposals only; the owner decides.", True),
    Tool("marketing_cluster_evidence_review", "marketing", "marketing.tasks.write",
         obj({"cluster_id": CLUSTER_ID,
              "evidence_level": {"enum": ["UNPROVEN", "PROMISING", "MARKET VALIDATED", "TESTING", "CORE", "ARCHIVED"]},
              "primary_role": {"enum": ["Reach", "Character", "Conversation", "Conversion Support"]},
              "criteria": {"type": "object", "maxProperties": 8}, "owner_instruction": TXT(300), "request_id": REQ, "reason": REASON},
             ["cluster_id", "owner_instruction", "request_id", "reason"]),
         "Record the owner's call on a Strategy Cluster: evidence level, primary role and/or the seven-criteria assessment"
         " (criteria = {market_proof|brand_fit|icp_fit|character_signal|conversation_potential|platform_continuity|"
         "monetization_fit|repeatability: {grade: High|Medium|Low|Unknown, reason}}). Pass the owner's own words; the"
         " previous values stay in the cluster's evidence history." + OWNER_NOTE),
    Tool("marketing_test_variables", "marketing", "marketing.tasks.write", obj({"test_id": TEST_ID}, ["test_id"]),
         "Proposed declared variables for one Reel Test: which fields change (from the Episode Cards' RV changed_fields,"
         " else the stage default) and which stay fixed, plus the current declaration. Changes nothing.", True),
    Tool("marketing_test_variables_declare", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "changed": {"type": "array", "items": {"enum": ['hook', 'situation', 'trigger', 'central_action', 'viewer_question', 'payoff', 'outfit', 'setting_background', 'language_voice', 'captions', 'caption_presentation', 'music', 'cta', 'pacing', 'framing_crop', 'edit', 'first_frame', 'format', 'identity', 'presentation']}, "maxItems": 20},
              "fixed": {"type": "array", "items": {"enum": ['hook', 'situation', 'trigger', 'central_action', 'viewer_question', 'payoff', 'outfit', 'setting_background', 'language_voice', 'captions', 'caption_presentation', 'music', 'cta', 'pacing', 'framing_crop', 'edit', 'first_frame', 'format', 'identity', 'presentation']}, "maxItems": 20}, "hypothesis": TXT(500),
              "owner_instruction": TXT(300), "request_id": REQ, "reason": REASON},
             ["test_id", "changed", "hypothesis", "owner_instruction", "request_id", "reason"]),
         "Declare a Test's variables before launch (playbook: Keep ___; change ___; expect ___). Observed changes outside the"
         " declared list are flagged UNDECLARED_CHANGE. The previous declaration is kept in history." + OWNER_NOTE),
    Tool("marketing_tracking_check", "marketing", "marketing.tasks.write", obj({}, []),
         "Gate 1 - can we trust the numbers? Per account: Zernio connected and its feed fresh, a Stacked link or oopsie page"
         " mapped; per Test: every read row matched to a Zernio post and published rows have reach. A Test on an account"
         " that FAILs Gate 1 is UNSCORED, not a pass or a miss. Local state only; no provider call.", True),
    Tool("marketing_test_next_steps", "marketing", "marketing.tasks.write", obj({"test_id": TEST_ID}, []),
         "What to do next for every live Reel Test (or one test_id), from the owner's testing flow (skill testing-flow):"
         " per Test the instruction code (FINISH_SAMPLE, USR_REPAIR, PVR_MISS (Stage B: PVR under 2.5% = lesson + next source; no PVR repair since v221), POST_MORE_OR_REVIEW_ACCOUNT (Qualification: too few Reels with 100+ views), REPLACE_RECORDED (v231: REPLACE is recorded; the hourly autopilot archives the account and links the COO card; nobody's decision), PARK_AND_NEXT_CLUSTER, KEEP_STRONG_REPLACE_WEAK,"
         " NEXT_CLUSTER, PRODUCTION_STAGE_B, RECONNECT_OR_RETIRE, WRITE_LESSON, ...), why, the tools to use, the decision the"
         " owner must make and a proposal (sources to keep, US package, ranked next clusters, the one variable to test next);"
         " plus portfolio steps (next account, cluster archive) and Production Health reviews. Each step has a lane (you / dot = the AI does it:"
         " the Chief of Staff, or the step's owner_bot such as analyst / wait); each card has its picks (choice) and PLANNED cards (plan:<profile_id>, step FINISH_ACCOUNT_CHECKLIST) are"
         " listed; engine = the portfolio mode, card plan and mode goals (see marketing_portfolio). Built on the existing evaluator"
         " verdicts and Gate 1. Read only: show it to the owner and act only on a yes.", True),
    Tool("marketing_attention_baseline", "marketing", "marketing.tasks.write", obj({"test_id": TEST_ID}, []),
         "The attention baseline of one Stage A-or-later Test (current status ok / missing / provisional / stale, and the"
         " proposal: the account's own Qualification Reels (the Test design's baseline size, 6 for new Tests; at least 6 are"
         " required) - comparable unboosted Reels at the 48-hour read (72 h before 2026-10-26) within 30 days, no EC id needed, removed and Trial Reels"
         " left out; fewer than the design size = provisional), or without test_id every Test that needs"
         " one. Read only.", True),
    Tool("marketing_attention_baseline_freeze", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "owner_instruction": TXT(300), "request_id": REQ, "reason": REASON},
             ["test_id", "owner_instruction", "request_id", "reason"]),
         "Freeze the proposed attention baseline on one Test (the owner's call; pass their words). The previous baseline is"
         " kept in the Test's baseline history. Views >= 1.5x its median is the Stage A attention bar." + OWNER_NOTE),
    Tool("marketing_autopilot", "marketing", "marketing.tasks.write", obj({}, []),
         "The autopilot (core/autoloop.py, hourly): mode (preview until the owner signs the rules on the dashboard, then live)"
         " and mode_label in plain words (signed rules with Autopilot off read 'rules signed; Autopilot off (Approval mode)'),"
         " the signed rules R1-R8 in plain words, what it did or would do now (rule, Test, action), the owner's open numbered"
         " questions (anything outside the rules; a bot adds its own as a Needs Vincent board card), stall alerts (no jobs"
         " sent, failed jobs, posts not live, reads due, worker down, spend cap, PPV price band, scale margin) with the bot"
         " that owns each, this month's money (NET, generation spend, fixed costs, margin, cost per $1 NET) and whether new"
         " paid jobs are paused by the spend cap. Test decisions are the autopilot's or the owner's, never a bot's. Read only.", True),
    Tool("marketing_autopilot_raise", "marketing", "marketing.tasks.write",
         obj({"bot": {"type": "string", "enum": ["Chief of Staff", "Strategist", "Producer", "Publisher", "Analyst", "Growth"]},
              "question": TXT(400), "evidence": TXT(800), "test_id": {"type": "string", "maxLength": 80},
              "account": {"type": "string", "maxLength": 80},
              "options": {"type": "array", "items": TXT(160), "maxItems": 4}, "recommendation": TXT(240),
              "level": {"type": "string", "enum": ["edge", "critical"]}, "request_id": REQ, "reason": REASON},
             ["bot", "question", "request_id", "reason"]),
         "Raise ONE policy edge case for Vincent (AP-v230.1, Vincent 2026-10-29 \"only edge case for us like blocker and physical"
         " thing\"): blocker, login/physical, signing, spend over caps, Brand Core, fans, switches/rules/caps/mappings, a Test call"
         " the signed rules don't cover. Everything else: do it inside the rules (auto-triage closes asks hole.fm already answers"
         " and routes bot work back). It becomes a numbered question + a Problems-list item (Inbox). Repeats from the same bot,"
         " similar text or the same ask for sibling accounts (FB1/FB2/FB3) merge into the first as 'also'. Give evidence, 2-4"
         " options, a recommendation; his answer shows in marketing_autopilot / ops_summary. Owner only; a retried request_id replays."),
    Tool("marketing_fixed_costs", "marketing", "marketing.tasks.write", obj({}, []),
         "The owner's monthly fixed costs as saved on the Autopilot page (name, USD a month, type: tools / accounts / people /"
         " other), the total, the count and when the list was saved. The autopilot's money (marketing_autopilot money) counts"
         " exactly this list; anything not on it is not counted. Read only; only the owner edits the list.", True),
    Tool("marketing_carousel_tests", "marketing", "marketing.tasks.write", obj({"test_id": TEST_ID}, []),
         "Carousel Tests (guide section 5, the formal pilot; separate from Carousel Qualification posts): per Test the account,"
         " Strategy Cluster x Carousel Format, stage, version (V1-V4), its post rows (one post = one sample, each read at 7 days),"
         " the frozen baseline (reach of the 9 comparable carousels before it), the checks, the revision and the evaluator's"
         " verdict: sample, Attention (batch median / baseline >= 1.5x), USR (>= 30%), PVR (>= 2.5%), the diagnostic KPI read"
         " (NF share >= 60%, sends/1K > 5, saves/1K > 10, follows/visit 8-15%; missing = N/A) and next_package (V2 cover /"
         " presentation, V3 US package S/L/O/M, V4 personality / curiosity / CTA). Never a Reel or Production pass. Read only.", True),
    Tool("marketing_carousel_test_create", "marketing", "marketing.tasks.write",
         obj({"profile_id": ID, "cluster_id": CLUSTER_ID, "stage": {"enum": ["baseline", "stage_a", "stage_b", "c1", "c2", "production"]},
              "version": {"enum": ["V1", "V2", "V3", "V4"]}, "package_kpi": {"enum": ["USR", "PVR"]},
              "carousel_format": {"enum": ["captioned_photo_story", "outfit_reveal", "mirror_sequence", "pov_moment",
                                           "day_out_sequence", "lifestyle_set"]},
              "primary_kpi": {"enum": ["reach", "views"]}, "supersedes_test_id": TEST_ID, "name": TXT(160), "note": TXT(1000),
              "request_id": REQ, "reason": REASON},
             ["profile_id", "cluster_id", "stage", "carousel_format", "request_id", "reason"]),
         "Create one carousel Test = one lane (account x Carousel Cluster x Carousel Format; guide: queue 2-3 lanes per account)."
         " stage baseline = the first 9 posts freeze the baseline (never a win); a repair is a new Test ID with version V2"
         " (cover / presentation), V3 (package_kpi USR: S/L/O/M) or V4 (package_kpi PVR), the same 9-post / 7-day plan and"
         " supersedes_test_id. The Carousel Cluster must exist (marketing_carousel_cluster_save)." + OWNER_NOTE),
    Tool("marketing_carousel_test_post", "marketing", "marketing.tasks.write",
         obj({"test_id": TEST_ID, "post": {"type": "object", "maxProperties": 20}, "remove_id": TXT(300),
              "baseline_posts": {"type": "array", "items": NUM0, "minItems": 9, "maxItems": 30},
              "primary_kpi": {"enum": ["reach", "views"]}, "package_kpi": {"enum": ["", "USR"]},
              "validation": obj({k: {"anyOf": [{"type": "boolean"}, {"type": "null"}]} for k in ("tracking_valid", "account_healthy", "fixed_conditions_valid")}),
              **EDIT}, ["test_id", "expected_revision", "request_id", "reason"]),
         "Save one post row on a carousel Test (upsert by post_url / id), remove one (remove_id), set the frozen baseline"
         " (baseline_posts: reach at 7 days of the 9+ comparable carousels before it; the last 9 count), the declared primary KPI,"
         " the repaired KPI or the three checks. post fields: ec_id, post_url, posted_at, read_at (read_age_days is computed),"
         " reach, views, non_follower_reach, sends, saves, us_pct (post-level reached-audience US %, never follower geography),"
         " profile_visits (post-attributed), follows, organic, valid, note. Unboosted posts only; no Reel watch / skip fields."
         " expected_revision is the Test revision from marketing_carousel_tests or marketing_test_detail; returns the verdict." + OWNER_NOTE),
    Tool("marketing_carousel_post_save", "marketing", "marketing.tasks.write",
         obj({"record_id": ID, "post": {"type": "object", "maxProperties": 20}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["post", "request_id", "reason"]),
         "Add a Carousel test post (no record_id) or edit one (record_id + expected_revision) through the Carousel Qualification"
         " save, as the Carousel tab does: account (profile_id), an existing Carousel Cluster, source carousel, package, variables,"
         " changed variables, post_url, posted_at, note. Revisions come from marketing_carousel_qualification." + OWNER_NOTE),
    Tool("marketing_carousel_read_add", "marketing", "marketing.tasks.write",
         obj({"record_id": ID, "measurement": {"type": "object", "maxProperties": 30}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["record_id", "measurement", "expected_revision", "request_id", "reason"]),
         "Record a Carousel test post's read (its measured numbers) through the Carousel Qualification read action." + OWNER_NOTE),
    Tool("marketing_carousel_review", "marketing", "marketing.tasks.write",
         obj({"record_id": ID, "next_action": {"type": "string", "maxLength": 80}, "note": {"type": "string", "maxLength": 2000},
              "expected_revision": {"type": "integer", "minimum": 0}, "request_id": REQ, "reason": REASON},
             ["record_id", "next_action", "expected_revision", "request_id", "reason"]),
         "Review a Carousel test post (the next action and a note) through the Carousel Qualification review action." + OWNER_NOTE),
    Tool("marketing_carousel_archive", "marketing", "marketing.tasks.write",
         obj({"record_id": ID, "archived": {"type": "boolean"}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["record_id", "archived", "expected_revision", "request_id", "reason"]),
         "Archive or restore a Carousel test post; nothing is deleted." + OWNER_NOTE),
    Tool("marketing_account_lifecycle_context", "marketing", "marketing.tasks.write", obj({"account_id": ID}, ["account_id"]),
         "Read one account's lifecycle state (archived, discarded, qualification failure/decision) and its revision for"
         " marketing_account_lifecycle.", True),
    Tool("marketing_account_lifecycle", "marketing", "marketing.tasks.write",
         obj({"account_id": ID, "action": {"enum": ["fail_qualification", "restore_qualification", "discard", "archive", "unarchive"]},
              "account_reason": {"type": "string", "maxLength": 300}, "expected_revision": REV, "request_id": REQ, "reason": REASON},
             ["account_id", "action", "expected_revision", "request_id", "reason"]),
         "Change an account's lifecycle through the Accounts page's own actions: fail its qualification (with account_reason),"
         " restore its qualification, discard a failed account (it and its Tests leave the dashboard; evidence is kept),"
         " archive or unarchive it. Never deletes, never fails Tests or changes scores." + OWNER_NOTE, destructive=True),
    Tool("marketing_account_health_record", "marketing", "marketing.tasks.write",
         obj({"account_id": ID, "value": {"enum": ["ok", "restricted", "action_blocked", "shadowbanned", "disabled", "suspended", "checkpoint", "not_read"]},
              "note": TXT(300), "owner_instruction": TXT(300), "request_id": REQ, "reason": REASON,
              "source": {"enum": ["person", "pixel_reader", "adspower_reader"]},
              "proxy": {"enum": ["connected", "off", "wrong_country", "unknown", "not_applicable"]},
              "flags": {"type": "array", "maxItems": 12, "items": {"enum": [
                  "link_flagged", "content_removed", "not_recommendable", "features_limited", "at_risk", "monetization_limited",
                  "checkpoint_screen", "logged_out", "screen_unreadable", "proxy_off", "wrong_country", "other"]}},
              "link_action": {"enum": ["none", "removed", "restored", "kept"]},
              "link_url": {"type": "string", "maxLength": 600, "pattern": r"^https://\S+$"},
              "evidence": TXT(1000),
              "device_user": {"type": "string", "pattern": r"^[0-9]{1,4}$"}},
             ["account_id", "value", "owner_instruction", "request_id", "reason"]),
         "Gate 2 + the daily account status check (Instagram and Facebook, bonus channels included): record what Instagram"
         " (Settings > Account Status) or Facebook (Account Status) shows for this account: what a person saw, or the"
         " screen the Pixel / AdsPower reader captured (source; put the captured screen text or file in evidence). Never a"
         " guess or a reading of the metrics. proxy = the account's proxy/VPN when it was read; flags = what the screen"
         " shows (link_flagged, content_removed, not_recommendable, features_limited, at_risk ...); link_action + link_url"
         " = the bio link removed / restored (so it can be put back). value not_read = the check ran but could not read"
         " (proxy off, logged out, unreadable): logged apart, it never replaces the last read. History is kept. A"
         " restriction makes the account's Tests INVALID in marketing_test_next_steps (ACCOUNT_RESTRICTED -> Formal Repair"
         " decides keep or replace); a flag on an ok account is a Gate 2 WARN (CHECK_ACCOUNT_STATUS). The daily summary"
         " (due / flagged accounts) is marketing_tracking_check gate2.daily." + OWNER_NOTE),
    Tool("marketing_story_read_save", "marketing", "marketing.tasks.write",
         obj({"account_id": ID, "day": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
              "posted": {"type": "integer", "minimum": 0, "maximum": 100}, "views": {"type": "integer", "minimum": 0},
              "link_taps": {"type": "integer", "minimum": 0}, "replies": {"type": "integer", "minimum": 0},
              "owner_instruction": TXT(300), "request_id": REQ, "reason": REASON},
             ["account_id", "day", "owner_instruction", "request_id", "reason"]),
         "Stories loop: save one account-day of story results typed from Instagram Insights (stories posted, total views,"
         " link-sticker taps, replies). Missing numbers stay missing (never 0 for an unknown); a re-entry replaces the day and"
         " keeps the old one in history." + OWNER_NOTE),
    Tool("marketing_loops", "marketing", "marketing.tasks.write", obj({}, []),
         "The 2026-10-20 feedback loops in one read: posting time per account (median views at 72 h by US Eastern slot),"
         " source-creator yield (which market creators' ECs pass attention / US), month-1 renewal per account (Chatting),"
         " and stories (last 7 vs previous 7 days, missing days, drops). Cost per result is on the bridge"
         " (bridge_loops_status: cost_outcome). Read only.", True),
    Tool("marketing_test_timeline", "marketing", "marketing.tasks.write",
         obj({"start": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}, "end": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}}, []),
         "The Test timeline (the dashboard's Notion-style view): every Test as a bar with its real clock - prep, posting"
         " (first to last Reel), the 48 h read and the decision (48 h after the last Reel; Production 72 h) - plus pencilled plans for upcoming"
         " Tests, and this week's running / posting / decisions due / starting / upcoming. Projected bars (no Reel posted yet)"
         " say projected. Optional start/end (YYYY-MM-DD) filter the window. Read only.", True),
    Tool("marketing_test_timeline_plan", "marketing", "marketing.tasks.write",
         obj({"action": {"type": "string", "enum": ["add", "update", "cancel"]}, "plan_id": ID, "title": TXT(160),
              "account_id": ID, "stage": {"type": "string", "enum": ["account_qualification", "stage_a", "usr_repair",
                                                                      "production", "stage_b", "c1", "c2", "funnel_path", "other"]},
              "start": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}, "end": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
              "test_id": ID, "notes": TXT(600), "expected_revision": {"type": "integer", "minimum": 0},
              "kind": {"type": "string", "enum": ["test", "prepare"]}, "cluster": TXT(40),
              "ec_ids": {"type": "array", "items": TXT(120), "maxItems": 12},
              "prepare_on": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
              "prep_days": {"anyOf": [{"type": "number", "minimum": 0, "maximum": 21}, {"type": "null"}]},
              "post_days": {"anyOf": [{"type": "number", "minimum": 0, "maximum": 21}, {"type": "null"}]},
              "read_hours": {"anyOf": [{"type": "integer", "minimum": 24, "maximum": 336}, {"type": "null"}]},
              "request_id": REQ, "reason": REASON},
             ["action", "request_id", "reason"]),
         "Prepare a batch (owner 2026-10-21): kind 'prepare' = make Reels in advance with no account and no Test yet: stage,"
         " optional cluster + ec_ids (1-12; leave both out and pick them yourself later), optional account_id (assign later with"
         " update), prepare_on (make date), optional start (post-from date). The bar shows ready X/target from finished,"
         " QA-passed, unposted RVs; you then send the bridge preparation job (plan.preparation). Use marketing_prep_options for"
         " the clusters and ECs."
         " Phase lengths (owner 2026-10-20): prep_days, post_days, read_hours shape a plan or a not-yet-posted Test's bar"
         " (null = back to the default 2 d / 1 d / 48 h). Plan the Test timeline (pencil): add an upcoming Test (title, account, stage, start, optional decision date, notes),"
         " give a not-yet-posted Test a planned start (test_id + start), move or edit a plan (update + plan_id), or remove it"
         " (cancel + plan_id). A plan NEVER creates a Test, schedules or publishes a Reel, approves an EC or spends: those stay"
         " with their own tools and the owner. Real clocks win once a Test posts. Pass expected_revision from"
         " marketing_test_timeline to avoid overwriting someone else's change."),
    Tool("marketing_looks", "marketing", "marketing.tasks.write",
         obj({"account_id": ID, "cluster": TXT(80)}, []),
         "The look loop (owner 2026-10-20): every outfit and background scored from our Reels (reach-weighted US %, a"
         " reach-aware 95% lower bound, views vs the account median; US % counts on 100+ reach). Verdicts: winner (US % > 30"
         " on 3+ measured Reels from 2+ different source stories, views not hurt), promising, mixed, avoid, unscored."
         " recommendations: promote (owner approves the item in the USR library), test_more, avoid (use it in the kept-look"
         " audit), brand_core (won across 2+ Tests: owner decides), describe (measured Reels whose look is unknown), seed"
         " (cold start competitor looks, a hypothesis). mode_advice: how much swap (1:1 competitor frames, discovery) vs"
         " composite (our original frames). Correlation only. Read only.", True),
    Tool("marketing_look_adopt", "marketing", "marketing.tasks.write",
         obj({"package_id": ID, "family": {"type": "string", "enum": ["outfit", "background"]}, "account_id": ID,
              "reel_url": {"type": "string", "pattern": r"^https://[^\s]{8,400}$"}, "item_id": ID,
              "item": {"type": "object", "maxProperties": 8}, "origin": {"type": "object", "maxProperties": 4},
              "brand_core_fit": {"type": "object", "maxProperties": 4}, "owner_instruction": TXT(400),
              "ec_id": ID, "test_id": ID, "qa_passed": {"type": "boolean"},
              "request_id": REQ, "reason": REASON},
             ["package_id", "family", "request_id", "reason"]),
         "Make a look a USR library item and pool its results: with item (label, description, image_url, setting_type,"
         " garment_notes) a new CANDIDATE item is added (or the same label matched); with item_id an existing one is used."
         " With account_id + reel_url that Reel's outfit/background evidence is linked to the item. origin: {kind: owned |"
         " competitor | discovered, handle, reel_url, note}. brand_core_fit: {bc_id, status: proposed | accepted | rejected,"
         " note}; accepted/rejected is the owner's call (pass owner_instruction). This tool never approves an item: the owner"
         " approves with marketing_usr_library_item_save status approved. ec_id (swap mode, keep the competitor look): the item"
         " is built from that EC's source Reel - the analyzer's description and the frame that shows it, origin competitor."
         " qa_passed=true: you checked the picture shows the look clearly (an EC mapping needs qa_passed or approved items);"
         " then map it with marketing_usr_ec_map before the first frame."),
    Tool("marketing_ec_board", "marketing", "marketing.tasks.write",
         obj({"test_id": ID, "ec_id": ID}, []),
         "The EC board (owner 2026-10-20). test_id only: the Test's EC cards (title, hook, source creator, poster)."
         " ec_id (+ test_id): that EC's variables board - row 1 the original competitor Reel, row 2 our version; every"
         " variable (hook, situation, trigger, central action, viewer question, payoff, first frame, outfit, background,"
         " caption presentation, language, script/captions, music, CTA, performer, viewer position, camera, framing, pacing,"
         " edit) with its value, status, evidence timestamps and frame link; our row says kept / changed / vs source and the"
         " analyzer's flags (UNDECLARED_CHANGE, SOURCE_FIDELITY_BREAK); usr = outfit and background we kept or chose,"
         " whether kept from the competitor, and the look loop's US % prediction. Read only.", True),
    Tool("marketing_ec_read_estimate", "marketing", "marketing.tasks.write", obj({"test_id": ID, "ec_id": ID}, ["test_id", "ec_id"]),
         "What the analyzer would read for one EC (its competitor source Reel and our posted Reel not yet analyzed) and the"
         " cost: free (local frames + transcript) for Qualification / Stage A, Gemini about US$0.06 per Reel otherwise."
         " Read only; show the owner before marketing_ec_read_request.", True),
    Tool("marketing_ec_read_request", "marketing", "marketing.tasks.write",
         obj({"test_id": ID, "ec_id": ID, "approved_usd": {"type": "number", "minimum": 0, "maximum": 30},
              "owner_instruction": TXT(400), "request_id": REQ, "reason": REASON},
             ["test_id", "ec_id", "request_id", "reason"]),
         "v186: with reel_observation.backend grok (now) this makes an Analyst card (no owner approval, no cost; owner_instruction"
         " and approved_usd optional). Otherwise: queue the analyzer for one EC (competitor source + our posted Reel) after the owner said yes to the estimate."
         " Refused above approved_usd or the US$30 cap; never on a timer. The read fills the EC board and feeds each Reel's"
         " look into the USR evidence (look loop)." + OWNER_NOTE),
    Tool("marketing_portfolio", "marketing", "marketing.tasks.write", obj({}, []),
         "The portfolio engine (owner 2026-10-20). mode: ramp_up (qualified accounts under the standing pool target: Ready"
         " accounts get Qualification cards for the gap = target - qualified - qualifying, readiest first = fewest missing"
         " launch-checklist items; other Ready accounts are backups; each qualified account gets its Stage A card), steady (pool"
         " full, Production filling: a stable account (1 week within target) gets START_NEXT_CLUSTER for you to review with the"
         " owner, up to 3 clusters; Stage B stays manual) or scale (every Production account 3/3 and stable: ONE new Qualification"
         " card at a time toward the $20K capacity). Returns mode, settings (pool_target, monthly_net), plan (qualification,"
         " stage_a, backup, gap), mode_goals (each mode's goal tiles), accounts (stage, production clusters x/3, stable days,"
         " launch_missing) and planned cards (plan:<profile_id>: a Qualification card waiting for its launch checklist; it"
         " becomes a real card by itself once the checklist is done). The system creates cards itself every hour and on every"
         " next-steps rebuild; never create a Qualification or Stage A test by hand. Read only.", True),
    Tool("marketing_portfolio_targets", "marketing", "marketing.tasks.write",
         obj({"pool_target": {"type": "integer", "minimum": 1, "maximum": 50},
              "monthly_net": {"type": "number", "minimum": 100, "maximum": 10000000},
              "mode": {"type": "string", "enum": ["ramp_up", "steady", "scale"]},
              "kpis": {"type": "array", "maxItems": 8, "items": {"type": "object", "additionalProperties": False,
                       "properties": {"metric": TXT(40), "target": {"type": "number", "minimum": 0, "maximum": 1000000000},
                                      "period": {"type": "string", "enum": ["week", "month"]}, "id": TXT(12)},
                       "required": ["metric", "target"]}},
              "owner_instruction": TXT(400), "request_id": REQ, "reason": REASON},
             ["owner_instruction", "request_id", "reason"]),
         "Change the standing portfolio targets: pool_target (qualified accounts that end ramp-up) and/or monthly_net (the NET"
         " the scale mode works toward), and/or one mode's own goals: mode + kpis [{metric (a Goals metric id, e.g."
         " normal_reels, ecs_made, views, subs, net), target, period week|month}] - they replace that mode's default tiles"
         " (its core tiles stay); kpis [] = back to the defaults. Only on the owner's words (owner_instruction). The mode and the card plan follow"
         " on the next run." + OWNER_NOTE),
    Tool("marketing_auto_tests_preview", "marketing", "marketing.tasks.write", obj({}, []),
         "Which test cards the system would create on its next run (dry run of core/auto_tests): Qualification cards (real,"
         " or PLANNED while the launch checklist is unfinished) and Stage A cards, with the auto-picked cluster. Read only;"
         " the system creates them itself.", True),
    Tool("marketing_card_choice", "marketing", "marketing.tasks.write", obj({"test_id": TXT(80)}, ["test_id"]),
         "A test card's picks (test_id = camp_... or plan:<profile_id> for a planned card): the cluster (declared / auto-picked /"
         " confirmed, ranked alternatives with evidence level, brand fit, ICP fit, other accounts on it) and the USR approach"
         " (discovery / mixed / package, the recommended one and the look library). Auto picks are reviewed with the owner at"
         " the Produce step: Vincent chooses; the Strategist records his call (marketing_card_choose with his own words)."
         " posted = any Reel of the Test is published. Read only.", True),
    Tool("marketing_card_choose", "marketing", "marketing.tasks.write",
         obj({"test_id": TXT(80), "kind": {"type": "string", "enum": ["cluster", "usr"]}, "cluster": TXT(12),
              "approach": {"type": "string", "enum": ["discovery", "mixed", "package"]},
              "owner_instruction": TXT(400), "request_id": REQ, "reason": REASON},
             ["test_id", "kind", "owner_instruction", "request_id", "reason"]),
         "Pick or confirm a card's cluster (kind cluster, cluster like C2) or USR approach (kind usr, approach) on the owner's"
         " words. Works on real cards (before any Reel is posted the cluster can still change; after, a new cluster needs a new"
         " Test) and on planned cards (plan:<profile_id>: the pick carries over when the card becomes real)." + OWNER_NOTE),
    Tool("marketing_owner_board", "marketing", "marketing.tasks.write", obj({}, []),
         "Who owns each live test card's next move (owner 2026-10-20). Roles come from Team & roles (CEO, COO and the six Grok"
         " bots: chief = Chief of Staff, strategist, producer, publisher, analyst, growth) plus Claude (executor); the retired"
         " id dot is kept only for old takeovers. Each card's default owner follows its lane: you = a decision (CEO), post ="
         " posting (the Publisher, through Zernio: marketing_reel_post), ops = account setup / readiness such as"
         " FINISH_ACCOUNT_CHECKLIST (COO), dot = the AI is on it (the Chief of Staff, or the step's owner_bot such as the"
         " Analyst), wait = nobody. A takeover pins a card to a role until it is cleared. Returns roles, defaults, tests [{test_id, handle, stage,"
         " next_move, lane, owner, default_owner, taken_over}] and recent changes. Read only.", True),
    Tool("marketing_owner_assign", "marketing", "marketing.tasks.write",
         obj({"test_id": TXT(120), "role": TXT(40), "preview": {"type": "boolean"},
              "expected_revision": {"type": "integer", "minimum": 0},
              "owner_instruction": TXT(400), "request_id": REQ, "reason": REASON},
             ["test_id", "role", "owner_instruction", "request_id", "reason"]),
         "Reassign one test card's next move (test_id = camp_... or plan:<profile_id>) to a role id from marketing_owner_board"
         " (e.g. ceo, coo, dot, claude), or role default to clear a takeover. Only on the owner's words, or the COO's when she"
         " takes over her own work (owner_instruction quotes them). It changes who does the work only: never the test, an"
         " approval or a spend. preview:true returns from/to and the revision without saving; pass expected_revision to guard"
         " against a concurrent change. The dashboard tag (Next steps) shows the new owner at once." + OWNER_NOTE),
    Tool("marketing_reel_post_check", "marketing", "marketing.tasks.write",
         obj({"ec_id": TXT(120), "rv_id": TXT(60), "test_id": TXT(80)}, ["ec_id", "rv_id"]),
         "Before posting a Reel: every blocker for one RV (finished video attached, QA passed, not yet published or sent, EC"
         " assigned to a Test, the Test's account active and connected to Zernio with a valid account id). Returns ok,"
         " blockers, test_id, handle and zernio_account_id. Read only; posts nothing.", True),
    Tool("marketing_bonus_post_check", "marketing", "marketing.tasks.write",
         obj({"account_id": ID, "content_type": {"type": "string", "enum": ["spotlight", "story", "saved_story"]},
              "ec_id": TXT(120), "rv_id": TXT(60), "media": {"type": "string", "maxLength": 600}}, ["account_id"]),
         "Before marketing_bonus_post: every blocker for an Instagram Story, a Facebook repost / story or a Snapchat bonus"
         " post (the account and its route: Zernio, or the AdsPower poster for a Facebook personal profile once Vincent"
         " turned it on; the Reel's finished video with QA passed, or a Story file). Read only; posts nothing.", True),
    Tool("marketing_bonus_post", "marketing", "marketing.tasks.write",
         obj({"account_id": ID, "content_type": {"type": "string", "enum": ["spotlight", "story", "saved_story"]},
              "caption": {"type": "string", "maxLength": 160}, "ec_id": TXT(120), "rv_id": TXT(60),
              "media": {"type": "string", "maxLength": 600}, "scheduled_for": {"type": "string", "maxLength": 40},
              "request_id": REQ, "reason": REASON}, ["account_id", "content_type", "request_id", "reason"]),
         "Post a Story or a repost outside the Test feed: Instagram Stories (account_id = the Instagram account, content_type"
         " story), Facebook (story or spotlight = repost a Reel; Zernio for a Page, the AdsPower poster for a personal profile"
         " that Vincent turned on, AI label off) and Snapchat bonus channels. content_type spotlight ="
         " repost an IG Reel (pass its ec_id + rv_id: the same finished video, usually already live on IG); story = one of the"
         " shared Stories (pass media: a workspace media path or https URL). Caption up to 160 characters. Queued, then the"
         " server sends it within a minute (or at scheduled_for, ISO with timezone); the Daily posting ticks count it. Read"
         " the result with marketing_reel_posts (kind bonus). A repeated request_id replays; a failed or unknown post is never"
         " retried by itself. Snapchat is a Zernio beta: a refusal comes back verbatim, report it. Bonus posts never count in a"
         " test read.", destructive=True),
    Tool("marketing_prep_options", "marketing", "marketing.tasks.write", obj({}, []),
         "For 'Prepare a batch' (owner 2026-10-21): every cluster with its EC cards: id, stage, a short label, ready RVs"
         " (finished, QA passed, unposted; target 2 per EC) and any Test the EC is already on. Read only.", True),
    Tool("marketing_daily_ops", "marketing", "marketing.tasks.write", obj({}, []),
         "Daily ops (owner 2026-10-21): Stories (the same 3 a day on every active IG account, i.e. a Zernio id and a saved"
         " feed, listed in active_accounts; one shared set of 21 unique a week, posted to each active account): today,"
         " bank, runway_days, this week's set, month, per account today / week / month; plus bonus channels (3 reposted Reels"
         " + 3 Stories a day each; via zernio = counted from Zernio, adspower = ticks; a channel with neither is on_hold,"
         " target 0, outside the totals); and `plan`, the"
         " ready-made next steps. Read only.", True),
    Tool("marketing_daily_ops_set", "marketing", "marketing.tasks.write",
         obj({"action": {"type": "string", "enum": ["set", "bank_add"]}, "account_id": ID,
              "kind": {"type": "string", "enum": ["stories", "reels"]}, "day": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
              "value": {"type": "integer", "minimum": 0, "maximum": 20}, "count": {"type": "integer", "minimum": -200, "maximum": 200},
              "note": TXT(200), "request_id": REQ, "reason": REASON}, ["action", "request_id", "reason"]),
         "Daily ops writes (owner 2026-10-21). set: how many Stories (kind stories, any IG or bonus account) or reposted Reels"
         " (kind reels, bonus channels) went up or are scheduled on one day (future days = scheduled ahead; within 60 days)."
         " bank_add: the Producer records `count` new unique Stories made by a finished Stories bridge job for the shared"
         " bank (note = the job id; negative corrects a wrong entry). Never"
         " part of a test read.", destructive=True),
    Tool("marketing_reel_post", "marketing", "marketing.tasks.write",
         obj({"ec_id": TXT(120), "rv_id": TXT(60), "caption": {"type": "string", "minLength": 1, "maxLength": 2200},
              "test_id": TXT(80), "trial": {"type": "boolean"}, "share_to_feed": {"type": "boolean"},
              "scheduled_for": {"type": "string", "maxLength": 40}, "request_id": REQ, "reason": REASON},
             ["ec_id", "rv_id", "caption", "request_id", "reason"]),
         "Post one approved Reel to its Test's Instagram account through Zernio (you own posting, Vincent 2026-10-20). Only"
         " when marketing_reel_post_check is clean; at the Test's planned time (POSTING_TIME on next steps) or pass"
         " scheduled_for (ISO with timezone). trial:true = a trial Reel (non-followers only). The post is queued and the"
         " server sends it within a minute: read the result with marketing_reel_posts (published = live and linked to the"
         " Reel and its Test). One post per RV; a repeated request_id replays its saved result. A FAILED post (Zernio refused it"
         " and holds no post) is queued once more by autopost under a new request_id (-r2); a failed"
         " retry waits for a person. An UNKNOWN post (it may be live) is never resent. While Zernio"
         " refuses for payment (402) nothing is sent and the post stays queued. Report failed and unknown"
         " posts.", destructive=True),
    Tool("marketing_carousel_post_check", "marketing", "marketing.tasks.write",
         obj({"job_id": TXT(160), "ec_id": TXT(120), "test_id": TEST_ID, "caption": {"type": "string", "maxLength": 2200},
              "scheduled_for": {"type": "string", "maxLength": 40}}, ["job_id", "ec_id", "test_id"]),
         "v221 before posting a carousel: every blocker for one carousel (job_id = the completed carousels bridge job, ec_id"
         " = its EC, test_id = the carousel Test). Same checks as Reels: QA (final_qa approved for the EC, 2-10 slide_NN.jpg),"
         " Test (a live carousel Test; the job's Test and account match), account (registered, valid Zernio id, no open Elle"
         " alert / needs_operator), caption (US English, under 125 characters, no paid platform, at most 3 hashtags) and slot"
         " (20+ minutes from every other Reel or carousel upload on that account) when caption / scheduled_for are given; plus"
         " the switch (OFF until Vincent turns it on). Read only; posts nothing.", True),
    Tool("marketing_carousel_post", "marketing", "marketing.tasks.write",
         obj({"job_id": TXT(160), "ec_id": TXT(120), "test_id": TEST_ID, "caption": {"type": "string", "minLength": 1, "maxLength": 2200},
              "scheduled_for": {"type": "string", "maxLength": 40}, "request_id": REQ, "reason": REASON},
             ["job_id", "ec_id", "test_id", "caption", "request_id", "reason"]),
         "v221 Publisher: queue one carousel (qualification lane, its carousel Test) to the Test's Instagram account through"
         " Zernio, only when marketing_carousel_post_check is clean. REFUSED while carousel posting is OFF (it ships OFF;"
         " Vincent turns it on). Carousels are never pooled with Reels: own queue, own stats; once live the post becomes a"
         " post row on its carousel Test (7-day read). scheduled_for = ISO with timezone at the account's next free slot."
         " One post per job x EC; a repeated request_id replays its result; a failed or unknown post is never retried.", destructive=True),
    Tool("marketing_carousel_posts", "marketing", "marketing.tasks.write",
         obj({"limit": {"type": "integer", "minimum": 1, "maximum": 100}}, []),
         "v221 the carousel post queue and results, newest last (request_id, job_id, ec_id, test_id, profile_id, status"
         " queued / uploading / sent / scheduled / published / failed / unknown, post_url, linked, error, caption,"
         " scheduled_for) and config.enabled (the switch). Read only.", True),
    Tool("marketing_carousel_post_switch", "marketing", "marketing.tasks.write",
         obj({"enabled": {"type": "boolean"}, "owner_words": TXT(1000), "dry_run": {"type": "boolean"},
              "request_id": REQ, "reason": REASON}, ["enabled", "owner_words", "request_id", "reason"]),
         "v221 OWNER switch for carousel posting (ships OFF). Chief of Staff only (bots: request_id grok-chief-...), and only"
         " on Vincent's own words: owner_words = his words, verbatim with the time. Never turned on by a bot's own call."
         " dry_run true = check only.", False),
    Tool("marketing_reel_posts", "marketing", "marketing.tasks.write",
         obj({"limit": {"type": "integer", "minimum": 1, "maximum": 100}}, []),
         "The Reel post queue and results, newest last: request_id, ec_id, rv_id, test_id, status (queued / uploading /"
         " published / scheduled / sent / failed / unknown), post_url, linked, error, scheduled_for, kind (reel / bonus),"
         " platform, profile_id, content_type and the caption. Read only.", True),
    Tool("marketing_task_schedule", "marketing", "marketing.tasks.write",
         obj({"task_id": WP, "scheduled_date": {"anyOf": [DATE, {"type": "null"}]}, "preview": {"type": "boolean"},
              "owner_instruction": TXT(400), "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["task_id"]),
         "As Chief of Staff: set (YYYY-MM-DD) or clear (null) the day of ONE open Weekly task, whoever owns it (CEO, COO or"
         " a Grok bot). Only the day changes: owner, links, status and checks are kept. A person's task (CEO / COO) needs"
         " owner_instruction quoting that person or Vincent; a Grok bot's own tasks (chief / strategist / producer / publisher"
         " / analyst / growth, legacy ai / codex) do not. preview:true (or no"
         " scheduled_date) returns the task, its current day and the revision. Sync: the assignee's Self picks the new day up"
         " in their War Map / Calendar on its next Business sync; for a Company-shared task push it now with"
         " self_company_task_plan and self_company_delivery_sync (member), then check self_war_map (member)."
         " Never count an Unscheduled task as done." + OWNER_NOTE, destructive=True),
    Tool("marketing_task_work", "marketing", "marketing.tasks.write",
         obj({"task_id": WP, "status": {"enum": ["planned", "in_progress", "blocked", "waiting", "done", "cancelled"]},
              "done_evidence": {"type": "string", "maxLength": 4000},
              "done_checks": {"type": "array", "maxItems": 20, "items": {"type": "object", "additionalProperties": False,
                              "properties": {"text": TXT(300), "done": {"type": "boolean"}}, "required": ["text", "done"]}},
              "expected_revision": REV, "request_id": REQ, "reason": REASON},
             ["task_id", "status", "expected_revision", "request_id", "reason"]),
         "Work YOUR OWN Weekly tasks: owner chief (Chief of Staff) / strategist / producer / publisher / analyst / growth -"
         " the six Grok bots (legacy owners ai / codex = the Chief of Staff's). Set status, done evidence and done checks. Board"
         " columns: Todo = planned, Working = in_progress, Blocked = blocked, Ready for review = waiting, Done = done (cancelled"
         " leaves the board). A task owned by a person (CEO / COO) is refused: it stays theirs. done needs real evidence (a"
         " link, a record id or a read)."
         + OWNER_NOTE, destructive=True),
    Tool("marketing_weekly_task_assign", "marketing", "marketing.tasks.write",
         obj({"mode": {"type": "string", "enum": ["create", "edit"]}, "task_id": WP,
              "kind": {"type": "string", "enum": ["custom", "account_setup", "qualification_prep", "source_research", "usr_thesis",
                                                   "ec_writing", "ec_approval", "reel_review", "weekly_review", "next_week_planning"]},
              "title": {"type": "string", "minLength": 1, "maxLength": 300}, "details": TXT(10000),
              "owner": {"type": "string", "enum": ["ceo", "coo", "ai", "codex", "you", "chief", "strategist", "producer", "publisher", "analyst", "growth"]},
              "scheduled_date": {"anyOf": [DATE, {"type": "null"}]},
              "links": obj({"profile_id": TXT(120), "test_id": TXT(80), "ec_id": TXT(120)}, []),
              "owner_instruction": TXT(400), "expected_revision": REV, "request_id": REQ, "reason": REASON},
             ["mode", "expected_revision", "request_id", "reason"]),
         "Create a Weekly task for any owner (mode create: title, kind, owner ceo / coo / chief (Chief of Staff) / strategist /"
         " producer / publisher / analyst / growth (legacy ai / codex = the Chief of Staff's), optional day,"
         " details, links) or edit one (mode edit + task_id: title, details, day, owner). A task for a person (ceo / coo / you)"
         " or any owner change needs owner_instruction quoting Vincent (or Elle for her own work). Self imports a person's task"
         " into their War Map / Calendar on its 5-minute Business sync; check with self_war_map (member)." + OWNER_NOTE,
         destructive=True),
    Tool("marketing_today_task_done", "marketing", "marketing.tasks.write",
         obj({"task_id": TXT(120), "request_id": REQ, "reason": REASON}, ["task_id", "request_id", "reason"]),
         "Mark one stored Today task done (the dashboard's Done button). Derived tasks clear by themselves when their data is"
         " fixed: fix the data instead.", destructive=True),
    Tool("marketing_roadmap", "marketing", "marketing.tasks.write", obj({"fresh": {"type": "boolean"}}, []),
         "The Live map (game card): levels / Macros, money and the party (accounts and their stage). v231: one account-stage source (core/account_stage.py): levels are independent bars (reached = any account got there; current = furthest level with work in progress), qualified_ever = all-time, via normal|owner_override (an override is never a Stage A pass); saved_at + as_of_ict, rebuilt on every stage write. Read only.", True),
    Tool("marketing_qualification_override", "marketing", "marketing.tasks.write",
         obj({"test_id": TXT(80), "override": {"anyOf": [obj({"usr": {"type": "number"}, "combined_reach": {"type": "number"},
                                                              "pvr": {"type": "number"}, "basis": TXT(400)}, ["basis"]), {"type": "null"}]},
              "decided_by": DECIDED_BY, "owner_instruction": TXT(400), "expected_revision": REV, "request_id": REQ, "reason": REASON},
             ["test_id", "override", "decided_by", "owner_instruction", "expected_revision", "request_id", "reason"]),
         "The Tests page \"Edit numbers\": owner-edited headline numbers for an exception (usr, combined_reach, pvr + basis),"
         " or null to go back to what the Reels add up to. Edited values are scored; computed ones stay visible. Revision from"
         " marketing_qualification_read_context." + " Needs owner_instruction (the owner's own words)." + DECIDED_NOTE + OWNER_NOTE, destructive=True),
    Tool("marketing_dashboard_job", "marketing", "marketing.tasks.write",
         obj({"kind": {"type": "string", "enum": ["zernio_candidates", "zernio_assign", "zernio_sync", "media_cleanup_apply"]},
              "profile_id": TXT(120), "days": {"type": "integer", "minimum": 7, "maximum": 366}, "test_id": TXT(80),
              "post_ids": {"type": "array", "maxItems": 60, "items": TXT(80)}, "report_id": TXT(40),
              "owner_instruction": TXT(400), "request_id": REQ, "reason": REASON},
             ["kind", "request_id", "reason"]),
         "Queue a dashboard job that needs the provider or the file system (run on the dashboard host within a minute; read"
         " the result with marketing_dashboard_jobs): zernio_candidates (profile_id, days: the account's Zernio Reels for the"
         " Tests page picker), zernio_assign (test_id, profile_id, post_ids: add them to the test's read), zernio_sync"
         " (test_id: refresh the Zernio numbers), media_cleanup_apply (report_id from marketing_media_cleanup: delete those"
         " analysed videos; needs owner_instruction). A failed job is never retried by itself.", destructive=True),
    Tool("marketing_dashboard_jobs", "marketing", "marketing.tasks.write",
         obj({"request_id": REQ, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, []),
         "Queued dashboard jobs and their results (status queued / running / done / failed). Read only.", True),
    Tool("marketing_reel_edit", "marketing", "marketing.tasks.write",
         obj({"ec_id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{3,80}$"}, "rv_id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{3,80}$"},
              "keep": {"type": "array", "minItems": 1, "maxItems": 12,
                       "items": {"type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "number", "minimum": 0, "maximum": 600}}},
              "crop": obj({"x": {"type": "number", "minimum": 0, "maximum": 1}, "y": {"type": "number", "minimum": 0, "maximum": 1},
                           "w": {"type": "number", "minimum": 0.3, "maximum": 1}, "h": {"type": "number", "minimum": 0.3, "maximum": 1}},
                          ["x", "y", "w", "h"]),
              "text": {"type": "string", "minLength": 4, "maxLength": 500}, "request_id": REQ, "reason": REASON},
             ["ec_id", "rv_id", "request_id", "reason"]),
         "v271 (F14, Vincent Nov 11 \"make a bot can use and edit it live for us\"): cut, crop or zoom ONE Reel that waits in Review,"
         " as Elle does in the Review editor (ffmpeg on the server, 0 credits). Give keep (the parts to KEEP, in seconds, e.g."
         " [[0, 7.5], [9, 14]]) and/or crop (shares of the frame, at least 0.3 wide and high; zoom = a centred crop), or text in plain"
         " words ('cut the last 2 seconds', 'cut from 3 to 5.5', 'zoom in 20%', 'crop the top 10%'). Words the server cannot read open"
         " ONE AI ask that watches and hears the video and only PROPOSES keep / crop: read it with marketing_reel_edit_status, then call"
         " again with that keep / crop (new request_id) to save it. The dashboard host makes the edit within a minute; the new file is"
         " attached to the SAME Reel (the old one stays in its history) and comes back to Review to be judged again. The edit is"
         " recorded under the bot (bot:<role> from a grok-<role>- request_id), never under a person. Same limits as people, counted"
         " together: one edit at a time, 30 a day, 40 AI asks a day, at least 3 s kept, never a posted Reel.", destructive=True),
    Tool("marketing_reel_edit_status", "marketing", "marketing.tasks.write",
         obj({"request_id": REQ}, ["request_id"]),
         "v271 (F14) the state of one marketing_reel_edit by its request_id: the queue job (queued / running / done / failed + why),"
         " then the edit (queued / rendering / done / failed) or the AI ask (watching / done with its proposed keep / crop and what it"
         " did). Read only.", True),
    Tool("marketing_carousel_plan", "marketing", "marketing.tasks.write", obj({}, []),
         "v271 (F12) this week's carousel plan (items per account, status, brand check), the carousel clusters (CC ids, never Reel"
         " verticals), Elle's training, the newest planning commands with their result, whether carousel MAKING is held"
         " (making_hold: R-LAUNCH-HOLD) and how to write a command. Read only.", True),
    Tool("marketing_carousel_plan_command", "marketing", "marketing.tasks.write",
         obj({"command": {"type": "string", "maxLength": 1000,
                          "pattern": r"^(CONFIRM|EDIT|DROP|ADD|TRAIN|PROPOSE|RERUN|CLUSTER_PROPOSE|CLUSTER_CONFIRM|CLUSTER_EDIT|CLUSTER_RETIRE)( [^\n\r]{1,990})?$"},
              "request_id": REQ, "reason": REASON}, ["command", "request_id", "reason"]),
         "v271 (F12) ONE planning command for the weekly carousel plan, the same line a wake_ack note carries ('VERB key=value ... |"
         " text'; see marketing_carousel_plan how), with no wake needed. The role comes from the request_id: grok-rosie- (Elle's words)"
         " CONFIRM brand=pass / EDIT / DROP / ADD / TRAIN / CLUSTER_CONFIRM / CLUSTER_EDIT / CLUSTER_RETIRE; grok-strategist- PROPOSE /"
         " CLUSTER_PROPOSE; grok-chief- (and rosie / strategist) RERUN. Checked at once (role, shape, carousel cluster ids CCn, no text"
         " on slides) and applied by the server within a minute. Plans only: it starts no job, render or post (making stays held while"
         " making_hold is set; SUBMIT, AUDIT, SOURCE and SCORE keep their own paths)."),
    Tool("marketing_rules_read", "marketing", "marketing.tasks.write",
         obj({"ids": {"type": "array", "minItems": 1, "maxItems": 40, "uniqueItems": True,
                      "items": {"type": "string", "pattern": r"^R-[A-Z0-9][A-Z0-9-]{0,60}$"}},
              "changed_since": {"type": "string", "pattern": r"^[0-9]{4}[.][0-9]{2}[.][0-9]{2}-[0-9]{1,4}$"}}, []),
         "v274 (BOT-4) the LIVE rules of record, read from the table the server keeps (state/rules_of_record.json), never the synced"
         " copy: the table version, when it took effect, and the rules. ids (up to 40, e.g. [\"R-LAUNCH-HOLD\"]) -> their full texts"
         " (unknown ids are listed apart); changed_since=<version> (e.g. 2026.12.02-10) -> which rules changed after that version, with"
         " their current texts; neither -> the index (id, area, first words). Quote the version with any rule you cite. Read only.", True),
    Tool("marketing_okr_month_create", "marketing", "marketing.tasks.write",
         obj({"month": {"type": "string", "pattern": r"^\d{4}-\d{2}$"},
              "objectives": {"type": "array", "minItems": 1, "maxItems": 6, "items": obj({"title": TXT(200), "macro": TXT(4),
                             "krs": {"type": "array", "maxItems": 8, "items": obj({"metric": TXT(40), "target": {"type": "number", "minimum": 0},
                                                                                     "account": TXT(120)}, ["metric", "target"])}}, ["title"])},
              "owner_instruction": TXT(400), "request_id": REQ, "reason": REASON},
             ["month", "objectives", "owner_instruction", "request_id", "reason"]),
         "Create the OKRs of a month that has none yet (to change an existing month use marketing_okr_update)."
         + " Needs owner_instruction (the owner's own words)." + OWNER_NOTE, destructive=True),
    Tool("marketing_account_cadence", "marketing", "marketing.tasks.write",
         obj({"profile_id": TXT(120), "values": {"type": "object", "maxProperties": 12}, "enabled": {"type": "boolean"},
              "owner_instruction": TXT(400), "request_id": REQ, "reason": REASON},
             ["profile_id", "owner_instruction", "request_id", "reason"]),
         "An account's posting cadence (Goals > Account OS): values {normal_reels, trial_reels, stories, carousels, ...: 0-50"
         " per week, null to clear} and/or enabled." + " Needs owner_instruction (the owner's own words)." + OWNER_NOTE, destructive=True),
    Tool("marketing_post_log", "marketing", "marketing.tasks.write",
         obj({"action": {"type": "string", "enum": ["log", "unlog"]}, "profile_id": TXT(120), "kind": TXT(40),
              "n": {"type": "integer", "minimum": 1, "maximum": 50}, "post_id": TXT(80), "at": TXT(40), "entry_id": TXT(20),
              "request_id": REQ, "reason": REASON}, ["action", "request_id", "reason"]),
         "Log posts made outside Zernio for the cadence (action log: profile_id, kind, n, optional post_id / at) or remove a"
         " wrong entry (action unlog: entry_id).", destructive=True),
    Tool("marketing_next_cluster_confirm", "marketing", "marketing.tasks.write",
         obj({"test_id": TXT(80), "cluster": TXT(12), "owner_instruction": TXT(400), "request_id": REQ, "reason": REASON},
             ["test_id", "cluster", "owner_instruction", "request_id", "reason"]),
         "Confirm the cluster of an account's NEXT test (the Next steps START_NEXT_CLUSTER / next-cluster pick)."
         + " Needs owner_instruction (the owner's own words)." + OWNER_NOTE, destructive=True),
    Tool("marketing_media_cleanup", "marketing", "marketing.tasks.write", obj({}, []),
         "Storage: the last list of analysed videos that can be deleted (report_id, totals per kind, first files with their"
         " Instagram embed) and the keep list. Read only; deleting is marketing_dashboard_job media_cleanup_apply with the"
         " owner's words.", True),
    Tool("marketing_media_keep", "marketing", "marketing.tasks.write",
         obj({"path": TXT(400), "keep": {"type": "boolean"}, "request_id": REQ, "reason": REASON}, ["path", "request_id", "reason"]),
         "Keep one video forever (or un-keep it): it never appears on the Storage delete list.", destructive=True),
    Tool("marketing_source_reels", "marketing", "marketing.tasks.write",
         obj({"cluster": TXT(40), "ec_id": TXT(160), "status": {"type": "string", "enum": ["all", "downloaded", "pending", "failed"]},
              "limit": {"type": "integer", "minimum": 1, "maximum": 200}}, []),
         "Source Reels the server downloaded for the EC cards (owner 2026-10-21): every current source Reel URL on an EC card"
         " (not its own published RVs or replaced sources; owner 2026-10-25) and in the"
         " fetch queue) is downloaded within ~10 minutes through the burner AdsPower profile + yt-dlp (1080x1920 with audio)."
         " Per Reel: url, code, account, clusters, ec_ids, status (downloaded / pending / failed after 3 tries), duration,"
         " size, audio, fetched_at, last_error, and the server path the Reels worker uses. Filter by cluster, ec_id or status;"
         " totals per cluster. To add material, put the source Reel URL on the EC card. Read only.", True),
    Tool("marketing_cluster_save", "marketing", "marketing.tasks.write",
         obj({"cluster_id": {"type": "string", "pattern": r"^[A-Za-z0-9._-]{1,80}$"}, "cluster": {"type": "object", "maxProperties": 30},
              "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["cluster", "expected_revision", "request_id", "reason"]),
         "Create a Reel Strategy Cluster (no cluster_id; expected_revision = catalog_revision from marketing_cluster_edit_context)"
         " or edit one (cluster_id + that cluster's revision) through the cluster service, as the Clusters page does. Source"
         " evidence is never changed." + OWNER_NOTE),
    Tool("marketing_carousel_cluster_save", "marketing", "marketing.tasks.write",
         obj({"cluster_id": {"type": "string", "pattern": r"^[A-Za-z0-9._-]{1,80}$"}, "cluster": {"type": "object", "maxProperties": 30},
              "assign_content_id": {"type": "string", "pattern": r"^[A-Za-z0-9:._-]{1,120}$"}, "request_id": REQ, "reason": REASON},
             ["request_id", "reason"]),
         "Create a Carousel Cluster (cluster without cluster_id), edit one (cluster_id + cluster), or assign a carousel to a"
         " cluster (cluster_id + assign_content_id) through the Carousel cluster service." + OWNER_NOTE),
    Tool("marketing_reel_card_save", "marketing", "marketing.tasks.write",
         obj({"ec_id": ID, "card": {"type": "object", "maxProperties": 60}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["card", "request_id", "reason"]),
         "Create or edit an EC card in the Reel Workspace through its own save (the dashboard's Save): story, DNA, premise,"
         " source, stage, cluster, format, variants (RVs) and workspace fields such as status draft or in_review. Omit ec_id to"
         " create a new draft EC; editing an existing EC needs its expected_revision (marketing_reel_db or marketing_reel_card_detail)."
         " Approving an EC stays a person's decision: status approved is refused. Produced or published RV results can only change"
         " through the output and publication tools." + OWNER_NOTE),
    Tool("marketing_reel_treatment_add", "marketing", "marketing.tasks.write",
         obj({"ec_id": ID, "rv": {"type": "object", "maxProperties": 40}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["ec_id", "rv", "expected_revision", "request_id", "reason"]),
         "Add a same-story RV (treatment) to an approved EC through the Reel Workspace's own treatment action: the approved"
         " version is kept and the EC returns to in_review for a person to approve. rv needs an id; it cannot carry output or"
         " publication results." + OWNER_NOTE),
    Tool("marketing_reel_attach_output", "marketing", "marketing.tasks.write",
         obj({"ec_id": ID, "rv_id": ID, "output_url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 2000},
              "qa_status": {"enum": ["passed", "failed", "needs_review"]}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["ec_id", "rv_id", "output_url", "qa_status", "expected_revision", "request_id", "reason"]),
         "Record a finished, approved Reel (e.g. from the Reels Factory after its last gate) on its EC's RV: the hosted link"
         " and QA state only; no media is copied to the server. A replaced output stays in the RV's output history;"
         " published Reels are locked." + OWNER_NOTE),
    Tool("marketing_reel_mark_published", "marketing", "marketing.tasks.write",
         obj({"ec_id": ID, "rv_id": ID, "post_url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 500},
              "test_id": TEST_ID, "campaign_version": {"type": "string", "maxLength": 40}, "expected_revision": {"type": "integer", "minimum": 0},
              "request_id": REQ, "reason": REASON}, ["ec_id", "rv_id", "post_url", "expected_revision", "request_id", "reason"]),
         "Link a Reel to its live post once it is confirmed published: the post must already appear in the account's synced"
         " Zernio feed (My Reels), which supplies its publish time and stats. Then the Reel Workspace's own publication link binds"
         " the immutable lineage (account, Test, Position, Brand Core, cluster, format, EC, RV) and adds the post to the Test's"
         " sample, so its stats count for that Test. Only metadata and the link are stored." + OWNER_NOTE),
    Tool("marketing_task_owner_sync", "gateway", "marketing.tasks.write",
         obj({"task_id": WP, "preview": {"type": "boolean"}, "accept_calendar_policy_change": {"type": "boolean"}, "expected_revision": REV, "expected_self_revision": REV,
              "request_id": REQ, "reason": REASON}, ["task_id"]),
         "Make the Marketing Weekly task owner match the person its linked Self Company task is assigned to (e.g. CEO → COO),"
         " through the native Weekly planner with history and a retry receipt. IDs, source links, dates and completion checks are"
         " kept. preview:true returns both systems' current state, the intended owner and the two revisions without writing."
         " Refuses until the shared copy has reached the assignee's Self (prevents a duplicate import). Returns a result for each"
         " system; if Marketing does not commit, Self is unchanged and the same request_id can be retried.", destructive=True),
    Tool("marketing_task_owner_apply", "marketing", "marketing.tasks.write",
         obj({"task_id": WP, "owner": {"type": "string", "pattern": r"^[a-z0-9_-]{1,40}$"}, "self_evidence": {"type": "object"}, "accept_calendar_policy_change": {"type": "boolean"}, **EDIT},
             ["task_id", "owner", "self_evidence", "expected_revision", "request_id", "reason"]),
         "Private worker step of marketing_task_owner_sync.", destructive=True, worker_only=True),
    Tool("marketing_task_calendar_policy", "marketing", "marketing.tasks.write",
         obj({"task_id": WP, "calendar_policy": {"enum": ["native_calendar", "war_map_only"]}, "preview": {"type": "boolean"},
              "expected_revision": REV, "request_id": REQ, "reason": REASON}, ["task_id"]),
         "Explicitly opt one Marketing Weekly task into Calendar (native_calendar) or back to War Map only, recorded as an audited"
         " entry in the task's own Weekly history. Title, dates, owner, status, links, completion checks and the linked Self task are"
         " unchanged; Self applies the policy at its next sync (then self_task_time_block can attach a time). preview:true (or no"
         " calendar_policy) shows the current policy and revision. Tasks you do not opt in stay War Map only." + OWNER_NOTE),
    # 2026-10-18 owner-approved automatic paid generation (no approval click): WaveSpeed through the worker's
    # official MCP session, US$30 per budget key (task) including retries, never above the account balance.
    Tool("generation_paid_models", "marketing", "generation.read",
         obj({"query": {"type": "string", "maxLength": 100}, "type": {"enum": ["image", "video", "audio", "3d"]},
              "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, []),
         "Search the live WaveSpeed model catalog (free). Returns model IDs for generation_paid_quote / generation_paid_run.", True),
    Tool("generation_paid_model_schema", "marketing", "generation.read", obj({"model": PAID_MODEL}, ["model"]),
         "Read a WaveSpeed model's real input schema (free). Use it to build the input object for a paid run.", True),
    Tool("generation_paid_quote", "marketing", "generation.read",
         obj({"model": PAID_MODEL, "input": PAID_INPUT, "budget_key": BUDGET_KEY}, ["model", "input", "budget_key"]),
         "Price one WaveSpeed run before charging (free): the provider's estimate, the account balance, and how much of"
         " the US$30 budget for this budget_key (one task or bridge job) is already spent, retries included.", True),
    Tool("generation_paid_run", "marketing", "generation.run",
         obj({"model": PAID_MODEL, "input": PAID_INPUT, "budget_key": BUDGET_KEY, "request_id": REQ, "reason": REASON},
             ["model", "input", "budget_key", "request_id", "reason"]),
         "PAID: run one WaveSpeed generation now, charged to the account with no approval step (owner-approved"
         " automation). Refused if the provider's price would take this budget_key past US$30 in total (retries count)"
         " A price above the current WaveSpeed balance returns balance_topping_up (nothing charged): the account tops up by"
         " itself, so wait retry_after_s and call again with the same request_id. A repeated request_id replays its saved run instead of"
         " charging again; an unclear submission is never retried automatically. Returns the prediction_id: read the"
         " outputs with generation_paid_status. Generated media is not published anywhere.", destructive=True),
    Tool("generation_paid_status", "marketing", "generation.read", obj({"prediction_id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{6,80}$"}}, ["prediction_id"]),
         "Read the status and output URLs of a paid WaveSpeed run (free; no new charge).", True),
    Tool("generation_paid_wait", "marketing", "generation.read",
         obj({"prediction_id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{6,80}$"},
              "timeout_s": {"type": "integer", "minimum": 5, "maximum": 110}}, ["prediction_id"]),
         "Wait for a paid WaveSpeed run and return its status and output URLs the moment it finishes (checks every 5 s, up to"
         " timeout_s, default 90, max 110). Free; no new charge. Use this instead of sleeping and polling generation_paid_status;"
         " if it returns still running, call it again.", True),
    Tool("marketing_okr_edit_context", "marketing", "marketing.tasks.write", obj({"month": MONTH}, ["month"]),
         "Read the authoritative stored Marketing OKR definitions for one month (objectives, Macro, key-result metric and target)"
         " with their revision, kept separate from the dashboard's calculated progress (cached, may be stale). No provider refresh.", True),
    Tool("marketing_okr_update", "marketing", "marketing.tasks.write",
         obj({"month": MONTH, "objective_id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{1,40}$"},
              "objective_patch": obj({"title": {"type": "string", "minLength": 1, "maxLength": 200},
                                      "macro": {"anyOf": [{"type": "string", "pattern": r"^[0-9.]{1,4}$"}, {"type": "null"}]}}, minProperties=1),
              "key_results": {"type": "array", "items": KR_PATCH, "minItems": 1, "maxItems": 8},
              "preview": {"type": "boolean"}, **EDIT},
             ["month", "objective_id", "expected_revision", "request_id", "reason"], anyOf=[{"required": ["objective_patch"]}, {"required": ["key_results"]}]),
         "Change named fields of one stored Marketing OKR objective (title, Macro) and/or its key results (metric, target) through"
         " the native OKR service. preview:true validates and shows the exact before/after without saving. Every other objective,"
         " key result and Account OS posting cadence is left unchanged; calculated progress/actuals are never written and no"
         " provider is refreshed." + OWNER_NOTE, destructive=True),
)
# ---- v267 (verticals-1130): vertical-named ALIASES of the cluster tools. Each alias is a copy of the old Tool entry with the
# ---- new name (same domain / scope / schema / flags) and the SAME handler (install: handlers[new] = handlers[old]). Old names
# ---- keep working unchanged; descriptions of both speak of verticals. No handler logic or id pattern changes here.
VERTICAL_ALIASES = {'marketing_cluster_edit_context': 'marketing_vertical_edit_context', 'marketing_cluster_reel_tag': 'marketing_vertical_reel_tag', 'marketing_cluster_desire_save': 'marketing_vertical_desire_save', 'marketing_cluster_tags_propose': 'marketing_vertical_tags_propose', 'marketing_cluster_tags_confirm': 'marketing_vertical_tags_confirm', 'marketing_cluster_reel_add': 'marketing_vertical_reel_add', 'marketing_cluster_evidence': 'marketing_vertical_evidence', 'marketing_cluster_evidence_review': 'marketing_vertical_evidence_review', 'marketing_next_cluster_confirm': 'marketing_next_vertical_confirm', 'marketing_cluster_save': 'marketing_vertical_save', 'marketing_carousel_cluster_save': 'marketing_carousel_vertical_save'}
_V267_DESC = {'marketing_cluster_edit_context': "Read verticals for editing: without arguments the vertical list; with cluster_id (a vertical id, e.g. C5) that vertical's saved source Reels (paged) and its revision for adding a Reel; with content_id one source Reel and its revision for tagging. Every source Reel row has used / used_by (EC ids) / use_count / uses_remaining (an EC card or a published Reel's lineage names it, incl. qualification ECs) and each vertical a source_use summary {total, judged, unscored, used, unused_ready}. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_vertical_edit_context (same tool; both names work).", 'marketing_vertical_edit_context': "Read verticals for editing: without arguments the vertical list; with cluster_id (a vertical id, e.g. C5) that vertical's saved source Reels (paged) and its revision for adding a Reel; with content_id one source Reel and its revision for tagging. Every source Reel row has used / used_by (EC ids) / use_count / uses_remaining (an EC card or a published Reel's lineage names it, incl. qualification ECs) and each vertical a source_use summary {total, judged, unscored, used, unused_ready}. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_cluster_edit_context (the older name, still works).", 'marketing_cluster_reel_tag': "Tag or re-tag one saved source Reel through the app's vertical (cluster) service: move it to another existing vertical (patch.normalized_cluster_id = the vertical id), set its performance tag, fit grade, US-fit score, selection bucket, operator note or its H/S/T/A/Q/P breakdown. Saved as an operator override; the source evidence snapshot is never changed and nothing is deleted. Moving a Reel never creates a vertical. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_vertical_reel_tag (same tool; both names work).", 'marketing_vertical_reel_tag': "Tag or re-tag one saved source Reel through the app's vertical (cluster) service: move it to another existing vertical (patch.normalized_cluster_id = the vertical id), set its performance tag, fit grade, US-fit score, selection bucket, operator note or its H/S/T/A/Q/P breakdown. Saved as an operator override; the source evidence snapshot is never changed and nothing is deleted. Moving a Reel never creates a vertical. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_cluster_reel_tag (the older name, still works).", 'marketing_cluster_desire_save': "Grok Analyst only; request_id grok-analyst-...: PROPOSE the desire tag of a vertical in the catalog (cluster_id = the vertical id) = desire_group must be a desire key of the FIXED bank (marketing_desire_pos; same as marketing_vertical_tags_propose with desire only); the Strategist confirms (marketing_vertical_tags_confirm). Stored as a tag (history kept); the next-vertical pick shows it with the bank strength. Never picks, confirms or creates a vertical: the next-vertical pick stays Vincent's (marketing_next_vertical_confirm). Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_vertical_desire_save (same tool; both names work).", 'marketing_vertical_desire_save': "Grok Analyst only; request_id grok-analyst-...: PROPOSE the desire tag of a vertical in the catalog (cluster_id = the vertical id) = desire_group must be a desire key of the FIXED bank (marketing_desire_pos; same as marketing_vertical_tags_propose with desire only); the Strategist confirms (marketing_vertical_tags_confirm). Stored as a tag (history kept); the next-vertical pick shows it with the bank strength. Never picks, confirms or creates a vertical: the next-vertical pick stays Vincent's (marketing_next_vertical_confirm). Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_cluster_desire_save (the older name, still works).", 'marketing_cluster_tags_propose': "Grok Analyst only; request_id grok-analyst-...: propose a catalog vertical's TWO tags (cluster_id = the vertical id): desire = one desire key of the fixed bank (approved list, or the pending proposal) and / or pos = POS-01 / POS-02 (which POS set it belongs to). Only the Strategist's confirm makes a tag count. Never picks or creates a vertical (the pick is Vincent's: marketing_next_vertical_confirm). Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_vertical_tags_propose (same tool; both names work).", 'marketing_vertical_tags_propose': "Grok Analyst only; request_id grok-analyst-...: propose a catalog vertical's TWO tags (cluster_id = the vertical id): desire = one desire key of the fixed bank (approved list, or the pending proposal) and / or pos = POS-01 / POS-02 (which POS set it belongs to). Only the Strategist's confirm makes a tag count. Never picks or creates a vertical (the pick is Vincent's: marketing_next_vertical_confirm). Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_cluster_tags_propose (the older name, still works).", 'marketing_cluster_tags_confirm': "Grok Strategist only; request_id grok-strategist-...: confirm a vertical's desire tag (APPROVED bank only; a desire other than the Analyst's proposal needs the reason) and / or POS fit (POS-02 only once Vincent approved the POS-02 set). Confirmed tags drive desire / POS status and the next-vertical filter; the pick stays Vincent's. A tag never creates a vertical. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_vertical_tags_confirm (same tool; both names work).", 'marketing_vertical_tags_confirm': "Grok Strategist only; request_id grok-strategist-...: confirm a vertical's desire tag (APPROVED bank only; a desire other than the Analyst's proposal needs the reason) and / or POS fit (POS-02 only once Vincent approved the POS-02 set). Confirmed tags drive desire / POS status and the next-vertical filter; the pick stays Vincent's. A tag never creates a vertical. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_cluster_tags_confirm (the older name, still works).", 'marketing_cluster_reel_add': "Add a source Reel to an existing vertical (cluster_id = the vertical id), or move an already saved Reel there, through the app's vertical (cluster) service. A new Reel is marked operator-added and UNSCORED with analysis pending; nothing is scraped or downloaded. expected_revision is the vertical's revision from marketing_vertical_edit_context. Adding a Reel never creates a vertical. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_vertical_reel_add (same tool; both names work).", 'marketing_vertical_reel_add': "Add a source Reel to an existing vertical (cluster_id = the vertical id), or move an already saved Reel there, through the app's vertical (cluster) service. A new Reel is marked operator-added and UNSCORED with analysis pending; nothing is scraped or downloaded. expected_revision is the vertical's revision from marketing_vertical_edit_context. Adding a Reel never creates a vertical. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_cluster_reel_add (the older name, still works).", 'marketing_cluster_evidence': "Each vertical's current evidence level next to the level its evidence now supports (UNPROVEN, PROMISING, MARKET VALIDATED from source Reels across independent creators; TESTING / CORE / ARCHIVED from OUR content Tests), why, the owned Tests, and what is missing (primary role, seven-criteria assessment). Account qualification Tests only inform the US direction. Proposals only; the owner decides. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_vertical_evidence (same tool; both names work).", 'marketing_vertical_evidence': "Each vertical's current evidence level next to the level its evidence now supports (UNPROVEN, PROMISING, MARKET VALIDATED from source Reels across independent creators; TESTING / CORE / ARCHIVED from OUR content Tests), why, the owned Tests, and what is missing (primary role, seven-criteria assessment). Account qualification Tests only inform the US direction. Proposals only; the owner decides. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_cluster_evidence (the older name, still works).", 'marketing_cluster_evidence_review': "Record the owner's call on a vertical (cluster_id = the vertical id): evidence level, primary role and/or the seven-criteria assessment (criteria = {market_proof|brand_fit|icp_fit|character_signal|conversation_potential|platform_continuity|monetization_fit|repeatability: {grade: High|Medium|Low|Unknown, reason}}). Pass the owner's own words; the previous values stay in the vertical's evidence history. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_vertical_evidence_review (same tool; both names work).", 'marketing_vertical_evidence_review': "Record the owner's call on a vertical (cluster_id = the vertical id): evidence level, primary role and/or the seven-criteria assessment (criteria = {market_proof|brand_fit|icp_fit|character_signal|conversation_potential|platform_continuity|monetization_fit|repeatability: {grade: High|Medium|Low|Unknown, reason}}). Pass the owner's own words; the previous values stay in the vertical's evidence history. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_cluster_evidence_review (the older name, still works).", 'marketing_next_cluster_confirm': "Confirm the vertical of an account's NEXT test (the Next steps START_NEXT_CLUSTER / next-vertical pick); the argument is still named cluster and holds the vertical id (e.g. C5). Needs owner_instruction (the owner's own words). Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_next_vertical_confirm (same tool; both names work).", 'marketing_next_vertical_confirm': "Confirm the vertical of an account's NEXT test (the Next steps START_NEXT_CLUSTER / next-vertical pick); the argument is still named cluster and holds the vertical id (e.g. C5). Needs owner_instruction (the owner's own words). Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_next_cluster_confirm (the older name, still works).", 'marketing_cluster_save': "Create a Reel vertical (no cluster_id; expected_revision = catalog_revision from marketing_vertical_edit_context) or edit one (cluster_id + that vertical's revision; the vertical's fields go in cluster) through the vertical (cluster) service, as the Clusters page does. A NEW vertical is created ONLY on Vincent's own word: the list is closed, so never on a bot's own initiative, from a proposal or to file an odd Reel. Source evidence is never changed. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_vertical_save (same tool; both names work).", 'marketing_vertical_save': "Create a Reel vertical (no cluster_id; expected_revision = catalog_revision from marketing_vertical_edit_context) or edit one (cluster_id + that vertical's revision; the vertical's fields go in cluster) through the vertical (cluster) service, as the Clusters page does. A NEW vertical is created ONLY on Vincent's own word: the list is closed, so never on a bot's own initiative, from a proposal or to file an odd Reel. Source evidence is never changed. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_cluster_save (the older name, still works).", 'marketing_carousel_cluster_save': "Create a carousel vertical (cluster without cluster_id), edit one (cluster_id + cluster), or assign a carousel to an existing vertical (cluster_id + assign_content_id) through the Carousel cluster service. A NEW carousel vertical is created ONLY on Vincent's own word (the list is closed); assigning a carousel creates nothing. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Older name of marketing_carousel_vertical_save (same tool; both names work).", 'marketing_carousel_vertical_save': "Create a carousel vertical (cluster without cluster_id), edit one (cluster_id + cluster), or assign a carousel to an existing vertical (cluster_id + assign_content_id) through the Carousel cluster service. A NEW carousel vertical is created ONLY on Vincent's own word (the list is closed); assigning a carousel creates nothing. Owner-only; acts on the authenticated owner's workspace unless member is passed. Requires a current revision, a unique request_id and a reason; a retried request_id replays its saved result; a stale revision is rejected. Vertical = one format + one desire + a one-line concept (the old word was cluster; ids keep their form: C2 and C5 are verticals). The list of verticals is closed: only Vincent adds one. Same tool as marketing_carousel_cluster_save (the older name, still works)."}


def _v267_tools(tools):
    import dataclasses
    out = [dataclasses.replace(t, description=_V267_DESC.get(t.name, t.description)) for t in tools]
    out += [dataclasses.replace(t, name=VERTICAL_ALIASES[t.name], schema=copy.deepcopy(t.schema),
                                description=_V267_DESC[VERTICAL_ALIASES[t.name]]) for t in tools if t.name in VERTICAL_ALIASES]
    return tuple(out)


TOOLS = _v267_tools(TOOLS)

BY_NAME = {t.name: t for t in TOOLS}
NAMES = frozenset(BY_NAME)
SELF_OPS = {"self_goal_edit_context": "self.goal_context", "self_goal_create": "self.goal_create", "self_goal_update": "self.goal_update",
            "self_war_note_context": "self.war_note_context", "self_war_note_save": "self.war_note_save",
            "self_company_owner_sync_context": "self.company_owner_evidence", "self_company_delivery_sync": "self.company_deliver",
            "self_task_time_block": "self.task_time_block", "self_task_calendar_policy_apply": "self.calendar_policy_apply",
            "self_metric_context": "self.metric_context", "self_metric_log": "self.metric_log", "self_fitness_log": "self.fitness_log",
            "self_metric_definition_context": "self.metric_definition_context", "self_metric_definition_save": "self.metric_definition_save",
            "self_fitness_summary": "self.fitness_summary", "self_fitness_profile_update": "self.fitness_profile_update", "self_meal_log": "self.meal_log",
            "self_database_rows": "self.database_rows", "self_database_row_save": "self.database_row_save",
            "self_sleep_log_context": "self.sleep_overview", "self_sleep_log": "self.sleep_log", "self_habit_context": "self.habits", "self_habit_log": "self.habit_log",
            "self_habit_save": "self.habit_save", "self_morning_routine": "self.morning_routine", "self_morning_check": "self.morning_check",
            "self_accounting_edit_context": "self.accounting_read", "self_accounting_entry_add": "self.accounting_post", "self_accounting_entry_reverse": "self.accounting_reverse", "self_accounting_draft_post": "self.accounting_post_draft", "self_execution_context": "self.execution_context", "self_identity_vote_log": "self.identity_vote_log", "self_time_entry_save": "self.time_entry_save", "self_day_close": "self.day_close", "self_week_end": "self.week_end",
            "self_progression": "self.progression_read", "self_reward_claim": "self.reward_claim", "self_page_edit_context": "self.page_context",
            "self_page_append": "self.page_append", "self_doctrine": "self.doctrine_read", "self_page_edit": "self.page_edit", "self_page_create": "self.page_create", "self_resistance_context": "self.resistance_context", "self_resistance_defeat": "self.resistance_defeat", "self_resistance_felt": "self.resistance_felt", "self_resistance_resolve": "self.resistance_resolve", "self_morning_resistance": "self.morning_resistance", "self_loop_stats": "self.loop_stats",
            }
WORKER_SCOPES = {t.name: t.scope for t in TOOLS if t.domain in ("self", "marketing")}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode()).hexdigest()


def detailed(code, message, status, detail):
    """Fault whose text ends with machine-readable JSON (the gateway also returns it as structuredContent)."""
    return Fault(code, message + "\nDETAIL " + json.dumps(detail, ensure_ascii=False, default=str), status)


def _owner(p):
    if not (p.tenant == "main" and p.owner == "Vincent" and p.role == "owner"):
        raise Fault("forbidden", "Only the agency owner may use this planning operation", 403)


def _machine_plan(op, a, now=None):
    """v273 (H22-fix, release4-1202): the autopilot's own plan row for this Test change, or None. Read from state/autoloop.json
    (the file AG reads; bots cannot write it): the hourly run's 'would' list (preview), its done or failed actions, and its own
    'The autopilot could not ...' questions, each no older than PLAN_MAX_AGE_S. Matched on the Test and the change:
    decision = "decision V" / "record V"; production = PRODUCTION_STAGE_B / "start Production"; failed = a park / close.
    Clearing a decision, unfailing and the numbers override are never the autopilot's plan."""
    import re as _re
    from datetime import datetime as _dt, timezone as _tz
    st = None
    for path in AG.PATHS:
        try:
            with open(path.replace("autopilot_effective.json", "autoloop.json"), encoding="utf-8") as fh:
                st = json.load(fh)
            break
        except (OSError, ValueError):
            continue
    if not isinstance(st, dict):
        return None
    now = time.time() if now is None else now

    def fresh(at):
        try:
            t = _dt.strptime(str(at)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=_tz.utc).timestamp()
        except ValueError:
            return False
        return -300 <= now - t <= PLAN_MAX_AGE_S

    if op == "decision":
        if not a.get("value"):
            return None
        pat = _re.compile(r"\b(?:decision|record) " + _re.escape(str(a["value"])) + r"\b")
    elif op == "production_started":
        pat = _re.compile(r"\bPRODUCTION_STAGE_B\b|\bstart Production\b|\bProduction \S+ started\b")
    elif op == "failed":
        pat = _re.compile(r"\bpark|\bclose this (?:cluster|vertical)\b", _re.I)
    else:
        return None
    rows = [(r, st.get("last_run")) for r in st.get("would") or [] if isinstance(r, dict)]
    rows += [(r, r.get("at")) for r in st.get("actions") or [] if isinstance(r, dict)]
    rows += [(e, e.get("since")) for e in (st.get("exceptions") or {}).values() if isinstance(e, dict)
             and e.get("status") == "open" and str(e.get("question") or "").startswith("The autopilot could not")]
    for r, at in rows:
        text = " ".join(str(r.get(k) or "") for k in ("code", "result", "summary", "question", "error"))
        if r.get("test_id") == a.get("test_id") and fresh(at) and pat.search(text):
            return {**{k: r[k] for k in ("id", "rule", "code") if r.get(k)}, "seen_at": at, "text": text.strip()[:200]}
    return None


def supported(backend, name, p):
    cfg = backend.config
    tool = BY_NAME.get(name)
    if tool is None or cfg.get("enable_planning_writes") is not True or name not in set(cfg.get("approved_planning_tools", ())):
        return False
    if not (p.tenant == "main" and p.owner == "Vincent" and p.role == "owner") or tool.scope not in p.scopes:
        return False
    if tool.domain == "self":
        return bool((backend.write_client or backend.writer) and p.self_account_id)
    return bool(p.marketing and backend.marketing_root.exists() and (tool.domain == "marketing" or backend.write_client))


def _log_member(p, member, name):
    print(json.dumps({"self_member_access": {"by": p.owner, "member": member, "tool": name, "probe": True,
          "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}), file=sys.stderr, flush=True)


class Planning:
    def __init__(self, backend):
        self.backend = backend

    # ---------------- Self (gateway delegates; Self worker runs the Node op) ----------------
    def self_call(self, name, p, a):
        _owner_or_member_owner(p)
        b = self.backend
        if b.write_client:
            data = b.write_client.call(name, a)
            if name == "self_goal_edit_context" and a.get("goal_id"):
                data = self._same_id_elsewhere(p, a, data)
            return data
        if not b.writer:
            raise Fault("activation_required", "Self planning writes are not activated in this worker", 403)
        return b.writer.call(SELF_OPS[name], p, a)

    def _same_id_elsewhere(self, p, a, data):
        from hole_mcp.write_transport import SELF_MEMBER, SELF_MEMBER_NAME
        if SELF_MEMBER_NAME.get() is not None:
            return data
        directory = self.backend.config.get("self_member_directory") or {}
        found = []
        for other, binding in sorted(directory.items()):
            if other == p.owner:
                continue
            _log_member(p, other, "self_goal_edit_context")
            t1, t2 = SELF_MEMBER.set(binding), SELF_MEMBER_NAME.set(other)
            try:
                theirs = self.backend.write_client.call("self_goal_edit_context", a)
                found.append({"member": other, "title": (theirs.get("goal") or {}).get("title"), "revision": theirs.get("revision")})
            except Fault:
                pass
            finally:
                SELF_MEMBER.reset(t1); SELF_MEMBER_NAME.reset(t2)
        if found:
            data = {**data, "same_id_in_other_workspaces": found,
                    "same_id_note": "These are separate copies. An edit changes only the workspace you choose (default: your own; pass member to edit theirs)."}
        return data

    # ---------------- Marketing OKRs (Marketing worker) ----------------
    def okr_context(self, p, a):
        _owner(p)
        G = self.backend._m("goals")
        with self.backend._read_context():
            d = G._load()
            cache = G._cache_load()
        month = a["month"]
        mdef = d["okrs"].get(month) or {"objectives": []}
        views = [v[1] for v in (cache.get("views") or {}).values() if isinstance(v, list) and len(v) == 2 and (v[1].get("month") or {}).get("key") == month]
        latest = max(views, key=lambda v: str(v.get("computed_at")), default=None)
        progress = None
        if latest:
            progress = {"source": "goals_cache.json (Marketing dashboard projection; read only)", "computed_at": latest.get("computed_at"),
                        "week": latest.get("week"),
                        "key_results": [{k: r.get(k) for k in ("objective_id", "id", "metric", "label", "month_target", "month_actual", "week_target", "week_actual", "status")}
                                        for r in latest.get("key_results") or []]}
        return {"owner": p.owner, "month": month, "stored_definition": mdef, "revision": _digest(mdef),
                "stored_months": sorted(d["okrs"]), "account_os_cadence_untouched_by_this_tool": True,
                "metrics": [{"id": k, "label": v[0], "kind": v[2], "source": v[3], "macro": G.METRIC_MACRO.get(k)} for k, v in G.METRICS.items()],
                "macros": sorted(G.SUGGEST, key=float), "calculated_progress": progress,
                "separation": "stored_definition is authoritative; calculated_progress is computed by the dashboard and is never written by this tool."}

    def okr_update(self, p, a):
        _owner(p)
        G, S = self.backend._m("goals"), self.backend._m("state")
        preview = a.get("preview") is True
        month = a["month"]
        args = {k: v for k, v in a.items() if k != "preview"}
        fingerprint = _digest({"subject": p.subject, "args": args})
        with S.campaigns_lock():
            d = G._load()
            mdef = d["okrs"].get(month)
            if not mdef:
                raise Fault("not_found", "No stored OKRs for this month", 404)
            prior = next((r for r in d.get("mcp_okr_receipts") or [] if r.get("request_id") == a["request_id"]), None)
            if prior and not preview:
                if prior.get("fingerprint") != fingerprint:
                    raise Fault("request_conflict", "This request ID was already used for a different OKR edit", 409)
                return {**prior["result"], "replayed": True}
            if _digest(mdef) != a["expected_revision"]:
                raise Fault("revision_conflict", "The stored OKRs changed; read marketing_okr_edit_context again", 409)
            known_o, known_k = {"id", "title", "macro", "krs"}, {"id", "metric", "target", "account"}
            if any(set(o) - known_o or any(set(k) - known_k for k in o.get("krs") or []) for o in mdef["objectives"]):
                raise Fault("unknown_fields_present", "Stored OKRs carry fields the native service would drop; edit them in the app", 409)
            objectives = copy.deepcopy(mdef["objectives"])
            target = next((o for o in objectives if o.get("id") == a["objective_id"]), None)
            if target is None:
                raise Fault("not_found", "Objective not found in this month", 404)
            changes = []
            for key, value in (a.get("objective_patch") or {}).items():
                if target.get(key) != value:
                    changes.append({"field": f"objectives[{target['id']}].{key}", "from": target.get(key), "to": value})
                    target[key] = value
            for kp in a.get("key_results") or []:
                kr = next((k for k in target.get("krs") or [] if k.get("id") == kp["kr_id"]), None)
                if kr is None:
                    raise Fault("not_found", f"Key result {kp['kr_id']} is not in this objective", 404)
                for key in ("metric", "target"):
                    if key in kp and kr.get(key) != (float(kp[key]) if key == "target" else kp[key]):
                        changes.append({"field": f"objectives[{target['id']}].krs[{kr['id']}].{key}", "from": kr.get(key), "to": kp[key]})
                        kr[key] = kp[key]
            if not changes:
                return {"owner": p.owner, "month": month, "record_id": a["objective_id"], "changed": False, "changed_fields": [],
                        "revision": a["expected_revision"], "saved": False, "preview": preview}
            box = {}
            original_save, original_invalidate = G._save, G._invalidate

            def save(data):
                saved = data["okrs"][month]
                result = {"owner": p.owner, "month": month, "record_id": a["objective_id"], "changed": True, "changed_fields": changes,
                          "before": mdef, "after": saved, "revision": _digest(saved), "before_revision": a["expected_revision"],
                          "unchanged": {"other_objectives_and_key_results": True, "account_os_posting_cadence": True, "calculated_actuals": True},
                          "calculated_progress_status": "The dashboard's cached projection is left as is (no provider refresh); it shows the new"
                                                        " targets after its next normal recompute.",
                          "provider_refresh_performed": False, "saved": not preview, "preview": preview, "replayed": False}
                box["result"] = result
                if preview:
                    return
                current = json.loads(G.STATE.read_text(encoding="utf-8"))
                if _digest((current.get("okrs") or {}).get(month)) != a["expected_revision"]:
                    raise Fault("revision_conflict", "The stored OKRs changed while saving; nothing was written", 409)
                data["mcp_okr_receipts"] = ((data.get("mcp_okr_receipts") or []) + [{"request_id": a["request_id"], "fingerprint": fingerprint, "result": result}])[-200:]
                data["mcp_okr_history"] = ((data.get("mcp_okr_history") or []) + [{"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "by": p.subject, "owner": p.owner, "month": month, "objective_id": a["objective_id"], "request_id": a["request_id"],
                    "reason": a["reason"], "changes": changes, "before_revision": a["expected_revision"], "after_revision": result["revision"]}])[-500:]
                original_save(data)

            G._save, G._invalidate = save, (lambda: None)
            try:
                G.set_okrs(month, objectives)
            except ValueError as exc:
                raise Fault("native_validation_failed", "The native OKR service rejected this change: " + str(exc)[:300], 409) from None
            finally:
                G._save, G._invalidate = original_save, original_invalidate
            return box["result"]

    # ---------------- linked task owner sync ----------------
    def owner_apply(self, p, a):
        _owner(p)
        ev = a["self_evidence"]
        seats = ((self.backend.config.get("planning_writes") or {}).get("seat_by_subject")) or {}
        people = ev.get("assignees") if isinstance(ev, dict) else None
        if (not isinstance(people, list) or len(people) != 1 or ev.get("task_id") != a["task_id"] or ev.get("company_shared") is not True
                or ev.get("schema") != "self-company-owner-evidence.v1"):
            raise Fault("self_evidence_invalid", "Exactly one current Company assignee is required", 409)
        if people[0].get("in_war_map") is not True:
            raise Fault("assignee_delivery_pending", "The shared copy has not reached the assignee's Self yet", 409)
        if seats.get(people[0].get("subject")) != a["owner"]:
            raise Fault("assignee_seat_mismatch", "The Company assignee does not hold this Marketing seat", 409)
        planner, S = self.backend._m("work_planning"), self.backend._m("state")
        with S.campaigns_lock():
            before = planner.view(task_id=a["task_id"])["task"]
            receipt = any(r.get("request_id") == a["request_id"] for r in planner._store().get("receipts", []))
            if before.get("owner") == a["owner"] and not receipt:
                return {"status": "unchanged", "task_id": a["task_id"], "owner_before": before["owner"], "owner_after": before["owner"],
                        "committed": False, "replayed": False}
            linked = {"self_task_id": ev.get("self_task_id"), "self_revision": ev.get("revision"), "assignee": people[0].get("owner")}
            # 2026-10-18: Marketing derives each task's Calendar policy from its latest MCP-stamped history row
            # (business_view._plan_calendar_policy). An owner change can flip War Map-only to native Calendar,
            # which Self then pushes to Google Calendar. Never do that as a side effect.
            if not receipt:
                B = self.backend._m("business_view")
                row = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "action": "update", "changes": {"owner": {"from": before.get("owner"), "to": a["owner"]}},
                       "origin": "holefm_private_mcp", "actor_owner_id": p.task_owner_id}
                was = B._plan_calendar_policy(before)
                will = B._plan_calendar_policy({**before, "owner": a["owner"], "history": list(before.get("history") or []) + [row]})
                if was != will and a.get("accept_calendar_policy_change") is not True:
                    raise detailed("calendar_policy_would_change", f"Owner not changed: this would switch the task's Marketing Calendar policy from"
                                   f" {was or 'default'} to {will or 'default'}, and Self would then move it onto Calendar.", 409,
                                   {"task_id": a["task_id"], "calendar_policy_before": was, "calendar_policy_after": will, "marketing_committed": False,
                                    "fix": "Re-run with accept_calendar_policy_change:true only if that Calendar change is wanted."})
            with _owner_origin(planner, p, a, linked):
                result = _native(planner.apply, "update", task_id=a["task_id"], patch={"owner": a["owner"]}, expected_revision=a["expected_revision"],
                                       request_id=a["request_id"], reason=a["reason"])
            after = result["task"]
            kept = {k: before.get(k) == after.get(k) for k in ("id", "source_key", "links", "scheduled_date", "done_checks", "status", "kind")}
            if not all(kept.values()):
                raise Fault("unexpected_native_effect", "The native owner change altered other task fields", 409)
            return {"status": "replayed" if result.get("replayed") else "committed", "committed": True, "replayed": bool(result.get("replayed")),
                    "task_id": a["task_id"], "owner_before": before.get("owner"), "owner_after": after.get("owner"),
                    "owner_label": after.get("owner_label"), "revision": result.get("revision"), "preserved": kept}

    def calendar_policy(self, p, a):
        _owner(p)
        planner, S, B = self.backend._m("work_planning"), self.backend._m("state"), self.backend._m("business_view")
        with S.campaigns_lock():
            view = planner.view(task_id=a["task_id"])
            before, revision = view["task"], view["revision"]
            current = B._plan_calendar_policy(before)
            base = {"owner": p.owner, "record_id": a["task_id"], "title": before.get("title"), "calendar_policy": current or "default",
                    "revision": revision, "provider_refresh_performed": False, "calendar_action_performed": False}
            wanted = a.get("calendar_policy")
            receipt = next((r for r in planner._store().get("receipts", []) if r.get("request_id") == a.get("request_id")), None)
            if a.get("preview") or not wanted:
                return {**base, "preview": True}
            for k in ("expected_revision", "request_id", "reason"):
                if not a.get(k):
                    raise Fault("invalid_arguments", "Provide expected_revision, request_id and reason (preview first)", 400)
            if current == wanted and not receipt:
                return {**base, "changed": False, "changed_fields": [], "replayed": False}
            stamp = {"origin": "holefm_private_mcp", "actor_owner_id": p.task_owner_id, "calendar_opt_in": True, "calendar_policy": wanted}
            row = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "action": "update", "changes": {}, **stamp}
            if not receipt and B._plan_calendar_policy({**before, "history": list(before.get("history") or []) + [row]}) != wanted:
                raise Fault("policy_not_applicable", "Marketing would not apply this policy (a newer Test-management entry decides it)", 409)
            original = planner._write

            def write(data):
                hits = [t for t in data.get("tasks", []) if (t.get("history") or [{}])[-1].get("request_id") == a["request_id"]]
                if len(hits) != 1:
                    raise Fault("origin_contract_changed", "Native atomic task audit changed; nothing was saved", 503)
                hits[0]["history"][-1].update(stamp)
                return original(data)
            planner._write = write
            try:
                result = _native(planner.apply, "update", task_id=a["task_id"], patch={}, expected_revision=a["expected_revision"],
                                       request_id=a["request_id"], reason=a["reason"])
            finally:
                planner._write = original
            after = result["task"]
            kept = {k: before.get(k) == after.get(k) for k in ("id", "title", "source_key", "links", "scheduled_date", "owner", "status", "done_checks", "kind")}
            if not all(kept.values()):
                raise Fault("unexpected_native_effect", "The policy entry altered other task fields", 409)
            now = B._plan_calendar_policy(after)
            return {**base, "calendar_policy_before": current or "default", "calendar_policy": now, "changed": now != current,
                    "changed_fields": [{"field": "calendar_policy", "from": current or "default", "to": now}] if now != current else [],
                    "revision": result.get("revision"), "replayed": bool(result.get("replayed")), "preserved": kept,
                    "self_effect": "Self applies it at its next Marketing sync: native_calendar lets the linked Self task take a time block;"
                                   " war_map_only keeps it date-only."}

    # ---------------- qualification read (native reel_schedule.save_row / set_decision) ----------------
    @staticmethod
    def _qual_rev(camp):
        return _digest({"read": camp.get("qualification_read"), "archived": bool(camp.get("archived")), "stage": camp.get("ofm_stage")})

    def _qual_gate(self, RS, camp):
        if camp.get("ofm_stage") == "account_qualification":
            return RS.qualification_test_decision(camp)
        return self.backend._m("funnels").evaluate_campaign(camp)

    def qual_context(self, p, a):
        _owner(p)
        RS = self.backend._m("reel_schedule")
        with self.backend._read_context():
            camp = RS.S.get_campaign(a["test_id"])
            if not camp:
                raise Fault("not_found", "Test not found", 404)
            gate, summary = self._qual_gate(RS, camp), RS.read_summary(camp)
        read = camp.get("qualification_read") or {}
        stage = camp.get("ofm_stage")
        return {"owner": p.owner, "test_id": camp["id"], "name": camp.get("name"), "profile_id": camp.get("profile_id"), "stage": stage,
                "archived": bool(camp.get("archived")), "evidence_domain": camp.get("evidence_domain") or "reel",
                "writable": not camp.get("archived") and camp.get("evidence_domain") in (None, "reel"),
                "read": {k: read.get(k) for k in ("version", "recorded_at", "source", "rows", "policy", "decision", "override")},
                "earlier_reads_kept": len(camp.get("qualification_read_history") or []), "summary": summary, "gate": gate,
                "allowed_decisions": list(RS.STAGE_DECISIONS.get(stage, RS.OTHER_DECISIONS)),
                "fields": {"counts": list(RS.READ_COUNTS), "percents": list(RS.READ_PCTS) + ["us_pct"], "extra": list(RS.READ_EXTRA),
                           "splits": list(RS.READ_SPLITS), "ids": list(RS.READ_IDS),
                           "zernio_fills": list((RS.STAGE_FIELDS.get(stage) or RS.LATER_FIELDS)["auto"]),
                           "typed_from_insights": list((RS.STAGE_FIELDS.get(stage) or RS.LATER_FIELDS)["manual"]),
                           "not_filled": {"link_clicks": "No automatic fill: Instagram has no per-Reel link clicks. Account bio-link"
                                          " taps (Instagram account insights website_clicks via Zernio) are in marketing_funnel_kpis"
                                          " -> bio_link_taps. Type link_clicks only if the Reel's Insights shows it; otherwise leave it empty."}},
                "revision": self._qual_rev(camp)}

    def _qual_write(self, p, a, op, decision=False):
        _owner(p)
        RS = self.backend._m("reel_schedule")
        S = RS.S
        args = {k: v for k, v in a.items() if k not in ("expected_revision",)}
        fingerprint = _digest({"subject": p.subject, "op": op, "args": args})
        with S.campaigns_lock():
            camp = S.get_campaign(a["test_id"])
            if not camp:
                raise Fault("not_found", "Test not found", 404)
            receipts = list(camp.get("mcp_read_receipts") or [])
            prior = next((r for r in receipts if r.get("request_id") == a["request_id"]), None)
            if prior:
                if prior.get("fingerprint") != fingerprint:
                    raise Fault("request_conflict", "This request ID was already used for a different read change", 409)
                return {**prior["result"], "replayed": True}
            who = self._decision_actor(p, a, op) if decision else None   # v273 (H22-fix): refused here, nothing written
            if self._qual_rev(camp) != a["expected_revision"]:
                raise Fault("revision_conflict", "The Test's read changed; read marketing_qualification_read_context again", 409)
            rows_before = copy.deepcopy((camp.get("qualification_read") or {}).get("rows") or [])
            dec_before = (camp.get("qualification_read") or {}).get("decision")
            box = {}
            original = S.upsert_campaign

            def upsert(c):
                box["receipt"] = {"request_id": a["request_id"], "fingerprint": fingerprint, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                  "by": p.subject, "owner": p.owner, "op": op, "reason": a["reason"], "before_revision": a["expected_revision"],
                                  **({"decided_by": who} if who else {})}
                box["camp"] = c
                return original({**c, "mcp_read_receipts": (receipts + [box["receipt"]])[-200:]})
            S.upsert_campaign = upsert
            try:
                if op == "decision":
                    gate = RS.set_decision(a["test_id"], a.get("value"), a.get("basis") or "")
                elif op == "override":
                    gate = RS.set_override(a["test_id"], a.get("override"))
                elif a.get("remove_n") is not None:
                    if not any(r.get("n") == a["remove_n"] for r in rows_before):
                        raise Fault("not_found", f"Reel #{a['remove_n']} is not in this read", 404)
                    gate = RS.save_row(a["test_id"], {"match_n": a["remove_n"], "status": "removed"})
                else:
                    row = dict(a["row"])
                    if a.get("match_n") is not None:
                        row["match_n"] = a["match_n"]
                    gate = RS.save_row(a["test_id"], row)
            except ValueError as exc:
                raise Fault("native_validation_failed", "The Tests page rejected this read: " + str(exc)[:300], 409) from None
            finally:
                S.upsert_campaign = original
            if "receipt" not in box:
                raise Fault("origin_contract_changed", "The native read service did not save through the campaign store; nothing was recorded", 503)
            after = S.get_campaign(a["test_id"])
            rows_after = (after.get("qualification_read") or {}).get("rows") or []
            changed = []
            for r in rows_after:
                old = next((x for x in rows_before if x.get("n") == r.get("n")), None)
                for k in sorted(set(r) | set(old or {})):
                    if (old or {}).get(k) != r.get(k):
                        changed.append({"field": f"rows[{r.get('n')}].{k}", "from": (old or {}).get(k), "to": r.get(k)})
            dec_after = (after.get("qualification_read") or {}).get("decision")
            if (dec_before or {}).get("value") != (dec_after or {}).get("value"):
                changed.append({"field": "decision", "from": (dec_before or {}).get("value"), "to": (dec_after or {}).get("value")})
            result = {"owner": p.owner, "test_id": a["test_id"], "record_id": a["test_id"], "changed_fields": changed,
                      "read_version": (after.get("qualification_read") or {}).get("version"), "earlier_reads_kept": len(after.get("qualification_read_history") or []),
                      "gate": gate, "revision": self._qual_rev(after), "before_revision": a["expected_revision"],
                      "provider_refresh_performed": False, "replayed": False}
            # Keep the result with the receipt so a retry returns it (second write inside the same lock).
            if who:
                result["decided_by"] = who
            box["receipt"]["result"] = {k: result[k] for k in ("owner", "test_id", "record_id", "changed_fields", "read_version", "revision", "before_revision", "decided_by") if k in result}
            original({**after, "mcp_read_receipts": (receipts + [box["receipt"]])[-200:]})
            return result

    def qual_save(self, p, a):
        return self._qual_write(p, a, "row")

    def qual_decision(self, p, a):
        return self._qual_write(p, a, "decision", decision=True)

    def _decision_actor(self, p, a, op):
        """v273 (H22-fix, release4-1202): who decided this Test change. decided_by Vincent / Elle: owner_instruction must carry that
        person's words (kept on the receipt). decided_by autopilot: only what the autopilot's own last run planned on this Test within
        PLAN_MAX_AGE_S (_machine_plan); a bot cannot invent it. Anything else is refused before any write."""
        who = a.get("decided_by")
        words = str(a.get("owner_instruction") or "").strip()
        if who in ("Vincent", "Elle"):
            if not words:
                raise Fault("owner_instruction_required", f"decided_by {who}: pass owner_instruction with {who}'s own words", 400)
            return {"decided_by": who, "words": words[:400]}
        if who == "autopilot":
            row = _machine_plan(op, a)
            if not row:
                raise Fault("not_the_machines_plan", "decided_by autopilot: the autopilot's last run (state/autoloop.json, read with"
                            " marketing_autopilot) did not plan this change on this Test in the last 2 h. A bot never decides a Test by"
                            " itself: pass decided_by Vincent or Elle with their own words in owner_instruction.", 409)
            return {"decided_by": "autopilot", "plan": row}
        raise Fault("decided_by_required", "Say who decided: decided_by autopilot, Vincent or Elle", 400)

    # ---------------- Strategy Clusters (native cluster_intelligence overrides) ----------------
    @staticmethod
    def _reel_rev(state, content_id):
        return _digest({"override": state["reel_overrides"].get(content_id), "custom": state["custom_reels"].get(content_id)})

    @staticmethod
    def _cluster_rev(CI, state, cluster_id):
        members = sorted(k for k, v in {**{r.get("content_id"): r for r in CI._base_report().get("reels") or [] if isinstance(r, dict)},
                                        **state["custom_reels"]}.items()
                         if ((state["reel_overrides"].get(k) or {}).get("normalized_cluster_id") or (v or {}).get("normalized_cluster_id")) == cluster_id)
        return _digest({"members": members, "override": state["cluster_overrides"].get(cluster_id), "custom": state["custom_clusters"].get(cluster_id)})

    def cluster_context(self, p, a):
        _owner(p)
        CI = self.backend._m("cluster_intelligence")
        with self.backend._read_context():
            data, state = CI.dataset(), CI._load_state()
        keep = ("content_id", "url", "creator", "normalized_cluster_id", "selection_bucket", "performance_tag", "fit_grade", "us_fit_score",
                "views", "likes", "comments", "duration_seconds", "caption", "hook", "situation", "trigger", "central_action", "viewer_question",
                "payoff", "operator_note", "playable")
        if a.get("content_id"):
            reel = next((r for r in data.get("reels") or [] if r.get("content_id") == a["content_id"]), None)
            if not reel:
                raise Fault("not_found", "Source Reel not found", 404)
            SU = self.backend._m("source_use")
            use, _ = SU.cluster_use([reel], cluster=str(reel.get("normalized_cluster_id") or ""))
            return {"owner": p.owner, "reel": {**{k: reel.get(k) for k in keep}, **(use.get(reel.get("content_id")) or {})},
                    "revision": self._reel_rev(state, a["content_id"]),
                    "taggable_fields": sorted(REEL_TAG["properties"])}
        clusters = data.get("clusters") or []
        if a.get("cluster_id"):
            c = next((x for x in clusters if x.get("id") == a["cluster_id"]), None)
            if not c:
                raise Fault("not_found", "Cluster not found", 404)
            reels = [r for r in data.get("reels") or [] if r.get("normalized_cluster_id") == c["id"]]
            off, lim = a.get("offset", 0), a.get("limit", 25)
            use, summary = self.backend._m("source_use").cluster_use(reels, cluster=c["id"])   # v210
            return {"owner": p.owner, "cluster": {k: c.get(k) for k in ("id", "label", "fit_grade", "evidence_level", "original_pattern", "dna",
                                                                         "position_translation", "guardrail", "example_content_ids", "creator_count")},
                    "source_reels": [{**{k: r.get(k) for k in keep}, **(use.get(r.get("content_id")) or {})} for r in reels[off:off + lim]],
                    "total_reels": len(reels), "source_use": summary,
                    "revision": self._cluster_rev(CI, state, c["id"])}
        SU = self.backend._m("source_use")
        tx = SU.texts()
        summaries = {c.get("id"): SU.cluster_use([r for r in data.get("reels") or [] if r.get("normalized_cluster_id") == c.get("id")],
                                                 tx, cluster=str(c.get("id") or ""))[1] for c in clusters}   # v210
        return {"owner": p.owner, "catalog_revision": _digest(sorted(c.get("id") for c in clusters)), "clusters": [{"id": c.get("id"), "label": c.get("label"), "fit_grade": c.get("fit_grade"),
                                                 "reels": sum(1 for r in data.get("reels") or [] if r.get("normalized_cluster_id") == c.get("id")),
                                                 "source_use": summaries.get(c.get("id"))} for c in clusters]}

    def production_factory_update(self, p, a):
        """v210: an account's Production plan (cluster_allocations / weekly_reel_target) via production_factory.update_plan."""
        _owner(p)
        pid, patch = a["profile_id"], dict(a["patch"])

        def work():
            PF = self.backend._m("production_factory")
            current = PF.get_plan(pid)
            if _digest(current) != a["expected_revision"]:
                raise Fault("revision_conflict", "The Production plan changed; read marketing_production_factory again (plan_revision)", 409)
            labels = {str(c.get("id")): str(c.get("label") or "") for c in self.backend._m("cluster_intelligence").dataset().get("clusters") or []}
            for row in patch.get("cluster_allocations") or []:
                cid = str(row["cluster_id"])
                if cid not in labels:
                    raise Fault("not_found", f"Cluster not found: {cid}", 404)
                state = labels[cid].split("|")[0].strip()
                if state.upper().startswith(("MERGED", "FROZEN", "ARCHIVED")):
                    raise Fault("native_validation_failed", f"Cluster {cid} is not active ({state})", 409)
            acct = next((x for x in self.backend._m("control_center").build().get("accounts") or [] if str(x.get("id")) == pid), None)
            if not acct:
                raise Fault("not_found", "Account not found", 404)
            fac = acct.get("factory") or {}
            if not fac.get("available"):
                raise Fault("native_validation_failed", "EC Factory planning unlocks after a Stage B pass or protected Production", 409)
            confirmed = {str(c.get("id")) for c in fac.get("clusters") or []}
            new = {k: patch[k] for k in ("weekly_reel_target", "cluster_allocations") if k in patch}
            reels = int(new.get("weekly_reel_target", current.get("weekly_reel_target") or 0))
            if int(current.get("fresh_ec_target") or 0) + int(current.get("variant_reel_target") or 0) != reels:
                rv = int((self.backend._m("test_design").get()["stages"]["stage_a"].get("rvs_per_ec")) or 2)
                fresh = -(-reels // rv) if reels else 0
                new.update(fresh_ec_target=fresh, variant_reel_target=reels - fresh)
            before = {k: current.get(k) for k in ("weekly_reel_target", "fresh_ec_target", "variant_reel_target", "cluster_allocations")}
            PF.update_plan(pid, new, allowed_cluster_ids=confirmed)
            data = PF._load()
            rec = data["accounts"][pid]
            rec["history"] = (rec.get("history") or [])[-49:] + [{
                "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "by": "mcp:" + p.owner, "request_id": a["request_id"],
                "reason": a["reason"][:500], "owner_instruction": str(a.get("owner_instruction") or "")[:300],
                "from": before, "to": {k: rec.get(k) for k in before}}]
            PF._save(data)
            saved = PF.get_plan(pid)
            ov = sorted(r["cluster_id"] for r in self.backend._m("production_override").list_overrides(pid, active=True))   # v212
            return {"profile_id": pid, "plan": saved, "plan_revision": _digest(saved), "confirmed_production_clusters": sorted(confirmed),
                    "owner_override_clusters": ov}
        return self._mkt_write(p, a, "production_factory_updated", work, grant="production_factory")

    # ---- v212: owner Production override + USR clean-up (core/production_override.py, core/usr_unbind.py) ----
    def production_owner_override(self, p, a):
        self._need_words(a)

        def work():
            r = self.backend._m("production_override").grant(a["profile_id"], a["cluster_id"], format=a.get("format") or "",
                                                             owner_instruction=a["owner_instruction"], reason=a["reason"],
                                                             request_id=a["request_id"], granted_by="mcp:" + p.owner)
            return {"record_id": r["override_id"], "override": r, "owner_override": True}
        return self._mkt_write(p, a, "production_owner_override_granted", work, grant="production_override")

    def production_owner_override_revoke(self, p, a):
        self._need_words(a)
        if not a.get("override_id") and not (a.get("profile_id") and a.get("cluster_id")):
            raise Fault("invalid_arguments", "Pass override_id, or profile_id + cluster_id", 400)

        def work():
            r = self.backend._m("production_override").revoke(override_id=a.get("override_id") or "", profile_id=a.get("profile_id") or "",
                                                              cluster_id=a.get("cluster_id") or "", owner_instruction=a["owner_instruction"],
                                                              reason=a["reason"], request_id=a["request_id"], revoked_by="mcp:" + p.owner)
            return {"record_id": r["override_id"], "override": r}
        return self._mkt_write(p, a, "production_owner_override_revoked", work, grant="production_override")

    def usr_package_unbind(self, p, a):
        self._need_words(a)

        def work():
            r = self.backend._m("usr_unbind").unbind_test(a["test_id"], a["package_id"], a["version"], owner_instruction=a["owner_instruction"],
                                                          reason=a["reason"], actor="mcp:" + p.owner)
            return {"record_id": a["test_id"], **r}
        return self._mkt_write(p, a, "usr_package_unbound", work, grant="usr_cleanup")

    def usr_mappings_clear(self, p, a):
        self._need_words(a)

        def work():
            r = self.backend._m("usr_unbind").clear_mappings(a["package_id"], a["version"], expected_revision=a["expected_revision"],
                                                             owner_instruction=a["owner_instruction"], reason=a["reason"],
                                                             actor="mcp:" + p.owner, clear_ec_ids=list(a.get("clear_ec_ids") or []))
            return {"record_id": a["package_id"], **r}
        return self._mkt_write(p, a, "usr_mappings_cleared", work, grant="usr_cleanup")

    # ---- v213: USR first-frame audit, frame vault, low-USR remakes, weekly USR lessons (core/usr_frame.py, UNPINNED) ----
    def _uf_read(self, fn):
        try:
            return fn(self.backend._m("usr_frame"))
        except ValueError as exc:
            raise Fault("native_validation_failed", str(exc)[:400], 409) from None

    def usr_frame_audit(self, p, a):
        if a["action"] == "skip" and not str(a.get("skip_reason") or "").strip():
            raise Fault("invalid_arguments", "skip needs skip_reason (why the image model / audit cannot run)", 400)
        if a.get("dry_run") is True and a["action"] == "start":
            _owner(p)
            with self.backend._read_context():
                return {"owner": p.owner, **self._uf_read(lambda F: F.start(a["ec_id"], by="mcp:" + p.owner, request_id=a["request_id"],
                                                                           job_id=a.get("job_id") or "", frame_path=a.get("frame_path") or "",
                                                                           test_id=a.get("test_id") or "", dry_run=True))}

        def work():
            F = self.backend._m("usr_frame")
            if a["action"] == "skip":
                r = F.skip(a["ec_id"], reason=a["skip_reason"], by="mcp:" + p.owner, request_id=a["request_id"], job_id=a.get("job_id") or "")
            else:
                r = F.start(a["ec_id"], by="mcp:" + p.owner, request_id=a["request_id"], job_id=a.get("job_id") or "",
                            frame_path=a.get("frame_path") or "", test_id=a.get("test_id") or "")
            return {"record_id": r.get("audit_id") or a["ec_id"], **r}
        return self._mkt_write(p, a, "usr_frame_audit_" + a["action"], work, grant="usr_frame")

    def usr_frame_status(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._uf_read(lambda F: F.status(ec_id=a.get("ec_id") or "", audit_id=a.get("audit_id") or "",
                                                                        job_id=a.get("job_id") or ""))}

    def usr_frame_score_save(self, p, a):
        if not str(a.get("request_id") or "").startswith("grok-analyst-"):
            raise Fault("native_validation_failed", "request_id must start with grok-analyst- (the Analyst's first-frame score)", 400)
        if a.get("score") is None and not a.get("breakdown"):
            raise Fault("invalid_arguments", "pass score or breakdown", 400)

        def work():
            r = self.backend._m("usr_frame").score(a["audit_id"], a["attempt"], value=a.get("score"), breakdown=a.get("breakdown"),
                                                   feedback=a["feedback"], by="mcp:" + p.owner, request_id=a["request_id"],
                                                   must_keep_missing=a.get("must_keep_missing") or None)
            return {"record_id": a["audit_id"], **r}
        return self._mkt_write(p, a, "usr_frame_scored", work, grant="usr_frame")

    def usr_vault(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._uf_read(lambda F: F.vault_view(a["view"], cluster=a.get("cluster") or "", ec_id=a.get("ec_id") or "",
                                                                            limit=int(a.get("limit") or 50)))}

    def usr_lessons_update(self, p, a):
        if a.get("overrides"):
            self._need_words(a)
        elif not str(a.get("request_id") or "").startswith("grok-analyst-") and not str(a.get("owner_instruction") or "").strip():
            raise Fault("native_validation_failed", "routine runs use request_id grok-analyst-...; anyone else passes the owner's words", 400)

        def work():
            r = self.backend._m("usr_frame").lessons_update(dry_run=False, by="mcp:" + p.owner, request_id=a["request_id"],
                                                            overrides=a.get("overrides") or None, owner_instruction=a.get("owner_instruction") or "",
                                                            reason=a["reason"])
            return {"record_id": "usr_lessons_v%s" % r.get("version"), **{k: v for k, v in r.items() if k != "ranking"},
                    "top": r["ranking"][:15]}
        return self._mkt_write(p, a, "usr_lessons_updated", work, grant="usr_frame")

    def usr_market_reel_flag(self, p, a):
        if not str(a.get("request_id") or "").startswith("grok-analyst-"):
            raise Fault("native_validation_failed", "request_id must start with grok-analyst-", 400)

        def work():
            r = self.backend._m("usr_frame").market_flag(a["content_id"], us_signal=a["us_signal"], tags=a["tags"], by="mcp:" + p.owner,
                                                         request_id=a["request_id"], note=a.get("note") or "")
            return {"record_id": r["content_id"], **r}
        return self._mkt_write(p, a, "usr_market_reel_flagged", work, grant="usr_frame")

    def usr_frame_config(self, p, a):
        self._need_words(a)
        if not a.get("patch"):
            raise Fault("invalid_arguments", "patch is empty", 400)

        def work():
            r = self.backend._m("usr_frame").set_config(dict(a["patch"]), owner_instruction=a["owner_instruction"], by="mcp:" + p.owner,
                                                        request_id=a["request_id"], reason=a["reason"])
            return {"record_id": "usr_frame_config", **r}
        return self._mkt_write(p, a, "usr_frame_config_set", work, grant="usr_frame")

    # ---- v220 (task_v220, Vincent 2026-10-28 19:44-20:06 ICT): core/reel_factory.py (UNPINNED) ----
    def _v220_role(self, a, roles, tool):
        rid = str(a.get("request_id") or "")
        if rid.startswith("grok-") and not any(rid.startswith(f"grok-{r}-") for r in roles):
            raise Fault("forbidden", f"{tool}: bots call this only as " + " / ".join(f"grok-{r}-..." for r in roles), 403)

    def reel_brief(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._uf_read(lambda F: self.backend._m("reel_factory").brief_get(a["content_id"]))}

    def reel_brief_save(self, p, a):
        self._v220_role(a, ("analyst",), "marketing_reel_brief_save")

        def work():
            r = self._v196_native(lambda: self.backend._m("reel_factory").brief_save(
                a["content_id"], a["brief"], by="mcp:" + p.owner, request_id=a["request_id"], replace=a.get("replace") is True,
                reason=a["reason"]))
            return {"record_id": r.get("content_id") or a["content_id"], **r}
        return self._mkt_write(p, a, "reel_brief_saved", work, grant="reel_factory")

    def look_library(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._uf_read(lambda F: self.backend._m("reel_factory").library_list(
                a.get("family") or "", include_retired=a.get("include_retired") is True, link=a.get("links") is True))}

    def look_library_save(self, p, a):
        self._v220_role(a, ("producer", "analyst", "strategist", "chief"), "marketing_look_library_save")

        def work():
            r = self._v196_native(lambda: self.backend._m("reel_factory").library_save(
                a["action"], by="mcp:" + p.owner, request_id=a["request_id"], family=a.get("family") or "", tag=a.get("tag") or "",
                description=a.get("description") or "", image_path=a.get("image_path") or "", image_url=a.get("image_url") or "",
                entry_id=a.get("entry_id") or "", dry_run=a.get("dry_run") is True))
            return {"record_id": (r.get("entry") or {}).get("id") or a.get("entry_id") or "look_library", **r}
        return self._mkt_write(p, a, "look_library_" + a["action"], work, grant="reel_factory")

    def outfit_variant_prep(self, p, a):
        self._v220_role(a, ("producer", "chief"), "marketing_outfit_variant_prep")

        def work():
            r = self._v196_native(lambda: self.backend._m("reel_factory").variant_prep(
                a["job_id"], a["ec_id"], by="mcp:" + p.owner, request_id=a["request_id"], video_path=a.get("video_path") or "",
                content_id=a.get("content_id") or "", outfit_id=a.get("outfit_id") or "", winner_note=a.get("winner_note") or "",
                count=int(a.get("count") or 1), dry_run=a.get("dry_run") is True))
            return {"record_id": a["ec_id"], **r}
        return self._mkt_write(p, a, "outfit_variant_prep", work, grant="reel_factory")

    def test_labels(self, p, a):
        _owner(p)
        with self.backend._read_context():
            RF = self.backend._m("reel_factory")
            if a.get("test_id"):
                n = RF.names().get(a["test_id"]) or {}
                return {"owner": p.owner, "test_id": a["test_id"], "label": n.get("name") or RF.test_label(a["test_id"]),
                        "status": n.get("status")}
            return {"owner": p.owner, **RF.labels()}

    # ---- v224 (task_v224, Vincent 2026-10-28 22:04 ICT): core/market_desire.py (UNPINNED) ----
    def _md_read(self, fn):
        try:
            return fn(self.backend._m("market_desire"))
        except LookupError as exc:
            raise Fault("not_found", str(exc)[:300], 404) from None
        except ValueError as exc:
            raise Fault("native_validation_failed", str(exc)[:400], 409) from None
    def _md_analyst(self, a, tool):
        if not str(a.get("request_id") or "").startswith("grok-analyst-"):
            raise Fault("forbidden", f"{tool}: the Grok Analyst saves this (request_id grok-analyst-...)", 403)
    def competitor_reads(self, p, a):
        _owner(p)
        with self.backend._read_context():
            if a.get("handle"):
                def one(M):
                    h = M._handle(a["handle"])
                    row = next((r for r in M.competitors()["competitors"] if r["handle"] == "@" + h), None)
                    if row is None:
                        raise LookupError("no material on @" + h)
                    return {"competitor": row, "stored_read": M.load()["reads"].get(h)}
                return {"owner": p.owner, **self._md_read(one)}
            return {"owner": p.owner, **self._md_read(lambda M: M.competitors())}
    def competitor_read_prep(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._md_read(lambda M: M.prep(a["handle"]))}
    def competitor_read_save(self, p, a):
        self._md_analyst(a, "marketing_competitor_read_save")
        def work():
            r = self._v196_native(lambda: self.backend._m("market_desire").read_save(
                a["handle"], a["read"], fingerprint_seen=a["fingerprint"], by="mcp:" + p.owner, request_id=a["request_id"],
                reason=a["reason"]))
            return {"record_id": (r.get("read") or {}).get("handle") or a["handle"], **r}
        return self._mkt_write(p, a, "competitor_read_saved", work, grant="market_desire")
    # ---- v253 (market-bot-1111, Vincent 2026-11-11): the Market bot, core/market_pack.py + core/market_bot.py (UNPINNED) ----
    def _mb_only(self, a, tool):
        if not str(a.get("request_id") or "").startswith("market-"):
            raise Fault("forbidden", f"{tool}: the Market bot saves this (request_id market-...)", 403)
    def market_pack(self, p, a):
        _owner(p)
        with self.backend._read_context():
            r = self._v196_native(lambda: self.backend._m("market_pack").pack(a["handle"]))
            if not r:
                raise Fault("not_found", "not a watched creator (people add creators on the Sourcing page)", 404)
            return {"owner": p.owner, **r}
    def market_view(self, p, a):
        _owner(p)
        with self.backend._read_context():
            def v():
                MB = self.backend._m("market_bot")
                rec = MB.view()
                try:
                    import json as _j
                    tr = _j.loads((MB.ROOT / "state" / "market_trends.json").read_text(encoding="utf-8"))
                    trends = {"generated_at": tr.get("generated_at"), "rising": tr.get("rising"), "falling": tr.get("falling"),
                              "desire": ((tr.get("dims") or {}).get("desire") or {}).get("items")}
                except Exception:  # noqa: BLE001
                    trends = None
                return {**rec, "score": MB.judge_bets(), "due": MB.due(), "trends": trends}
            return {"owner": p.owner, **self._v196_native(v)}
    def market_card_save(self, p, a):
        self._mb_only(a, "marketing_market_card_save")
        def work():
            r = self._v196_native(lambda: self.backend._m("market_bot").card_save(
                a["handle"], a["card"], fingerprint_seen=a["fingerprint"], by="mcp:" + p.owner, request_id=a["request_id"]))
            return {"record_id": (r.get("card") or {}).get("handle") or a["handle"], **r}
        return self._mkt_write(p, a, "market_card_saved", work, grant="market_card_v2")   # v265: + value proposals, label queue
    # ---- v279 (connector-1203): marketbot-1202 labels + checklist-1203 shadow verdicts (core/market_bot, core/reel_inspector) ----
    def market_labels_save(self, p, a):
        self._mb_only(a, "marketing_market_labels_save")
        def work():
            r = self._v196_native(lambda: self.backend._m("market_bot").labels_save(
                a["handle"], a["labels"], fingerprint_seen=a["fingerprint"], by="mcp:" + p.owner, request_id=a["request_id"]))
            return {"record_id": r.get("handle") or a["handle"], **r}
        return self._mkt_write(p, a, "market_labels_saved", work, grant="market_card_v2")
    def reel_verdict_save(self, p, a):
        if not str(a.get("request_id") or "").startswith("reviewer-"):
            raise Fault("forbidden", "marketing_reel_verdict_save: the Reviewer saves verdicts (request_id reviewer-...)", 403)
        def work():
            RI = self.backend._m("reel_inspector")
            try:
                r = RI.verdict_save(item=a["item"], verdict=a["verdict"], lines=a.get("lines") or [], seconds=a.get("seconds") or "-",
                                    confidence=a["confidence"], saw=a.get("saw") or "", by="mcp:" + p.owner, request_id=a["request_id"])
            except RI.Refused as exc:
                raise Fault("refused", str(exc)[:900], 422)
            return {"record_id": a["item"], **r}
        return self._mkt_write(p, a, "reel_verdict_saved", work, grant="reel_verdicts")
    def market_memo_save(self, p, a):
        self._mb_only(a, "marketing_market_memo_save")
        def work():
            r = self._v196_native(lambda: self.backend._m("market_bot").memo_save(a["memo"], by="mcp:" + p.owner, request_id=a["request_id"]))
            return {"record_id": (r.get("memo") or {}).get("week") or "memo", **r}
        return self._mkt_write(p, a, "market_memo_saved", work, grant="market_desire")
    def market_options_save(self, p, a):
        self._mb_only(a, "marketing_market_options_save")
        def work():
            r = self._v196_native(lambda: self.backend._m("market_bot").options_save(
                a["desire"], a["step"], a["options"], by="mcp:" + p.owner, request_id=a["request_id"]))
            return {"record_id": a["desire"] + ":" + a["step"], **r}
        return self._mkt_write(p, a, "market_options_saved", work, grant="market_desire")
    def market_desire_merge(self, p, a):
        if not str(a.get("request_id") or "").startswith("market-merge-"):
            raise Fault("forbidden", "marketing_market_desire_merge: the merger answers this (request_id market-merge-...)", 403)
        def work():
            r = self._v196_native(lambda: self.backend._m("market_bot").merge_save(
                a["target"], a["action"], into=a.get("into") or "", why=a.get("why") or "", differs_from=a.get("differs_from") or "",
                by="mcp:" + p.owner, request_id=a["request_id"]))
            return {"record_id": r.get("target") or a["target"], **r}
        return self._mkt_write(p, a, "market_desire_merged", work, grant="market_desire")
    # ---- v279 (connector-1203): labeller-1202, core/labeller.py (UNPINNED) ----
    def label_queue(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._v196_native(lambda: self.backend._m("labeller").batch_view(a.get("batch") or None))}
    def label_save(self, p, a):
        if not str(a.get("request_id") or "").startswith("labeller-"):
            raise Fault("forbidden", "marketing_label_save: the Labeller saves labels (request_id labeller-...)", 403)
        def work():
            LB = self.backend._m("labeller")
            try:
                r = LB.save(a["code"], a["label"], by="mcp:" + p.owner, request_id=a["request_id"], model=a.get("model") or "")
            except LB.Refused as exc:
                raise Fault("refused", str(exc)[:900], 422)
            return {"record_id": a["code"], **r}
        return self._mkt_write(p, a, "label_saved", work, grant="labels")
    # ---- v280 (storycar-1203): Story Picker, core/story_picker.py (UNPINNED) ----
    def story_pick_queue(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._v196_native(lambda: self.backend._m("story_picker").queue(a.get("account") or None))}
    def story_pick_save(self, p, a):
        if not str(a.get("request_id") or "").startswith("storypicker-"):
            raise Fault("forbidden", "marketing_story_pick_save: the Story Picker saves picks (request_id storypicker-...)", 403)
        def work():
            SP = self.backend._m("story_picker")
            try:
                r = SP.pick_save(a["account"], a["day"], a["slot"], a["item"], by="mcp:" + p.owner, request_id=a["request_id"],
                                 why=a.get("why") or "")
            except SP.Refused as exc:
                raise Fault("refused", str(exc)[:900], 422)
            return {"record_id": f"{a['account']}:{a['day']}:{a['slot']}", **r}
        return self._mkt_write(p, a, "story_pick_saved", work, grant="story_picks")
    # ---- v265 (poscards-1122 Task 12): positioning cards v2 - core/positioning_codebook, positioning_values, positioning_gold (UNPINNED) ----
    def positioning_codebook(self, p, a):
        _owner(p)
        with self.backend._read_context():
            def v():
                PC = self.backend._m("positioning_codebook")
                book = PC.load()
                try:
                    bank = PC.clusters()
                except Exception as exc:  # noqa: BLE001 - the codebook still answers when the bank cannot be read
                    bank = {"error": type(exc).__name__}
                return {"codebook": book, "rules": book.get("rules"), "clusters": bank}
            return {"owner": p.owner, **self._v196_native(v)}
    def codebook_second_read_save(self, p, a):
        if not str(a.get("request_id") or "").startswith("second-"):
            raise Fault("forbidden", "marketing_codebook_second_read_save: the second blind reader saves this (request_id second-...)", 403)
        def work():
            r = self._v196_native(lambda: self.backend._m("positioning_values").second_read_save(
                a["id"], a["answers"], by="second-reader:mcp:" + p.owner, request_id=a["request_id"]))
            return {"record_id": a["id"], **r}
        return self._mkt_write(p, a, "codebook_second_read_saved", work, grant="positioning_values")
    def gold_pack(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._v196_native(lambda: self.backend._m("positioning_gold").blind_pack(a["handle"]))}
    def gold_read_save(self, p, a):
        if not str(a.get("request_id") or "").startswith("gold-"):
            raise Fault("forbidden", "marketing_gold_read_save: the gold blind read is saved with request_id gold-...", 403)
        def work():
            r = self._v196_native(lambda: self.backend._m("positioning_gold").read_save(
                a["handle"], a["card"], by="mcp:" + p.owner, request_id=a["request_id"]))
            return {"record_id": r.get("handle") or a["handle"], **r}
        return self._mkt_write(p, a, "gold_read_saved", work, grant="positioning_gold")
    # ---- v266 (upbank-1125 Task 2.5): the weekly pattern batch - core/pattern_batch (UNPINNED) ----
    def pattern_batch(self, p, a):
        _owner(p)
        with self.backend._read_context():
            def v():
                PB = self.backend._m("pattern_batch")
                CB = self.backend._m("cluster_bank")
                idx = PB.index()
                weeks = idx.get("weeks") or {}
                wk = a.get("week") or (max(weeks) if weeks else None)
                w = weeks.get(wk) or {}
                parts = [{"part": x.get("k"), "file": x.get("file"), "request_id": x.get("request_id"), "reels": len(x.get("codes") or []),
                          "saved": bool(x.get("saved"))} for x in w.get("parts") or []]
                out = {"week": wk, "parts": parts, "wait_labels": w.get("wait_labels"), "rolled": w.get("rolled")}
                if a.get("part") and wk:
                    out["card"] = PB.card_text(wk, int(a["part"]))
                sup = (PB._read(PB.ROOT / "state" / "source_supply.json", {}) or {}).get("clusters") or {}
                out["patterns"] = PB.patterns(CB.load(), PB._catalog(), sup)[:60]
                return out
            return {"owner": p.owner, **self._v196_native(v)}
    def pattern_batch_save(self, p, a):
        rid = str(a.get("request_id") or "")
        if not (rid.startswith("pattern-") and "-W" in rid and "-p" in rid):
            raise Fault("forbidden", "marketing_pattern_batch_save: request_id is the part's pattern-<week>-p<k>", 403)
        def work():
            r = self._v196_native(lambda: self.backend._m("pattern_batch").save(a["result"], by=a["reader"], request_id=rid))
            return {"record_id": rid, **r}
        return self._mkt_write(p, a, "pattern_batch_saved", work, grant="pattern_batch")
    def desire_bank(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._md_read(lambda M: {**M.bank(), "cluster_desires": M.cluster_desires()})}
    def cluster_desire_save(self, p, a):
        self._md_analyst(a, "marketing_cluster_desire_save")
        def work():
            r = self._v196_native(lambda: self.backend._m("market_desire").cluster_desire_save(
                a["cluster_id"], a["desire_group"], by="mcp:" + p.owner, request_id=a["request_id"], note=a.get("note") or ""))
            return {"record_id": a["cluster_id"], **r}
        return self._mkt_write(p, a, "cluster_desire_set", work, grant="market_desire")
    def model_check(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._md_read(lambda M: M.model_check())}

    # ---- v225 (task_v225, Vincent 2026-10-28 22:36 ICT): desire / POS / model in core/market_desire.py (UNPINNED) ----
    def _v225_role(self, a, role, tool):
        if not str(a.get("request_id") or "").startswith(f"grok-{role}-"):
            raise Fault("forbidden", f"{tool}: the Grok {role.title()} saves this (request_id grok-{role}-...)", 403)
    def _v225_owner_gate(self, a, tool):
        rid = str(a.get("request_id") or "")
        if rid.startswith("grok-") and not rid.startswith("grok-chief-"):
            raise Fault("forbidden", f"{tool}: only the Chief of Staff (grok-chief-...) or the operator records Vincent's decision", 403)
        if len(str(a.get("owner_words") or "").strip()) < 2:
            raise Fault("owner_instruction_required", "Pass owner_words: Vincent's own words, verbatim", 400)
    def _v225_write(self, p, a, event, call, record_id):
        def work():
            r = self._v196_native(lambda: call(self.backend._m("market_desire")))
            return {"record_id": record_id, **r}
        return self._mkt_write(p, a, event, work, grant="market_desire")
    # ---- v230 (task_v230, Vincent 2026-10-29 07:05 ICT): Problems list + ops summary (core/problems.py, core/ops_view.py) ----
    def problems_log(self, p, a):
        def work():
            PB = self.backend._m("problems")
            r = self._v196_native(lambda: PB.log(
                title=a["title"], owner=a["owner"], raised_by=a["raised_by"], kind=a["kind"], details=a.get("details") or "",
                asks_for=a.get("options") or [], recommendation=a.get("recommendation") or "", severity=a.get("severity") or "normal",
                due=a.get("due"), links={k: a.get(k) for k in ("test_id", "profile_id", "ec_id")}, actor="mcp:" + a["raised_by"],
                request_id=a["request_id"]))
            q = r["problem"]
            return {"record_id": q["id"], "merged": bool(r.get("merged")), "existing": bool(r.get("existing")), "count": q.get("count"),
                    "status": q["status"], "owner": q["owner"],
                    "next": "Its card, Self to-do, War Map entry and Calendar event follow within about a minute (ops_summary shows the ids)."}
        return self._mkt_write(p, a, "problem_logged", work, grant="ops")

    def _pb_update(self, p, a):
        PB = self.backend._m("problems")
        if a["action"] == "solve" and not str(a.get("note") or "").strip():
            raise Fault("native_validation_failed", "solve needs a note: what solved it, with the hole.fm record id", 400)
        r = self._v196_native(lambda: PB.update(a["problem_id"], action=a["action"], by="mcp:" + str(a.get("bot") or p.owner),
                                                note=a.get("note") or "", owner=a.get("owner"), until=a.get("until")))
        q = r["problem"]
        return {"record_id": q["id"], "status": q["status"], "owner": q["owner"], "before": r["before"]}

    def problems_update(self, p, a):
        return self._mkt_write(p, a, "problem_updated", lambda: self._pb_update(p, a), grant="ops")

    def problems_summary(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._v196_native(lambda: self.backend._m("problems").summary(a.get("view") or "all"))}

    def ops_summary(self, p, a):
        _owner(p)
        with self.backend._read_context():
            if a.get("view") == "wakes":   # v236: the Chief of Staff tracks the bots through hole.fm, not routines
                return {"owner": p.owner, **self._v196_native(lambda: self.backend._m("wake_dispatch").wake_log())}
            out = {"owner": p.owner, **self._v196_native(lambda: self.backend._m("ops_view").view(a.get("view") or "all", a.get("since")))}
            try:
                out["wakes"] = {b["bot"]: {"status": b["status"], "open": b["open"], "today": b["today"]}
                                for b in self.backend._m("wake_dispatch").status()["bots"]}
            except Exception:  # additive only: the summary never fails on the wake block
                pass
            return out

    def ops_update(self, p, a):
        def work():
            OV, PB = self.backend._m("ops_view"), self.backend._m("problems")
            act, by = a["action"], "mcp:" + str(a.get("bot") or p.owner)
            if act == "production":
                if not a.get("test_id"):
                    raise Fault("native_validation_failed", "production needs test_id", 400)
                return {"record_id": a["test_id"], **self._v196_native(lambda: OV.set_production(a["test_id"], by=by, status=a.get("status"), note=a.get("note")))}
            if act == "routine":
                if not (a.get("bot") and a.get("routine")):
                    raise Fault("native_validation_failed", "routine needs bot and routine", 400)
                return {"record_id": a["bot"] + ":" + a["routine"], **self._v196_native(lambda: OV.set_routine(
                    bot=a["bot"], routine=a["routine"], by=by, times_ict=a.get("times_ict"), every_min=a.get("every_min"),
                    paused=a.get("paused"), note=a.get("note") or ""))}
            if act == "wake_ack":   # v236: a bot reports on the items hole.fm woke it for (core/wake_dispatch.ack validates)
                if not (a.get("wake_id") and a.get("item_ids") and a.get("ack_state") and a.get("bot")):
                    raise Fault("native_validation_failed", "wake_ack needs wake_id, item_ids, ack_state and bot", 400)
                r = self._v196_native(lambda: self.backend._m("wake_dispatch").ack(a["wake_id"], a["item_ids"], a["ack_state"], a["bot"],
                                                                                    note=a.get("note") or "", by="mcp:" + str(a["bot"])))
                return {"record_id": a["wake_id"], **r}
            if not a.get("problem_id"):
                raise Fault("native_validation_failed", act + " needs problem_id", 400)
            if act == "answer_requested":
                r = self._v196_native(lambda: PB.update(a["problem_id"], action="note", by=by, note="answer requested: " + (a.get("note") or "")))
                return {"record_id": a["problem_id"], "status": r["problem"]["status"]}
            return self._pb_update(p, a)
        return self._mkt_write(p, a, "ops_updated", work, grant="ops")

    def system_map(self, p, a):
        # v227 (task_v227, Vincent 2026-10-28 23:04 ICT): read the snapshot core/system_map.py writes (reels-system-map.timer)
        _owner(p)
        with self.backend._read_context():
            d = self._v196_native(lambda: self.backend._m("system_map").snapshot())
        secs = d.get("sections") or []
        edges = d.get("edges") or []
        if a.get("section"):
            secs = [s for s in secs if s.get("id") == a["section"]]
            edges = [e for e in edges if e.get("section") == a["section"]]
        if a.get("problems_only"):
            secs = [{**s, "nodes": [n for n in s.get("nodes") or [] if n.get("status") != "working"]} for s in secs]
            secs = [s for s in secs if s["nodes"]]
            edges = [e for e in edges if e.get("status") != "working"]
        return {"owner": p.owner, **{k: v for k, v in d.items() if k not in ("sections", "edges")}, "sections": secs, "edges": edges}
    def desire_pos(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self._md_read(lambda M: M.overview())}
    def desire_bank_propose(self, p, a):
        if not str(a.get("request_id") or "").startswith("market-"):   # v253: the Market bot may propose too
            self._v225_role(a, "analyst", "marketing_desire_bank_propose")
        return self._v225_write(p, a, "desire_bank_proposed", lambda M: M.bank_propose(
            a["desires"], by="mcp:" + p.owner, request_id=a["request_id"], reason=a["reason"]), "desire_bank")
    def desire_bank_decide(self, p, a):
        self._v225_owner_gate(a, "marketing_desire_bank_decide")
        return self._v225_write(p, a, "desire_bank_decided", lambda M: M.bank_decide(
            a["decision"], version=a["version"], owner_words=a["owner_words"], by="mcp:" + p.owner, request_id=a["request_id"],
            note=a.get("note") or ""), "desire_bank")
    def cluster_tags_propose(self, p, a):
        self._v225_role(a, "analyst", "marketing_cluster_tags_propose")
        return self._v225_write(p, a, "cluster_tags_proposed", lambda M: M.tags_propose(
            a["cluster_id"], desire=a.get("desire"), pos=a.get("pos"), by="mcp:" + p.owner, request_id=a["request_id"],
            note=a.get("note") or ""), a["cluster_id"])
    def cluster_tags_confirm(self, p, a):
        self._v225_role(a, "strategist", "marketing_cluster_tags_confirm")
        return self._v225_write(p, a, "cluster_tags_confirmed", lambda M: M.tags_confirm(
            a["cluster_id"], desire=a.get("desire"), pos=a.get("pos"), by="mcp:" + p.owner, request_id=a["request_id"],
            reason=a["reason"]), a["cluster_id"])
    def pos02_draft_save(self, p, a):
        self._v225_role(a, "strategist", "marketing_pos02_draft_save")
        return self._v225_write(p, a, "pos02_drafted", lambda M: M.pos02_draft_save(
            a["clusters"], hypothesis=a["hypothesis"], by="mcp:" + p.owner, request_id=a["request_id"], bio=a.get("bio") or "",
            grid=a.get("grid") or "", stories=a.get("stories") or "", submit=a.get("submit") is True, reason=a["reason"]), "POS-02")
    def pos02_decide(self, p, a):
        self._v225_owner_gate(a, "marketing_pos02_decide")
        return self._v225_write(p, a, "pos02_decided", lambda M: M.pos02_decide(
            a["decision"], version=a["version"], owner_words=a["owner_words"], by="mcp:" + p.owner, request_id=a["request_id"],
            note=a.get("note") or ""), "POS-02")
    def model_flag_answer(self, p, a):
        self._v225_owner_gate(a, "marketing_model_flag_answer")
        return self._v225_write(p, a, "model_flag_answered", lambda M: M.model_flag_answer(
            a["answer"], owner_words=a["owner_words"], by="mcp:" + p.owner, request_id=a["request_id"]), "model_flag")

    def _cluster_write(self, p, a, op):
        _owner(p)
        from hole_mcp.write_guard import extra_grant
        CI = self.backend._m("cluster_intelligence")
        fingerprint = _digest({"subject": p.subject, "op": op, "args": {k: v for k, v in a.items() if k != "expected_revision"}})
        rev = (lambda st: self._reel_rev(st, a["content_id"])) if op == "tag" else (lambda st: self._cluster_rev(CI, st, a["cluster_id"]))
        with extra_grant("clusters"), CI._lock:
            state = CI._load_state()
            prior = next((r for r in state.get("mcp_receipts") or [] if r.get("request_id") == a["request_id"]), None)
            if prior:
                if prior.get("fingerprint") != fingerprint:
                    raise Fault("request_conflict", "This request ID was already used for a different cluster change", 409)
                return {**prior["result"], "replayed": True}
            if rev(state) != a["expected_revision"]:
                raise Fault("revision_conflict", "The cluster data changed; read marketing_cluster_edit_context again", 409)
            if op == "add" and not any(c.get("id") == a["cluster_id"] for c in CI.dataset().get("clusters") or []):
                raise Fault("not_found", "Cluster not found", 404)
            box, original = {}, CI._write_state
            receipt = {"request_id": a["request_id"], "fingerprint": fingerprint, "by": p.subject, "owner": p.owner, "op": op, "reason": a["reason"],
                       "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

            def write(st, event):
                if rev(CI._load_state()) != a["expected_revision"]:
                    raise Fault("revision_conflict", "The cluster data changed while saving; nothing was written", 409)
                box["before"] = rev(CI._load_state())
                st["mcp_receipts"] = (list(st.get("mcp_receipts") or []) + [receipt])[-200:]
                return original(st, {**event, "origin": "holefm_private_mcp", "by": p.subject, "request_id": a["request_id"], "reason": a["reason"]})
            CI._write_state = write
            try:
                if op == "tag":
                    if a["patch"].get("normalized_cluster_id") and not any(c.get("id") == a["patch"]["normalized_cluster_id"] for c in CI.dataset().get("clusters") or []):
                        raise Fault("not_found", "Target cluster not found", 404)
                    out = CI.update_reel(a["content_id"], dict(a["patch"]))
                else:
                    out = CI.add_reel(a["cluster_id"], dict(a["reel"]))
            except ValueError as exc:
                raise Fault("native_validation_failed", "The cluster service rejected this change: " + str(exc)[:300], 409) from None
            finally:
                CI._write_state = original
            reel = out.get("reel") or {}
            state = CI._load_state()
            result = {"owner": p.owner, "record_id": reel.get("content_id"), "cluster_id": reel.get("normalized_cluster_id"),
                      "changed_fields": sorted((a.get("patch") or {"normalized_cluster_id": a.get("cluster_id")}).keys()),
                      "revision": self._reel_rev(state, reel.get("content_id")) if op == "tag" else self._cluster_rev(CI, state, a["cluster_id"]),
                      "before_revision": a["expected_revision"], "source_evidence_unchanged": True, "replayed": False}
            receipt["result"] = result
            state["mcp_receipts"] = [r for r in state.get("mcp_receipts") or [] if r.get("request_id") != a["request_id"]] + [receipt]
            tmp = CI.OVERRIDES_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(CI.OVERRIDES_PATH)
            return {**result, "reel": {k: reel.get(k) for k in ("content_id", "url", "creator", "normalized_cluster_id", "performance_tag", "fit_grade", "selection_bucket")}}

    def cluster_tag(self, p, a):
        return self._cluster_write(p, a, "tag")

    def cluster_add(self, p, a):
        return self._cluster_write(p, a, "add")

    # ---------------- ICP / Position / Brand Core cards (native parent_cards) ----------------
    def card_context(self, p, a):
        _owner(p)
        PC = self.backend._m("parent_cards")
        with self.backend._read_context():
            d = PC._load()
            active = self.backend._m("business_state").snapshot()
        cards = d.get("cards") or {}
        if not a.get("card_id"):
            return {"owner": p.owner, "active": {k: (active.get(k) or {}).get("id") for k in ("active_icp", "active_position", "active_brand_core")},
                    "cards": [{"id": c.get("id") or k, "kind": c.get("kind"), "name": c.get("name"), "status": c.get("status")} for k, c in sorted(cards.items())]}
        card = cards.get(a["card_id"])
        if not card:
            raise Fault("not_found", "Card not found", 404)
        kind = card["kind"]
        fields = [{"key": k, "label": l, "type": t, "core": c} for k, l, t, c, _h in PC.FIELDS[kind]]
        locked = card.get("status") == "locked"
        return {"owner": p.owner, "card": card, "fields": fields, "revision": _digest(card),
                "edit_rule": ("draft/unlocked: any field" if not locked else
                              "locked ICP: non-core refinements only, with a note" if kind == "ICP" else
                              "locked: no in-place edit (start a new version in the app)")}

    def card_save(self, p, a):
        _owner(p)
        from hole_mcp.write_guard import extra_grant
        PC = self.backend._m("parent_cards")
        fingerprint = _digest({"subject": p.subject, "args": {k: v for k, v in a.items() if k != "expected_revision"}})
        with extra_grant("parent_cards"):
            d = PC._load()
            prior = next((r for r in d.get("mcp_receipts") or [] if r.get("request_id") == a["request_id"]), None)
            if prior:
                if prior.get("fingerprint") != fingerprint:
                    raise Fault("request_conflict", "This request ID was already used for a different card edit", 409)
                return {**prior["result"], "replayed": True}
            card = (d.get("cards") or {}).get(a["card_id"])
            if not card:
                raise Fault("not_found", "Card not found", 404)
            if _digest(card) != a["expected_revision"]:
                raise Fault("revision_conflict", "The card changed; read marketing_positioning_card_context again", 409)
            spec = {k for k, *_ in PC.FIELDS[card["kind"]]}
            unknown = sorted(set(a["fields"]) - spec)
            if unknown:
                raise Fault("invalid_arguments", "Not fields of a " + card["kind"] + " card: " + ", ".join(unknown), 400)
            before = copy.deepcopy(card)
            receipt = {"request_id": a["request_id"], "fingerprint": fingerprint, "by": p.subject, "owner": p.owner, "reason": a["reason"],
                       "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            original = PC._save

            def save(data):
                cur = (PC._load().get("cards") or {}).get(a["card_id"])
                if _digest(cur) != a["expected_revision"]:
                    raise Fault("revision_conflict", "The card changed while saving; nothing was written", 409)
                after = data["cards"][a["card_id"]]
                receipt["result"] = {"owner": p.owner, "record_id": a["card_id"], "replayed": False, "before_revision": a["expected_revision"],
                                     "revision": _digest(after), "changed_fields": [{"field": k, "from": (before.get("fields") or {}).get(k), "to": v}
                                                                                    for k, v in (after.get("fields") or {}).items() if (before.get("fields") or {}).get(k) != v]
                                     + ([{"field": "name", "from": before.get("name"), "to": after.get("name")}] if before.get("name") != after.get("name") else [])}
                data["mcp_receipts"] = (list(data.get("mcp_receipts") or []) + [receipt])[-200:]
                return original(data)
            PC._save = save
            try:
                PC.save_card(a["card_id"], a["fields"], a.get("note") or "", a.get("name"))
            except ValueError as exc:
                raise Fault("native_validation_failed", "The card service refused this edit: " + str(exc)[:300], 409) from None
            finally:
                PC._save = original
            return receipt["result"]

    # ---------------- link pages (bridge config through bridge_admin) ----------------
    _PAGE_KEYS = ("id", "account_id", "enabled", "name", "handle", "bio", "links")

    def link_context(self, p, a):
        _owner(p)
        BA = self.backend._m("bridge_admin")
        code, cfg = BA.get_config()
        if code != 200:
            raise Fault("bridge_unavailable", "The link-page bridge did not return its configuration", 503)
        routes = cfg.get("routes") or []
        if not a.get("page_id"):
            return {"owner": p.owner, "config_revision": cfg.get("revision"), "pages": [{"id": x.get("id"), "account_id": x.get("account_id"), "name": x.get("name"),
                    "enabled": bool(x.get("enabled")), "addresses": [f"{r.get('host')}{r.get('path') or ''}" for r in routes if r.get("page_id") == x.get("id")]}
                    for x in cfg.get("pages") or []]}
        page = next((x for x in cfg.get("pages") or [] if x.get("id") == a["page_id"]), None)
        if not page:
            raise Fault("not_found", "Link page not found", 404)
        return {"owner": p.owner, "page": {k: page.get(k) for k in self._PAGE_KEYS}, "config_revision": cfg.get("revision"),
                "revision": _digest({k: page.get(k) for k in self._PAGE_KEYS}), "live": bool(page.get("enabled"))}

    def link_assign(self, p, a):
        # owner 2026-10-22: attach an existing bridge page to another account (only account_id changes).
        _owner(p)
        from hole_mcp.write_guard import extra_grant
        BA = self.backend._m("bridge_admin"); F = self.backend._m("funnels")
        fingerprint = _digest({"subject": p.subject, "op": "assign", "args": {k: v for k, v in a.items() if k not in ("expected_revision", "preview")}})
        db = _ledger()
        db.execute("CREATE TABLE IF NOT EXISTS link_receipts(request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL, subject TEXT, reason TEXT, at TEXT)")
        prior = db.execute("SELECT fingerprint, result FROM link_receipts WHERE request_id=?", (a["request_id"],)).fetchone()
        if prior and not a.get("preview"):
            if prior["fingerprint"] != fingerprint:
                raise Fault("request_conflict", "This request ID was already used for a different link-page change", 409)
            return {**json.loads(prior["result"]), "replayed": True}
        with self.backend._read_context():
            account = F.profile(a["account_id"])
        if not account:
            raise Fault("not_found", "Account not found (bonus channels: marketing_bonus_account_save)", 404)
        code, cfg = BA.get_config()
        if code != 200:
            raise Fault("bridge_unavailable", "The link-page bridge did not return its configuration", 503)
        page = next((x for x in cfg.get("pages") or [] if x.get("id") == a["page_id"]), None)
        if not page:
            raise Fault("not_found", "Link page not found", 404)
        view = lambda pg: {k: pg.get(k) for k in self._PAGE_KEYS}
        if _digest(view(page)) != a["expected_revision"]:
            raise Fault("revision_conflict", "The link page changed; read marketing_link_page_context again", 409)
        before = page.get("account_id")
        page["account_id"] = a["account_id"]
        host = cfg.get("shared_domain")
        addresses = [f"{r.get('host')}{'' if r.get('path') in (None, '', '/') else r.get('path')}" for r in cfg.get("routes") or []
                     if r.get("page_id") == a["page_id"] and r.get("host") not in ("localhost", "127.0.0.1")]
        result = {"owner": p.owner, "record_id": a["page_id"], "page_id": a["page_id"], "from_account": before,
                  "to_account": a["account_id"], "account_label": account.get("label"), "addresses": addresses,
                  "live": bool(page.get("enabled")), "before_revision": a["expected_revision"], "revision": _digest(view(page)),
                  "preview": bool(a.get("preview")), "untouched": ["name", "bio", "links", "photos", "style", "routes", "protection", "enabled"],
                  "replayed": False}
        if a.get("preview") or before == a["account_id"]:
            return {**result, "saved": False, **({"note": "Already assigned to this account."} if before == a["account_id"] else {})}
        with extra_grant("bridge_config"):
            try:
                code, out = BA.save_config(cfg)
            except BA.BridgeError as exc:
                raise Fault("bridge_rejected", str(exc)[:300], 409 if exc.status in (400, 409, 413) else 503) from None
        if code == 409:
            raise Fault("revision_conflict", "Someone saved the link pages in the meantime; nothing was changed", 409)
        if code != 200:
            raise Fault("bridge_rejected", "The bridge refused the change: " + json.dumps(out)[:300], 409)
        result = {**result, "saved": True, "config_revision": out.get("revision")}
        db.execute("INSERT INTO link_receipts VALUES(?,?,?,?,?,?)", (a["request_id"], fingerprint, json.dumps(result), p.subject, a["reason"],
                                                                     time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
        return result

    def funnel_test_start(self, p, a):
        """Owner 2026-10-25 (R12): one link-page change as a funnel test with automatic rollback."""
        import copy as _copy
        _owner(p)
        if str(a.get("request_id") or "").startswith("grok-"):   # v179 (Vincent 2026-10-26): funnel work stays human
            raise Fault("autopilot_rule_refused", "funnel work stays human (Vincent 2026-10-26): Growth only raises funnel ideas "
                        "with marketing_autopilot_raise; Vincent or Elle starts a funnel test", 409)
        try:
            basis = AG.check("R12", a["request_id"], a.get("owner_instruction") or "")
        except AG.Refused as exc:
            raise Fault("autopilot_rule_refused", str(exc)[:300], 409) from None
        with self.backend._read_context():
            FT = self.backend._m("funnel_tests")
            if FT.running() and not a.get("preview"):
                t = FT.running()[0]
                raise Fault("autopilot_rule_refused", f"one funnel test at a time: {t['id']} runs until {t['ends_at']}", 409)
        BA = self.backend._m("bridge_admin")
        code, cfg = BA.get_config()
        if code != 200:
            raise Fault("bridge_unavailable", "The link-page bridge did not return its configuration", 503)
        before = _copy.deepcopy(next((x for x in cfg.get("pages") or [] if x.get("id") == a["page_id"]), None))
        if not before:
            raise Fault("not_found", "Link page not found", 404)
        res = self.link_update(p, {k: a[k] for k in ("page_id", "patch", "expected_revision", "request_id", "reason")})
        if not res.get("saved") or res.get("replayed"):
            return {**res, "funnel_test": None if not res.get("replayed") else "already recorded"}
        code, cfg = BA.get_config()
        after = next((x for x in cfg.get("pages") or [] if x.get("id") == a["page_id"]), None) or {}
        hours = int(AG.effective().get("rollback_hours") or 72)

        def work():
            rec = self.backend._m("funnel_tests").start(test_id="ft-" + a["request_id"][-40:], page_id=a["page_id"],
                                                        account_id=before.get("account_id"), before=before, after=after,
                                                        hypothesis=a["hypothesis"], by=basis, hours=hours)
            return {"record_id": rec["id"], "ends_at": rec["ends_at"], "change": rec["change"]}
        ft = self._mkt_write(p, {**a, "request_id": a["request_id"][:110] + ":ft"}, "funnel_test_started", work, grant="funnel_tests")
        return {**res, "funnel_test": ft, "basis": basis}

    def link_update(self, p, a):
        _owner(p)
        import sqlite3
        from hole_mcp.write_guard import extra_grant
        BA = self.backend._m("bridge_admin")
        fingerprint = _digest({"subject": p.subject, "args": {k: v for k, v in a.items() if k not in ("expected_revision", "preview")}})
        db = _ledger()
        try:
            db.execute("CREATE TABLE IF NOT EXISTS link_receipts(request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL, subject TEXT, reason TEXT, at TEXT)")
            prior = db.execute("SELECT fingerprint, result FROM link_receipts WHERE request_id=?", (a["request_id"],)).fetchone()
            if prior and not a.get("preview"):
                if prior["fingerprint"] != fingerprint:
                    raise Fault("request_conflict", "This request ID was already used for a different link-page edit", 409)
                return {**json.loads(prior["result"]), "replayed": True}
            code, cfg = BA.get_config()
            if code != 200:
                raise Fault("bridge_unavailable", "The link-page bridge did not return its configuration", 503)
            page = next((x for x in cfg.get("pages") or [] if x.get("id") == a["page_id"]), None)
            if not page:
                raise Fault("not_found", "Link page not found", 404)
            view = lambda pg: {k: pg.get(k) for k in self._PAGE_KEYS}
            if _digest(view(page)) != a["expected_revision"]:
                raise Fault("revision_conflict", "The link page changed; read marketing_link_page_context again", 409)
            before = copy.deepcopy(page)
            for k in ("name", "handle", "bio"):
                if k in a["patch"]:
                    page[k] = a["patch"][k]
            for lp in a["patch"].get("links") or []:
                link = next((x for x in page.setdefault("links", []) if x.get("id") == lp["id"]), None)
                if link is None:
                    if not lp.get("title") or not lp.get("destination_url"):
                        raise Fault("invalid_arguments", f"New link {lp['id']} needs a title and destination_url", 400)
                    link = {"id": lp["id"], "title": "", "image_path": None, "destination_url": "", "visible": True, "adult": bool((page["links"] or [{}])[0].get("adult"))}
                    page["links"].append(link)
                for k in ("title", "destination_url", "visible"):
                    if k in lp:
                        link[k] = lp[k]
            changes = [{"field": k, "from": before.get(k), "to": page.get(k)} for k in ("name", "handle", "bio", "links") if before.get(k) != page.get(k)]
            result = {"owner": p.owner, "record_id": a["page_id"], "changed_fields": changes, "live": bool(page.get("enabled")),
                      "before_revision": a["expected_revision"], "revision": _digest(view(page)), "preview": bool(a.get("preview")),
                      "untouched": ["enabled", "routes", "domains", "protection", "style", "photos"], "replayed": False}
            if a.get("preview") or not changes:
                return {**result, "saved": False}
            with extra_grant("bridge_config"):
                try:
                    code, out = BA.save_config(cfg)
                except BA.BridgeError as exc:
                    raise Fault("bridge_rejected", str(exc)[:300], 409 if exc.status in (400, 409, 413) else 503) from None
            if code == 409:
                raise Fault("revision_conflict", "Someone saved the link pages in the meantime; nothing was changed", 409)
            if code != 200:
                raise Fault("bridge_rejected", "The bridge refused the update: " + json.dumps(out)[:300], 409)
            result = {**result, "saved": True, "config_revision": out.get("revision")}
            db.execute("INSERT INTO link_receipts VALUES(?,?,?,?,?,?)", (a["request_id"], fingerprint, json.dumps(result), p.subject, a["reason"],
                                                                         time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
            return result
        finally:
            db.close()

    def link_create(self, p, a):
        """create (look + protection from a template page) or duplicate (everything copied) one link page."""
        _owner(p)
        from hole_mcp.write_guard import extra_grant
        BA = self.backend._m("bridge_admin"); F = self.backend._m("funnels")
        op = "duplicate" if a.get("source_page_id") else "create"
        fingerprint = _digest({"subject": p.subject, "op": op, "args": {k: v for k, v in a.items() if k != "preview"}})
        db = _ledger()
        try:
            db.execute("CREATE TABLE IF NOT EXISTS link_receipts(request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL, subject TEXT, reason TEXT, at TEXT)")
            prior = db.execute("SELECT fingerprint, result FROM link_receipts WHERE request_id=?", (a["request_id"],)).fetchone()
            if prior and not a.get("preview"):
                if prior["fingerprint"] != fingerprint:
                    raise Fault("request_conflict", "This request ID was already used for a different link-page change", 409)
                return {**json.loads(prior["result"]), "replayed": True}
            with self.backend._read_context():
                account = F.profile(a["account_id"])
            if not account:
                raise Fault("not_found", "Account not found: add it first (bonus accounts: marketing_bonus_account_save)", 404)
            code, cfg = BA.get_config()
            if code != 200:
                raise Fault("bridge_unavailable", "The link-page bridge did not return its configuration", 503)
            pages, routes, host = cfg.setdefault("pages", []), cfg.setdefault("routes", []), cfg.get("shared_domain")
            if not host:
                raise Fault("bridge_unavailable", "The bridge has no shared domain configured", 503)
            new_id = a["new_page_id"]
            if any(x.get("id") == new_id for x in pages):
                raise Fault("conflict", f"A link page called {new_id} already exists", 409)
            path = "/" + str(a.get("path") or new_id).strip("/")
            taken = next((r for r in routes if r.get("host") == host and (r.get("path") or "/") == path), None)
            if taken:
                raise Fault("conflict", f"{host}{path} already points to page {taken.get('page_id')}; pick another path", 409)
            if op == "duplicate":
                src = next((x for x in pages if x.get("id") == a["source_page_id"]), None)
                if not src:
                    raise Fault("not_found", "Source link page not found", 404)
            else:
                tid = a.get("template_page_id")
                src = next((x for x in pages if x.get("id") == tid), None) if tid else \
                    next((x for x in pages if x.get("enabled")), None) or (pages[0] if pages else None)
                if not src:
                    raise Fault("not_found", "No template page to copy the look and protection from", 404)
            dest = a["destination_url"]
            if not a.get("allow_shared_destination"):
                for x in pages:
                    if any(str(l.get("destination_url") or "").rstrip("/") == dest.rstrip("/") for l in x.get("links") or []):
                        raise Fault("shared_destination", f"Page {x.get('id')} already sends to {dest}: give this account its own"
                                    " Stacked link (or pass allow_shared_destination)", 409)
            page = copy.deepcopy(src)
            page.update(id=new_id, account_id=a["account_id"], enabled=bool(a.get("enabled", True)), source=None)
            for k in ("name", "handle", "bio"):
                if a.get(k) is not None:
                    page[k] = a[k]
            links = page.setdefault("links", [])
            if op == "create":
                base = (links or [{}])[0]
                page["links"] = [{"id": "main", "title": a.get("link_title") or base.get("title") or "Open",
                                  "image_path": base.get("image_path"), "destination_url": dest, "visible": True,
                                  "adult": bool(base.get("adult"))}]
            elif links:
                main = next((l for l in links if l.get("id") == "main"), links[0])
                main["destination_url"] = dest
            else:
                page["links"] = [{"id": "main", "title": "Open", "image_path": None, "destination_url": dest, "visible": True, "adult": False}]
            pages.append(page)
            routes.append({"host": host, "path": path, "page_id": new_id})
            result = {"owner": p.owner, "op": op, "record_id": new_id, "page_id": new_id, "account_id": a["account_id"],
                      "account_label": account.get("label"), "address": f"https://{host}{path}", "copied_from": src.get("id"),
                      "live": bool(page["enabled"]), "main_destination": dest, "preview": bool(a.get("preview")),
                      "page": {k: page.get(k) for k in self._PAGE_KEYS}, "replayed": False}
            if a.get("preview"):
                return {**result, "saved": False}
            with extra_grant("bridge_config"):
                try:
                    code, out = BA.save_config(cfg)
                except BA.BridgeError as exc:
                    raise Fault("bridge_rejected", str(exc)[:300], 409 if exc.status in (400, 409, 413) else 503) from None
            if code == 409:
                raise Fault("revision_conflict", "Someone saved the link pages in the meantime; nothing was changed", 409)
            if code != 200:
                raise Fault("bridge_rejected", "The bridge refused the new page: " + json.dumps(out)[:300], 409)
            result = {**result, "saved": True, "config_revision": out.get("revision"), "changed_fields": [{"field": op, "to": new_id}]}
            db.execute("INSERT INTO link_receipts VALUES(?,?,?,?,?,?)", (a["request_id"], fingerprint, json.dumps(result), p.subject, a["reason"],
                                                                         time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
            return result
        finally:
            db.close()

    def bonus_channels(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("funnels").bonus_channels(a.get("window") or "month")}

    _SL_KEYS = ("request_id", "account_id", "platform", "name", "status", "url", "long_url", "code", "tracking_link_id",
                "destination", "recorded", "error", "at", "updated")

    def stacked_link_create(self, p, a):
        try:  # owner 2026-10-25: autopilot rule R12 for bot calls
            AG.check("R12", a["request_id"], a.get("owner_instruction") or "")
        except AG.Refused as exc:
            raise Fault("autopilot_rule_refused", str(exc)[:300], 409) from None
        a = {k: v for k, v in a.items() if k != "owner_instruction"}

        def work():
            SL = self.backend._m("stacked_links")
            rec = SL.enqueue(a["account_id"], request_id=a["request_id"], name=a.get("name") or "", actor="mcp:" + p.owner)
            rec = SL.wait(a["request_id"], a.get("wait_seconds", 25)) or rec
            out = {k: rec.get(k) for k in self._SL_KEYS}
            nxt = {"created": "Use url as the bridge page's destination_url (marketing_link_page_duplicate).",
                   "queued": "Still queued: read it with marketing_stacked_links (request_id) in a minute.",
                   "sending": "Being created now: read it with marketing_stacked_links (request_id) in a minute."}
            return {"record_id": a["request_id"], "link": out,
                    "next": nxt.get(rec.get("status"), "Not created: report the error; ask again with a new request_id.")}
        return self._mkt_write(p, a, "stacked_link_create", work, grant="stacked_links")

    def stacked_links(self, p, a):
        _owner(p)
        if a.get("view") == "accounts":
            import re as _re
            with self.backend._read_context():
                rows = self.backend._m("funnels").account_source_mappings().get("profiles") or []
                try:
                    code, cfg = self.backend._m("bridge_admin").get_config()
                except Exception:
                    code, cfg = 0, {}
            codes = {}
            for pg in (cfg.get("pages") or []) if code == 200 else []:
                for ln in pg.get("links") or []:
                    m = _re.search(r"/l/([A-Za-z0-9]+)", str(ln.get("destination_url") or ""))
                    if m and pg.get("account_id"):
                        codes.setdefault(pg["account_id"], []).append({"page_id": pg.get("id"), "code": m.group(1),
                                                                       "url": "https://www.stacked.com/l/" + m.group(1)})
            return {"owner": p.owner, "accounts": [{"profile_id": r.get("profile_id"), "label": r.get("profile_label"),
                                                    "platform": r.get("platform"), "stacked_link_names": r.get("stacked_link_ids") or [],
                                                    "bio_page_links": codes.get(r.get("profile_id"), []),
                                                    "issues": (r.get("integrity") or {}).get("issues") or []} for r in rows],
                    "note": "Names are the Stacked tracking-link names mapped on the Funnel page; bio_page_links are the codes"
                            " the account's live bio page sends visitors to. An account with neither has no link yet."}
        with self.backend._read_context():
            SL = self.backend._m("stacked_links")
            if a.get("request_id"):
                rec = SL.get(a["request_id"])
                if not rec:
                    raise Fault("not_found", "No Stacked link request with that request_id", 404)
                rows = [rec]
            else:
                rows = SL.recent(int(a.get("limit") or 20), a.get("account_id") or "")
            mapped = []
            if not a.get("request_id"):
                # v163: links mapped on the Funnel page (e.g. the IG Stacked links) were never requests; list them too
                try:
                    profs = self.backend._m("funnels").account_source_mappings().get("profiles") or []
                except Exception:
                    profs = []
                for r in profs:
                    if a.get("account_id") and r.get("profile_id") != a["account_id"]:
                        continue
                    if r.get("stacked_link_ids"):
                        mapped.append({"profile_id": r.get("profile_id"), "label": r.get("profile_label"), "platform": r.get("platform"),
                                       "stacked_link_names": r.get("stacked_link_ids")})
        out = {"owner": p.owner, "requests": [{k: r.get(k) for k in self._SL_KEYS} for r in rows]}
        if not a.get("request_id"):
            out["mapped_links"] = mapped
            out["note"] = ("requests = links created through marketing_stacked_link_create. mapped_links = the Stacked tracking"
                           " links mapped to each account on the Funnel page (made in Stacked directly, so they have no request);"
                           " codes and bio pages: view accounts.")
        return out

    def bonus_account_save(self, p, a):
        def work():
            F = self.backend._m("funnels")
            if a.get("account_id"):
                row = F.profile(a["account_id"])
                if not row or not row.get("bonus_of"):
                    raise Fault("not_found", "Bonus account not found", 404)
                patch = {k: a[k] for k in ("label", "handle") if a.get(k) is not None}
                if a.get("ig_account_id"):
                    patch["bonus_of"] = a["ig_account_id"]
                if a.get("stacked_link_ids") is not None:
                    patch["stacked_link_ids"] = a["stacked_link_ids"]
                if patch:
                    row = F.update_profile(a["account_id"], patch)
                if a.get("archived") is not None:
                    row = F.archive_profile(a["account_id"], bool(a["archived"]))
            else:
                missing = [k for k in ("ig_account_id", "platform", "label") if not a.get(k)]
                if missing:
                    raise Fault("invalid_arguments", "A new bonus account needs " + ", ".join(missing), 400)
                row = F.create_profile({"label": a["label"], "platform": a["platform"], "bonus_of": a["ig_account_id"],
                                        "handle": a.get("handle"), "stacked_link_ids": a.get("stacked_link_ids") or []})
            return {"record_id": row.get("id"), "account": {k: row.get(k) for k in ("id", "label", "platform", "handle", "bonus_of",
                                                                                    "stacked_link_match", "archived")}}
        return self._mkt_write(p, a, "bonus_account_saved", work)

    # ---------------- Reel database (native reel_workspace + reel_lineage + Zernio My Reels) ----------------
    _ORIGIN = {"direct_copy": "Direct Copy", "adapted": "Reference-led", "reference_led": "Reference-led", "faithful_adaptation": "Reference-led",
               "remix": "Remix", "source_mechanic_remix": "Remix", "multi_source_dna_synthesis": "Remix", "original": "Original"}
    _STATS = {"views": "views", "reach": "reach", "likes": "likes", "comments": "comments", "shares": "shares", "saves": "saves",
              "follows": "follows", "profile_visits": "profileViews", "link_clicks": "websiteClicks", "avg_watch_seconds": "igReelsAvgWatchTime"}
    _READ_STATS = ("views", "reach", "likes", "comments", "shares", "saves", "follows", "profile_visits", "link_clicks", "us_pct",
                   "three_second_watch_pct", "skip_pct", "avg_watch_seconds")

    def _stats(self, post, read_row):
        out, src = {}, []
        if post:
            m = post.get("metrics") or {}
            out = {k: m.get(z) for k, z in self._STATS.items() if m.get(z) is not None and k != "avg_watch_seconds"}
            if m.get("igReelsAvgWatchTime") is not None:   # Zernio reports milliseconds
                out["avg_watch_seconds"] = round(m["igReelsAvgWatchTime"] / 1000, 1)
            if m.get("reelsSkipRate") is not None:
                out["skip_pct"] = m["reelsSkipRate"]
            if out:
                src.append("zernio_feed")
        if read_row:
            extra = {k: read_row[k] for k in self._READ_STATS if read_row.get(k) is not None and k not in out}
            if extra:
                out.update(extra); src.append("test_read:" + read_row["_test"])
        return (out or None), src

    def _origin(self, card):
        sf = card.get("source_fidelity") or {}
        mode = sf.get("adaptation_mode") or sf.get("mode") or card.get("material_origin")
        if card.get("stage") in ("account_qualification", "stage_a") or mode == "direct_copy":
            return "Direct Copy"
        return self._ORIGIN.get(str(mode or "").lower(), str(mode or "unknown"))

    def _feed(self, S, RL, profile_id, cache):
        if profile_id not in cache:
            data = S.get_my_reels(profile_id) if profile_id else {}
            cache[profile_id] = {RL.canonical_url(r.get("url")): r for r in (data or {}).get("reels") or [] if r.get("url")}
        return cache[profile_id]

    def reel_db(self, p, a):
        _owner(p)
        RW, RL = self.backend._m("reel_workspace"), self.backend._m("reel_lineage")
        S = RW.S
        status = a.get("status", "all")
        with self.backend._read_context():
            cards = RW._read()["cards"]
            cache, rows = {}, []
            reads = {}
            for camp in S.get_campaigns():
                for rr in (camp.get("qualification_read") or {}).get("rows") or []:
                    if rr.get("reel_url") and rr.get("status") != "removed":
                        reads.setdefault(RL.canonical_url(rr["reel_url"]), {**rr, "_test": camp.get("id")})
            for c in cards:
                work = c.get("workspace") or {}
                if work.get("deleted_at") or (a.get("ec_id") and c.get("id") != a["ec_id"]):
                    continue
                tests = [t.get("test_id") for t in work.get("test_assignments") or []]
                profile = work.get("profile_id")
                if a.get("test_id") and a["test_id"] not in tests:
                    continue
                if a.get("profile_id") and a["profile_id"] != profile:
                    continue
                feed = self._feed(S, RL, profile, cache)
                for v in c.get("variants") or [{"id": None}]:
                    url = v.get("published_url")
                    post = feed.get(RL.canonical_url(url)) if url else None
                    stats, stats_src = self._stats(post, reads.get(RL.canonical_url(url)) if url else None)
                    removed = bool(url and (RL.get(profile, url) or {}).get("post_status") == "removed")
                    state = "removed" if removed else "published" if url else "produced" if v.get("output") else "approved" if work.get("status") == "approved" else work.get("status") or c.get("status")
                    if status == "published" and not url or status == "unpublished" and url or status in ("approved", "produced") and state != status:
                        continue
                    rows.append({"ec_id": c.get("id"), "rv_id": v.get("id"), "title": (c.get("story") or {}).get("title") if isinstance(c.get("story"), dict) else c.get("premise"),
                                 "stage": c.get("stage"), "origin": self._origin(c), "strategy_cluster": c.get("strategy_cluster"), "format": c.get("format"),
                                 "profile_id": profile, "tests": tests, "state": state, "ec_status": work.get("status") or c.get("status"),
                                 "output_url": v.get("output"), "qa_status": v.get("qa_status"), "published_url": url, "published_at": v.get("published_at"),
                                 "test_link": (v.get("publication_sync") or {}).get("status"), "archived": bool(work.get("archived_at")),
                                 "stats": stats, "stats_sources": stats_src, "in_zernio_feed": bool(post),
                                 "insights": bool(post and post.get("instagram_insights")),
                                 "revision": int(work.get("revision") or 0)})
        off, lim = a.get("offset", 0), a.get("limit", 25)
        counts = {k: sum(1 for r in rows if r["state"] == k) for k in ("approved", "produced", "published", "removed")}
        linked = {RL.canonical_url(r["published_url"]) for r in rows if r.get("published_url")}
        unlinked = [{"post_url": u, "test_id": r["_test"], "n": r.get("n"), "ec_id": r.get("ec_id"), "rv_id": r.get("rv_id")}
                    for u, r in reads.items() if u not in linked]
        return {"owner": p.owner, "total": len(rows), "counts": counts, "reels": rows[off:off + lim],
                "origin_mix": {o: sum(1 for r in rows if r["origin"] == o) for o in sorted({r["origin"] for r in rows})},
                "published_posts_not_linked_to_an_ec": {"count": len(unlinked), "sample": unlinked[:10]},
                "note": "Stats come from the saved Zernio feed, else the Test's qualification read for the same post; media files are never stored here."}

    def _reel_write(self, p, a, op, work):
        _owner(p)
        from hole_mcp.write_guard import extra_grant
        RW = self.backend._m("reel_workspace")
        fingerprint = _digest({"subject": p.subject, "op": op, "args": a})
        db = _ledger()
        try:
            db.execute("CREATE TABLE IF NOT EXISTS reel_receipts(request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL, subject TEXT, reason TEXT, at TEXT)")
            key = p.subject + ":" + a["request_id"]
            prior = db.execute("SELECT fingerprint, result FROM reel_receipts WHERE request_id=?", (key,)).fetchone()
            if prior:
                if prior["fingerprint"] != fingerprint:
                    raise Fault("request_conflict", "This request ID was already used for a different Reel change", 409)
                return {**json.loads(prior["result"]), "replayed": True}
            with extra_grant("reel_workspace"):
                try:
                    card = work(RW)
                except RW.RevisionConflict as exc:
                    raise Fault("revision_conflict", str(exc)[:300], 409) from None
                except (KeyError, ValueError) as exc:
                    raise Fault("native_validation_failed", "The Reel Workspace refused this: " + str(exc)[:400], 409) from None
            w = card.get("workspace") or {}
            v = next((x for x in card.get("variants") or [] if x.get("id") == a.get("rv_id")), {})
            result = {"owner": p.owner, "record_id": card.get("id"), "rv_id": a.get("rv_id"), "revision": int(w.get("revision") or 0),
                      "before_revision": a["expected_revision"], "tests": [t.get("test_id") for t in w.get("test_assignments") or []],
                      "output_url": v.get("output"), "qa_status": v.get("qa_status"), "published_url": v.get("published_url"),
                      "test_link": (v.get("publication_sync") or {}).get("status"), "changed_fields": [{"field": op}], "replayed": False}
            db.execute("INSERT INTO reel_receipts VALUES(?,?,?,?,?,?)", (key, fingerprint, json.dumps(result), p.subject, a["reason"],
                                                                        time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
            return result
        finally:
            db.close()

    def reel_assign(self, p, a):
        return self._reel_write(p, a, "test_assignment", lambda RW: RW.assign_test(a["ec_id"], a["test_id"], expected_revision=a["expected_revision"], actor="holefm_private_mcp"))

    def _test_step(self, p, a, op, work, grant=None, decision=False):
        """Run one native Test action under the Tests lock after checking the Test revision; idempotent receipt."""
        _owner(p)
        from hole_mcp.write_guard import extra_grant
        from contextlib import nullcontext
        S = self.backend._m("state"); F = self.backend._m("funnels")
        rev = lambda row: hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
        fingerprint = _digest({"subject": p.subject, "op": op, "args": a})
        db = _ledger()
        try:
            db.execute("CREATE TABLE IF NOT EXISTS test_step_receipts(request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL, subject TEXT, reason TEXT, at TEXT)")
            key = p.subject + ":" + a["request_id"]
            prior = db.execute("SELECT fingerprint, result FROM test_step_receipts WHERE request_id=?", (key,)).fetchone()
            if prior:
                if prior["fingerprint"] != fingerprint:
                    raise Fault("request_conflict", "This request ID was already used for a different Test change", 409)
                return {**json.loads(prior["result"]), "replayed": True}
            who = self._decision_actor(p, a, op) if decision else None   # v273 (H22-fix): refused here, nothing written
            with S.campaigns_lock():
                raw = S.get_campaign(a["test_id"])
                if raw is None:
                    raise Fault("not_found", "Test not found in this workspace", 404)
                if raw.get("archived"):
                    raise Fault("test_archived", "Restore this archived Test in Test management first", 409)
                if rev(raw) != a["expected_revision"]:
                    raise Fault("revision_conflict", "The Test changed; read marketing_test_detail again", 409)
                with (extra_grant(grant) if grant else nullcontext()):
                    try:
                        out = work(S, F, raw)
                    except PermissionError as exc:
                        raise Fault("owner_review_required", str(exc)[:400] + " (pass owner_approved only on the owner's exact instruction)", 409) from None
                    except (KeyError, TypeError, ValueError) as exc:
                        raise Fault("native_validation_failed", "The app refused this: " + str(exc)[:400], 409) from None
                row = S.get_campaign((out or {}).get("id") or a["test_id"]) or {}
                active = (S.get_business_state() or {}).get("test_id")
            result = {"owner": p.owner, "test_id": a["test_id"], "result_test_id": row.get("id"), "revision": rev(row) if row else None,
                      "before_revision": a["expected_revision"], "stage": row.get("ofm_stage") or row.get("stage"),
                      "versions": [str(v.get("version")) for v in row.get("variants") or []], "failed": bool(row.get("failed")),
                      "active_test_id": active, "changed_fields": [{"field": op}], "replayed": False,
                      **({"decided_by": who} if who else {})}
            db.execute("INSERT INTO test_step_receipts VALUES(?,?,?,?,?,?)", (key, fingerprint, json.dumps(result), p.subject, a["reason"],
                                                                             time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
            return result
        finally:
            db.close()

    def test_new_version(self, p, a):
        if "pvr" in str((a.get("patch") or {}).get("ofm_stage") or "").lower():   # v221 (Vincent 2026-10-28): no PVR repairs
            raise Fault("native_validation_failed", "No PVR repairs (Vincent 2026-10-28): a PVR miss = the lesson + the next source", 400)
        return self._test_step(p, a, "new_version", lambda S, F, raw: F.create_campaign_version(a["test_id"], dict(a.get("patch") or {}), owner_approved=a.get("owner_approved") is True))

    def test_activate(self, p, a):
        def work(S, F, raw):
            BS = self.backend._m("business_state")
            BS.bind_campaign(raw, owner_approved=a.get("owner_approved") is True)
            return raw
        return self._test_step(p, a, "activated", work, grant="business_state")

    def test_start_production(self, p, a):
        def work(S, F, raw):
            if str((S.get_business_state() or {}).get("test_id") or "") != a["test_id"]:
                raise ValueError("Activate this Stage A Test before starting Production")
            c = F.start_production_from_a(a["test_id"])
            if c:
                self.backend._m("business_state").bind_campaign(c)
            return c
        return self._test_step(p, a, "production_started", work, grant="business_state", decision=True)

    def test_failed_set(self, p, a):
        return self._test_step(p, a, "failed" if a["failed"] else "unfailed", lambda S, F, raw: F.fail_campaign(a["test_id"], a.get("failure_reason") or "", a["failed"]),
                               decision=True)

    def _mkt_write(self, p, a, op, work, grant=None):
        """One native Marketing action with an idempotent receipt, under an optional per-call write grant."""
        _owner(p)
        from hole_mcp.write_guard import extra_grant
        from contextlib import nullcontext
        fingerprint = _digest({"subject": p.subject, "op": op, "args": a})
        db = _ledger()
        try:
            db.execute("CREATE TABLE IF NOT EXISTS mkt_receipts(request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL, subject TEXT, reason TEXT, at TEXT)")
            key = p.subject + ":" + a["request_id"]
            prior = db.execute("SELECT fingerprint, result FROM mkt_receipts WHERE request_id=?", (key,)).fetchone()
            if prior:
                if prior["fingerprint"] != fingerprint:
                    raise Fault("request_conflict", "This request ID was already used for a different change", 409)
                return {**json.loads(prior["result"]), "replayed": True}
            with (extra_grant(grant) if grant else nullcontext()):
                try:
                    result = work()
                except Fault:
                    raise
                except (KeyError, TypeError, ValueError) as exc:
                    code = "revision_conflict" if "changed" in str(exc).lower() and "reload" in str(exc).lower() else "native_validation_failed"
                    raise Fault(code, "The app refused this: " + str(exc)[:400], 409) from None
                except PermissionError as exc:  # v203: a write-guard refusal is named, not the catalog 503
                    raise Fault("forbidden", "The write guard refused this native write: " + str(exc)[:300], 403) from None
                except Exception as exc:
                    if type(exc).__name__ == "Conflict":
                        raise Fault("revision_conflict", str(exc)[:300], 409) from None
                    raise
            result = {"owner": p.owner, **result, "changed_fields": [{"field": op}], "replayed": False}
            db.execute("INSERT INTO mkt_receipts VALUES(?,?,?,?,?,?)", (key, fingerprint, json.dumps(result, default=str), p.subject, a["reason"],
                                                                       time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
            return result
        finally:
            db.close()

    def funnel_manual_context(self, p, a):
        _owner(p)
        with self.backend._read_context():
            if not self.backend._m("funnels").profile(a["profile_id"]):
                raise Fault("not_found", "Account not found", 404)
            rec = self.backend._m("state").get_funnel(a["profile_id"]) or {}
        return {"owner": p.owner, "profile_id": a["profile_id"], "funnel": rec, "revision": _digest(rec)}

    def funnel_manual_save(self, p, a):
        keys = ("link_clicks", "subs", "card_clicks", "fanvue_clicks", "revenue", "cost")
        metrics = {k: a[k] for k in keys if k in a}
        if not metrics:
            raise Fault("invalid_arguments", "Give at least one number", 400)
        def work():
            S = self.backend._m("state")
            if not self.backend._m("funnels").profile(a["profile_id"]):
                raise Fault("not_found", "Account not found", 404)
            cur = S.get_funnel(a["profile_id"]) or {}
            if _digest(cur) != a["expected_revision"]:
                raise Fault("revision_conflict", "The funnel numbers changed; read marketing_funnel_manual_context again", 409)
            from hole_mcp.write_guard import extra_grant
            with extra_grant("funnel_series"):
                S.set_funnel(a["profile_id"], {**metrics, "by_source": {**(cur.get("by_source") or {}), "manual": {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "by": "mcp:" + p.owner}}})
            after = S.get_funnel(a["profile_id"]) or {}
            return {"record_id": a["profile_id"], "saved": metrics, "revision": _digest(after), "before_revision": a["expected_revision"]}
        return self._mkt_write(p, a, "funnel_manual_saved", work, grant="funnel")

    def _research_rev(self):
        return _digest((self.backend._m("research_workspace")._load() or {}).get("creators") or {})

    def research_staging_context(self, p, a):
        _owner(p)
        with self.backend._read_context():
            RW = self.backend._m("research_workspace")
            creators = (RW._load() or {}).get("creators") or {}
            return {"owner": p.owner, "creators": [RW._status(r) for r in creators.values()], "revision": _digest(creators)}

    def _research(self, p, a, op, call):
        def work():
            if self._research_rev() != a["expected_revision"]:
                raise Fault("revision_conflict", "The research list changed; read marketing_research_staging_context again", 409)
            out = call(self.backend._m("research_workspace"))
            out = {k: v for k, v in (out or {}).items() if k != "workspace"}
            return {"record_id": op, **out, "revision": self._research_rev(), "before_revision": a["expected_revision"]}
        return self._mkt_write(p, a, op, work, grant="research")

    def research_creators_stage(self, p, a):
        return self._research(p, a, "research_creators_staged", lambda RW: RW.stage_creators(
            a["handles"], reel_count=a.get("reel_count", 15), cooldown_days=a.get("cooldown_days", 14),
            schedule_mode=a.get("schedule_mode", "manual"), scheduled_for=a.get("scheduled_for")))

    def research_creator_update(self, p, a):
        return self._research(p, a, "research_creator_updated", lambda RW: RW.update_creator(a["handle"], dict(a["patch"])))

    def research_creator_remove(self, p, a):
        def call(RW):
            key = RW.normalize_handle(a["handle"])
            if key not in ((RW._load() or {}).get("creators") or {}):
                raise Fault("not_found", "Creator is not in the research list", 404)
            return RW.remove_creator(a["handle"])
        return self._research(p, a, "research_creator_removed", call)

    def _pair(self, PC, icp, pos):
        d = PC._load()
        cards = d.get("cards") or {}
        if (cards.get(icp) or {}).get("kind") != "ICP":
            raise Fault("not_found", "ICP card not found", 404)
        if (cards.get(pos) or {}).get("kind") not in ("POS", "Position"):
            raise Fault("not_found", "Position card not found", 404)
        return (d.get("pairs") or {}).get(f"{icp}|{pos}") or {}

    def positioning_pair_context(self, p, a):
        _owner(p)
        PC = self.backend._m("parent_cards")
        with self.backend._read_context():
            pair = self._pair(PC, a["icp"], a["pos"])
        return {"owner": p.owner, "pair": pair, "fields": [{"key": k, "label": l, "type": t, "hint": h} for k, l, t, h in PC.PAIR_FIELDS],
                "locked": pair.get("status") == "locked", "revision": _digest(pair)}

    def positioning_pair_save(self, p, a):
        def work():
            PC = self.backend._m("parent_cards")
            pair = self._pair(PC, a["icp"], a["pos"])
            if _digest(pair) != a["expected_revision"]:
                raise Fault("revision_conflict", "The pair changed; read marketing_positioning_pair_context again", 409)
            if pair.get("status") == "locked":
                raise Fault("forbidden", "This ICP x Position pair is locked; changes go through a new version in the app", 403)
            spec = {k for k, *_ in PC.PAIR_FIELDS}
            unknown = sorted(set(a["fields"]) - spec)
            if unknown:
                raise Fault("invalid_arguments", "Not pair fields: " + ", ".join(unknown), 400)
            after = PC.save_pair(a["icp"], a["pos"], dict(a["fields"]))
            return {"record_id": f"{a['icp']}|{a['pos']}", "saved_fields": sorted(a["fields"]), "status": after.get("status"),
                    "revision": _digest(after), "before_revision": a["expected_revision"]}
        return self._mkt_write(p, a, "positioning_pair_saved", work, grant="parent_cards")

    def _learnings(self):
        import json as _json
        p = self.backend.marketing_root / "state" / "test_learnings.json"
        try:
            return _json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def test_learning(self, p, a):
        _owner(p)
        with self.backend._read_context():
            camps = self.backend._m("state").get_campaigns()
            notes = self._learnings()
        tests = []
        for c in camps:
            if a.get("profile_id") and c.get("profile_id") != a["profile_id"]:
                continue
            q = c.get("qualification_read") or {}
            rows = [r for r in q.get("rows") or [] if r.get("status") != "removed"]
            reach = sum(float(r.get("reach") or 0) for r in rows)
            us = [(float(r["reach"]), float(r["us_pct"])) for r in rows if r.get("reach") and r.get("us_pct") is not None]
            visits = sum(float(r.get("profile_visits") or 0) for r in rows)
            watch = [float(r["avg_watch_seconds"]) for r in rows if r.get("avg_watch_seconds") is not None]
            usr = round(sum(x * y for x, y in us) / sum(x for x, _ in us), 1) if us and sum(x for x, _ in us) else None
            us_reach = sum(x for x, _ in us)
            coverage = round(100 * us_reach / reach, 1) if reach else None
            measured = bool(usr is not None and coverage is not None and coverage >= 60)
            dec = q.get("decision") or {}
            pkg = c.get("usr_package") or {}
            tests.append({"test_id": c.get("id"), "name": c.get("name"), "stage": c.get("ofm_stage") or c.get("stage"),
                          "cluster": (c.get("strategy_cluster") or {}).get("label") or (c.get("strategy_cluster") or {}).get("id"),
                          "format": (c.get("format") or {}).get("label") or (c.get("format") or {}).get("id"),
                          "usr_thesis": (pkg.get("id") + " v" + str(pkg.get("version"))) if isinstance(pkg, dict) and pkg.get("id") else None,
                          "account": c.get("profile_id"), "reels_read": len(rows), "reach": round(reach),
                          "usr_pct": usr, "usr_reach": round(us_reach), "usr_coverage_pct": coverage, "usr_measured": measured,
                          "usr_basis": ("measured" if measured else "owner call - USR not measured" if (dec.get("by") if isinstance(dec, dict) else None) == "owner"
                                        else "partial - not used in averages") if usr is not None or dec else None,
                          "profile_visit_rate_pct": round(100 * visits / reach, 2) if reach and visits else None,
                          "avg_watch_s": round(sum(watch) / len(watch), 1) if watch else None,
                          "decision": dec.get("value") if isinstance(dec, dict) else dec, "decided_by": dec.get("by") if isinstance(dec, dict) else None,
                          "learned": notes.get(c.get("id")) or []})
        def score(key):
            groups = {}
            for t in tests:
                k = key(t)
                if not k or not t["reels_read"]:
                    continue
                g = groups.setdefault(k, {"tests": 0, "reels": 0, "reach": 0, "usr_w": 0.0, "usr_reach": 0, "passed": 0})
                g["tests"] += 1; g["reels"] += t["reels_read"]; g["reach"] += t["reach"]
                if t["usr_pct"] is not None and t["usr_measured"]:
                    g["usr_w"] += t["usr_pct"] * t["usr_reach"]; g["usr_reach"] += t["usr_reach"]
                elif t["reels_read"]:
                    g["usr_excluded"] = g.get("usr_excluded", 0) + 1
                if str(t["decision"] or "").upper() in ("QUALIFY", "PASS", "QUALIFIED", "STRONG"):
                    g["passed"] += 1
            out = [{"key": k, "tests": g["tests"], "reels": g["reels"], "reach": g["reach"],
                    "usr_pct": round(g["usr_w"] / g["usr_reach"], 1) if g["usr_reach"] else None, "passed": g["passed"],
                    "usr_tests_not_measured": g.get("usr_excluded", 0),
                    "sample": "small" if g["reels"] < 9 else "ok"} for k, g in groups.items()]
            return sorted(out, key=lambda r: (-(r["usr_pct"] or -1), -r["reels"]))
        return {"owner": p.owner, "tests": tests,
                "scorecard": {"cluster": score(lambda t: t["cluster"]), "format": score(lambda t: t["format"]),
                              "cluster_x_format": score(lambda t: t["cluster"] and t["format"] and f"{t['cluster']} x {t['format']}"),
                              "usr_thesis": score(lambda t: t["usr_thesis"]), "account": score(lambda t: t["account"])},
                "how_to_use": "Propose the next Test from the best-performing Cluster x format with an ok sample; repeat what passed, "
                              "change one variable family where USR was low; record what each finished Test taught with "
                              "marketing_test_learning_note."}

    def test_learning_note(self, p, a):
        def work():
            import json as _json, time as _time
            S = self.backend._m("state")
            if not S.get_campaign(a["test_id"]):
                raise Fault("not_found", "Test not found", 404)
            path = self.backend.marketing_root / "state" / "test_learnings.json"
            data = self._learnings()
            row = {"learned": a["learned"].strip(), "tags": [t.strip() for t in a.get("tags") or [] if t.strip()],
                   "by": "mcp:" + p.owner, "at": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())}
            data.setdefault(a["test_id"], []).append(row)
            tmp = path.with_name("test_learnings.json.tmp")
            tmp.write_text(_json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            import os as _os
            _os.replace(tmp, path)
            return {"record_id": a["test_id"], "notes": len(data[a["test_id"]])}
        return self._mkt_write(p, a, "test_learning_noted", work, grant="test_learnings")

    def usr_library(self, p, a):
        _owner(p)
        L = self.backend._m("usr_library")
        with self.backend._read_context():
            if not a.get("package_id"):
                if a.get("from_version") or a.get("to_version"):
                    raise Fault("invalid_arguments", "from_version/to_version need a package_id", 400)
                return {"owner": p.owner, "theses": L.summary(), "families_default": L.FAMILIES}
            try:
                if a.get("from_version") or a.get("to_version"):
                    if not (a.get("from_version") and a.get("to_version")):
                        raise Fault("invalid_arguments", "Pass both from_version and to_version", 400)
                    return {"owner": p.owner, "diff": L.diff(a["package_id"], a["from_version"], a["to_version"])}
                return {"owner": p.owner, "library": L.get(a["package_id"])}
            except ValueError as exc:
                raise Fault("not_found" if "unknown" in str(exc).lower() else "invalid_arguments", str(exc)[:300], 404 if "unknown" in str(exc).lower() else 400) from None

    def _usr_lib(self, p, a, op, call):
        def work():
            lib = call(self.backend._m("usr_library"), "mcp:" + p.owner)
            return {"record_id": a["package_id"], "revision": lib.get("revision"), "before_revision": a["expected_revision"], "library": lib}
        return self._mkt_write(p, a, op, work, grant="usr_library")

    def usr_library_item_save(self, p, a):
        return self._usr_lib(p, a, "usr_library_item_saved", lambda L, who: L.save_item(a["package_id"], a["family"], dict(a["item"]),
                                                                                         expected_revision=a["expected_revision"], actor=who))

    def usr_library_item_archive(self, p, a):
        return self._usr_lib(p, a, "usr_library_item_archived", lambda L, who: L.archive_item(a["package_id"], a["family"], a["item_id"], a["archived"],
                                                                                            expected_revision=a["expected_revision"], actor=who))

    def usr_library_family_add(self, p, a):
        if a["key"] in {"language", "music", "cta", "voice", "audio", "captions"}:
            raise Fault("invalid_arguments", "Language, music and CTA come from the source Reel; a USR thesis does not control them", 400)
        return self._usr_lib(p, a, "usr_library_family_added", lambda L, who: L.add_family(a["package_id"], a["key"], a["label"],
                                                                                           expected_revision=a["expected_revision"], actor=who))

    def usr_ec_map(self, p, a):
        return self._usr_lib(p, a, "usr_ec_mapped", lambda L, who: L.map_ec(a["package_id"], a["version"], a["ec_id"], dict(a["selections"]),
                                                                             expected_revision=a["expected_revision"], actor=who, note=a.get("note", ""),
                                                                             links={k: a[k] for k in ("job_id", "reel_id", "stage") if a.get(k)}))

    def usr_packages(self, p, a):
        _owner(p)
        with self.backend._read_context():
            data = self.backend._m("usr_workflow").read()
        off, lim = a.get("offset", 0), a.get("limit", 25)
        pk = data.get("packages") or []
        return {"owner": p.owner, "packages": pk[off:off + lim], "total": len(pk), "bindings": data.get("bindings") or []}

    def usr_package_save(self, p, a):
        def work():
            row = self.backend._m("usr_workflow").save_package(dict(a["spec"]), package_id=a.get("package_id"),
                                                               expected_revision=a.get("expected_revision"), new_version=a.get("new_version") is True)
            return {"record_id": row["id"], "version": row["version"], "revision": row["revision"], "before_revision": a.get("expected_revision")}
        return self._mkt_write(p, a, "usr_package_saved", work, grant="usr")

    # ---- 2026-10-19 USR feedback loop + imported posts (core/usr_evidence.py, core/imported_posts.py) ----
    def _ue(self):
        return self.backend._m("usr_evidence")

    def usr_positive_library(self, p, a):
        _owner(p)
        with self.backend._read_context():
            out = self._ue().positive_library(cluster=a.get("cluster"), format=a.get("format"),
                                              include_other_clusters=a.get("include_other_clusters") is True)
        for g in out["combinations"]:
            g["evidence"] = g["evidence"][:12]
        out["combinations"] = out["combinations"][:30]
        return {"owner": p.owner, **out}

    def usr_evidence(self, p, a):
        _owner(p)
        with self.backend._read_context():
            h = self._ue().history(cluster=a.get("cluster"), format=a.get("format"), stage=a.get("stage"), test_id=a.get("test_id"),
                                   positive=a.get("positive"), limit=a.get("limit", 20), offset=a.get("offset", 0))
        keep = ("id", "profile_id", "reel_url", "context", "published_at", "tracking", "flags", "review", "current_reading",
                "eligibility", "elements_display", "attribution_note")
        rows = [{**{k: r.get(k) for k in keep}, "readings": len(r.get("readings") or []),
                 "recent_readings": [{k: x.get(k) for k in ("id", "captured_at", "us_pct", "reach", "read_age_hours", "geo_basis", "status", "source")}
                                     for x in (r.get("readings") or [])[-5:]]} for r in h["rows"]]
        return {"owner": p.owner, "total": h["total"], "threshold": h["threshold"], "rows": rows,
                "note": "Complete result history (failures included). Recommend only from marketing_usr_positive_library."}

    def usr_evidence_record(self, p, a):
        def work():
            out = self._ue().ingest(dict(a["record"]), actor="mcp:" + p.owner)
            return {"record_id": out["entry"]["id"], "created": out["created"], "changed": out["changed"], "eligibility": out["eligibility"]}
        return self._mkt_write(p, a, "usr_evidence_recorded", work, grant="usr_library")

    def usr_evidence_review(self, p, a):
        if a.get("basis_verified") is not None and not str(a.get("owner_instruction") or "").strip():
            raise Fault("owner_instruction_required", "Confirming a reading's geography basis is the owner's call: pass owner_instruction with the owner's words", 400)
        if a.get("basis_verified") is None and a.get("removed") is None and not a.get("note"):
            raise Fault("invalid_arguments", "Pass basis_verified, removed or a note", 400)

        def work():
            note = str(a.get("note") or "") + (f" | owner: {a['owner_instruction']}" if a.get("owner_instruction") else "")
            v = self._ue().review(a["profile_id"], a["reel_url"], actor="mcp:" + p.owner, basis_verified=a.get("basis_verified"),
                                  removed=a.get("removed"), note=note.strip(" |"), owner=True)
            return {"record_id": v["id"], "eligibility": v["eligibility"], "flags": v["flags"], "review": v["review"]}
        return self._mkt_write(p, a, "usr_evidence_reviewed", work, grant="usr_library")

    def usr_version_fork(self, p, a):
        def work():
            from hole_mcp.write_guard import extra_grant
            with extra_grant("usr"):
                out = self._ue().fork_version(a["package_id"], reason=a["why"], changed_families=list(a["changed_families"]),
                                              actor="mcp:" + p.owner, expected_revision=a.get("expected_revision"))
            return {"record_id": a["package_id"], "version": out["package"]["version"], "revision": out["package"]["revision"],
                    "version_meta": out["version_meta"]}
        return self._mkt_write(p, a, "usr_version_forked", work, grant="usr_library")

    def imported_posts(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, "posts": self.backend._m("imported_posts").records(a.get("profile_id"))}

    def imported_post_save(self, p, a):
        def work():
            from hole_mcp.write_guard import extra_grant
            I = self.backend._m("imported_posts")
            with extra_grant("imported_posts"):
                out = I.upsert(dict(a["record"]), actor="mcp:" + p.owner)
            rd = I.usr_reading(out["record"], geo_basis=a.get("geo_basis") or "unknown", read_age_hours=a.get("read_age_hours"))
            ev = self._ue().ingest(rd, actor="mcp:" + p.owner)["eligibility"] if rd else None
            return {"record_id": out["record"]["id"], "created": out["created"], "changed_metrics": out["changed_metrics"],
                    "record": out["record"], "usr_evidence": ev}
        return self._mkt_write(p, a, "imported_post_saved", work, grant="usr_library")

    # ---- 2026-10-19 v105: Reel variables, cluster evidence, Test variables, Gate 1 ----
    def _need_words(self, a):
        if not str(a.get("owner_instruction") or "").strip():
            raise Fault("owner_instruction_required", "This is the owner's call: pass owner_instruction with the owner's own words", 400)

    def reel_observations(self, p, a):
        _owner(p)
        with self.backend._read_context():
            RO = self.backend._m("reel_observation")
            if a.get("post"):
                rec = RO.get(a["post"])
                return {"owner": p.owner, "records": [RO.compact(rec)] if rec else []}
            rows = RO.list_records(test_id=a.get("test_id"), flagged=a.get("flagged"))
            return {"owner": p.owner, "total": len(rows), "records": [RO.compact(r) for r in rows[:a.get("limit", 12)]]}

    def reel_observe_estimate(self, p, a):
        _owner(p)
        with self.backend._read_context():
            try:
                return {"owner": p.owner, **self.backend._m("reel_observation").estimate_test(a["test_id"], force=a.get("force") is True)}
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 409) from None

    def attention_gate_set(self, p, a):
        self._need_words(a)

        def work():
            TD = self.backend._m("test_design")
            saved = TD.save({"stages": {"stage_a": {"strong_ecs_for_attention": a["strong_ecs"]}},
                             "decision": "v187 owner " + time.strftime("%Y-%m-%d") + ": attention gate at "
                                         + str(a["strong_ecs"]) + " strong EC(s) (" + str(a["owner_instruction"])[:200] + ")"},
                            by="mcp:" + p.owner)
            return {"test_design": saved, "strong_ecs_for_attention": saved["stages"]["stage_a"].get("strong_ecs_for_attention")}
        return self._mkt_write(p, a, "attention_gate_set", work, grant="test_design")

    def _auto_reads(self):
        with self.backend._read_context():
            return bool(getattr(self.backend._m("reel_observation"), "auto_reads", lambda: False)())

    # ---- v192 (Vincent 2026-10-27): Story inspiration library for the Story Maker bot (core/story_inspo.py) ----
    def _si_native(self, fn):
        try:
            return fn()
        except LookupError as exc:
            raise Fault("not_found", str(exc)[:300], 404) from None

    # ---- v194 (Vincent 2026-10-27 00:26 ICT): Story runway + handle requests (core/story_images.py) ----
    def story_runway_status(self, p, a):
        _owner(p)
        with self.backend._read_context():
            SIM = self.backend._m("story_images")
            try:
                out = SIM.runway_view()
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 400) from None
        return {"owner": p.owner, **out}

    def story_handles_request(self, p, a):
        def work():
            SIM = self.backend._m("story_images")
            return SIM.request_handles(by="mcp:" + p.owner, note=a.get("note"))
        return self._mkt_write(p, a, "story_handles_requested", work, grant="story_images")

    # ---- v198 (task_v198): read-only source filter queue view for the Analyst (core/source_filter_view.py) ----
    def source_filter_queue(self, p, a):
        _owner(p)
        with self.backend._read_context():
            SFV = self.backend._m("source_filter_view")
            try:
                out = SFV.overview(cluster=a.get("cluster"), source_for=a.get("source_for"), status=a.get("status"),
                                   max_age_days=a.get("max_age_days", 90), handle=a.get("handle"),
                                   limit=a.get("limit") or 50, offset=a.get("offset") or 0, sort=a.get("sort") or "newest")
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 400) from None
        return {"owner": p.owner, **out}

    # ---- v197 (Vincent 2026-10-27 01:15 ICT): FB Reels feed, Mode 1 recycle + Mode 2 weekly folder (core/fb_feed.py) ----
    def _fbf_read(self, p, fn):
        _owner(p)
        with self.backend._read_context():
            FBF = self.backend._m("fb_feed")
            try:
                out = fn(FBF)
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 400) from None
        return {"owner": p.owner, **out}

    def fb_feed_status(self, p, a):
        return self._fbf_read(p, lambda F: F.queue_view(a.get("week")))

    def fb_weekly_folder_list(self, p, a):
        return self._fbf_read(p, lambda F: F.folder_list())

    def fb_weekly_folder_set(self, p, a):
        def work():
            return self.backend._m("fb_feed").folder_set(a["week"], a["drive_folder"], by="mcp:" + p.owner)
        return self._mkt_write(p, a, "fb_weekly_folder_set", work, grant="fb_feed")

    def fb_weekly_folder_clear(self, p, a):
        def work():
            return self.backend._m("fb_feed").folder_clear(a["week"], by="mcp:" + p.owner)
        return self._mkt_write(p, a, "fb_weekly_folder_cleared", work, grant="fb_feed")

    def fb_feed_mode_set(self, p, a):
        def work():
            return self.backend._m("fb_feed").mode_set(a["mode"], bool(a["on"]), by="mcp:" + p.owner)
        return self._mkt_write(p, a, "fb_feed_mode_set", work, grant="fb_feed")

    def story_inspo_list(self, p, a):
        _owner(p)
        with self.backend._read_context():
            SI = self.backend._m("story_inspo")
            try:
                out = SI.overview(handle=a.get("handle"), source=a.get("source"), label_filter=a.get("label"),
                                  unlabeled=a.get("unlabeled") is True, limit=a.get("limit") or 20, offset=a.get("offset") or 0,
                                  with_links=a.get("with_links") is True)
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 400) from None
        return {"owner": p.owner, **out}

    def story_inspo_add_handle(self, p, a):
        def work():
            SI = self.backend._m("story_inspo")
            return self._si_native(lambda: SI.add_handle(
                a["handle"], by="mcp:" + p.owner, note=a.get("note"), recurring_hours=a.get("recurring_hours") or 0,
                scrape_now=a.get("scrape_now") is not False, include=a.get("include") or ("stories", "highlights"),
                max_highlights=a.get("max_highlights")))
        return self._mkt_write(p, a, "story_inspo_handle_saved", work, grant="story_inspo")

    def story_inspo_scrape(self, p, a):
        def work():
            SI = self.backend._m("story_inspo")
            return self._si_native(lambda: SI.request_scrape(
                a["handle"], by="mcp:" + p.owner, include=a.get("include") or ("stories", "highlights"),
                max_highlights=a.get("max_highlights")))
        return self._mkt_write(p, a, "story_inspo_scrape_queued", work, grant="story_inspo")

    def story_inspo_label(self, p, a):
        def work():
            SI = self.backend._m("story_inspo")
            labels = {k: a[k] for k in SI.LABEL_FIELDS if k in a}
            if not labels:
                raise ValueError("pass at least one label field")
            return self._si_native(lambda: SI.label(a["item_id"], labels, by="mcp:" + p.owner))
        return self._mkt_write(p, a, "story_inspo_labelled", work, grant="story_inspo")

    # ---- v196 (Vincent 2026-10-27): Warm-up bot, Qualification bank, feed hygiene (core/warmup.py, qual_bank.py, reel_archive.py) ----
    def _v196_native(self, fn):
        try:
            return fn()
        except LookupError as exc:
            raise Fault("not_found", str(exc)[:300], 404) from None
        except ValueError as exc:
            raise Fault("native_validation_failed", str(exc)[:300], 400) from None

    def warmup_handles_list(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("warmup").handles_list()}

    def warmup_status(self, p, a):
        _owner(p)
        with self.backend._read_context():
            W = self.backend._m("warmup")
            return {"owner": p.owner, **self._v196_native(lambda: W.status(a.get("account")))}

    def warmup_handles_set(self, p, a):
        def work():
            W = self.backend._m("warmup")
            return self._v196_native(lambda: W.handles_set(a["handles"], mode=a.get("mode") or "replace", by="mcp:" + p.owner,
                                                            note=a.get("note") or ""))
        return self._mkt_write(p, a, "warmup_handles_saved", work, grant="warmup")

    def warmup_run_step(self, p, a):
        def work():
            W = self.backend._m("warmup")
            return self._v196_native(lambda: W.request_step(a["account"], dry_run=a.get("dry_run") is not False, by="mcp:" + p.owner))
        return self._mkt_write(p, a, "warmup_step_queued", work, grant="warmup")

    # ---- v217 (Vincent 2026-10-28 17:05 / 17:06 ICT): per-account warm-up phone user + hold, bot Day 2 handle list ----
    def _v217_gate(self, a, roles, tool):
        rid = str(a.get("request_id") or "")
        if rid.startswith("grok-") and not any(rid.startswith(f"grok-{r}-") for r in roles):
            raise Fault("forbidden", f"{tool}: bots call this only as " + " / ".join(f"grok-{r}-..." for r in roles), 403)
        if len(str(a.get("owner_words") or "").strip()) < 2:
            raise Fault("owner_instruction_required", "Pass owner_words: the owner's (Vincent's) own words, verbatim", 400)

    def warmup_device_user_set(self, p, a):
        self._v217_gate(a, ("chief",), "warmup_device_user_set")

        def work():
            W = self.backend._m("warmup")
            return {"record_id": a["account"], **self._v196_native(lambda: W.device_user_set(
                a["account"], a["device_user"], owner_words=a["owner_words"], by="mcp:" + p.owner, dry_run=a.get("dry_run") is True))}
        return self._mkt_write(p, a, "warmup_device_user_saved", work, grant="warmup")

    def warmup_live_set(self, p, a):
        self._v217_gate(a, ("chief",), "warmup_live_set")

        def work():
            W = self.backend._m("warmup")
            return {"record_id": a["account"], **self._v196_native(lambda: W.live_set(
                a["account"], a["live"] is True, owner_words=a["owner_words"], by="mcp:" + p.owner, dry_run=a.get("dry_run") is True))}
        return self._mkt_write(p, a, "warmup_live_saved", work, grant="warmup")

    def warmup_day2_handles_set(self, p, a):
        self._v217_gate(a, ("chief", "strategist"), "warmup_day2_handles_set")

        def work():
            W = self.backend._m("warmup")
            return self._v196_native(lambda: W.handles_set(a["handles"], mode=a.get("mode") or "replace", by="mcp:" + p.owner,
                                                            note=a.get("note") or "", owner_words=a["owner_words"],
                                                            dry_run=a.get("dry_run") is True))
        return self._mkt_write(p, a, "warmup_day2_handles_saved", work, grant="warmup")

    def qual_bank_list(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("qual_bank").listing(a.get("status"))}

    def qual_bank_add(self, p, a):
        def work():
            Q = self.backend._m("qual_bank")
            url = a["reel_url"].split("?", 1)[0].split("#", 1)[0]   # F10 v269: a share link's ?igsh= tail is dropped
            return self._v196_native(lambda: Q.add(a["profile_id"], url, by="mcp:" + p.owner,
                                                   owner_instruction=a.get("owner_instruction") or "", note=a.get("note") or ""))
        return self._mkt_write(p, a, "qual_bank_added", work, grant="qual_bank")

    def qual_batch_build(self, p, a):
        if a.get("dry_run") is not False:
            _owner(p)
            with self.backend._read_context():
                Q = self.backend._m("qual_bank")
                return {"owner": p.owner, **self._v196_native(lambda: Q.batch_build(a["account"], dry_run=True))}
        def work():
            Q = self.backend._m("qual_bank")
            return self._v196_native(lambda: Q.batch_build(a["account"], dry_run=False, by="mcp:" + p.owner))
        return self._mkt_write(p, a, "qual_batch_queued", work, grant="qual_bank")

    def reel_archive_queue_list(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("reel_archive").queue()}

    def reel_archive_run(self, p, a):
        def work():
            RA = self.backend._m("reel_archive")
            return self._v196_native(lambda: RA.request(a["account"], dry_run=a.get("dry_run") is not False, by="mcp:" + p.owner))
        return self._mkt_write(p, a, "reel_archive_queued", work, grant="reel_archive")

    def reel_media_link(self, p, a):
        _owner(p)
        with self.backend._read_context():
            try:
                return {"owner": p.owner, **self.backend._m("reel_observation").media_link(a["content_id"])}
            except LookupError as exc:
                raise Fault("not_found", str(exc)[:300], 404) from None
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 409) from None

    def reel_analysis_save(self, p, a):
        if not str(a.get("request_id") or "").startswith("grok-analyst-"):
            raise Fault("native_validation_failed", "request_id must start with grok-analyst-", 400)

        def work():
            rec = self.backend._m("reel_observation").save_analysis(
                {k: v for k, v in a.items() if k not in ("request_id", "reason", "member")}, by=p.owner, request_id=a["request_id"])
            return {"record_id": rec["id"], "kind": rec.get("analysis_kind"), "filter_checks": rec.get("filter_checks"),
                    "flags": rec.get("flags") or [], "usable": False}
        return self._mkt_write(p, a, "reel_analysis_saved", work, grant="reel_observations")

    def reel_observe_request(self, p, a):
        if not self._auto_reads():
            self._need_words(a)
            if a.get("approved_usd") is None:
                raise Fault("native_validation_failed", "approved_usd is required (the owner's approved amount)", 400)

        def work():
            return self.backend._m("reel_observation").request_test(
                a["test_id"], owner=p.owner, approved_usd=a.get("approved_usd") or 0, force=a.get("force") is True,
                note=f"owner: {a.get('owner_instruction') or 'v186 automatic Analyst read (Vincent rule 2)'}")
        return self._mkt_write(p, a, "reel_observe_requested", work, grant="reel_observation_requests")

    def reel_observation_confirm(self, p, a):
        def work():
            rec = self.backend._m("reel_observation").confirm(a["post"], owner=p.owner, corrections=a.get("corrections") or {},
                                                             note=a.get("note") or "")
            return {"record_id": rec["id"], "review": rec["review"]}
        return self._mkt_write(p, a, "reel_observation_confirmed", work, grant="reel_observations")

    def cluster_evidence(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, "clusters": self.backend._m("cluster_evidence").proposals()}

    def cluster_evidence_review(self, p, a):
        self._need_words(a)

        def work():
            c = self.backend._m("cluster_evidence").review(a["cluster_id"], owner=p.owner, evidence_level=a.get("evidence_level"),
                                                         primary_role=a.get("primary_role"), criteria=a.get("criteria"),
                                                         reason=f"{a['reason']} | owner: {a['owner_instruction']}")
            return {"record_id": a["cluster_id"], "evidence_level": c.get("evidence_level"), "primary_role": c.get("primary_role"),
                    "assessment": c.get("assessment")}
        return self._mkt_write(p, a, "cluster_evidence_reviewed", work, grant="clusters")

    def test_variables(self, p, a):
        _owner(p)
        with self.backend._read_context():
            try:
                return {"owner": p.owner, **self.backend._m("test_variables").propose(a["test_id"])}
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 409) from None

    def test_variables_declare(self, p, a):
        self._need_words(a)

        def work():
            S = self.backend._m("state")
            with S.campaigns_lock():
                out = self.backend._m("test_variables").declare(a["test_id"], owner=p.owner, changed=list(a["changed"]),
                                                               fixed=a.get("fixed"), hypothesis=a["hypothesis"])
            return {"record_id": a["test_id"], **out}
        return self._mkt_write(p, a, "test_variables_declared", work)

    def tracking_check(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("tracking_check").check()}

    # ---- 2026-10-19 v107: Test next steps + attention baseline ----
    def test_next_steps(self, p, a):
        _owner(p)
        with self.backend._read_context():
            try:
                return {"owner": p.owner, **self.backend._m("next_test").guide(a.get("test_id"))}
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 409) from None

    def attention_baseline(self, p, a):
        _owner(p)
        with self.backend._read_context():
            AB = self.backend._m("attention_baseline")
            try:
                if a.get("test_id"):
                    return {"owner": p.owner, **AB.propose(a["test_id"])}
                return {"owner": p.owner, "needs_attention": AB.review_all()}
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 409) from None

    def attention_baseline_freeze(self, p, a):
        self._need_words(a)

        def work():
            b = self.backend._m("attention_baseline").freeze(a["test_id"], owner=p.owner,
                                                            reason=f"{a['reason']} | owner: {a['owner_instruction']}")
            return {"record_id": a["test_id"], "baseline": {k: b.get(k) for k in ("reels", "views_median", "reach_median", "provisional", "source", "frozen_at")}}
        return self._mkt_write(p, a, "attention_baseline_frozen", work)

    def usr_package_bind(self, p, a):
        def work():
            S = self.backend._m("state"); F = self.backend._m("funnels")
            camp = S.get_campaign(a["test_id"])
            if not camp:
                raise Fault("not_found", "Test not found in this workspace", 404)
            if not F.profile(camp.get("profile_id")):
                raise ValueError("Test has no configured account")
            b = self.backend._m("usr_workflow").bind_test(camp, {"id": a["package_id"], "version": a["version"]})
            return {"record_id": a["test_id"], "binding": b}
        return self._mkt_write(p, a, "usr_package_bound", work, grant="usr")

    def _carousel_rows(self, test_id=None):
        S = self.backend._m("state"); F = self.backend._m("funnels")
        rev = lambda row: hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
        labels = {x["id"]: x.get("label") or x["id"] for x in F.profiles()}
        out = []
        for c in S.get_campaigns():
            if c.get("evidence_domain") != "carousel" or (test_id and c.get("id") != test_id) or (c.get("archived") and not test_id):
                continue
            try:
                v = F.evaluate_campaign(c)
            except Exception as exc:
                v = {"gate_status": "INVALID", "reason": str(exc)[:200]}
            m = c.get("ofm_metrics") or {}
            out.append({"test_id": c["id"], "revision": rev(c), "name": c.get("name"), "account": c.get("profile_id"),
                        "account_label": labels.get(c.get("profile_id")), "cluster": c.get("strategy_cluster"),
                        "carousel_format": c.get("carousel_format"), "stage": c.get("ofm_stage"),
                        "version": c.get("carousel_version") or "V1", "supersedes_test_id": c.get("supersedes_test_id"),
                        "archived": bool(c.get("archived")), "posts": m.get("posts") or [], "baseline_posts": m.get("baseline_posts") or [],
                        "primary_kpi": m.get("primary_kpi") or "reach", "package_kpi": m.get("package_kpi"),
                        "validation": c.get("ofm_validation") or {}, "verdict": v})
        return out

    def carousel_tests(self, p, a):
        _owner(p)
        with self.backend._read_context():
            CO = self.backend._m("carousel_ofm")
            rows = self._carousel_rows(a.get("test_id"))
            if a.get("test_id") and not rows:
                raise Fault("not_found", "Carousel Test not found", 404)
            return {"owner": p.owner, "tests": rows, "rules": CO.RULES, "kpi_targets": CO.KPI_TARGETS,
                    "packages": CO.NEXT_PACKAGE, "slide_map": CO.SLIDE_MAP}

    def carousel_test_create(self, p, a):
        def work():
            S = self.backend._m("state"); F = self.backend._m("funnels"); CARI = self.backend._m("carousel_intelligence")
            CO = self.backend._m("carousel_ofm")
            prof = F.profile(a["profile_id"])
            if not prof:
                raise ValueError("select an existing account")
            cl = next((c for c in CARI.clusters() if c["id"] == a["cluster_id"]), None)
            if cl is None:
                raise ValueError("select an existing Carousel Cluster (marketing_carousel_cluster_save)")
            if a.get("version") in ("V3", "V4") and not a.get("package_kpi"):
                raise ValueError("V3 repairs USR and V4 repairs PVR: pass package_kpi")
            if a.get("supersedes_test_id"):
                old = S.get_campaign(a["supersedes_test_id"])
                if not old or old.get("evidence_domain") != "carousel":
                    raise ValueError("supersedes_test_id must be a carousel Test")
            fmt = a["carousel_format"]
            label = fmt.replace("_", " ")
            with S.campaigns_lock():
                c = F.create_campaign({
                    "action": "create", "stage_source": "carousel_lane", "evidence_domain": "carousel",
                    "name": a.get("name") or f"{prof.get('label') or a['profile_id']} · {cl.get('label') or cl['id']} · {label} · {a.get('version') or 'V1'}",
                    "profile_id": a["profile_id"], "profile_ids": [a["profile_id"]], "mode": "carousels", "target_reel_count": 9,
                    "observation_days": 7, "ofm_stage": a["stage"], "account_role": "tester",
                    "strategy_cluster": {"id": cl["id"], "label": cl.get("label") or cl["id"]},
                    "format": {"id": "carousel", "label": "Carousel"}, "v1_note": a.get("note") or ""})
                metrics = CO.apply_post(c.get("ofm_metrics"), primary_kpi=a.get("primary_kpi") or "reach",
                                        package_kpi=a.get("package_kpi") or "")
                S.upsert_campaign({"id": c["id"], "ofm_metrics": metrics, "carousel_version": a.get("version") or "V1",
                                   "carousel_format": {"id": fmt, "label": label}, "carousel_lane": f"{cl['id']}x{fmt}",
                                   "supersedes_test_id": a.get("supersedes_test_id")})
            row = self._carousel_rows(c["id"])[0]
            return {"record_id": c["id"], "test_id": c["id"], "revision": row["revision"], "verdict": row["verdict"]}
        return self._mkt_write(p, a, "carousel_test_created", work)

    def carousel_test_post(self, p, a):
        def work(S, F, raw):
            if raw.get("evidence_domain") != "carousel":
                raise ValueError("not a carousel Test (Reel reads: marketing_qualification_read_save)")
            CO = self.backend._m("carousel_ofm")
            metrics = CO.apply_post(raw.get("ofm_metrics"), a.get("post"), remove_id=a.get("remove_id"),
                                    baseline_posts=a.get("baseline_posts"), primary_kpi=a.get("primary_kpi"),
                                    package_kpi=a.get("package_kpi"))
            upd = {"id": raw["id"], "ofm_metrics": metrics, "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
            if a.get("validation"):
                upd["ofm_validation"] = {**(raw.get("ofm_validation") or {}), **a["validation"]}
            S.upsert_campaign(upd)
            return S.get_campaign(raw["id"])
        out = self._test_step(p, a, "carousel_post", work)
        if not out.get("replayed"):
            with self.backend._read_context():
                row = (self._carousel_rows(a["test_id"]) or [{}])[0]
            out = {**out, "verdict": row.get("verdict"), "posts": len(row.get("posts") or [])}
        return out

    def carousel_post_save(self, p, a):
        def work():
            CQ = self.backend._m("carousel_qualification"); F = self.backend._m("funnels"); CARI = self.backend._m("carousel_intelligence")
            post = dict(a["post"])
            if not F.profile(post.get("profile_id")):
                raise ValueError("select an existing account")
            cluster = next((c for c in CARI.clusters() if c["id"] == (post.get("cluster") or {}).get("id")), None)
            if cluster is None:
                raise ValueError("select an existing Carousel Cluster")
            post["cluster"] = {"id": cluster["id"], "label": cluster.get("label") or cluster["id"]}
            row = CQ.save_post(post, record_id=a.get("record_id"), expected_revision=a.get("expected_revision"))
            return {"record_id": row.get("id"), "revision": row.get("revision"), "before_revision": a.get("expected_revision")}
        return self._mkt_write(p, a, "carousel_post_saved", work, grant="carousel")

    def carousel_read_add(self, p, a):
        def work():
            row = self.backend._m("carousel_qualification").add_read(a["record_id"], dict(a["measurement"]), a["expected_revision"])
            return {"record_id": a["record_id"], "revision": (row or {}).get("revision"), "before_revision": a["expected_revision"]}
        return self._mkt_write(p, a, "carousel_read_added", work, grant="carousel")

    def carousel_review(self, p, a):
        def work():
            row = self.backend._m("carousel_qualification").review(a["record_id"], a["next_action"], a.get("note") or "", a["expected_revision"])
            return {"record_id": a["record_id"], "revision": (row or {}).get("revision"), "before_revision": a["expected_revision"]}
        return self._mkt_write(p, a, "carousel_reviewed", work, grant="carousel")

    def carousel_archive(self, p, a):
        def work():
            row = self.backend._m("carousel_qualification").archive(a["record_id"], a["archived"], a["expected_revision"])
            return {"record_id": a["record_id"], "archived": a["archived"], "revision": (row or {}).get("revision"), "before_revision": a["expected_revision"]}
        return self._mkt_write(p, a, "carousel_archived" if a["archived"] else "carousel_restored", work, grant="carousel")

    def _account_row(self, account_id):
        FA = self.backend._m("fresh_accounts")
        row = next((r for r in FA._registry()["profiles"] if r.get("id") == account_id), None)
        if row is None:
            raise Fault("not_found", "Account not found in this workspace", 404)
        return FA, row

    def account_lifecycle_context(self, p, a):
        _owner(p)
        with self.backend._read_context():
            FA, row = self._account_row(a["account_id"])
            return {"owner": p.owner, "account_id": a["account_id"], "label": row.get("label"), "archived": bool(row.get("archived")),
                    "discarded": row.get("discarded"), "qualification_failure": row.get("qualification_failure"),
                    "qualification_decision": row.get("qualification_decision"), "revision": FA._digest(row)}

    def account_lifecycle(self, p, a):
        def work():
            F = self.backend._m("funnels")
            FA, row = self._account_row(a["account_id"])
            if FA._digest(row) != a["expected_revision"]:
                raise Fault("revision_conflict", "The account changed; read marketing_account_lifecycle_context again", 409)
            act, why = a["action"], (a.get("account_reason") or "").strip()
            if act == "fail_qualification":
                F.fail_qualification(a["account_id"], why, a["expected_revision"])
            elif act == "restore_qualification":
                F.restore_qualification(a["account_id"], why, a["expected_revision"])
            elif act == "discard":
                F.discard_profile(a["account_id"], why)
            else:
                F.archive_profile(a["account_id"], act == "archive")
            FA, after = self._account_row(a["account_id"])
            return {"record_id": a["account_id"], "action": act, "archived": bool(after.get("archived")), "discarded": bool(after.get("discarded")),
                    "qualification_failed": bool(after.get("qualification_failure")), "revision": FA._digest(after), "before_revision": a["expected_revision"]}
        return self._mkt_write(p, a, "account_" + a["action"], work)

    def account_health_record(self, p, a):
        self._need_words(a)

        def work():
            self._account_row(a["account_id"])
            check = {k: a.get(k) for k in ("source", "proxy", "flags", "link_action", "link_url", "evidence", "device_user")
                     if a.get(k) not in (None, "")}   # v168: the daily account status check
            row = self.backend._m("tracking_check").record_account_status(
                a["account_id"], a["value"], ((a.get("note") or "") + " | owner: " + a["owner_instruction"]).strip(" |"),
                check or None)
            out = {"record_id": a["account_id"], "account_status": row.get("account_status")}
            if a["value"] == "not_read":
                out["attempt"] = (row.get("account_status_attempts") or [None])[-1]
            return out
        return self._mkt_write(p, a, "account_health_recorded", work)

    def story_read_save(self, p, a):
        self._need_words(a)

        def work():
            self._account_row(a["account_id"])
            row = self.backend._m("stories").record(a["account_id"], a["day"], by="mcp:" + p.owner,
                                                    **{k: a.get(k) for k in ("posted", "views", "link_taps", "replies")})
            return {"record_id": a["account_id"] + ":" + a["day"], "saved": {k: row.get(k) for k in ("posted", "views", "link_taps", "replies")}}
        return self._mkt_write(p, a, "story_read_saved", work, grant="stories")

    def loops(self, p, a):
        _owner(p)
        with self.backend._read_context():
            out = {"owner": p.owner}
            for key, mod, fn in (("posting_time", "posting_time", "all_accounts"), ("source_yield", "source_yield", "build"),
                                 ("retention", "retention", "build"), ("stories", "stories", "summary")):
                try:
                    out[key] = getattr(self.backend._m(mod), fn)()
                except Exception as exc:
                    out[key] = {"error": str(exc)[:200]}
            return out

    def test_timeline(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("test_timeline").view(a.get("start"), a.get("end"))}

    def test_timeline_plan(self, p, a):
        def work():
            TL = self.backend._m("test_timeline")
            patch = {k: a[k] for k in ("title", "stage", "start", "end", "test_id", "notes", "prep_days", "post_days", "read_hours",
                                       "kind", "cluster", "ec_ids", "prepare_on") if k in a}
            if a.get("account_id"):
                _, row = self._account_row(a["account_id"])
                label = str(row.get("label") or a["account_id"])
                handle = next((w for w in label.replace("(", " ").split() if w.startswith("@")), None)
                patch.update(profile_id=a["account_id"], account=handle or label)
            if a["action"] != "add" and not a.get("plan_id"):
                raise ValueError("plan_id is required to update or cancel a plan")
            r = TL.apply(a["action"], plan_id=a.get("plan_id"), patch=None if a["action"] == "cancel" else patch,
                         expected_revision=a.get("expected_revision"), request_id="mcp:" + a["request_id"],
                         by="mcp:" + p.owner, reason=a["reason"])
            return {"record_id": r["plan"]["id"], "plan": r["plan"], "revision": r["revision"]}
        return self._mkt_write(p, a, "test_timeline_plan", work, grant="test_timeline")

    def looks(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("look_loop").build(a.get("account_id"), a.get("cluster"))}

    def look_adopt(self, p, a):
        fit = a.get("brand_core_fit") or None
        if fit and fit.get("status") in ("accepted", "rejected"):
            self._need_words(a)

        def work():
            item = dict(a.get("item") or {})
            if set(item) - {"label", "description", "image_url", "setting_type", "garment_notes", "tags", "notes", "us_cues"}:
                raise ValueError("item fields: label, description, image_url, setting_type, garment_notes, tags, notes, us_cues")
            if fit and a.get("owner_instruction"):
                fit["decided_by"] = p.owner
                fit["note"] = (str(fit.get("note") or "") + " | owner: " + a["owner_instruction"]).strip(" |")
            r = self.backend._m("look_loop").adopt(profile_id=a.get("account_id"), reel_url=a.get("reel_url"), family=a["family"],
                                                   package_id=a["package_id"], item_id=a.get("item_id"), item=item or None,
                                                   origin=a.get("origin"), brand_core_fit=fit, from_ec=a.get("ec_id"),
                                                   test_id=a.get("test_id"), qa_passed=a.get("qa_passed") is True,
                                                   actor="mcp:" + p.owner)
            return {"record_id": r["item"]["id"], "action": r["action"], "item": r["item"], "revision": r["revision"],
                    "linked_reel": r["linked_reel"]}
        return self._mkt_write(p, a, "look_adopted", work, grant="usr_library")

    def ec_board(self, p, a):
        _owner(p)
        with self.backend._read_context():
            B = self.backend._m("ec_board")
            try:
                if a.get("ec_id"):
                    out = B.ec(a["ec_id"], a.get("test_id"))
                    for row in ("competitor", "ours"):
                        out[row]["frame_count"] = len(out[row].pop("frames", []) or [])
                    return {"owner": p.owner, **out}
                if not a.get("test_id"):
                    raise ValueError("pass test_id (its EC cards) or ec_id (one EC's board)")
                return {"owner": p.owner, **B.board(a["test_id"])}
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 409) from None

    def ec_read_estimate(self, p, a):
        _owner(p)
        with self.backend._read_context():
            try:
                return {"owner": p.owner, **self.backend._m("reel_observation").estimate_ec(a["ec_id"], a["test_id"])}
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 409) from None

    def ec_read_request(self, p, a):
        if not self._auto_reads():
            self._need_words(a)
            if a.get("approved_usd") is None:
                raise Fault("native_validation_failed", "approved_usd is required (the owner's approved amount)", 400)

        def work():
            r = self.backend._m("reel_observation").request_ec(
                a["ec_id"], a["test_id"], owner=p.owner, approved_usd=a.get("approved_usd") or 0,
                note=f"owner: {a.get('owner_instruction') or 'v186 automatic Analyst read (Vincent rule 2)'}")
            return {"record_id": r["id"], **r}
        return self._mkt_write(p, a, "ec_read_requested", work, grant="reel_observation_requests")

    def portfolio(self, p, a):
        _owner(p)
        with self.backend._read_context():
            g = self.backend._m("next_test").guide()
            AT = self.backend._m("auto_tests")
            eng = dict(g.get("engine") or {})
            log = AT._log_read()
            return {"owner": p.owner, **eng, "planned": AT.planned(), "recent_auto_errors": (log.get("errors") or [])[-5:],
                    "last_auto_run": log.get("last_run")}

    def portfolio_targets(self, p, a):
        self._need_words(a)
        if a.get("pool_target") is None and a.get("monthly_net") is None and a.get("kpis") is None:
            raise Fault("native_validation_failed", "pass pool_target, monthly_net and/or mode + kpis", 409)
        if (a.get("kpis") is None) != (a.get("mode") is None):
            raise Fault("native_validation_failed", "mode and kpis go together", 409)

        def work():
            G, PE = self.backend._m("goals"), self.backend._m("portfolio_engine")
            g = G._load()
            m = g.setdefault("modes", {"ramp_up": {}, "steady": {}, "scale": {}})
            if a.get("pool_target") is not None:
                m.setdefault("ramp_up", {})["pool_target"] = int(a["pool_target"])
            if a.get("monthly_net") is not None:
                m.setdefault("scale", {})["monthly_net"] = float(a["monthly_net"])
            m["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            m["updated_by"] = "mcp:" + p.owner
            G._save(g)
            out = {"record_id": "portfolio_targets", "settings": PE.mode_settings()}
            if a.get("mode"):
                out["goals"] = self.backend._m("mode_goals").save(a["mode"], a["kpis"], by="mcp:" + p.owner)
            return out
        return self._mkt_write(p, a, "portfolio_targets", work)

    def auto_tests_preview(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("auto_tests").ensure(dry=True)}

    def card_choice(self, p, a):
        _owner(p)
        with self.backend._read_context():
            try:
                return {"owner": p.owner, **self.backend._m("cluster_choice").card(a["test_id"])}
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 409) from None

    def card_choose(self, p, a):
        self._need_words(a)

        def work():
            CC = self.backend._m("cluster_choice")
            by, basis = "mcp:" + p.owner, "owner: " + a["owner_instruction"]
            if a["kind"] == "cluster":
                if not a.get("cluster"):
                    raise ValueError("pass cluster (like C2)")
                r = CC.choose(a["test_id"], a["cluster"], by=by, basis=basis)
            else:
                if not a.get("approach"):
                    raise ValueError("pass approach (discovery, mixed or package)")
                r = CC.choose_usr(a["test_id"], a["approach"], by=by, basis=basis)
            return {"record_id": a["test_id"], "choice": r}
        return self._mkt_write(p, a, "card_choose", work, grant="test_cards")

    def autopilot(self, p, a):
        _owner(p)
        with self.backend._read_context():
            AL = self.backend._m("autoloop")
            st = AL.status()
        # v163 (owner 2026-10-25): plain label only; no state change. 'live' = the rules are signed; Autopilot itself is
        # a separate switch (autopilot_mode.on) that only Vincent turns on.
        on = bool(((st.get("autopilot_mode") or {}) if isinstance(st, dict) else {}).get("on"))
        if isinstance(st, dict) and "mode_label" not in st:
            st["mode_label"] = (("rules signed; Autopilot on" if on else "rules signed; Autopilot off (Approval mode)")
                                if st.get("mode") == "live" else "rules not signed (preview)")
        return {"owner": p.owner, **st}

    def autopilot_raise(self, p, a):
        def work():
            import json as _json, os as _os, time as _time
            if not str(a.get("question") or "").strip():
                raise ValueError("write the question")
            path = self.backend.marketing_root / "state" / "autopilot_inbox.json"
            try:
                data = _json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {"items": []}
            row = {"request_id": p.subject + ":" + a["request_id"], "bot": a["bot"], "question": a["question"].strip(),
                   "evidence": (a.get("evidence") or "").strip() or None, "test_id": a.get("test_id") or None,
                   "account": a.get("account") or None, "options": [o.strip() for o in a.get("options") or [] if o.strip()],
                   "recommendation": (a.get("recommendation") or "").strip() or None, "level": a.get("level") or "edge",
                   "reason": a["reason"], "by": "mcp:" + p.owner, "at": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())}
            data["items"] = (data.get("items") or [])[-299:] + [row]
            tmp = path.with_name("autopilot_inbox.json.tmp")
            tmp.write_text(_json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            _os.replace(tmp, path)
            return {"record_id": row["request_id"], "queued": True,
                    "next": "The relay numbers it within 5 minutes; Slack only while Autopilot mode is on. Read the answer in marketing_autopilot."}
        return self._mkt_write(p, a, "autopilot_question_raised", work, grant="autopilot_inbox")

    def fixed_costs(self, p, a):
        _owner(p)
        with self.backend._read_context():
            c = self.backend._m("money").costs()
        items = [{"name": i.get("name"), "usd_month": i.get("usd_month"), "kind": i.get("kind")} for i in c.get("items") or []]
        return {"owner": p.owner, "items": items, "count": len(items),
                "total_usd_month": round(sum(float(i["usd_month"] or 0) for i in items), 2),
                "by_kind": {k: round(sum(float(i["usd_month"] or 0) for i in items if i["kind"] == k), 2)
                            for k in ("tools", "accounts", "people", "other")},
                "saved_at": c.get("updated")}

    def owner_board(self, p, a):
        _owner(p)
        with self.backend._read_context():
            AS, NT = self.backend._m("assignments"), self.backend._m("next_test")
            return {"owner": p.owner, **AS.board(NT.guide())}

    def owner_assign(self, p, a):
        self._need_words(a)
        AS = self.backend._m("assignments")
        if a.get("preview"):
            _owner(p)
            try:
                return {"owner": p.owner, **AS.set_owner(a["test_id"], a["role"], preview=True)}
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:300], 409) from None

        def work():
            r = AS.set_owner(a["test_id"], a["role"], by="mcp:" + p.owner, reason=a["owner_instruction"][:300],
                             expected_revision=a.get("expected_revision"))
            return {"record_id": a["test_id"], "role": r["role"], "previous": r["previous"], "revision": r["revision"]}
        return self._mkt_write(p, a, "owner_assign", work, grant="assignments")

    def reel_post_check(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("reel_post").check(a["ec_id"], a["rv_id"], a.get("test_id") or "")}

    def reel_post(self, p, a):
        def work():
            r = self.backend._m("reel_post").enqueue(a["ec_id"], a["rv_id"], caption=a["caption"], request_id=a["request_id"],
                                                     trial=bool(a.get("trial")), scheduled_for=a.get("scheduled_for") or "",
                                                     test_id=a.get("test_id") or "", share_to_feed=a.get("share_to_feed"),
                                                     actor="mcp:" + p.owner,
                                                     reason=a["reason"])   # F09 v268: the reason goes in explicitly
            return {"record_id": a["request_id"], "status": r.get("status"), "test_id": r.get("test_id"),
                    "next": "The server sends it within a minute: check marketing_reel_posts."}
        return self._mkt_write(p, a, "reel_post", work, grant="reel_posts")

    def bonus_post_check(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("reel_post").bonus_check(
                a["account_id"], content_type=a.get("content_type") or "spotlight", ec_id=a.get("ec_id") or "",
                rv_id=a.get("rv_id") or "", media=a.get("media") or "")}

    def bonus_post(self, p, a):
        def work():
            r = self.backend._m("reel_post").bonus_enqueue(
                a["account_id"], content_type=a["content_type"], caption=a.get("caption") or "", request_id=a["request_id"],
                ec_id=a.get("ec_id") or "", rv_id=a.get("rv_id") or "", media=a.get("media") or "",
                scheduled_for=a.get("scheduled_for") or "", actor="mcp:" + p.owner)
            return {"record_id": a["request_id"], "status": r.get("status"), "platform": r.get("platform") or "snapchat",
                    "route": r.get("route") or "zernio",
                    "next": "The server sends it within a minute: check marketing_reel_posts."}
        return self._mkt_write(p, a, "bonus_post", work, grant="reel_posts")

    def prep_options(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("test_timeline").prep_options()}

    def daily_ops(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("stories").daily_ops()}

    def daily_ops_set(self, p, a):
        def work():
            STO = self.backend._m("stories")
            if a["action"] == "set":
                missing = [k for k in ("account_id", "kind", "day") if not a.get(k)] + ([] if "value" in a else ["value"])
                if missing:
                    raise Fault("invalid_arguments", "set needs " + ", ".join(missing), 400)
                self._account_row(a["account_id"])
                r = STO.set_count(a["account_id"], a["kind"], a["day"], int(a["value"]), by="mcp:" + p.owner)
                return {"record_id": f"{a['account_id']}:{a['kind']}:{a['day']}", "set": a["value"], "result": r}
            if not a.get("count"):
                raise Fault("invalid_arguments", "bank_add needs count (not 0)", 400)
            r = STO.bank_add(int(a["count"]), by="mcp:" + p.owner, note=a.get("note") or "")
            return {"record_id": r.get("id"), "bank": STO.daily_ops().get("bank")}
        return self._mkt_write(p, a, "daily_ops_set", work, grant="stories")

    # ---- v221 carousel posting through Zernio (ships OFF; core/carousel_post.py, grant carousel_posts) ----
    def carousel_post_check(self, p, a):
        _owner(p)
        with self.backend._read_context():
            CP = self.backend._m("carousel_post")
            return {"owner": p.owner, **self._v196_native(lambda: CP.check(
                a["job_id"], a["ec_id"], a["test_id"], caption=a.get("caption") or "", scheduled_for=a.get("scheduled_for") or ""))}

    def carousel_post(self, p, a):
        def work():
            CP = self.backend._m("carousel_post")
            r = self._v196_native(lambda: CP.enqueue(a["job_id"], a["ec_id"], a["test_id"], caption=a["caption"],
                                                      request_id=a["request_id"], scheduled_for=a.get("scheduled_for") or "",
                                                      actor="mcp:" + p.owner))
            return {"record_id": a["request_id"], "status": r.get("status"), "test_id": r.get("test_id"),
                    "next": "The server sends it within a minute: check marketing_carousel_posts."}
        return self._mkt_write(p, a, "carousel_post", work, grant="carousel_posts")

    def carousel_posts(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, **self.backend._m("carousel_post").posts(int(a.get("limit") or 50))}

    def carousel_post_switch(self, p, a):
        rid = str(a.get("request_id") or "")
        if rid.startswith("grok-") and not rid.startswith("grok-chief-"):
            raise Fault("forbidden", "marketing_carousel_post_switch: bots call this only as grok-chief-... (Chief of Staff)", 403)
        if len(str(a.get("owner_words") or "").strip()) < 2:
            raise Fault("owner_instruction_required", "Pass owner_words: Vincent's own words, verbatim", 400)

        def work():
            CP = self.backend._m("carousel_post")
            return {"record_id": "carousel_post_switch", **self._v196_native(lambda: CP.switch_set(
                a["enabled"] is True, owner_words=a["owner_words"], by="mcp:" + p.owner, dry_run=a.get("dry_run") is True))}
        return self._mkt_write(p, a, "carousel_post_switch_set", work, grant="carousel_posts")

    def reel_posts(self, p, a):
        _owner(p)
        with self.backend._read_context():
            rows = self.backend._m("reel_post").recent(int(a.get("limit") or 20))
            return {"owner": p.owner, "posts": [{k: r.get(k) for k in ("request_id", "ec_id", "rv_id", "test_id", "status", "post_url",
                                                                      "linked", "error", "trial", "scheduled_for", "at", "sent_at", "kind", "platform", "profile_id",
                                                                      "content_type", "caption")} for r in rows]}

    def _weekly_task(self, p, task_id):
        detail = self.backend.marketing_task_detail(p, {"task_id": task_id})
        task = detail.get("task") or {}
        if not task:
            raise Fault("not_found", "Weekly task not found", 404)
        return task, detail.get("revision")

    def task_schedule(self, p, a):
        _owner(p)
        task, rev = self._weekly_task(p, a["task_id"])
        state = {"task_id": a["task_id"], "title": task.get("title"), "owner": task.get("owner"), "owner_label": task.get("owner_label"),
                 "status": task.get("status"), "scheduled_date": task.get("scheduled_date"), "revision": rev}
        if a.get("preview") or "scheduled_date" not in a:
            return {**state, "preview": True, "intended": a.get("scheduled_date")}
        if task.get("status") in ("done", "cancelled"):
            raise Fault("native_validation_failed", "This task is finished; nothing to schedule", 409)
        if task.get("owner") not in ("ai", "codex") + ("chief", "strategist", "producer", "publisher", "analyst", "growth"):
            self._need_words(a)
        missing = [k for k in ("expected_revision", "request_id", "reason") if not a.get(k)]
        if missing:
            raise Fault("invalid_arguments", "Provide " + ", ".join(missing) + " (run with preview:true to get the revision)", 400)

        def work():
            b = self.backend
            with b._m("state").campaigns_lock():
                r = b._m("work_planning").apply("update", task_id=a["task_id"], patch={"scheduled_date": a["scheduled_date"]},
                                                expected_revision=a["expected_revision"], request_id=a["request_id"],
                                                reason=(a["reason"] + (" | owner: " + a["owner_instruction"] if a.get("owner_instruction") else ""))[:500])
            t = r.get("task") or {}
            return {"record_id": a["task_id"], "scheduled_date": t.get("scheduled_date"), "owner": t.get("owner"),
                    "revision": r.get("revision"),
                    "sync": "Self shows the new day in the assignee's War Map / Calendar on its next Business sync. For a Company-shared"
                            " task push it now: self_company_task_plan, then self_company_delivery_sync (member)."}
        return self._mkt_write(p, a, "task_schedule", work)

    def task_work(self, p, a):
        _owner(p)
        task, rev = self._weekly_task(p, a["task_id"])
        if task.get("owner") not in ("ai", "codex") + ("chief", "strategist", "producer", "publisher", "analyst", "growth"):
            raise Fault("forbidden", "Only a Grok bot's own tasks (owner chief / strategist / producer / publisher / analyst / growth, or legacy ai / codex /"
                        " chief / strategist / producer / publisher / analyst / growth); a person's task stays theirs", 403)
        if a["status"] == "done" and not str(a.get("done_evidence") or task.get("done_evidence") or "").strip():
            raise Fault("native_validation_failed", "done needs done_evidence (a link, a record id or a read)", 409)

        def work():
            b = self.backend
            patch = {k: a[k] for k in ("status", "done_evidence", "done_checks") if k in a}
            with b._m("state").campaigns_lock():
                r = b._m("work_planning").apply("status", task_id=a["task_id"], patch=patch, expected_revision=a["expected_revision"],
                                                request_id=a["request_id"], reason=a["reason"])
            t = r.get("task") or {}
            return {"record_id": a["task_id"], "status": t.get("status"), "revision": r.get("revision")}
        return self._mkt_write(p, a, "task_work", work)

    def weekly_task_assign(self, p, a):
        _owner(p)
        b = self.backend
        person = {"ceo", "coo", "you"}
        if a["mode"] == "create":
            for k in ("title", "kind", "owner"):
                if not a.get(k):
                    raise Fault("invalid_arguments", f"create needs {k}", 400)
            if a["owner"] in person:
                self._need_words(a)
            patch = {k: a[k] for k in ("title", "kind", "owner", "details", "scheduled_date", "links") if k in a}
            action, task_id = "create", None
        else:
            if not a.get("task_id"):
                raise Fault("invalid_arguments", "edit needs task_id", 400)
            task, _ = self._weekly_task(p, a["task_id"])
            patch = {k: a[k] for k in ("title", "details", "owner", "scheduled_date", "links") if k in a}
            if not patch:
                raise Fault("invalid_arguments", "nothing to change", 400)
            if ("owner" in patch and patch["owner"] != task.get("owner")) or task.get("owner") in person:
                self._need_words(a)
            action, task_id = "update", a["task_id"]

        def work():
            with b._m("state").campaigns_lock():
                r = b._m("work_planning").apply(action, task_id=task_id, patch=patch, expected_revision=a["expected_revision"],
                                                request_id=a["request_id"],
                                                reason=(a["reason"] + (" | owner: " + a["owner_instruction"] if a.get("owner_instruction") else ""))[:500])
            t = r.get("task") or {}
            return {"record_id": t.get("id"), "task": {k: t.get(k) for k in ("id", "title", "owner", "owner_label", "scheduled_date", "status", "kind")},
                    "revision": r.get("revision"),
                    "sync": "Self imports a person's task into their War Map / Calendar on its 5-minute Business sync."}
        return self._mkt_write(p, a, "weekly_task_assign", work)

    def today_task_done(self, p, a):
        def work():
            try:
                t = self.backend._m("operating_state").set_task_done(a["task_id"])
            except ValueError as exc:
                raise Fault("not_found", str(exc)[:200], 404) from None
            return {"record_id": a["task_id"], "done_at": t.get("done_at"), "title": t.get("title")}
        return self._mkt_write(p, a, "today_task_done", work, grant="today_tasks")

    def roadmap(self, p, a):
        _owner(p)
        with self.backend._read_context():
            snap = __import__("pathlib").Path(self.backend.marketing_root) / "state" / "roadmap_snapshot.json"
            try:
                d = json.loads(snap.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise Fault("not_found", "No Live map snapshot yet: it is saved each time the dashboard shows the Live map", 404) from None
            return {"owner": p.owner, "saved_at": d.get("saved_at"), **(d.get("data") or {})}

    def qual_override(self, p, a):
        self._need_words(a)
        return self._qual_write(p, a, "override", decision=True)

    def dashboard_job(self, p, a):
        if a["kind"] == "media_cleanup_apply":
            self._need_words(a)

        def work():
            args = {k: a[k] for k in ("profile_id", "days", "test_id", "post_ids", "report_id") if k in a}
            r = self.backend._m("mcp_jobs").enqueue(a["kind"], args, request_id=a["request_id"], by="mcp:" + p.owner,
                                                   reason=(a["reason"] + (" | owner: " + a["owner_instruction"] if a.get("owner_instruction") else ""))[:300])
            return {"record_id": a["request_id"], "kind": r["kind"], "status": r["status"],
                    "next": "The dashboard host runs it within a minute: read marketing_dashboard_jobs."}
        return self._mkt_write(p, a, "dashboard_job", work, grant="mcp_jobs")

    def dashboard_jobs(self, p, a):
        _owner(p)
        with self.backend._read_context():
            return {"owner": p.owner, "jobs": self.backend._m("mcp_jobs").recent(int(a.get("limit") or 20), a.get("request_id") or "")}

    # ---- v271 (release round 3a, release3-1202) ----
    def reel_edit(self, p, a):
        """F14: a bot's cut / crop / zoom of one Reel in Review. This worker may start no process, so the edit is queued for the
        dashboard host (core/mcp_jobs.py kind reel_edit, run within a minute by reels-mcp-jobs) under the mcp_jobs grant. The edit is
        recorded under the bot (bot:<role> from a grok-<role>- request_id; else bot:connector), never under a person."""
        import re
        if not (a.get("keep") or a.get("crop") or str(a.get("text") or "").strip()):
            raise Fault("invalid_arguments", "marketing_reel_edit: give keep / crop, or text in plain words", 400)
        m = re.match(r"^grok-([a-z][a-z0-9_]{1,30})-", str(a["request_id"]))
        actor = "bot:" + (m.group(1) if m else "connector")

        def work():
            args = {"rv_id": a["rv_id"], "ec_id": a["ec_id"], "actor": actor, **{k: a[k] for k in ("keep", "crop", "text") if a.get(k)}}
            r = self.backend._m("mcp_jobs").enqueue("reel_edit", args, request_id=a["request_id"], by="mcp:" + p.owner, reason=a["reason"][:300])
            return {"record_id": a["request_id"], "kind": "reel_edit", "status": r["status"], "by": actor,
                    "next": "The dashboard host makes the edit within a minute: read marketing_reel_edit_status with this request_id."}
        return self._mkt_write(p, a, "reel_edit_queued", work, grant="mcp_jobs")

    def reel_edit_status(self, p, a):
        _owner(p)
        with self.backend._read_context():
            jobs = [j for j in self.backend._m("mcp_jobs").recent(request_id=a["request_id"]) if j.get("kind") == "reel_edit"]
            if not jobs:
                raise Fault("not_found", "No Reel edit has this request_id (marketing_reel_edit queues one)", 404)
            j = jobs[-1]
            out = {"owner": p.owner, "request_id": j.get("request_id"), "job": j.get("status"), "error": j.get("error"),
                   "by": (j.get("args") or {}).get("actor"), "result": j.get("result")}
            eid = str((j.get("result") or {}).get("id") or "")
            if eid:
                RE = self.backend._m("reel_edit")
                out["edit"] = RE.ai_status(eid) if eid.startswith("ai-") else RE.status(eid)
            return out

    def carousel_plan(self, p, a):
        _owner(p)
        with self.backend._read_context():
            CP, WD = self.backend._m("carousel_plan"), self.backend._m("wake_dispatch")
            out = {"owner": p.owner, **CP.summary(compact=True)}
            out["commands"] = WD.carousel_commands(10)
            out["making_hold"] = CP.making_hold()
            out["how"] = CP.HOW
            return out

    def carousel_plan_command(self, p, a):
        import re
        rid = str(a["request_id"])
        m = re.match(r"^grok-(rosie|strategist|chief)-", rid)
        if not m:
            raise Fault("forbidden", "marketing_carousel_plan_command: request_id grok-rosie-... (Elle's words), grok-strategist-... or grok-chief-...", 403)

        def work():
            r = self.backend._m("wake_dispatch").carousel_command(m.group(1), a["command"], by="mcp:" + p.owner)
            return {"record_id": rid, **r}
        return self._mkt_write(p, a, "carousel_plan_command", work, grant="ops")

    # ---- v274 (release round 4, release4-1202): BOT-4 ----
    def rules_read(self, p, a):
        """BOT-4: the live rules of record through core/rules_of_record.load_strict (a missing, half-written or empty table is said,
        never read as 'no rule'), so bots quote the live table and its version instead of a synced copy. Read only."""
        import re
        _owner(p)
        with self.backend._read_context():
            RR = self.backend._m("rules_of_record")
            try:
                t = RR.load_strict()
            except Exception as exc:
                if type(exc).__name__ == "TableUnreadable":
                    raise Fault("rules_unreadable", str(exc)[:300], 503) from None
                raise
        rows = {r.get("id"): r for r in t.get("rules") or [] if isinstance(r, dict) and r.get("id")}

        def full(r):
            return {"id": r.get("id"), "area": r.get("area"), "text": r.get("text"), "value": r.get("value")}
        out = {"owner": p.owner, "version": t.get("version"), "effective": t.get("effective"), "count": len(rows),
               "source": "state/rules_of_record.json (live table)"}
        if a.get("changed_since"):
            hist = [h for h in t.get("history") or [] if isinstance(h, dict)]
            at = next((i for i, h in enumerate(hist) if h.get("version") == a["changed_since"]), None)
            if at is None:
                raise Fault("not_found", f"Rule table version {a['changed_since']} is not in the table history (live: {t.get('version')})", 404)
            changed, ids = [], []
            for h in hist[at + 1:]:
                rid = []
                for c in h.get("changes") or []:
                    m = re.match(r"^(R-[A-Z0-9][A-Z0-9-]*)", str(c))
                    if m and m.group(1) not in rid:
                        rid.append(m.group(1))
                changed.append({"version": h.get("version"), "effective": h.get("effective"), "rule_ids": rid})
                ids += [x for x in rid if x not in ids]
            out.update(since=a["changed_since"], changed=changed, rules=[full(rows[i]) for i in ids if i in rows],
                       retired=[i for i in ids if i not in rows])
            return out
        if a.get("ids"):
            out.update(rules=[full(rows[i]) for i in a["ids"] if i in rows], unknown_ids=[i for i in a["ids"] if i not in rows])
            return out
        out.update(index=[{"id": i, "area": r.get("area"), "head": str(r.get("text") or "")[:140]} for i, r in rows.items()],
                   how="Pass ids (up to 40) for the full texts, or changed_since=<version> for what changed after that version."
                       " Quote the version with any rule you cite.")
        return out

    def _goals_call(self, fn):
        G = self.backend._m("goals")
        original = G._invalidate
        G._invalidate = lambda: None          # the cache refresh is the dashboard's job (its file is outside this grant)
        try:
            return fn(G)
        except ValueError as exc:
            raise Fault("native_validation_failed", "The Goals page rejected this: " + str(exc)[:300], 409) from None
        finally:
            G._invalidate = original

    def okr_month_create(self, p, a):
        self._need_words(a)

        def work():
            G = self.backend._m("goals")
            if (G._load().get("okrs") or {}).get(a["month"]):
                raise Fault("native_validation_failed", "That month already has OKRs: use marketing_okr_update", 409)
            saved = self._goals_call(lambda G: G.set_okrs(a["month"], a["objectives"]))
            return {"record_id": a["month"], "okrs": saved}
        return self._mkt_write(p, a, "okr_month_create", work)

    def account_cadence(self, p, a):
        self._need_words(a)

        def work():
            own = self._goals_call(lambda G: G.set_account_os(a["profile_id"], a.get("values"), a.get("enabled")))
            return {"record_id": a["profile_id"], "cadence": own}
        return self._mkt_write(p, a, "account_cadence", work)

    def post_log(self, p, a):
        def work():
            if a["action"] == "log":
                for k in ("profile_id", "kind"):
                    if not a.get(k):
                        raise Fault("invalid_arguments", f"log needs {k}", 400)
                e = self._goals_call(lambda G: G.log_post(a["profile_id"], a["kind"], a.get("n") or 1, a.get("post_id"), a.get("at"), by="mcp:" + p.owner))
                return {"record_id": e["id"], "entry": e}
            if not a.get("entry_id"):
                raise Fault("invalid_arguments", "unlog needs entry_id", 400)
            self._goals_call(lambda G: G.unlog(a["entry_id"]))
            return {"record_id": a["entry_id"], "removed": True}
        return self._mkt_write(p, a, "post_log", work)

    def next_cluster_confirm(self, p, a):
        self._need_words(a)

        def work():
            r = self.backend._m("cluster_choice").confirm_next(a["test_id"], a["cluster"], by="mcp:" + p.owner,
                                                               basis="owner: " + a["owner_instruction"])
            return {"record_id": a["test_id"], "choice": r}
        return self._mkt_write(p, a, "next_cluster_confirm", work, grant="test_cards")

    def media_cleanup(self, p, a):
        _owner(p)
        with self.backend._read_context():
            MC = self.backend._m("media_cleanup")
            r = MC.last_report()
            return {"owner": p.owner, **{k: v for k, v in r.items() if k != "files"}, "files": (r.get("files") or [])[:40],
                    "keep_list": sorted(MC.keep_list())}

    def media_keep(self, p, a):
        def work():
            try:
                return {"record_id": a["path"], **self.backend._m("media_cleanup").set_keep(a["path"], a.get("keep", True))}
            except ValueError as exc:
                raise Fault("native_validation_failed", str(exc)[:200], 409) from None
        return self._mkt_write(p, a, "media_keep", work, grant="media_keep")

    def source_reels(self, p, a):
        from pathlib import Path
        _owner(p)
        base = Path("/var/lib/reel-sources")
        with self.backend._read_context():
            try:
                manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                manifest = {"items": {}}
            rows, totals, superseded, non_ig = [], {}, 0, []
            for key, it in (manifest.get("items") or {}).items():
                if it.get("superseded"):   # v163: no current EC card wants it (a published RV or a replaced source)
                    superseded += 1
                    continue
                if "instagram.com/" not in str(it.get("url") or "") and not str(key).startswith("ig:"):
                    non_ig.append(key)   # v166: source Reels are Instagram only (owner 2026-10-25); data kept, hidden
                    continue
                path = it.get("path") or ""
                ok = bool(path) and Path(path).is_file()
                status = "downloaded" if ok else ("failed" if int(it.get("attempts") or 0) >= 3 else "pending")
                clusters = [c for c in (it.get("clusters") or []) if c and str(c).strip() not in ("None", "none", "null")]
                ec_ids = list(it.get("ec_ids") or [])
                for c in clusters or ["unsorted"]:
                    t = totals.setdefault(c, {"downloaded": 0, "pending": 0, "failed": 0})
                    t[status] += 1
                if a.get("cluster") and a["cluster"] not in clusters:
                    continue
                if a.get("ec_id") and a["ec_id"] not in ec_ids:
                    continue
                if a.get("status") not in (None, "all") and a["status"] != status:
                    continue
                rows.append({"code": key.split(":", 1)[-1], "url": it.get("url"), "account": it.get("account"),
                             "clusters": clusters, "ec_ids": ec_ids, "status": status,
                             "duration_s": it.get("duration_s"), "width": it.get("width"), "height": it.get("height"),
                             "has_audio": it.get("has_audio"), "fetched_at": it.get("fetched_at"),
                             "attempts": it.get("attempts"), "last_error": (it.get("last_error") or "")[:300] or None,
                             "server_path": path if ok else None})
        rows.sort(key=lambda r: ({"failed": 0, "pending": 1, "downloaded": 2}[r["status"]], ",".join(r["clusters"]), r["code"]))
        limit = int(a.get("limit") or 60)
        return {"owner": p.owner, "totals_by_cluster": totals, "count": len(rows), "items": rows[:limit],
                "truncated": len(rows) > limit, "superseded_hidden": superseded,
                "non_instagram_hidden": len(non_ig), "non_instagram_ids": sorted(non_ig)[:40],
                "how": "Every current source Reel URL on an EC card downloads automatically within ~10 minutes (burner profile,"
                       " never a model account). The card's own published RVs and replaced sources (older creative versions,"
                       " history) are not sources and are hidden (superseded_hidden). Failed = 3 tries; tell the owner with last_error."}

    def cluster_save(self, p, a):
        def work():
            from hole_mcp.write_guard import extra_grant
            CI = self.backend._m("cluster_intelligence")
            with extra_grant("clusters"), CI._lock:
                state = CI._load_state()
                if a.get("cluster_id"):
                    if self._cluster_rev(CI, state, a["cluster_id"]) != a["expected_revision"]:
                        raise Fault("revision_conflict", "The cluster changed; read marketing_cluster_edit_context again", 409)
                    out = CI.update_cluster(a["cluster_id"], dict(a["cluster"]))
                else:
                    if _digest(sorted(c.get("id") for c in CI.dataset().get("clusters") or [])) != a["expected_revision"]:
                        raise Fault("revision_conflict", "The cluster catalog changed; read marketing_cluster_edit_context again", 409)
                    out = CI.create_cluster(dict(a["cluster"]))
            cluster = (out or {}).get("cluster") if isinstance(out, dict) and "cluster" in out else out
            cid = (cluster or {}).get("id") or a.get("cluster_id")
            state = CI._load_state()
            return {"record_id": cid, "action": "update" if a.get("cluster_id") else "create", "revision": self._cluster_rev(CI, state, cid),
                    "before_revision": a["expected_revision"], "source_evidence_unchanged": True}
        return self._mkt_write(p, a, "cluster_saved", work)

    def carousel_cluster_save(self, p, a):
        def work():
            CARI = self.backend._m("carousel_intelligence")
            if a.get("assign_content_id"):
                if not a.get("cluster_id"):
                    raise Fault("invalid_arguments", "assigning needs cluster_id", 400)
                out = CARI.assign_carousel(a["assign_content_id"], a["cluster_id"]); action = "assign"
            elif a.get("cluster_id"):
                out = CARI.update_cluster(a["cluster_id"], dict(a.get("cluster") or {})); action = "update"
            else:
                if not a.get("cluster"):
                    raise Fault("invalid_arguments", "creating needs cluster", 400)
                out = CARI.create_cluster(dict(a["cluster"])); action = "create"
            cluster = (out or {}).get("cluster") if isinstance(out, dict) and "cluster" in out else out
            return {"record_id": (cluster or {}).get("id") or a.get("cluster_id"), "action": action, "content_id": a.get("assign_content_id")}
        return self._mkt_write(p, a, "carousel_cluster_saved", work, grant="carousel_clusters")

    def reel_card_save(self, p, a):
        card = dict(a["card"])
        if a.get("ec_id"):
            card["id"] = a["ec_id"]
        work = card.get("workspace")
        if work is not None and not isinstance(work, dict):
            raise Fault("invalid_arguments", "card.workspace must be an object", 400)
        if str((work or {}).get("status") or "").lower() == "approved" or str(card.get("status") or "").upper() == "APPROVED":
            raise Fault("forbidden", "Approving an EC is a person's decision in the Reel Workspace; save it as draft or in_review", 403)
        if len(json.dumps(card, default=str)) > 120000:
            raise Fault("invalid_arguments", "The card is too large; save it in smaller edits", 400)
        a = {**a, "expected_revision": a.get("expected_revision")}
        return self._reel_write(p, a, "card_saved", lambda RW: RW.save_card(card, expected_revision=a.get("expected_revision"), actor="holefm_private_mcp"))

    def reel_treatment_add(self, p, a):
        return self._reel_write(p, {**a, "rv_id": (a.get("rv") or {}).get("id")}, "treatment_added",
                                lambda RW: RW.new_treatment(a["ec_id"], dict(a["rv"]), expected_revision=a["expected_revision"], actor="holefm_private_mcp"))

    def reel_attach(self, p, a):
        return self._reel_write(p, a, "output", lambda RW: RW.attach_output(a["ec_id"], a["rv_id"], output=a["output_url"], qa_status=a["qa_status"],
                                                                         expected_revision=a["expected_revision"], actor="holefm_private_mcp"))

    def reel_publish(self, p, a):
        RL = self.backend._m("reel_lineage")

        def work(RW):
            card = RW.get_card(a["ec_id"])
            if not card:
                raise ValueError("EC not found")
            profile = (card.get("workspace") or {}).get("profile_id")
            key = RL.canonical_url(a["post_url"])
            post = self._feed(RW.S, RL, profile, {}).get(key)
            if not post:   # accounts without a feed file: a Zernio-sourced row in one of this account's Test reads
                post = next((rr for camp in RW.S.get_campaigns() if camp.get("profile_id") == profile
                             for rr in (camp.get("qualification_read") or {}).get("rows") or []
                             if rr.get("reel_url") and RL.canonical_url(rr["reel_url"]) == key and rr.get("post_id") and rr.get("published_at")
                             and rr.get("status") != "removed"), None)
            removed = any(rr.get("status") == "removed" and RL.canonical_url(rr.get("reel_url")) == key
                          for camp in RW.S.get_campaigns() for rr in (camp.get("qualification_read") or {}).get("rows") or [])
            if removed:
                raise Fault("post_removed", "This post is marked removed from Instagram in a Test read; it is not linked.", 409)
            if not post:
                raise Fault("not_confirmed_published", "This post is not in the account's synced Zernio feed or its Test read yet. Refresh"
                            " My Reels (or sync the Test read) for the account, then retry with the same request_id.", 409)
            when = post.get("published_at")
            if not when:
                raise Fault("not_confirmed_published", "Zernio has no publish time for this post yet; refresh My Reels and retry", 409)
            return RW.mark_published(a["ec_id"], a["rv_id"], url=a["post_url"], expected_revision=a["expected_revision"],
                                     test_id=a.get("test_id", ""), campaign_version=a.get("campaign_version", ""),
                                     published_at=when, actor="holefm_private_mcp")
        return self._reel_write(p, a, "published", work)

    # ---------------- automatic paid generation (worker side) ----------------
    def _ws(self):
        return self.backend._m("clients.wavespeed_mcp_client").session()

    def paid_models(self, p, a):
        _owner(p)
        args = {k: a[k] for k in ("query", "type", "limit") if k in a}
        return {"models": self._ws().call("list_models", {**args, "refresh": False}, timeout=8)}

    def paid_schema(self, p, a):
        _owner(p)
        return {"model": a["model"], "schema": self._ws().call("get_model_schema", {"model": a["model"]}, timeout=8)}

    def _price(self, model, inp):
        _clean_input(inp)
        # 2026-10-19: name missing required fields up front (the provider price call fails without them).
        try:
            schema = self._ws().call("get_model_schema", {"model": model}, timeout=3)
        except Exception:
            schema = None
        missing = [k for k in ((schema or {}).get("required") or []) if isinstance(k, str) and k not in inp] if isinstance(schema, dict) else []
        if missing:
            raise Fault("invalid_arguments", "This model needs these input fields: " + ", ".join(missing)
                        + " (see generation_paid_model_schema). Nothing was charged.", 400)
        raw = self._ws().call("get_price", {"model": model, "input": inp}, timeout=3)
        micros = _micros(raw)
        if micros is None:
            raise Fault("price_unavailable", "WaveSpeed returned no usable price for this run; nothing was charged", 503)
        return micros, raw

    def paid_quote(self, p, a):
        _owner(p)
        micros, raw = self._price(a["model"], a["input"])
        balance = _micros(self._ws().call("get_balance", {}, timeout=8))
        spent = _ledger_spent(a["budget_key"])
        return {"model": a["model"], "price_usd": micros / 1e6, "balance_usd": None if balance is None else balance / 1e6,
                "budget_key": a["budget_key"], "budget_spent_usd": spent / 1e6, "budget_cap_usd": PAID_CAP_MICROS / 1e6,
                "would_be_allowed": spent + micros <= PAID_CAP_MICROS and (balance is None or micros <= balance),
                "provider_estimate": raw, "charged": False}

    def paid_run(self, p, a):
        _owner(p)
        fingerprint = _digest({"subject": p.subject, "model": a["model"], "input": a["input"], "budget_key": a["budget_key"]})
        import sqlite3
        db = _ledger()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM runs WHERE request_id=?", (a["request_id"],)).fetchone()
            if row:
                db.execute("ROLLBACK")
                if row["fingerprint"] != fingerprint:
                    raise Fault("request_conflict", "This request_id was already used for a different paid run", 409)
                return {**_run_view(row), "replayed": True, "charged_now": False}
            micros, raw = self._price(a["model"], a["input"])
            spent = _ledger_spent(a["budget_key"], db)
            if spent + micros > PAID_CAP_MICROS:
                raise detailed("budget_cap_reached", f"Not run: this would take budget '{a['budget_key']}' to US${(spent + micros) / 1e6:.2f}, above the US$30 cap (retries included). Nothing was charged.", 409,
                               {"budget_key": a["budget_key"], "spent_usd": spent / 1e6, "price_usd": micros / 1e6, "cap_usd": PAID_CAP_MICROS / 1e6, "charged": False})
            balance = _micros(self._ws().call("get_balance", {}, timeout=2))
            if balance is not None and micros > balance:
                # owner 2026-10-22: the WaveSpeed account tops up by itself; a low balance is a wait, never a stop
                raise detailed("balance_topping_up", f"Not run yet: the price US${micros / 1e6:.3f} is above the WaveSpeed balance US${balance / 1e6:.3f}, which tops up automatically. Nothing was charged or reserved: wait about 60 s and call again with the same request_id.", 409,
                               {"price_usd": micros / 1e6, "balance_usd": balance / 1e6, "charged": False, "retry_after_s": 60, "auto_top_up": True})
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            # Reserve before the paid call: an unclear outcome still counts against the budget and is never retried.
            db.execute("INSERT INTO runs(request_id,fingerprint,budget_key,model,price_micros,status,prediction_id,subject,reason,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (a["request_id"], fingerprint, a["budget_key"], a["model"], micros, "submitting", None, p.subject, a["reason"], now))
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            db.close()
            raise
        status, prediction = "uncertain", None
        try:
            submitted = self._ws().call("run_model", {"model": a["model"], "input": a["input"], "wait_seconds": 0}, timeout=4)
            prediction = submitted.get("id") if isinstance(submitted, dict) else None
            status = "submitted" if prediction else "uncertain"
        except Exception:
            status = "uncertain"
        finally:
            db.execute("UPDATE runs SET status=?, prediction_id=? WHERE request_id=?", (status, prediction, a["request_id"]))
            db.commit()
            row = db.execute("SELECT * FROM runs WHERE request_id=?", (a["request_id"],)).fetchone()
            db.close()
            print(json.dumps({"paid_generation": {"request_id": a["request_id"], "budget_key": a["budget_key"], "model": a["model"],
                  "price_usd": micros / 1e6, "status": status, "prediction_id": prediction, "principal": p.subject, "at": now}}), file=sys.stderr, flush=True)
        view = {**_run_view(row), "replayed": False, "charged_now": status != "uncertain" or None,
                "budget_spent_usd": _ledger_spent(a["budget_key"]) / 1e6, "budget_cap_usd": PAID_CAP_MICROS / 1e6}
        if status == "uncertain":
            view["warning"] = ("The provider did not confirm the submission. It may or may not have been charged; it counts against the"
                               " budget and will not be retried automatically. Check the WaveSpeed dashboard before running it again with a new request_id.")
        return view

    def paid_wait(self, p, a):
        """owner 2026-10-22: return as soon as the run is done instead of the caller sleeping a fixed time."""
        import time as _t
        end = _t.time() + min(int(a.get("timeout_s") or 90), 110)
        while True:
            res = self.paid_status(p, {"prediction_id": a["prediction_id"]})
            if res.get("outputs") or res.get("status") in ("completed", "failed", "error", "cancelled") or _t.time() >= end:
                res["waited_until_done"] = bool(res.get("outputs") or res.get("status") in ("completed", "failed", "error", "cancelled"))
                return res
            _t.sleep(5)

    def paid_status(self, p, a):
        _owner(p)
        raw = self._ws().call("get_prediction", {"id": a["prediction_id"]}, timeout=8)
        outputs = self.backend._m("clients.wavespeed_mcp_client")._outputs(raw)
        status = str((raw or {}).get("status") or ((raw or {}).get("data") or {}).get("status") or ("completed" if outputs else "unknown")).lower()
        db = _ledger()
        try:
            if status in ("completed", "failed", "error", "cancelled"):
                db.execute("UPDATE runs SET status=? WHERE prediction_id=?", ("completed" if outputs or status == "completed" else status, a["prediction_id"]))
                db.commit()
            row = db.execute("SELECT * FROM runs WHERE prediction_id=?", (a["prediction_id"],)).fetchone()
        finally:
            db.close()
        return {"prediction_id": a["prediction_id"], "status": status, "outputs": outputs,
                "run": _run_view(row) if row else None, "charged_now": False, "published": False}

    def policy_sync(self, p, a):
        _owner(p)
        b = self.backend
        if not b.write_client:
            raise Fault("activation_required", "The policy sync runs in the gateway", 403)
        pv = b.write_client.call("self_task_calendar_policy_apply", {"task_id": a["task_id"], "preview": True})
        mk = b.write_client.call("marketing_task_calendar_policy", {"task_id": pv["marketing_task_id"]})
        state = {"self": {k: pv.get(k) for k in ("record_id", "title", "self_policy", "company_scope", "revision")},
                 "marketing": {"task_id": pv["marketing_task_id"], "calendar_policy": mk.get("calendar_policy")}}
        if a.get("preview"):
            return {**state, "preview": True}
        for k in ("expected_revision", "request_id", "reason"):
            if not a.get(k):
                raise Fault("invalid_arguments", "Provide expected_revision (Self revision from preview), request_id and reason", 400)
        res = b.write_client.call("self_task_calendar_policy_apply", {"task_id": a["task_id"], "marketing_policy": mk.get("calendar_policy") or "default",
                                  "expected_revision": a["expected_revision"], "request_id": a["request_id"], "reason": a["reason"]})
        return {**res, "marketing": state["marketing"]}

    def owner_sync(self, p, a):
        _owner(p)
        b = self.backend
        if not b.write_client:
            raise Fault("activation_required", "The owner sync runs in the gateway", 403)
        ev = b.write_client.call("self_company_owner_sync_context", {"task_id": a["task_id"]})
        detail = b.marketing_task_detail(p, {"task_id": a["task_id"]})
        task, mrev = detail.get("task") or {}, detail.get("revision")
        seats = ((b.config.get("planning_writes") or {}).get("seat_by_subject")) or {}
        people = ev.get("assignees") or []
        seat = seats.get(people[0].get("subject")) if len(people) == 1 else None
        blockers = []
        if not ev.get("company_shared"):
            blockers.append({"code": "not_company_shared", "fix": "Share and assign the Self task first (self_linked_task_share, self_company_task_assign)"})
        if len(people) != 1:
            blockers.append({"code": "assignee_count", "fix": "Assign exactly one Company member"})
        elif seat is None:
            blockers.append({"code": "assignee_has_no_marketing_seat", "fix": "The assignee has no Marketing seat binding"})
        if len(people) == 1 and not people[0].get("in_war_map"):
            blockers.append({"code": "assignee_delivery_pending", "fix": f"The shared task is not in {people[0].get('owner')}'s War Map yet: run"
                             f" self_company_delivery_sync with member {people[0].get('owner')} and task_id {a['task_id']}, check read_back.in_war_map, then retry."})
        state = {"self": {"self_task_id": ev.get("self_task_id"), "company_shared": ev.get("company_shared"),
                          "assignee": people[0].get("owner") if len(people) == 1 else None,
                          "delivered_to_assignee": people[0].get("delivered") if len(people) == 1 else None,
                          "in_assignee_war_map": people[0].get("in_war_map") if len(people) == 1 else None, "revision": ev.get("revision")},
                 "marketing": {"task_id": a["task_id"], "title": task.get("title"), "owner": task.get("owner"), "revision": mrev},
                 "intended_owner": seat, "already_consistent": seat is not None and task.get("owner") == seat, "blockers": blockers}
        if a.get("preview"):
            return {**state, "preview": True, "next": {"expected_revision": mrev, "expected_self_revision": ev.get("revision")}}
        missing = [k for k in ("expected_revision", "expected_self_revision", "request_id", "reason") if not a.get(k)]
        if missing:
            raise Fault("invalid_arguments", "Provide " + ", ".join(missing) + " (run with preview:true to get them)", 400)
        if ev.get("revision") != a["expected_self_revision"]:
            raise Fault("revision_conflict", "The Self Company assignment changed; preview again", 409)
        if blockers:
            raise detailed(blockers[0]["code"], "Owner sync not performed: " + blockers[0]["fix"], 409,
                           {**state, "self_committed": "unchanged", "marketing_committed": False})
        try:
            res = b.write_client.call("marketing_task_owner_apply", {"task_id": a["task_id"], "owner": seat, "self_evidence": ev,
                                      "expected_revision": a["expected_revision"], "request_id": a["request_id"], "reason": a["reason"],
                                      **({"accept_calendar_policy_change": True} if a.get("accept_calendar_policy_change") is True else {})})
        except Fault as exc:
            uncertain = exc.code in {"write_worker_unavailable", "write_rejected", "private_operation_rejected"}
            raise detailed(exc.code, str(exc).split("\nDETAIL ")[0], exc.status,
                           {"self": {"status": "unchanged (assignment already committed earlier)", **state["self"]},
                            "marketing": {"committed": "unknown" if uncertain else False},
                            "recovery": "Retry with the same request_id; it replays if Marketing already saved." if uncertain
                                        else "Nothing changed in Marketing; fix the reason above and retry (new revision, same or new request_id)."}) from None
        after = b.write_client.call("self_company_owner_sync_context", {"task_id": a["task_id"]})
        stable = after.get("revision") == ev.get("revision")
        return {"self": {"status": "unchanged (assignment committed earlier)", **state["self"], "unchanged_during_sync": stable},
                "marketing": res, "owner": p.owner, "record_id": a["task_id"],
                "changed_fields": [{"field": "owner", "from": res.get("owner_before"), "to": res.get("owner_after")}] if res.get("committed") else [],
                "revision": res.get("revision"), "consistent": stable and res.get("owner_after") == seat,
                "recovery": None if stable else "The Self assignment changed during the sync; run preview again and resync."}


def _owner_or_member_owner(p):
    # Self tools: the caller is the owner (member routing is the catalog's audited member handler).
    _owner(p)


@contextmanager
def _owner_origin(planner, p, a, linked):
    original = planner._write

    def write(data):
        hits = [t for t in data.get("tasks", []) if (t.get("history") or [{}])[-1].get("request_id") == a["request_id"]]
        if len(hits) != 1 or hits[0].get("owner") != a["owner"]:
            raise Fault("origin_contract_changed", "Native atomic task audit changed; no task was saved", 503)
        hits[0]["history"][-1].update(origin="holefm_private_mcp", actor_owner_id=p.task_owner_id, linked_self=linked)
        return original(data)

    planner._write = write
    try:
        yield
    finally:
        planner._write = original


def install(catalog):
    backend = catalog.backend
    cfg = backend.config
    if cfg.get("enable_planning_writes") is not True:
        return 0
    planning = Planning(backend)
    worker = backend.write_client is None
    handlers = {"marketing_okr_edit_context": planning.okr_context, "marketing_okr_update": planning.okr_update,
                "marketing_task_owner_apply": planning.owner_apply, "marketing_task_owner_sync": planning.owner_sync,
                "marketing_task_calendar_policy": planning.calendar_policy, "self_task_calendar_policy_sync": planning.policy_sync,
                "generation_paid_models": planning.paid_models, "generation_paid_model_schema": planning.paid_schema,
                "generation_paid_quote": planning.paid_quote, "generation_paid_run": planning.paid_run, "generation_paid_status": planning.paid_status, "generation_paid_wait": planning.paid_wait,
                "marketing_qualification_read_context": planning.qual_context, "marketing_qualification_read_save": planning.qual_save,
                "marketing_qualification_decision": planning.qual_decision,
                "marketing_cluster_edit_context": planning.cluster_context, "marketing_cluster_reel_tag": planning.cluster_tag,
                "marketing_cluster_reel_add": planning.cluster_add, "marketing_production_factory_update": planning.production_factory_update, "marketing_production_owner_override": planning.production_owner_override, "marketing_production_owner_override_revoke": planning.production_owner_override_revoke, "marketing_usr_package_unbind": planning.usr_package_unbind, "marketing_usr_mappings_clear": planning.usr_mappings_clear, "marketing_usr_frame_audit": planning.usr_frame_audit, "marketing_usr_frame_status": planning.usr_frame_status, "marketing_usr_frame_score_save": planning.usr_frame_score_save, "marketing_usr_vault": planning.usr_vault, "marketing_usr_lessons_update": planning.usr_lessons_update, "marketing_usr_market_reel_flag": planning.usr_market_reel_flag, "marketing_usr_frame_config": planning.usr_frame_config, "marketing_reel_brief": planning.reel_brief, "marketing_reel_brief_save": planning.reel_brief_save, "marketing_look_library": planning.look_library, "marketing_look_library_save": planning.look_library_save, "marketing_outfit_variant_prep": planning.outfit_variant_prep, "marketing_test_labels": planning.test_labels, "marketing_competitor_reads": planning.competitor_reads, "marketing_competitor_read_prep": planning.competitor_read_prep, "marketing_competitor_read_save": planning.competitor_read_save, "marketing_market_pack": planning.market_pack, "marketing_market_view": planning.market_view, "marketing_market_card_save": planning.market_card_save, "marketing_market_labels_save": planning.market_labels_save, "marketing_reel_verdict_save": planning.reel_verdict_save, "marketing_market_memo_save": planning.market_memo_save, "marketing_market_options_save": planning.market_options_save, "marketing_market_desire_merge": planning.market_desire_merge, "marketing_label_queue": planning.label_queue, "marketing_label_save": planning.label_save, "marketing_story_pick_queue": planning.story_pick_queue, "marketing_story_pick_save": planning.story_pick_save, "marketing_pattern_batch": planning.pattern_batch, "marketing_pattern_batch_save": planning.pattern_batch_save, "marketing_positioning_codebook": planning.positioning_codebook, "marketing_codebook_second_read_save": planning.codebook_second_read_save, "marketing_gold_pack": planning.gold_pack, "marketing_gold_read_save": planning.gold_read_save, "marketing_desire_bank": planning.desire_bank, "marketing_cluster_desire_save": planning.cluster_desire_save, "marketing_model_check": planning.model_check, "marketing_desire_pos": planning.desire_pos, "marketing_system_map": planning.system_map, "problems_log": planning.problems_log, "problems_update": planning.problems_update, "problems_summary": planning.problems_summary, "ops_summary": planning.ops_summary, "ops_update": planning.ops_update, "marketing_desire_bank_propose": planning.desire_bank_propose, "marketing_desire_bank_decide": planning.desire_bank_decide, "marketing_cluster_tags_propose": planning.cluster_tags_propose, "marketing_cluster_tags_confirm": planning.cluster_tags_confirm, "marketing_pos02_draft_save": planning.pos02_draft_save, "marketing_pos02_decide": planning.pos02_decide, "marketing_model_flag_answer": planning.model_flag_answer, "marketing_positioning_card_context": planning.card_context,
                "marketing_positioning_card_save": planning.card_save, "marketing_link_page_context": planning.link_context,
                "marketing_link_page_update": planning.link_update, "marketing_funnel_test_start": planning.funnel_test_start, "marketing_link_page_assign": planning.link_assign, "marketing_link_page_create": planning.link_create, "marketing_link_page_duplicate": planning.link_create, "marketing_bonus_channels": planning.bonus_channels, "marketing_bonus_account_save": planning.bonus_account_save, "marketing_stacked_link_create": planning.stacked_link_create, "marketing_stacked_links": planning.stacked_links,
                "marketing_reel_db": planning.reel_db, "marketing_reel_assign_test": planning.reel_assign, "marketing_reel_card_save": planning.reel_card_save, "marketing_carousel_post_save": planning.carousel_post_save, "marketing_carousel_tests": planning.carousel_tests, "marketing_autopilot": planning.autopilot, "marketing_fixed_costs": planning.fixed_costs, "marketing_autopilot_raise": planning.autopilot_raise, "marketing_carousel_test_create": planning.carousel_test_create, "marketing_carousel_test_post": planning.carousel_test_post, "marketing_usr_packages": planning.usr_packages, "marketing_usr_library": planning.usr_library, "marketing_test_learning": planning.test_learning, "marketing_test_learning_note": planning.test_learning_note, "marketing_funnel_manual_context": planning.funnel_manual_context, "marketing_funnel_manual_save": planning.funnel_manual_save, "marketing_research_staging_context": planning.research_staging_context, "marketing_research_creators_stage": planning.research_creators_stage, "marketing_research_creator_update": planning.research_creator_update, "marketing_research_creator_remove": planning.research_creator_remove, "marketing_positioning_pair_context": planning.positioning_pair_context, "marketing_positioning_pair_save": planning.positioning_pair_save, "marketing_usr_library_item_save": planning.usr_library_item_save, "marketing_usr_library_item_archive": planning.usr_library_item_archive, "marketing_usr_library_family_add": planning.usr_library_family_add, "marketing_usr_ec_map": planning.usr_ec_map, "marketing_usr_package_save": planning.usr_package_save, "marketing_usr_package_bind": planning.usr_package_bind, "marketing_test_next_steps": planning.test_next_steps, "marketing_attention_baseline": planning.attention_baseline, "marketing_attention_baseline_freeze": planning.attention_baseline_freeze, "marketing_reel_observations": planning.reel_observations, "marketing_reel_observe_estimate": planning.reel_observe_estimate, "marketing_reel_observe_request": planning.reel_observe_request, "marketing_reel_media_link": planning.reel_media_link, "warmup_handles_list": planning.warmup_handles_list, "warmup_handles_set": planning.warmup_handles_set, "warmup_status": planning.warmup_status, "warmup_run_step": planning.warmup_run_step, "warmup_device_user_set": planning.warmup_device_user_set, "warmup_live_set": planning.warmup_live_set, "warmup_day2_handles_set": planning.warmup_day2_handles_set, "qual_bank_list": planning.qual_bank_list, "qual_bank_add": planning.qual_bank_add, "qual_batch_build": planning.qual_batch_build, "reel_archive_queue_list": planning.reel_archive_queue_list, "reel_archive_run": planning.reel_archive_run, "story_inspo_add_handle": planning.story_inspo_add_handle, "story_inspo_scrape": planning.story_inspo_scrape, "story_inspo_list": planning.story_inspo_list, "fb_weekly_folder_set": planning.fb_weekly_folder_set, "fb_weekly_folder_clear": planning.fb_weekly_folder_clear, "fb_weekly_folder_list": planning.fb_weekly_folder_list, "fb_feed_status": planning.fb_feed_status, "fb_feed_mode_set": planning.fb_feed_mode_set, "marketing_source_filter_queue": planning.source_filter_queue, "story_inspo_label": planning.story_inspo_label, "story_runway_status": planning.story_runway_status, "story_handles_request": planning.story_handles_request, "marketing_attention_gate_set": planning.attention_gate_set, "marketing_reel_analysis_save": planning.reel_analysis_save, "marketing_reel_observation_confirm": planning.reel_observation_confirm, "marketing_cluster_evidence": planning.cluster_evidence, "marketing_cluster_evidence_review": planning.cluster_evidence_review, "marketing_test_variables": planning.test_variables, "marketing_test_variables_declare": planning.test_variables_declare, "marketing_tracking_check": planning.tracking_check, "marketing_usr_positive_library": planning.usr_positive_library, "marketing_usr_evidence": planning.usr_evidence, "marketing_usr_evidence_record": planning.usr_evidence_record, "marketing_usr_evidence_review": planning.usr_evidence_review, "marketing_usr_version_fork": planning.usr_version_fork, "marketing_imported_posts": planning.imported_posts, "marketing_imported_post_save": planning.imported_post_save, "marketing_carousel_read_add": planning.carousel_read_add, "marketing_carousel_review": planning.carousel_review, "marketing_carousel_archive": planning.carousel_archive, "marketing_account_lifecycle_context": planning.account_lifecycle_context, "marketing_account_lifecycle": planning.account_lifecycle, "marketing_account_health_record": planning.account_health_record, "marketing_story_read_save": planning.story_read_save, "marketing_loops": planning.loops, "marketing_test_timeline": planning.test_timeline, "marketing_test_timeline_plan": planning.test_timeline_plan, "marketing_looks": planning.looks, "marketing_look_adopt": planning.look_adopt, "marketing_ec_board": planning.ec_board, "marketing_ec_read_estimate": planning.ec_read_estimate, "marketing_ec_read_request": planning.ec_read_request, "marketing_portfolio": planning.portfolio, "marketing_owner_board": planning.owner_board, "marketing_owner_assign": planning.owner_assign, "marketing_reel_post_check": planning.reel_post_check, "marketing_reel_post": planning.reel_post, "marketing_prep_options": planning.prep_options, "marketing_daily_ops": planning.daily_ops, "marketing_daily_ops_set": planning.daily_ops_set, "marketing_bonus_post_check": planning.bonus_post_check, "marketing_bonus_post": planning.bonus_post, "marketing_reel_posts": planning.reel_posts, "marketing_carousel_post_check": planning.carousel_post_check, "marketing_carousel_post": planning.carousel_post, "marketing_carousel_posts": planning.carousel_posts, "marketing_carousel_post_switch": planning.carousel_post_switch, "marketing_task_schedule": planning.task_schedule, "marketing_task_work": planning.task_work, "marketing_source_reels": planning.source_reels, "marketing_weekly_task_assign": planning.weekly_task_assign, "marketing_today_task_done": planning.today_task_done, "marketing_roadmap": planning.roadmap, "marketing_qualification_override": planning.qual_override, "marketing_dashboard_job": planning.dashboard_job, "marketing_dashboard_jobs": planning.dashboard_jobs, "marketing_reel_edit": planning.reel_edit, "marketing_reel_edit_status": planning.reel_edit_status, "marketing_carousel_plan": planning.carousel_plan, "marketing_carousel_plan_command": planning.carousel_plan_command, "marketing_rules_read": planning.rules_read, "marketing_okr_month_create": planning.okr_month_create, "marketing_account_cadence": planning.account_cadence, "marketing_post_log": planning.post_log, "marketing_next_cluster_confirm": planning.next_cluster_confirm, "marketing_media_cleanup": planning.media_cleanup, "marketing_media_keep": planning.media_keep, "marketing_portfolio_targets": planning.portfolio_targets, "marketing_auto_tests_preview": planning.auto_tests_preview, "marketing_card_choice": planning.card_choice, "marketing_card_choose": planning.card_choose, "marketing_cluster_save": planning.cluster_save, "marketing_carousel_cluster_save": planning.carousel_cluster_save, "marketing_test_new_version": planning.test_new_version, "marketing_test_activate": planning.test_activate, "marketing_test_start_production": planning.test_start_production, "marketing_test_failed_set": planning.test_failed_set, "marketing_reel_treatment_add": planning.reel_treatment_add,
                "marketing_reel_attach_output": planning.reel_attach, "marketing_reel_mark_published": planning.reel_publish}
    handlers.update({_new: handlers[_old] for _old, _new in VERTICAL_ALIASES.items()})  # v267 vertical aliases
    count = 0
    for t in TOOLS:
        if t.worker_only and not worker:
            continue
        if t.name in catalog.tools:
            raise ValueError("A planning tool collides with the current catalog")
        if t.domain == "self":
            handler = (lambda p, a, name=t.name: planning.self_call(name, p, a))
        elif t.domain == "marketing" and not worker:
            handler = (lambda p, a, name=t.name: (_owner(p), backend.write_client.call(name, a))[1])
        else:
            handler = handlers[t.name]
        catalog.add(t.name, t.description, t.schema, t.scope, handler, read_only=t.read_only, destructive=t.destructive,
                    open_world=False, member_scoped=t.member_scoped)
        count += 1
    return count


def _clean_input(value, depth=0):
    """Provider input only: no local file references (the provider would read worker files) and bounded size."""
    if depth > 6:
        raise Fault("invalid_arguments", "Input is nested too deeply", 400)
    if isinstance(value, dict):
        for v in value.values():
            _clean_input(v, depth + 1)
    elif isinstance(value, list):
        if len(value) > 50:
            raise Fault("invalid_arguments", "Input list too long", 400)
        for v in value:
            _clean_input(v, depth + 1)
    elif isinstance(value, str):
        if value.startswith("@") or value.startswith("file:") or len(value) > 20000:
            raise Fault("invalid_arguments", "Local file references are not allowed; pass hosted https URLs instead", 400)
    if depth == 0 and len(json.dumps(value)) > 40000:
        raise Fault("invalid_arguments", "Input is too large", 400)


def _micros(raw):
    """USD → integer micros from a provider price/balance payload."""
    def find(v):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
        if isinstance(v, str):
            try:
                return float(v.strip().lstrip("$"))
            except ValueError:
                return None
        if isinstance(v, dict):
            for k in ("price", "cost", "estimated_cost", "total_cost", "unit_price", "balance", "amount", "usd"):
                if k in v:
                    x = find(v[k])
                    if x is not None:
                        return x
            for k in ("data", "result", "estimate"):
                if k in v:
                    x = find(v[k])
                    if x is not None:
                        return x
        return None
    x = find(raw)
    return None if x is None or x < 0 or x > 1e6 else int(round(x * 1_000_000))


def _ledger():
    import sqlite3
    db = sqlite3.connect(PAID_LEDGER, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS runs(request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, budget_key TEXT NOT NULL,
                  model TEXT NOT NULL, price_micros INTEGER NOT NULL, status TEXT NOT NULL, prediction_id TEXT, subject TEXT NOT NULL,
                  reason TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS runs_budget ON runs(budget_key)")
    return db


def _ledger_spent(budget_key, db=None):
    own = db is None
    db = db or _ledger()
    try:
        row = db.execute("SELECT COALESCE(SUM(price_micros),0) FROM runs WHERE budget_key=? AND status NOT IN ('failed','error','cancelled')", (budget_key,)).fetchone()
        return int(row[0])
    finally:
        if own:
            db.close()


def _run_view(row):
    return {"request_id": row["request_id"], "budget_key": row["budget_key"], "model": row["model"], "price_usd": row["price_micros"] / 1e6,
            "status": row["status"], "prediction_id": row["prediction_id"], "created_at": row["created_at"]}


def _native(fn, *args, **kwargs):
    """Native Weekly errors (revision_conflict, not_found, invalid …) keep their own code and message."""
    try:
        return fn(*args, **kwargs)
    except Fault:
        raise
    except ValueError as exc:
        raise Fault(getattr(exc, "code", "native_rejected"), "The native Weekly planner rejected this change: " + str(exc)[:300],
                    getattr(exc, "status", 409)) from None


class AG:
    """Owner 2026-10-25: autopilot rules R12 / R13 for bot calls (request_id grok-...). v179: only Vincent's own yes on the
    Autopilot card passes (owner_instruction "Q<n>"); otherwise R13 only in Autopilot mode inside the signed caps
    (core/autoloop.py writes state/autopilot_effective.json) and R12 never (funnel work stays human, Vincent 2026-10-26).
    Every other caller is unchanged. Kept inside this file: the workers allow only reviewed hole_mcp modules."""
    PATHS = ("/home/admin/reels-expert/state/autopilot_effective.json",
             "/opt/hole-mcp/marketing-native/state/autopilot_effective.json")

    class Refused(ValueError):
        pass

    @staticmethod
    def effective():
        import json as _json
        for path in AG.PATHS:
            try:
                with open(path, encoding="utf-8") as fh:
                    return _json.load(fh)
            except (OSError, ValueError):
                continue
        return {}

    YES = {"yes", "y", "ok", "okay", "approve", "approved", "go", "do", "sure", "yep", "yeah", "agree", "recommended",
           "yes please", "go ahead", "do it", "yes do it", "ok do it", "okay do it", "yes go", "ok go", "go for it",
           "approve it", "confirm", "confirmed", "yes confirm", "sounds good", "yes recommended", "ok yes", "yes ok"}

    @staticmethod
    def strict_yes(answer):
        """v179 (stress test 2026-10-26): the whole answer is a plain yes ("yes", "4 yes", "Q4 go ahead"); anything added
        ("ok wait for Elle first", "yes but not today", "go ahead? no") is not a yes."""
        import re as _re
        t = str(answer or "").strip().lower()
        t = _re.sub(r"^(q?\d+)\s*[.:,)\-]?\s*", "", t)
        t = _re.sub(r"\s+", " ", _re.sub(r"[.!]+$", "", t).strip())
        return bool(t) and "?" not in t and t in AG.YES

    @staticmethod
    def owner_answer(owner_instruction):
        """v179: only Vincent's own approval counts: owner_instruction names a question ("Q12") that Vincent answered himself
        on the Autopilot card (answered_by "owner ...") with a plain yes. Words a bot relays never count."""
        import json as _json, re as _re
        m = _re.search(r"\bq\s?(\d{1,5})\b", str(owner_instruction or ""), _re.I)
        if not m:
            return None
        for path in AG.PATHS:
            try:
                with open(path.replace("autopilot_effective.json", "autoloop.json"), encoding="utf-8") as fh:
                    st = _json.load(fh)
            except (OSError, ValueError):
                continue
            ex = next((e for e in (st.get("exceptions") or {}).values() if e.get("n") == int(m.group(1))), None)
            if (ex and ex.get("status") in ("answered", "done") and str(ex.get("answered_by") or "").startswith("owner")
                    and AG.strict_yes(ex.get("answer"))):
                return ex
            return None
        return None

    @staticmethod
    def check(rule, request_id, owner_instruction="", prices=()):
        if not str(request_id or "").startswith("grok-"):
            return "not a bot call"
        ex = AG.owner_answer(owner_instruction)
        if ex:
            return f"owner (answer to Q{ex['n']})"
        eff = AG.effective()
        if rule == "R12":   # v179 (Vincent 2026-10-26): funnel work stays human; never by the autopilot
            raise AG.Refused("funnel work stays human (Vincent 2026-10-26): raise the idea with marketing_autopilot_raise; "
                             "only Vincent's own yes on the Autopilot card (owner_instruction \"Q<n>\") lets a bot do it")
        if not eff.get("autopilot_mode"):
            raise AG.Refused("Approval mode: this is Vincent's call. Raise it with marketing_autopilot_raise; after Vincent "
                             "answers yes on the Autopilot card pass owner_instruction \"Q<n>\" (words a bot relays never count).")
        if not (eff.get("rules") or {}).get(rule):
            raise AG.Refused(f"autopilot rule {rule} is switched off; raise it with marketing_autopilot_raise")
        if rule == "R12" and eff.get("funnel_tests_running"):
            t = eff["funnel_tests_running"][0]
            raise AG.Refused(f"one funnel test at a time: {t.get('id')} runs until {t.get('ends_at')}")
        if rule == "R13":
            lo, hi = (list(eff.get("ppv_band") or []) + [0, 0])[:2]
            if not (lo and hi):
                raise AG.Refused("no R5 price band is set, so no PPV price may change in Autopilot mode")
            bad = [x for x in prices if not lo <= float(x) <= hi]
            if bad:
                raise AG.Refused("PPV price(s) " + ", ".join("$%g" % float(x) for x in bad) + f" outside the R5 band ${lo}-${hi}")
        return f"autopilot rule {rule}"

    @staticmethod
    def prices(value):
        out = []
        if isinstance(value, dict):
            for k, v in value.items():
                if k in ("price", "priceUsd") and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                    out.append(float(v))
                else:
                    out += AG.prices(v)
        elif isinstance(value, list):
            for v in value:
                out += AG.prices(v)
        return out

    @staticmethod
    def changed_prices(before, after):
        left, new = list(AG.prices(before)), []
        for x in AG.prices(after):
            if x in left:
                left.remove(x)
            else:
                new.append(x)
        return new
