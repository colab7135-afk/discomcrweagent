import streamlit as st
import pandas as pd
import requests
import math
import time
from io import BytesIO

st.set_page_config(page_title="DISCOM Crew Allocation Agent", page_icon="⚡", layout="wide")

st.title("⚡ DISCOM AI Crew Dispatch & Coordination Agent")
st.caption("Training demonstration | Upload complaint and maintenance-team records at runtime")

st.warning(
    "TRAINING USE ONLY. This application generates recommendations, not dispatch orders. "
    "Do not use it for live utility operations. A qualified control-room authority must verify "
    "all information and approve any assignment. Never use this app to issue switching commands."
)

REQUIRED_COMPLAINTS = [
    "Complaint_ID", "Complaint_Location", "Required_Skill", "Severity",
    "Consumers_Affected", "Reported_Date_Time", "Complaint_Status"
]
REQUIRED_TEAMS = [
    "Team_ID", "Team_Location", "Availability", "Technical_Skill",
    "Authorized", "Current_Assignment"
]

def clean_text(value):
    if pd.isna(value):
        return ""
    return str(value).strip()

def normalize(value):
    return clean_text(value).lower()

def validate_columns(df, required, label):
    missing = [c for c in required if c not in df.columns]
    if missing:
        st.error(f"{label} file is missing required columns: {', '.join(missing)}")
        st.stop()

def parse_yes(value):
    return normalize(value) in {"yes", "y", "true", "1", "authorized"}

def parse_available(value):
    return normalize(value) in {"available", "free", "yes", "true"}

def severity_rank(value):
    return {"high": 0, "medium": 1, "low": 2}.get(normalize(value), 3)

@st.cache_data(show_spinner=False, ttl=86400)
def geocode_location(location):
    """Best-effort OSM geocoding. Public Nominatim service is rate-limited."""
    query = clean_text(location)
    if not query:
        return None
    url = "https://nominatim.openstreetmap.org/search"
    headers = {"User-Agent": "DISCOM-Training-Crew-Allocation-Demo/1.0 (educational use)"}
    try:
        response = requests.get(
            url, params={"q": query + ", India", "format": "json", "limit": 1},
            headers=headers, timeout=12
        )
        response.raise_for_status()
        results = response.json()
        if not results:
            return None
        return (float(results[0]["lat"]), float(results[0]["lon"]))
    except Exception:
        return None

@st.cache_data(show_spinner=False, ttl=86400)
def road_distance_km(origin_lat, origin_lon, dest_lat, dest_lon):
    """Best-effort OSRM driving route distance; None means unavailable."""
    url = (
        f"https://router.project-osrm.org/route/v1/driving/"
        f"{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
    )
    try:
        response = requests.get(
            url, params={"overview": "false", "steps": "false"}, timeout=15
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") == "Ok" and payload.get("routes"):
            return round(payload["routes"][0]["distance"] / 1000, 2)
    except Exception:
        return None
    return None

def locality_estimate(a, b):
    """Only a rough text similarity indicator; deliberately not a distance."""
    aa = set(normalize(a).replace(",", " ").split())
    bb = set(normalize(b).replace(",", " ").split())
    aa.discard("india")
    bb.discard("india")
    if not aa or not bb:
        return 0.0
    return len(aa & bb) / max(1, len(aa | bb))

def get_proximity(complaint_loc, team_loc, use_roads, geo_cache):
    if use_roads:
        if complaint_loc not in geo_cache:
            geo_cache[complaint_loc] = geocode_location(complaint_loc)
            time.sleep(1.05)  # Respect public Nominatim's one-request-per-second policy.
        if team_loc not in geo_cache:
            geo_cache[team_loc] = geocode_location(team_loc)
            time.sleep(1.05)
        a, b = geo_cache.get(complaint_loc), geo_cache.get(team_loc)
        if a and b:
            km = road_distance_km(a[0], a[1], b[0], b[1])
            if km is not None:
                return (km, "OSRM road-route estimate")
    score = locality_estimate(complaint_loc, team_loc)
    return (score, "Locality text similarity only (not a distance)")

def allocate(complaints, teams, use_roads):
    c = complaints.copy()
    t = teams.copy()
    c["Reported_Date_Time"] = pd.to_datetime(c["Reported_Date_Time"], errors="coerce")
    c["Consumers_Affected"] = pd.to_numeric(c["Consumers_Affected"], errors="coerce").fillna(0)
    c["Complaint_Status"] = c["Complaint_Status"].fillna("").astype(str).str.strip()
    t["Availability"] = t["Availability"].fillna("").astype(str).str.strip()
    t["Current_Assignment"] = t["Current_Assignment"].fillna("").astype(str).str.strip()

    c["__severity"] = c["Severity"].apply(severity_rank)
    c = c.sort_values(
        ["__severity", "Consumers_Affected", "Reported_Date_Time"],
        ascending=[True, False, True], na_position="last"
    )

    team_used = set()
    recommendations, exceptions = [], []
    geo_cache = {}

    # Retain teams with a live/busy assignment. If a team points to a Closed
    # complaint, flag the stale reference and do not treat it as an active job.
    complaint_status_by_id = {
        clean_text(r["Complaint_ID"]): normalize(r["Complaint_Status"])
        for _, r in c.iterrows()
    }
    for _, row in t.iterrows():
        assignment = clean_text(row["Current_Assignment"])
        if assignment.lower() in {"", "none", "nan", "na"}:
            if not parse_available(row["Availability"]):
                team_used.add(clean_text(row["Team_ID"]))
            continue
        linked_status = complaint_status_by_id.get(assignment)
        if linked_status == "closed" and parse_available(row["Availability"]):
            exceptions.append(
                f"{clean_text(row['Team_ID'])}: current assignment references Closed complaint "
                f"{assignment}; verify and clear the stale assignment before operational use."
            )
        else:
            team_used.add(clean_text(row["Team_ID"]))

    for _, row in c.iterrows():
        cid = clean_text(row["Complaint_ID"])
        status = normalize(row["Complaint_Status"])
        existing = clean_text(row.get("Assigned_Team_ID", "")) if "Assigned_Team_ID" in c.columns else ""

        if status == "closed":
            recommendations.append({
                "Complaint_ID": cid, "Priority": clean_text(row["Severity"]),
                "Recommended_Team": "", "Proximity": "", "Basis": "",
                "Decision": "Excluded - Closed"
            })
            continue

        if status in {"in progress", "in-progress", "inprogress"}:
            recommendations.append({
                "Complaint_ID": cid, "Priority": clean_text(row["Severity"]),
                "Recommended_Team": existing, "Proximity": "", "Basis": "",
                "Decision": "Retain existing assignment - In Progress"
            })
            if existing:
                matching = t[t["Team_ID"].astype(str).str.strip() == existing]
                if matching.empty:
                    exceptions.append(f"{cid}: assigned team {existing} was not found in Teams file.")
                else:
                    team_row = matching.iloc[0]
                    if clean_text(team_row["Current_Assignment"]) not in {cid, "None", ""}:
                        exceptions.append(f"{cid}: team {existing} assignment does not match complaint record.")
                    if not parse_available(team_row["Availability"]):
                        # Busy is expected for an in-progress assignment; do not alter it.
                        pass
            else:
                exceptions.append(f"{cid}: In Progress complaint has no Assigned_Team_ID; verify manually.")
            continue

        if status != "open":
            recommendations.append({
                "Complaint_ID": cid, "Priority": clean_text(row["Severity"]),
                "Recommended_Team": "", "Proximity": "", "Basis": "",
                "Decision": f"Not processed - unrecognised status: {clean_text(row['Complaint_Status'])}"
            })
            exceptions.append(f"{cid}: unrecognised complaint status.")
            continue

        candidates = []
        for _, team in t.iterrows():
            tid = clean_text(team["Team_ID"])
            if tid in team_used:
                continue
            if not parse_available(team["Availability"]):
                continue
            if not parse_yes(team["Authorized"]):
                continue
            if normalize(team["Technical_Skill"]) != normalize(row["Required_Skill"]):
                continue
            proximity, basis = get_proximity(
                clean_text(row["Complaint_Location"]),
                clean_text(team["Team_Location"]),
                use_roads, geo_cache
            )
            candidates.append((proximity, tid, basis, clean_text(team["Team_Location"])))

        if not candidates:
            recommendations.append({
                "Complaint_ID": cid, "Priority": clean_text(row["Severity"]),
                "Recommended_Team": "", "Proximity": "", "Basis": "",
                "Decision": "Escalate - No eligible available authorised team"
            })
            continue

        if use_roads and all(x[2] == "OSRM road-route estimate" for x in candidates):
            chosen = min(candidates, key=lambda x: x[0])
            proximity_text = f"{chosen[0]:.2f} km"
            chosen_basis = chosen[2]
        else:
            # If any routing lookup fails, avoid mixing kilometres with text scores.
            # Choose by locality similarity and label the result as an unverified heuristic.
            chosen = max(candidates, key=lambda x: (
                locality_estimate(clean_text(row["Complaint_Location"]), x[3]), x[1]
            ))
            proximity_text = "Not verified"
            chosen_basis = "Locality text similarity only (not a distance)"

        team_used.add(chosen[1])
        recommendations.append({
            "Complaint_ID": cid, "Priority": clean_text(row["Severity"]),
            "Recommended_Team": chosen[1], "Proximity": proximity_text,
            "Basis": chosen_basis,
            "Decision": "Recommendation - awaiting human approval"
        })

    result = pd.DataFrame(recommendations)
    # Return in original complaint order for easy reconciliation.
    order = {clean_text(v): i for i, v in enumerate(complaints["Complaint_ID"])}
    result["__order"] = result["Complaint_ID"].map(order)
    result = result.sort_values("__order").drop(columns="__order")
    return result, exceptions

def csv_bytes(df):
    return df.to_csv(index=False).encode("utf-8-sig")

with st.sidebar:
    st.header("1. Upload input files")
    complaints_file = st.file_uploader("Complaints CSV", type=["csv"], key="complaints_upload")
    teams_file = st.file_uploader("Maintenance Teams CSV", type=["csv"], key="teams_upload")
    st.divider()
    st.header("2. Proximity method")
    use_roads = st.checkbox(
        "Try OpenStreetMap + OSRM road-route estimates",
        value=True,
        help="Uses public best-effort services. Geocoding can take time and may fail. No service-level guarantee."
    )
    st.caption("If route lookup fails, the app falls back to locality text similarity. This is not a road distance.")
    st.caption("Map data attribution: © OpenStreetMap contributors; routing by OSRM demo service.")

if not complaints_file or not teams_file:
    st.info("Upload both CSV files in the sidebar to begin. Sample files are included in the downloadable project ZIP.")
    st.subheader("What the agent checks")
    st.markdown(
        "- Complaint status: Closed / In Progress / Open\n"
        "- Priority: High, then Medium, then Low; affected consumers; report time\n"
        "- Required skill, availability and authorisation\n"
        "- One team can receive at most one new recommendation\n"
        "- Escalation when no eligible team is found"
    )
    st.stop()

try:
    complaints = pd.read_csv(complaints_file).fillna("")
    teams = pd.read_csv(teams_file).fillna("")
except Exception as exc:
    st.error(f"Could not read the uploaded CSV file: {exc}")
    st.stop()

validate_columns(complaints, REQUIRED_COMPLAINTS, "Complaints")
validate_columns(teams, REQUIRED_TEAMS, "Teams")
if "Assigned_Team_ID" not in complaints.columns:
    complaints["Assigned_Team_ID"] = ""

# Keep editable working copies in the current browser session.
if "working_complaints" not in st.session_state:
    st.session_state.working_complaints = complaints.copy()
if "working_teams" not in st.session_state:
    st.session_state.working_teams = teams.copy()

st.subheader("Input data and runtime updates")
left, right = st.columns(2)
with left:
    st.markdown("**Complaints**")
    edited_complaints = st.data_editor(
        st.session_state.working_complaints,
        use_container_width=True, num_rows="dynamic", key="complaints_editor"
    )
with right:
    st.markdown("**Maintenance teams**")
    edited_teams = st.data_editor(
        st.session_state.working_teams,
        use_container_width=True, num_rows="dynamic", key="teams_editor"
    )

st.session_state.working_complaints = edited_complaints.copy()
st.session_state.working_teams = edited_teams.copy()

if st.button("🔄 Recalculate crew recommendations", type="primary", use_container_width=True):
    with st.spinner("Checking eligibility and proximity. Road lookups may take a little time..."):
        result, exceptions = allocate(
            st.session_state.working_complaints,
            st.session_state.working_teams,
            use_roads
        )
    st.session_state.allocation_result = result
    st.session_state.exceptions = exceptions

if "allocation_result" in st.session_state:
    result = st.session_state.allocation_result
    st.divider()
    st.subheader("Allocation recommendations")
    a, b, c, d = st.columns(4)
    a.metric("Total complaints", len(st.session_state.working_complaints))
    b.metric("New team recommendations", int(result["Decision"].str.startswith("Recommendation").sum()))
    c.metric("Escalations", int(result["Decision"].str.startswith("Escalate").sum()))
    d.metric("Closed complaints", int((result["Decision"] == "Excluded - Closed").sum()))
    st.dataframe(result, use_container_width=True, hide_index=True)

    escalations = result[result["Decision"].str.startswith("Escalate")]
    if not escalations.empty:
        st.error("Escalations require control-room review.")
        st.dataframe(escalations[["Complaint_ID", "Priority", "Decision"]], use_container_width=True, hide_index=True)

    if st.session_state.exceptions:
        st.warning("Data consistency checks")
        for item in st.session_state.exceptions:
            st.write(f"- {item}")

    st.subheader("Control-room summary")
    recs = result[result["Decision"].str.startswith("Recommendation")]
    st.write(
        f"Reviewed {len(result)} complaint records. "
        f"{len(recs)} new team recommendation(s) were generated, "
        f"{len(escalations)} complaint(s) require escalation, and "
        f"{int((result['Decision'] == 'Excluded - Closed').sum())} closed complaint(s) were excluded. "
        "All recommendations remain subject to human verification and approval."
    )

    st.subheader("Optional: Apply approved recommendations to working data")
    st.caption("Use only after a trainer/control-room role-play approval. This changes the session's working tables, not the original uploaded files.")
    if st.button("Apply recommendations as approved assignments"):
        updated_c = st.session_state.working_complaints.copy()
        updated_t = st.session_state.working_teams.copy()
        for _, item in recs.iterrows():
            cid, tid = item["Complaint_ID"], item["Recommended_Team"]
            c_mask = updated_c["Complaint_ID"].astype(str).str.strip() == str(cid)
            t_mask = updated_t["Team_ID"].astype(str).str.strip() == str(tid)
            updated_c.loc[c_mask, "Assigned_Team_ID"] = tid
            updated_c.loc[c_mask, "Complaint_Status"] = "In Progress"
            updated_t.loc[t_mask, "Availability"] = "Busy"
            updated_t.loc[t_mask, "Current_Assignment"] = cid
        st.session_state.working_complaints = updated_c
        st.session_state.working_teams = updated_t
        st.success("Approved recommendations applied to this browser session's working data. Recalculate to verify.")

    st.subheader("Download outputs")
    out1, out2, out3 = st.columns(3)
    with out1:
        st.download_button("Download allocation report", csv_bytes(result), "Allocation_Recommendations.csv", "text/csv")
    with out2:
        st.download_button("Download working complaints", csv_bytes(st.session_state.working_complaints), "Updated_Complaints.csv", "text/csv")
    with out3:
        st.download_button("Download working teams", csv_bytes(st.session_state.working_teams), "Updated_Teams.csv", "text/csv")

st.caption(
    "Important limitations: rule-based training prototype, not a production AI/SCADA/OMS system. "
    "Road routes are approximate public-service estimates and may be unavailable or inaccurate. "
    "Locality similarity is not a measured distance. Use approved DISCOM data, procedures and safety controls in real operations."
)
