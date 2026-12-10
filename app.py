import streamlit as st
from sqlalchemy import text

st.set_page_config(page_title="Project Manager", page_icon="📊", layout="wide")
st.title("📊 Project Management & Financial Tracker")

# Connect to Neon using [connections.postgresql] in Secrets
conn = st.connection("postgresql", type="sql")


def run_write(query_sql: str, params: dict):
    """Execute an INSERT or UPDATE safely and clear cached reads."""
    with conn.session as session:
        session.execute(text(query_sql), params)
        session.commit()
    st.cache_data.clear()


# Load core lookup data
users_df = conn.query("SELECT id, full_name, role, hourly_rate FROM users ORDER BY id;", ttl=60)
projects_df = conn.query("SELECT id, title, status, priority, progress, budget FROM projects ORDER BY id;", ttl=0)

user_map = dict(zip(users_df["full_name"], users_df["id"]))
project_map = dict(zip(projects_df["title"], projects_df["id"]))

tab_overview, tab_tasks, tab_finance = st.tabs([
    "📋 Dashboard & Financials",
    "✅ Projects & Tasks",
    "⏱️ Log Time & Expenses",
])

# ---------------------------------------------------------
# TAB 1: LIVE DASHBOARD & FINANCIALS
# ---------------------------------------------------------
with tab_overview:
    dashboard_df = conn.query("SELECT * FROM project_dashboard ORDER BY due_date ASC;", ttl=0)
    finance_df = conn.query("SELECT * FROM project_financials ORDER BY id ASC;", ttl=0)

    # Convert PostgreSQL NUMERIC (Decimal) columns to float for metrics and charts
    for col in ["budget", "total_hours", "labor_cost", "direct_expenses", "total_spent", "remaining_budget"]:
        finance_df[col] = finance_df[col].astype(float)

    total_budget = finance_df["budget"].sum()
    total_spent = finance_df["total_spent"].sum()
    total_remaining = finance_df["remaining_budget"].sum()
    total_hours = finance_df["total_hours"].sum()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Budget", f"${total_budget:,.2f}")
    c2.metric("Total Spent", f"${total_spent:,.2f}")
    c3.metric("Remaining Budget", f"${total_remaining:,.2f}")
    c4.metric("Hours Logged", f"{total_hours:.1f} hrs")

    st.divider()

    # Financial Charts
    chart_left, chart_right = st.columns(2)

    with chart_left:
        st.subheader("Budget vs. Actual Spend")
        budget_chart_df = finance_df[["title", "budget", "total_spent"]].rename(
            columns={
                "title": "Project",
                "budget": "Budget ($)",
                "total_spent": "Actual Spend ($)",
            }
        )
        st.bar_chart(
            budget_chart_df,
            x="Project",
            y=["Budget ($)", "Actual Spend ($)"],
            stack=False,
        )

    with chart_right:
        st.subheader("Spend Breakdown: Labor vs. Expenses")
        breakdown_chart_df = finance_df[["title", "labor_cost", "direct_expenses"]].rename(
            columns={
                "title": "Project",
                "labor_cost": "Labor Cost ($)",
                "direct_expenses": "Direct Expenses ($)",
            }
        )
        st.bar_chart(
            breakdown_chart_df,
            x="Project",
            y=["Labor Cost ($)", "Direct Expenses ($)"],
            stack=True,
        )

    st.divider()

    st.subheader("Project Progress & Tasks")
    st.dataframe(dashboard_df, use_container_width=True, hide_index=True)

    st.subheader("Budget vs. Actual Spend (Details)")
    st.dataframe(finance_df, use_container_width=True, hide_index=True)

# ---------------------------------------------------------
# TAB 2: ADD PROJECTS & MANAGE TASKS
# ---------------------------------------------------------
with tab_tasks:
    col_left, col_right = st.columns(2)

    with col_left:
        st.subheader("Create New Project")
        with st.form("new_project_form", clear_on_submit=True):
            p_title = st.text_input("Project Title")
            p_desc = st.text_area("Description")
            p_owner = st.selectbox("Owner", options=list(user_map.keys()))
            p_status = st.selectbox("Status", ["backlog", "in_progress", "review", "completed", "on_hold"])
            p_priority = st.selectbox("Priority", ["low", "medium", "high", "critical"], index=1)
            p_budget = st.number_input("Budget ($)", min_value=0.0, step=500.0, value=5000.0)
            p_start = st.date_input("Start Date")
            p_due = st.date_input("Due Date")

            if st.form_submit_button("Add Project"):
                if not p_title.strip():
                    st.error("Project title is required.")
                elif p_due < p_start:
                    st.error("Due date must be on or after the start date.")
                else:
                    run_write(
                        """
                        INSERT INTO projects (title, description, status, priority, owner_id, budget, start_date, due_date)
                        VALUES (:title, :desc, CAST(:status AS project_status), CAST(:priority AS priority_level),
                                :owner_id, :budget, :start_date, :due_date)
                        """,
                        {
                            "title": p_title.strip(),
                            "desc": p_desc.strip(),
                            "status": p_status,
                            "priority": p_priority,
                            "owner_id": int(user_map[p_owner]),
                            "budget": p_budget,
                            "start_date": p_start,
                            "due_date": p_due,
                        },
                    )
                    st.success(f"Created '{p_title}'!")
                    st.rerun()

    with col_right:
        st.subheader("Add New Task")
        with st.form("new_task_form", clear_on_submit=True):
            t_project = st.selectbox("Project", options=list(project_map.keys()))
            t_title = st.text_input("Task Title")
            t_assignee = st.selectbox("Assignee", options=list(user_map.keys()))
            t_status = st.selectbox("Task Status", ["todo", "in_progress", "done"])
            t_due = st.date_input("Task Due Date")

            if st.form_submit_button("Add Task"):
                if not t_title.strip():
                    st.error("Task title is required.")
                else:
                    run_write(
                        """
                        INSERT INTO tasks (project_id, assignee_id, title, status, due_date)
                        VALUES (:project_id, :assignee_id, :title, CAST(:status AS task_status), :due_date)
                        """,
                        {
                            "project_id": int(project_map[t_project]),
                            "assignee_id": int(user_map[t_assignee]),
                            "title": t_title.strip(),
                            "status": t_status,
                            "due_date": t_due,
                        },
                    )
                    st.success("Task added!")
                    st.rerun()

    st.divider()
    st.subheader("All Tasks")
    tasks_df = conn.query(
        """
        SELECT t.id, p.title AS project, t.title AS task, u.full_name AS assignee, t.status, t.due_date
        FROM tasks t
        JOIN projects p ON t.project_id = p.id
        LEFT JOIN users u ON t.assignee_id = u.id
        ORDER BY t.due_date ASC NULLS LAST;
        """,
        ttl=0,
    )
    st.dataframe(tasks_df, use_container_width=True, hide_index=True)

# ---------------------------------------------------------
# TAB 3: LOG TIME & EXPENSES
# ---------------------------------------------------------
with tab_finance:
    col_time, col_exp = st.columns(2)

    with col_time:
        st.subheader("Log Work Hours")
        with st.form("log_time_form", clear_on_submit=True):
            te_project = st.selectbox("Project", options=list(project_map.keys()), key="te_proj")
            te_user = st.selectbox("Team Member", options=list(user_map.keys()), key="te_user")
            te_hours = st.number_input("Hours Worked", min_value=0.25, max_value=24.0, step=0.25, value=2.0)
            te_date = st.date_input("Work Date")
            te_billable = st.checkbox("Billable", value=True)
            te_notes = st.text_input("Notes")

            if st.form_submit_button("Save Time Entry"):
                run_write(
                    """
                    INSERT INTO time_entries (project_id, user_id, hours, billable, work_date, notes)
                    VALUES (:project_id, :user_id, :hours, :billable, :work_date, :notes)
                    """,
                    {
                        "project_id": int(project_map[te_project]),
                        "user_id": int(user_map[te_user]),
                        "hours": te_hours,
                        "billable": te_billable,
                        "work_date": te_date,
                        "notes": te_notes.strip(),
                    },
                )
                st.success("Time entry logged! Labor costs updated.")
                st.rerun()

    with col_exp:
        st.subheader("Log Direct Expense")
        with st.form("log_expense_form", clear_on_submit=True):
            ex_project = st.selectbox("Project", options=list(project_map.keys()), key="ex_proj")
            ex_user = st.selectbox("Logged By", options=list(user_map.keys()), key="ex_user")
            ex_category = st.selectbox("Category", ["software", "design", "infrastructure", "marketing", "general"])
            ex_desc = st.text_input("Expense Description")
            ex_amount = st.number_input("Amount ($)", min_value=1.0, step=10.0, value=50.0)
            ex_date = st.date_input("Incurred On")

            if st.form_submit_button("Save Expense"):
                if not ex_desc.strip():
                    st.error("Description is required.")
                else:
                    run_write(
                        """
                        INSERT INTO expenses (project_id, logged_by, category, description, amount, incurred_on)
                        VALUES (:project_id, :logged_by, :category, :description, :amount, :incurred_on)
                        """,
                        {
                            "project_id": int(project_map[ex_project]),
                            "logged_by": int(user_map[ex_user]),
                            "category": ex_category,
                            "description": ex_desc.strip(),
                            "amount": ex_amount,
                            "incurred_on": ex_date,
                        },
                    )
                    st.success("Expense saved! Budget totals updated.")
                    st.rerun()
