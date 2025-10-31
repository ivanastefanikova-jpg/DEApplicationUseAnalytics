import streamlit as st
import pandas as pd
import numpy as np
from datetime import date, timedelta
import altair as alt
from snowflake.snowpark.context import get_active_session


st.set_page_config(page_title="GA4 Dev Tools – Summary", layout="wide")

# --- CSS: cards, charts, fonts, colors ---
st.markdown("""
<style>
/* overall */
html, body, [class*="css"]  { font-family: Inter, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif; }
h1,h2,h3 { letter-spacing: .2px; }

/* sidebar */
section[data-testid="stSidebar"] {
  background: #fbfbfd;
  border-right: 1px solid #ececf1;
}

/* card container */
.card {
  background: #ffffff;
  border: 1px solid #ececf1;
  border-radius: 16px;
  padding: 18px 18px 14px 18px;
  box-shadow: 0 6px 16px rgba(0,0,0,.05);
}

/* KPI card grid spacing */
div[data-testid="column"] > div:has(.kpi) { padding: 6px 8px; }

/* KPI card */
.kpi {
  background: linear-gradient(180deg, #ffffff 0%, #f8f9ff 100%);
  border: 1px solid #e6e8f5;
  border-radius: 16px;
  padding: 16px 18px;
  box-shadow: 0 4px 10px rgba(46,64,255,.06);
}
.kpi .label { color:#5f6b7a; font-size:12px; text-transform:uppercase; letter-spacing:.6px; }
.kpi .value { font-size:26px; font-weight:700; margin-top:6px; }
.kpi .sub   { color:#6a7584; font-size:12px; margin-top:4px; }

/* section title spacing */
.section-title { margin: 6px 0 8px 2px; }

/* subtle page padding */
.block-container { padding-top: 1rem; padding-bottom: 2rem; }
</style>
""", unsafe_allow_html=True)

st.markdown("<h1>Summary Page Analytics</h1>", unsafe_allow_html=True)
st.caption("Daily GA4 usage metrics across Dev Tools. Use the filters on the left to slice by date range and country.")

session = get_active_session()

# -------------------------
# Helpers
# -------------------------
def run_sql_safe(sql: str) -> pd.DataFrame:
    try:
        df = session.sql(sql).to_pandas()
        return df if df is not None else pd.DataFrame()
    except Exception:
        return pd.DataFrame()

def to_zero(v, dtype=float):
    try:
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return dtype(0)
        return dtype(v)
    except Exception:
        return dtype(0)

def build_in_clause(values):
    if not values:
        return "(NULL)"
    esc = [v.replace("'", "''") for v in values]
    return "(" + ",".join(f"'{v}'" for v in esc) + ")"

def kpi_card(label:str, value:str, sub:str=""):
    st.markdown(
        f"""<div class="kpi">
              <div class="label">{label}</div>
              <div class="value">{value}</div>
              <div class="sub">{sub}</div>
            </div>""",
        unsafe_allow_html=True
    )

# unified Altair theme
alt.themes.enable("opaque")
base_cfg = alt.themes.get()()
# palette: nice categorical
palette = ['#4F46E5','#06B6D4','#10B981','#F59E0B','#EF4444','#8B5CF6','#22C55E','#0EA5E9','#E11D48','#A855F7']

# -------------------------
# Sidebar – Filters
# -------------------------
with st.sidebar:
    st.header("Filters")

    default_start = date.today() - timedelta(days=30)
    start_date = st.date_input("Start date", default_start)
    end_date   = st.date_input("End date", date.today())
    if start_date > end_date:
        st.info("Start date was after End date – swapping them.")
        start_date, end_date = end_date, start_date

    countries_df = run_sql_safe("""
        SELECT DISTINCT GEO_COUNTRY
        FROM _RAW_GBQ.GBQ_STG_DEV.GA4_DEVTOOLS_EVENTS_STG
        WHERE GEO_COUNTRY IS NOT NULL
        ORDER BY 1
    """)
    country_options = countries_df["GEO_COUNTRY"].dropna().tolist() if not countries_df.empty else []
    selected_countries = st.multiselect("Country (empty = ALL)", options=country_options)

# -------------------------
# Queries 
# -------------------------
no_country_filter = len(selected_countries) == 0

if no_country_filter:
    monthly_sql = f"""
        SELECT
          APP_NAME,
          DATE_TRUNC('month', EVENT_DATE) AS MONTH,
          SUM(TOTAL_USERS) AS USERS,
          SUM(SESSIONS) AS SESSIONS,
          ROUND(SUM(ENGAGED_SESSIONS)::FLOAT / NULLIF(SUM(SESSIONS),0), 4) AS ENGAGEMENT_RATE,
          ROUND(SUM(SESSIONS*AVG_SESSION_DURATION_SECONDS)::FLOAT / NULLIF(SUM(SESSIONS),0), 2) AS AVG_SESSION_SECONDS
        FROM _RAW_GBQ.GBQ_STG_DEV.GA4_DEV_TOOLS_DAILY_METRICS
        WHERE EVENT_DATE BETWEEN '{start_date}'::DATE AND '{end_date}'::DATE
        GROUP BY 1,2
        ORDER BY MONTH, APP_NAME;
    """
    kpi_sql = f"""
        SELECT
          SUM(TOTAL_USERS) AS TOTAL_USERS,
          SUM(SESSIONS) AS TOTAL_SESSIONS,
          ROUND(SUM(ENGAGED_SESSIONS)::FLOAT / NULLIF(SUM(SESSIONS),0), 4) AS ENGAGEMENT_RATE,
          ROUND(SUM(SESSIONS*AVG_SESSION_DURATION_SECONDS)::FLOAT / NULLIF(SUM(SESSIONS),0), 2) AS AVG_SESSION_SECONDS
        FROM _RAW_GBQ.GBQ_STG_DEV.GA4_DEV_TOOLS_DAILY_METRICS
        WHERE EVENT_DATE BETWEEN '{start_date}'::DATE AND '{end_date}'::DATE;
    """
    pie_sql = f"""
        WITH U AS (
          SELECT APP_NAME, SUM(TOTAL_USERS) AS USERS
          FROM _RAW_GBQ.GBQ_STG_DEV.GA4_DEV_TOOLS_DAILY_METRICS
          WHERE EVENT_DATE BETWEEN '{start_date}'::DATE AND '{end_date}'::DATE
          GROUP BY 1
        )
        SELECT APP_NAME, USERS, ROUND(USERS / NULLIF(SUM(USERS) OVER (),0), 4) AS PCT_OF_TOTAL
        FROM U
        ORDER BY USERS DESC;
    """
else:
    country_in = build_in_clause(selected_countries)
    monthly_sql = f"""
        WITH base AS (
          SELECT *
          FROM _RAW_GBQ.GBQ_STG_DEV.GA4_DEVTOOLS_EVENTS_STG
          WHERE EVENT_DATE BETWEEN '{start_date}'::DATE AND '{end_date}'::DATE
            AND GEO_COUNTRY IN {country_in}
        ),
        sessions AS (
          SELECT APP_NAME, EVENT_DATE, SESSION_ID, ANY_VALUE(USER_PSEUDO_ID) AS USER_PSEUDO_ID
          FROM base
          WHERE EVENT_NAME='session_start' AND SESSION_ID IS NOT NULL
          GROUP BY 1,2,3
        ),
        engaged AS (
          SELECT DISTINCT APP_NAME, EVENT_DATE, SESSION_ID
          FROM base
          WHERE EVENT_NAME='user_engagement' AND SESSION_ID IS NOT NULL
        ),
        durations AS (
          SELECT APP_NAME, EVENT_DATE, SESSION_ID, SUM(ENGAGEMENT_TIME_MSEC) AS MSEC
          FROM base
          WHERE SESSION_ID IS NOT NULL
          GROUP BY 1,2,3
        ),
        users_daily AS (
          SELECT APP_NAME, EVENT_DATE, COUNT(DISTINCT USER_PSEUDO_ID) AS USERS
          FROM base
          GROUP BY 1,2
        )
        SELECT
          u.APP_NAME,
          DATE_TRUNC('month', u.EVENT_DATE) AS MONTH,
          SUM(u.USERS) AS USERS,
          SUM(sc.SESSIONS) AS SESSIONS,
          ROUND(SUM(es.ENGAGED_SESSIONS)::FLOAT / NULLIF(SUM(sc.SESSIONS),0), 4) AS ENGAGEMENT_RATE,
          ROUND(SUM(sd.TOTAL_MSEC)::FLOAT / NULLIF(SUM(sc.SESSIONS),0) / 1000, 2) AS AVG_SESSION_SECONDS
        FROM users_daily u
        LEFT JOIN (SELECT APP_NAME, EVENT_DATE, COUNT(*) AS SESSIONS FROM sessions GROUP BY 1,2) sc
          USING (APP_NAME, EVENT_DATE)
        LEFT JOIN (SELECT APP_NAME, EVENT_DATE, COUNT(*) AS ENGAGED_SESSIONS FROM engaged GROUP BY 1,2) es
          USING (APP_NAME, EVENT_DATE)
        LEFT JOIN (SELECT APP_NAME, EVENT_DATE, SUM(MSEC) AS TOTAL_MSEC FROM durations GROUP BY 1,2) sd
          USING (APP_NAME, EVENT_DATE)
        GROUP BY 1,2
        ORDER BY MONTH, APP_NAME;
    """
    kpi_sql = f"""
        WITH base AS (
          SELECT *
          FROM _RAW_GBQ.GBQ_STG_DEV.GA4_DEVTOOLS_EVENTS_STG
          WHERE EVENT_DATE BETWEEN '{start_date}'::DATE AND '{end_date}'::DATE
            AND GEO_COUNTRY IN {country_in}
        ),
        sessions AS (
          SELECT APP_NAME, EVENT_DATE, SESSION_ID
          FROM base
          WHERE EVENT_NAME='session_start' AND SESSION_ID IS NOT NULL
          GROUP BY 1,2,3
        ),
        engaged AS (
          SELECT DISTINCT APP_NAME, EVENT_DATE, SESSION_ID
          FROM base
          WHERE EVENT_NAME='user_engagement' AND SESSION_ID IS NOT NULL
        ),
        durations AS (
          SELECT APP_NAME, EVENT_DATE, SESSION_ID, SUM(ENGAGEMENT_TIME_MSEC) AS MSEC
          FROM base
          WHERE SESSION_ID IS NOT NULL
          GROUP BY 1,2,3
        ),
        users_daily AS (
          SELECT APP_NAME, EVENT_DATE, COUNT(DISTINCT USER_PSEUDO_ID) AS USERS
          FROM base
          GROUP BY 1,2
        )
        SELECT
          SUM(u.USERS) AS TOTAL_USERS,
          SUM(sc.SESSIONS) AS TOTAL_SESSIONS,
          ROUND(SUM(es.ENGAGED_SESSIONS)::FLOAT / NULLIF(SUM(sc.SESSIONS),0), 4) AS ENGAGEMENT_RATE,
          ROUND(SUM(sd.TOTAL_MSEC)::FLOAT / NULLIF(SUM(sc.SESSIONS),0) / 1000, 2) AS AVG_SESSION_SECONDS
        FROM users_daily u
        LEFT JOIN (SELECT APP_NAME, EVENT_DATE, COUNT(*) AS SESSIONS FROM sessions GROUP BY 1,2) sc
          USING (APP_NAME, EVENT_DATE)
        LEFT JOIN (SELECT APP_NAME, EVENT_DATE, COUNT(*) AS ENGAGED_SESSIONS FROM engaged GROUP BY 1,2) es
          USING (APP_NAME, EVENT_DATE)
        LEFT JOIN (SELECT APP_NAME, EVENT_DATE, SUM(MSEC) AS TOTAL_MSEC FROM durations GROUP BY 1,2) sd
          USING (APP_NAME, EVENT_DATE);
    """
    pie_sql = f"""
        WITH base AS (
          SELECT *
          FROM _RAW_GBQ.GBQ_STG_DEV.GA4_DEVTOOLS_EVENTS_STG
          WHERE EVENT_DATE BETWEEN '{start_date}'::DATE AND '{end_date}'::DATE
            AND GEO_COUNTRY IN {country_in}
        )
        SELECT
          APP_NAME,
          COUNT(DISTINCT USER_PSEUDO_ID) AS USERS,
          ROUND(COUNT(DISTINCT USER_PSEUDO_ID) / NULLIF(SUM(COUNT(DISTINCT USER_PSEUDO_ID)) OVER (),0), 4) AS PCT_OF_TOTAL
        FROM base
        GROUP BY APP_NAME
        ORDER BY USERS DESC;
    """

# -------------------------
# Fetch data
# -------------------------
monthly_df = run_sql_safe(monthly_sql)
kpi_df = run_sql_safe(kpi_sql)
pie_df = run_sql_safe(pie_sql)

# month name for table only
if not monthly_df.empty:
    monthly_df["MONTH_NAME"] = pd.to_datetime(monthly_df["MONTH"]).dt.strftime("%B %Y")
    table_cols = ["APP_NAME","MONTH_NAME","USERS","SESSIONS","ENGAGEMENT_RATE","AVG_SESSION_SECONDS"]
    table_df = monthly_df[table_cols].copy()
else:
    table_df = monthly_df.copy()

# KPI zeros fallback
if kpi_df.empty:
    total_users = 0; total_sessions = 0; engagement_rate = 0.0; avg_session_seconds = 0.0
else:
    row = kpi_df.iloc[0]
    total_users = to_zero(row.get("TOTAL_USERS", 0), int)
    total_sessions = to_zero(row.get("TOTAL_SESSIONS", 0), int)
    engagement_rate = to_zero(row.get("ENGAGEMENT_RATE", 0.0), float)
    avg_session_seconds = to_zero(row.get("AVG_SESSION_SECONDS", 0.0), float)

# -------------------------
# KPI Cards
# -------------------------
c1, c2, c3, c4 = st.columns(4)
with c1: kpi_card("Total Users", f"{total_users:,}")
with c2: kpi_card("Sessions", f"{total_sessions:,}")
with c3: kpi_card("Engagement Rate", f"{engagement_rate:.2%}")
with c4: kpi_card("Avg. Session (s)", f"{avg_session_seconds:.0f}")

# -------------------------
# Pie chart
# -------------------------

st.markdown('<h3 class="section-title"> % of Total Users per Tool </h3>', unsafe_allow_html=True)

with st.container():
    if pie_df.empty or pie_df["USERS"].fillna(0).sum() == 0:
        st.info("No user data for the selected filters.")
    else:
        pie_plot = pie_df.copy()
        pie_plot["PCT_OF_TOTAL"] = pie_plot["PCT_OF_TOTAL"].fillna(0)
        pie_plot["PCT_LABEL"] = (pie_plot["PCT_OF_TOTAL"] * 100).round(1).astype(str) + "%"
        pie_plot["LEGEND_LABEL"] = pie_plot["APP_NAME"] + " — " + pie_plot["PCT_LABEL"]

        pie = (
            alt.Chart(pie_plot)
            .mark_arc(outerRadius=120, innerRadius=48)
            .encode(
                theta=alt.Theta("PCT_OF_TOTAL:Q"),
                color=alt.Color(
                    "LEGEND_LABEL:N",
                    legend=alt.Legend(
                        title=None,
                        orient="left",
                        columns=1,
                        labelLimit=500,
                        labelFontSize=12,
                        symbolSize=180,
                        symbolStrokeWidth=1,
                    ),
                    scale=alt.Scale(range=palette),
                ),
                tooltip=[
                    alt.Tooltip("APP_NAME:N", title="Tool"),
                    alt.Tooltip("USERS:Q", title="Users", format=",.0f"),
                    alt.Tooltip("PCT_OF_TOTAL:Q", title="% of Total", format=".1%"),
                ],
            )
            .properties(height=360, width=680)
        )

        labels = (
            alt.Chart(pie_plot)
            .mark_text(radius=140, size=12)
            .encode(
                theta="PCT_OF_TOTAL:Q",
                text="PCT_LABEL:N",
                color=alt.value("#111"),
            )
        )

        layered = (
            (pie) #(pie +labels)
            .configure_view(stroke=None)
            .configure_axis(labelFontSize=12, titleFontSize=12)
        )

        st.altair_chart(layered, use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)


# -------------------------
# Stacked bar
# -------------------------
st.markdown('<h3 class="section-title"> Sessions per Tool (Monthly) </h3>', unsafe_allow_html=True)
with st.container():
    if monthly_df.empty or monthly_df["SESSIONS"].fillna(0).sum() == 0:
        st.info("No session data for the selected filters.")
    else:
        stacked = (
            alt.Chart(monthly_df, width={"step": 48})  
            .mark_bar()
            .encode(
                x=alt.X(
                    'yearmonth(MONTH):O',
                    title='Month',
                    axis=alt.Axis(format='%b %Y', labelAngle=0)
                ),
                y=alt.Y('SESSIONS:Q', title='Sessions'),
                color=alt.Color(
                    'APP_NAME:N',
                    legend=alt.Legend(title=None, orient='left', labelLimit=400),
                    scale=alt.Scale(range=palette)
                )
            )
            .properties(height=360)
            .configure_view(stroke=None)
            .configure_axis(labelFontSize=12, titleFontSize=12)
        )
        st.altair_chart(stacked, use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

# -------------------------
# Line chart
# -------------------------
st.markdown('<h3 class="section-title"> Engagement Rate per Tool (Monthly) </h3>', unsafe_allow_html=True)
with st.container():
    if monthly_df.empty:
        st.info("No engagement data for the selected filters.")
    else:
        md = monthly_df.copy()
        md["ENGAGEMENT_RATE"] = md["ENGAGEMENT_RATE"].fillna(0.0)
        line = (
            alt.Chart(md)
            .mark_line(point=True)
            .encode(
                x=alt.X("MONTH:T", title="Month", axis=alt.Axis(format="%b %Y")),
                y=alt.Y("ENGAGEMENT_RATE:Q", title="Engagement Rate", axis=alt.Axis(format="%")),
                color=alt.Color(
                    "APP_NAME:N",
                    legend=alt.Legend(title=None, orient="left", labelLimit=400),
                    scale=alt.Scale(range=palette)
                )
            )
            .properties(height=360)
            .configure_view(stroke=None)
            .configure_axis(labelFontSize=12, titleFontSize=12)
        )

        st.altair_chart(line, use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

# -------------------------
# Data table
# -------------------------
st.markdown('<h3 class="section-title"> Data </h3>', unsafe_allow_html=True)
with st.container():
    if table_df.empty:
        st.info("No rows to display for the selected filters.")
    else:
        display_df = table_df.rename(columns={
            "APP_NAME": "Tool",
            "MONTH_NAME": "Month",
            "USERS": "Users",
            "SESSIONS": "Sessions",
            "ENGAGEMENT_RATE": "Engagement rate",
            "AVG_SESSION_SECONDS": "Avg. session (s)"
        })
        st.dataframe(display_df, use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

st.markdown("### 🔗 Navigate to Tool Dashboards")

tools = [
    "Tools in Scope",
    "Antibody Lookup Tool",
    "CST Product Finder",
    "Peptide Search Tool",
    "Sample Lineage",
    "Protein Expression Search",
    "Target List Lookup Tool",
    "Development Request Dashboard",
    "Data Sources",
]

cols = st.columns(3)
for i, tool in enumerate(tools):
    filename = f"{i+1}_{tool.replace(' ', '_').replace('/', '_')}.py"
    with cols[i % 3]:
        st.page_link(f"pages/{filename}", label=tool, icon="📊")
