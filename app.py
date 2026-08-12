import streamlit as st
import pandas as pd
import re

st.set_page_config(page_title="Lead Triage", layout="wide")

# ── DISQUALIFICATION SIGNALS ──────────────────────────────────────────────────
# If any of these appear in a lead's notes, they're out — not a buyer.

DQ_NOTES = [
    "not looking to buy",
    "developer looking for a role",
    "attaching my cv",
    "vc here",
    "not a direct buyer",
    "journalist writing about",
    "looking for a quote",
    "cs student",
    "free template",
    "cheap smm panel",
    "you have won",
    "offshore dev team",
    "bulk email blasting",
    "automation devs on our bench",
    "are you hiring",
    "university project",
    "final year student",
    "competing automation agency",
    "not a buyer",
    "newsletter signup",
    "mostly researching the market",
    "pricing for benchmarking",
    "high-da backlinks",
    "rank #1 guaranteed",
    "reply stop to opt out",
    "can't really pay right now",
    "bootcamp grad",
    "free material or mentorship",
    "we do similar work",
    "test test ignore",
    "qa test entry",
    "doing a university project",
    "would love to place candidates",
    "buy followers",
    "small local business, not an agency",
    "solo consultant wanting to automate my own outreach",
    "no real budget yet",
    "wanting to intro you to a few portfolio companies",
    "offer offshore",
    "we sell high-da",
    "selling a bulk",
]

DQ_TITLES = {"student", "developer", "recruiter"}

JUNK_IDS = {
    "asdf", "testrow", "header", "test",
    "l-9001", "l-9002", "l-9003", "l-9004",
}

# Agency types that are squarely in-ICP
AGENCY_TYPES = [
    "cold email agency", "demand gen agency", "b2b marketing",
    "seo agency", "performance marketing", "social media agency",
    "ppc agency", "email marketing agency", "outbound agency",
    "content agency", "influencer marketing agency", "gtm agency",
    "lead gen agency", "appointment-setting agency", "media buying agency",
    "growth agency", "ecommerce marketing agency", "recruitment marketing agency",
    "full-service marketing agency",
]


# ── HELPERS ────────────────────────────────────────────────────────────────────

def parse_budget(s):
    """Parse messy budget strings into a monthly USD amount (float or None)."""
    if not s:
        return None
    s = str(s).lower().strip()
    if s in {"", "nan", "tbd", "depends", "n/a"}:
        return None

    s = s.replace(",", "").replace("$", "").replace("/mo", "").replace("per month", "").strip()

    # Range: "6-8k", "8k-12k", "5000-7000"
    m = re.match(r"^(\d+\.?\d*)\s*k?\s*[-–]\s*(\d+\.?\d*)\s*k?$", s)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        if lo < 100:
            lo *= 1000
        if hi < 100:
            hi *= 1000
        return (lo + hi) / 2

    # Single "Xk"
    m = re.match(r"^(\d+\.?\d*)\s*k$", s)
    if m:
        return float(m.group(1)) * 1000

    # Plain number
    m = re.match(r"^(\d+\.?\d*)$", s)
    if m:
        return float(m.group(1))

    return None


def clean_email(s):
    if not s:
        return None
    s = str(s).replace("[at]", "@").replace(" ", "").strip()
    if s.lower() in {"weird-email-no-domain", "nan", ""}:
        return None
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", s):
        return None
    return s.lower()


def normalize_date(s):
    if not s or str(s).strip() in {"", "nan"}:
        return None
    try:
        from dateutil import parser as dp
        return dp.parse(str(s)).strftime("%Y-%m-%d")
    except Exception:
        return None


# ── SCORING ────────────────────────────────────────────────────────────────────
# Max score: Budget(30) + Urgency(35) + Fit(20) + Authority(15) = 100
# Contact Now: ≥ 60 | Nurture: 28–59 | Disqualify: < 28 or explicit DQ signal

def score_lead(row):
    notes = str(row.get("notes", "")).lower()
    title = str(row.get("title", "")).lower().strip()
    budget = row.get("budget_num")
    is_dup = bool(row.get("is_duplicate", False))

    if is_dup:
        return 0, "disqualify", "Duplicate submission"

    for sig in DQ_NOTES:
        if sig in notes:
            return 0, "disqualify", sig.capitalize()

    if title in DQ_TITLES:
        return 0, "disqualify", f"Non-buyer title: {title}"

    if budget == 0.0:
        return 0, "disqualify", "Budget stated as $0"

    # Budget (0–30)
    if budget is None:
        b = 5
    elif budget >= 10000:
        b = 30
    elif budget >= 8000:
        b = 26
    elif budget >= 6000:
        b = 22
    elif budget >= 4000:
        b = 15
    elif budget >= 2000:
        b = 5
    else:
        b = 0

    # Urgency / intent (0–35)
    u = 0
    u += 12 if "budget approved" in notes else 0
    u += 12 if any(x in notes for x in [
        "wants to start asap",
        "ready to pilot in the next 2 weeks",
        "wants to move in 2 weeks",
    ]) else 0
    u += 8 if ("want to start this month" in notes or "keen to move fast" in notes) else 0
    u += 8 if "decision this month" in notes else 0
    u += 6 if "this is a priority for the quarter" in notes else 0
    u += 5 if "this is my priority to solve" in notes else 0
    u += 4 if "want it automated end to end" in notes else 0
    u -= 5 if "budget not locked yet" in notes else 0
    u -= 4 if "comparing a few options" in notes else 0
    u -= 5 if "not totally sure what we need yet" in notes else 0
    u -= 3 if "would need to loop in the team" in notes else 0
    u -= 3 if "price sensitive" in notes else 0
    u -= 3 if "wont share budget yet" in notes else 0
    u -= 5 if "interested but vague on scope" in notes else 0
    u -= 2 if "decision in about a month" in notes else 0
    u_score = max(0, min(35, u))

    # Fit / ICP (0–20)
    if any(t in notes for t in AGENCY_TYPES):
        f = 20
    elif ("saas company" in notes or "ecom brand" in notes) and (
        "budgeted, serious" in notes or "real budget" in notes
    ):
        f = 16
    elif "car dealership" in notes and "money to spend" in notes:
        f = 10
    elif "want it automated end to end" in notes or "want to automate" in notes:
        f = 12
    elif "automate" in notes or "automating" in notes:
        f = 8
    elif "want to add an ai service line" in notes:
        f = 8
    else:
        f = 3
    f_score = f

    # Authority (0–15)
    senior = {
        "ceo", "founder", "owner", "coo", "managing director",
        "managing partner", "vp", "head of", "director",
    }
    a = 7 if any(t in title for t in senior) else 3
    if "i make the call here" in notes or "decision is mine" in notes:
        a += 8
    elif "this is my priority to solve" in notes:
        a += 4
    if "not sure who signs off internally" in notes:
        a = max(0, a - 4)
    elif "would need to loop in the team" in notes:
        a = max(0, a - 2)
    a_score = min(15, a)

    total = b + u_score + f_score + a_score
    triage = (
        "contact now" if total >= 60
        else "nurture" if total >= 28
        else "disqualify"
    )
    breakdown = f"Budget {b} | Urgency {u_score} | Fit {f_score} | Authority {a_score}"
    return total, triage, breakdown


# ── DATA CLEANING ──────────────────────────────────────────────────────────────

def clean_df(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df.columns = [c.strip().lower() for c in df.columns]

    if "monthly_budget" in df.columns and "budget" not in df.columns:
        df.rename(columns={"monthly_budget": "budget"}, inplace=True)

    # Remove the stray embedded header row
    df = df[df["lead_id"].astype(str).str.strip().str.lower() != "header"]

    # Drop junk/test IDs
    df = df[~df["lead_id"].astype(str).str.strip().str.lower().isin(JUNK_IDS)]
    df = df[~df["lead_id"].astype(str).str.strip().str.lower().isin({"asdf", "testrow", "test", "nan", ""})]

    # Drop rows that carry no useful data
    key_cols = [c for c in ["email", "company", "notes"] if c in df.columns]
    df = df.dropna(subset=key_cols, how="all")
    df = df[df["notes"].astype(str).str.strip().str.lower() != "nan"]

    df["email_clean"] = df["email"].apply(clean_email)
    df["date"] = df.get("created", pd.Series(dtype=str)).apply(normalize_date)
    df["budget_num"] = df["budget"].apply(parse_budget)
    df["title"] = df.get("title", pd.Series(dtype=str)).fillna("").astype(str).str.strip()
    df["name"] = df.get("name", pd.Series(dtype=str)).fillna("").astype(str).str.strip().str.title()

    df["is_duplicate"] = (
        df["notes"].astype(str).str.lower().str.contains("duplicate submission", na=False)
        | df["lead_id"].astype(str).str.lower().str.contains(r"-dup$", na=False, regex=True)
    )

    return df.reset_index(drop=True)


# ── UI ─────────────────────────────────────────────────────────────────────────

st.title("Lead Triage")
st.caption("Upload a leads export to score and rank your inbound pipeline.")

uploaded = st.file_uploader("Upload leads CSV", type=["csv"])

if not uploaded:
    st.info(
        "Upload a CSV to get started. "
        "Expected columns: lead_id, created, name, email, company, employees, "
        "website, title, source, monthly_budget (or budget), notes."
    )
    st.stop()

raw = pd.read_csv(uploaded, dtype=str)
df = clean_df(raw)

n_raw = len(raw)
n_clean = len(df)
n_dupes = int(df["is_duplicate"].sum())

scored = df.apply(score_lead, axis=1, result_type="expand")
scored.columns = ["score", "triage", "breakdown"]
df = pd.concat([df, scored], axis=1)
df = df.sort_values("score", ascending=False).reset_index(drop=True)

n_now = int((df["triage"] == "contact now").sum())
n_nurture = int((df["triage"] == "nurture").sum())
n_dq = int((df["triage"] == "disqualify").sum())

st.markdown(
    f"**{n_raw}** rows in — **{n_raw - n_clean}** removed as junk/test entries — "
    f"**{n_dupes}** duplicates flagged — **{n_clean}** leads scored"
)

st.divider()

c1, c2, c3 = st.columns(3)
c1.metric("Contact Now", n_now)
c2.metric("Nurture", n_nurture)
c3.metric("Disqualify", n_dq)

st.divider()

triage_filter = st.radio(
    "Show:", ["All", "Contact Now", "Nurture", "Disqualify"], horizontal=True
)

view = df if triage_filter == "All" else df[df["triage"] == triage_filter.lower()]

SHOW = [
    "score", "triage", "name", "email_clean", "company",
    "title", "budget", "budget_num", "source", "notes", "breakdown", "date",
]
show_cols = [c for c in SHOW if c in view.columns]

st.dataframe(
    view[show_cols].rename(columns={"email_clean": "email", "budget_num": "budget ($)"}),
    use_container_width=True,
    hide_index=True,
    column_config={
        "score": st.column_config.NumberColumn("Score", format="%d"),
    },
)

dl_cols = [
    "score", "triage", "lead_id", "name", "email_clean",
    "company", "title", "budget", "budget_num", "source", "date", "notes", "breakdown",
]
dl_cols = [c for c in dl_cols if c in df.columns]
dl = df[dl_cols].rename(columns={"email_clean": "email", "budget_num": "budget_parsed"})

st.download_button(
    "Download scored CSV",
    data=dl.to_csv(index=False),
    file_name="leads_scored.csv",
    mime="text/csv",
)