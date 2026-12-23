# DISCOM Crew Dispatch & Coordination Agent (Training Prototype)

## What this app does
- Uploads Complaints CSV and Maintenance Teams CSV at runtime.
- Excludes Closed complaints and retains In Progress assignments.
- Prioritises Open complaints by severity, affected consumers, then report time.
- Checks skill match, availability, authorisation and existing assignments.
- Tries OpenStreetMap geocoding + OSRM road-route distance estimates.
- If routing is unavailable, uses locality text similarity and clearly labels it as unverified (not a distance).
- Prevents a team from receiving more than one new recommendation.
- Shows escalations, a control-room summary and downloadable CSV outputs.
- Allows a trainer to edit the working tables during the session and optionally apply approved recommendations.

## Important
This is a rule-based training prototype, not an operational dispatch system. It does not send messages, dispatch crews, operate SCADA/OMS, or issue electrical switching/restoration instructions. Human review and approval are mandatory. Do not upload confidential or live utility/customer data.

Public geocoding/routing services are best-effort, rate-limited and not guaranteed. Road distances and times are estimates, not operational navigation instructions. OpenStreetMap attribution is shown in the app.

## Files
- `app.py` - Streamlit application
- `requirements.txt` - Python dependencies
- `sample_data/Agent1_Complaints.csv` - fictional training complaints
- `sample_data/Agent1_Teams.csv` - fictional training team records

## Run locally
1. Install Python 3.10 or later.
2. Open a terminal in this folder.
3. Run:
   ```bash
   pip install -r requirements.txt
   streamlit run app.py
   ```
4. Open the local URL shown in the terminal (usually http://localhost:8501).
5. Upload both CSV files in the sidebar.

## Deploy free on Streamlit Community Cloud
1. Create/sign in to GitHub.
2. Create a new repository (public is simplest for a training demo).
3. Upload `app.py`, `requirements.txt`, and the `sample_data` folder.
4. Open https://share.streamlit.io and sign in with GitHub.
5. Select **Create app**, choose your repository, branch (usually `main`) and `app.py`.
6. Click **Deploy**. Streamlit will provide a shareable `*.streamlit.app` URL.

Free hosting availability, resource limits and policies can change. See the official docs:
https://docs.streamlit.io/deploy/streamlit-community-cloud

## Input CSV columns

### Complaints CSV (required)
`Complaint_ID, Complaint_Location, Required_Skill, Severity, Consumers_Affected, Reported_Date_Time, Complaint_Status`
Optional: `Assigned_Team_ID`, `Feeder_ID`, `Voltage_Level`, `Fault_Type`, `Last_Updated_Date_Time`, etc.

Complaint status values: `Open`, `In Progress`, `Closed`.
Severity values: `High`, `Medium`, `Low`.

### Teams CSV (required)
`Team_ID, Team_Location, Availability, Technical_Skill, Authorized, Current_Assignment`

Availability values: `Available`, `Busy`.
Authorised values: `Yes`, `No`.
Use `None` or blank in `Current_Assignment` when no current assignment exists.

## Suggested classroom exercise
1. Upload the sample CSV files.
2. Run the allocation.
3. Change a complaint from Medium to High and increase its consumer count.
4. Change a team from Available to Busy.
5. Mark a complaint Closed or In Progress and observe the result.
6. Apply recommendations as approved assignments and download the updated CSVs.
