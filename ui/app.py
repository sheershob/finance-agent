import streamlit as st
import tempfile
import json
from decimal import Decimal

from agents.chat_agent import ChatAgent
from agents.llm import (
    DEFAULT_OPENROUTER_MODEL,
    LLMConnectionError,
)
from graph.workflow import build_workflow

from tools.csv_parser import CSVParser
from tools.validators import TransactionValidator
from tools.transaction_normalizer import TransactionNormalizer
from schemas.debt import Debt
from schemas.goal import FinancialGoal


st.set_page_config(
    page_title="AI Financial Planner",
    page_icon="💰",
    layout="wide",
)

st.markdown(
    """
    <style>
    /* Single-file uploader: hide the trailing "+" (it replaces the file, it does not add another). */
    [data-testid="stFileUploader"] button[aria-label="Add files"] {
        display: none;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

@st.cache_resource
def get_workflow():
    print("Building LangGraph workflow...", flush=True)
    workflow = build_workflow()
    print("LangGraph workflow built.", flush=True)
    return workflow

csv_parser = CSVParser()
validator = TransactionValidator()
normalizer = TransactionNormalizer()

workflow = get_workflow()


# ─────────────────────────────────────────────────────────
# Pipeline flow-diagram helpers
# ─────────────────────────────────────────────────────────

PIPELINE_STEPS = [
    ("📂", "Parse File"),
    ("✅", "Validate"),
    ("⚙️", "Normalize"),
    ("📊", "Analyse"),
    ("💡", "Recommend"),
    ("📝", "Report"),
]

_PIPELINE_CSS = """
<style>
@keyframes pulse-ring {
  0%   { box-shadow: 0 0 0 0 rgba(99,179,237,.7); }
  70%  { box-shadow: 0 0 0 8px rgba(99,179,237,0); }
  100% { box-shadow: 0 0 0 0 rgba(99,179,237,0); }
}
.pipeline-wrap {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0;
  padding: 10px 0 6px;
  font-family: 'Inter', 'Segoe UI', sans-serif;
}
.pip-step {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  min-width: 68px;
}
.pip-icon {
  width: 36px; height: 36px;
  border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  font-size: 15px;
  border: 2px solid transparent;
  transition: background .3s, border-color .3s;
}
.pip-icon.pending { background: #1e2a38; border-color: #2d3d50; color: #4a6077; }
.pip-icon.active  { background: #1a3a5c; border-color: #63b3ed; color: #fff;
                    animation: pulse-ring 1.4s ease-out infinite; }
.pip-icon.done    { background: #153a28; border-color: #38a169; color: #68d391; }
.pip-icon.error   { background: #3a1515; border-color: #e53e3e; color: #fc8181; }
.pip-label {
  font-size: 10px; font-weight: 600; letter-spacing: .03em;
  white-space: nowrap;
}
.pip-label.pending { color: #4a6077; }
.pip-label.active  { color: #90cdf4; }
.pip-label.done    { color: #68d391; }
.pip-label.error   { color: #fc8181; }
.pip-connector {
  flex: 1; height: 2px; min-width: 6px; max-width: 28px;
  margin-bottom: 16px;
  transition: background .3s;
}
.pip-connector.pending { background: #2d3d50; }
.pip-connector.done    { background: #38a169; }
.pip-connector.active  { background: linear-gradient(90deg, #38a169, #63b3ed); }
.pip-step-num {
  font-size: 9px; color: #4a6077; margin-top: -2px;
}
</style>
"""


def _render_pipeline(completed: int, active: int, error: bool = False) -> str:
    """
    Render the 6-step pipeline as an HTML string.

    completed : number of fully-done steps (0–6)
    active    : index (0–5) of the currently-running step, or -1
    error     : colour the active step red
    """
    html = _PIPELINE_CSS + '<div class="pipeline-wrap">'
    n = len(PIPELINE_STEPS)
    for i, (icon, label) in enumerate(PIPELINE_STEPS):
        if i < completed:
            cls, disp = "done", "✓"
        elif i == active:
            cls = "error" if error else "active"
            disp = "✕" if error else icon
        else:
            cls, disp = "pending", icon

        html += (
            f'<div class="pip-step">'
            f'  <div class="pip-icon {cls}">{disp}</div>'
            f'  <div class="pip-label {cls}">{label}</div>'
            f'  <div class="pip-step-num">{i + 1}/6</div>'
            f'</div>'
        )

        if i < n - 1:
            if i < completed:
                conn = "done"
            elif i == active - 1:
                conn = "active"
            else:
                conn = "pending"
            html += f'<div class="pip-connector {conn}"></div>'

    html += "</div>"
    return html


def show_pipeline(placeholder, completed: int, active: int, error: bool = False):
    placeholder.markdown(
        _render_pipeline(completed, active, error),
        unsafe_allow_html=True,
    )

# ─────────────────────────────────────────────────────────
# Render helpers
# ─────────────────────────────────────────────────────────

def render_expense_savings_chart(analysis) -> None:
    """
    Renders an interactive pie/doughnut chart for expense and savings breakdown
    with smooth loading animation and dynamic hover effects using Chart.js.
    """
    if not analysis:
        return

    if isinstance(analysis, dict):
        income = float(analysis.get("monthly_income", 0))
        expenses = float(analysis.get("monthly_expenses", 0))
        surplus = float(analysis.get("monthly_surplus", 0))
        savings_rate = float(analysis.get("savings_rate", 0))
        breakdown = analysis.get("expense_breakdown", [])
    else:
        income = float(analysis.monthly_income)
        expenses = float(analysis.monthly_expenses)
        surplus = float(analysis.monthly_surplus)
        savings_rate = float(analysis.savings_rate)
        breakdown = analysis.expense_breakdown

    labels = []
    values = []

    if isinstance(breakdown, list):
        for item in breakdown:
            cat_name = getattr(item, "category", "")
            if hasattr(cat_name, "value"):
                cat_name = cat_name.value
            cat_name = str(cat_name).replace("_", " ").title()
            amt = float(getattr(item, "amount", 0))
            if amt > 0:
                labels.append(cat_name)
                values.append(amt)
    elif isinstance(breakdown, dict):
        for cat_name, amt in breakdown.items():
            amt = float(amt)
            if amt > 0:
                labels.append(str(cat_name).replace("_", " ").title())
                values.append(amt)

    if surplus > 0:
        labels.append("Savings & Surplus")
        values.append(surplus)

    if not labels or sum(values) == 0:
        return

    sorted_slices = sorted(zip(values, labels), reverse=True)
    values, labels = zip(*sorted_slices)
    values = list(values)
    labels = list(labels)

    palette = [
        "#38BDF8",  # Sky Blue
        "#F59E0B",  # Amber
        "#8B5CF6",  # Purple
        "#EC4899",  # Pink
        "#06B6D4",  # Cyan
        "#F97316",  # Orange
        "#A855F7",  # Violet
        "#64748B",  # Slate
    ]

    colors = []
    palette_idx = 0
    for l in labels:
        if "saving" in l.lower() or "surplus" in l.lower():
            colors.append("#10B981")  # Emerald Green
        else:
            colors.append(palette[palette_idx % len(palette)])
            palette_idx += 1

    chart_data_json = json.dumps({
        "labels": labels,
        "values": values,
        "colors": colors,
    })

    surplus_label = f"₹{surplus:,.2f}" if surplus >= 0 else f"-₹{abs(surplus):,.2f}"
    surplus_sub = f"{savings_rate:.1f}% Savings Rate" if surplus >= 0 else "Deficit"
    surplus_color = "#34d399" if surplus >= 0 else "#f87171"
    expense_categories_count = sum(
        1 for label in labels if label != "Savings & Surplus"
    )

    chart_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8">
      <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
      <style>
        * {{
          box-sizing: border-box;
          margin: 0;
          padding: 0;
        }}
        body {{
          background: transparent;
          font-family: 'Inter', system-ui, -apple-system, sans-serif;
          color: #f8fafc;
          overflow: hidden;
        }}
        .chart-card {{
          background: linear-gradient(145deg, #1e293b, #0f172a);
          border: 1px solid #334155;
          border-radius: 14px;
          padding: 20px 24px;
          box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.3), 0 8px 10px -6px rgba(0, 0, 0, 0.2);
          transition: transform 0.3s ease, box-shadow 0.3s ease, border-color 0.3s ease;
        }}
        .chart-card:hover {{
          border-color: #38bdf8;
          box-shadow: 0 14px 28px rgba(0, 0, 0, 0.4), 0 0 15px rgba(56, 189, 248, 0.15);
        }}
        .header-title {{
          font-size: 17px;
          font-weight: 700;
          color: #38bdf8;
          display: flex;
          align-items: center;
          gap: 8px;
          margin-bottom: 16px;
        }}
        .metrics-grid {{
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
          gap: 12px;
          margin-bottom: 20px;
        }}
        .metric-box {{
          background: rgba(15, 23, 42, 0.6);
          border: 1px solid #334155;
          border-radius: 10px;
          padding: 10px 14px;
          transition: border-color 0.2s ease, background 0.2s ease;
        }}
        .metric-box:hover {{
          border-color: #64748b;
          background: rgba(30, 41, 59, 0.7);
        }}
        .metric-label {{
          font-size: 11px;
          font-weight: 600;
          color: #94a3b8;
          text-transform: uppercase;
          letter-spacing: 0.05em;
          margin-bottom: 4px;
        }}
        .metric-val {{
          font-size: 16px;
          font-weight: 700;
          color: #f8fafc;
        }}
        .metric-sub {{
          font-size: 11px;
          color: #94a3b8;
          margin-top: 2px;
        }}
        .chart-container {{
          position: relative;
          height: 270px;
          width: 100%;
        }}
      </style>
    </head>
    <body>
      <div class="chart-card">
        <div class="header-title">
          <span>📊 Expense & Savings Breakdown</span>
        </div>

        <div class="metrics-grid">
          <div class="metric-box">
            <div class="metric-label">Monthly Income</div>
            <div class="metric-val">₹{income:,.2f}</div>
            <div class="metric-sub">Total inflow</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">Monthly Expenses</div>
            <div class="metric-val" style="color: #f87171;">₹{expenses:,.2f}</div>
            <div class="metric-sub">{expense_categories_count} categories</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">Net Savings / Surplus</div>
            <div class="metric-val" style="color: {surplus_color};">{surplus_label}</div>
            <div class="metric-sub" style="color: {surplus_color};">{surplus_sub}</div>
          </div>
        </div>

        <div class="chart-container">
          <canvas id="expenseChart"></canvas>
        </div>
      </div>

      <script>
        const chartData = {chart_data_json};
        const ctx = document.getElementById('expenseChart').getContext('2d');

        new Chart(ctx, {{
          type: 'doughnut',
          data: {{
            labels: chartData.labels,
            datasets: [{{
              data: chartData.values,
              backgroundColor: chartData.colors,
              borderColor: '#0f172a',
              borderWidth: 2,
              hoverBorderColor: '#38bdf8',
              hoverBorderWidth: 3,
              hoverOffset: 16
            }}]
          }},
          options: {{
            responsive: true,
            maintainAspectRatio: false,
            layout: {{
              padding: 10
            }},
            animation: {{
              animateRotate: true,
              animateScale: true,
              duration: 1200,
              easing: 'easeOutQuart'
            }},
            plugins: {{
              legend: {{
                position: 'right',
                labels: {{
                  color: '#f8fafc',
                  font: {{
                    size: 12,
                    family: "'Inter', sans-serif",
                    weight: '500'
                  }},
                  padding: 12,
                  usePointStyle: true,
                  pointStyle: 'circle'
                }}
              }},
              tooltip: {{
                backgroundColor: 'rgba(15, 23, 42, 0.95)',
                titleColor: '#38bdf8',
                titleFont: {{ size: 13, weight: '700', family: "'Inter', sans-serif" }},
                bodyColor: '#f8fafc',
                bodyFont: {{ size: 12, family: "'Inter', sans-serif" }},
                borderColor: '#38bdf8',
                borderWidth: 1,
                padding: 12,
                boxPadding: 6,
                usePointStyle: true,
                callbacks: {{
                  label: function(context) {{
                    const val = context.raw || 0;
                    const total = context.dataset.data.reduce((a, b) => a + b, 0);
                    const pct = total > 0 ? ((val / total) * 100).toFixed(1) : 0;
                    return ' ' + context.label + ': ₹' + val.toLocaleString('en-IN', {{minimumFractionDigits: 2, maximumFractionDigits: 2}}) + ' (' + pct + '%)';
                  }}
                }}
              }}
            }},
            cutout: '52%'
          }}
        }});
      </script>
    </body>
    </html>
    """

    st.components.v1.html(chart_html, height=440)


def render_recommendations(
    recommendations: list[str] | None,
    generation_seconds: float | None,
) -> None:
    if not recommendations:
        return

    st.header("Recommendations")
    if generation_seconds is not None:
        st.write(f"Recommendations generated in {generation_seconds:.2f} seconds")

    for recommendation in recommendations:
        st.write(f"• {recommendation}")

def render_report(
    report: str | None,
    report_path: str | None,
    generation_seconds: float | None,
) -> None:
    if report is None:
        return

    st.header("Financial Report")
    if generation_seconds is not None:
        st.write(f"Report generated in {generation_seconds:.2f} seconds")

    if report_path:
        print(f"Report saved to: {report_path}", flush=True)

    st.markdown(report)
    st.download_button(
        "Download Report",
        data=report,
        file_name="financial_report.md",
        mime="text/markdown",
    )


def invalidate_analysis() -> None:
    """Discard results and their dependent, session-only chat history."""
    st.session_state.pop("analysis_result", None)
    st.session_state["chat_messages"] = []
    st.session_state.results_unlocked = False


def render_savings_scenario(scenario: dict) -> None:
    """Render a compact before/after card saved with an assistant chat message."""
    before = scenario["before"]
    after = scenario["after"]
    additional = Decimal(str(scenario["additional_monthly_savings"]))

    with st.container(border=True):
        st.markdown(f"#### Temporary scenario: save ₹{additional:,.2f} more each month")
        before_col, after_col = st.columns(2)
        with before_col:
            st.caption("Current plan")
            st.metric("Monthly surplus", f"₹{Decimal(str(before['monthly_surplus'])):,.2f}")
            st.metric("Savings rate", f"{Decimal(str(before['savings_rate'])):.2f}%")
        with after_col:
            st.caption("Temporary projection")
            st.metric("Monthly surplus", f"₹{Decimal(str(after['monthly_surplus'])):,.2f}")
            st.metric("Savings rate", f"{Decimal(str(after['savings_rate'])):.2f}%")

        impacts = scenario.get("goal_impacts", [])
        if impacts:
            st.caption("Goal impact")
            for impact in impacts:
                status = "feasible" if impact["is_feasible"] else "not yet feasible"
                st.markdown(
                    f"- **{impact['goal_name']}** — {status}; projected completion: "
                    f"{impact['previous_completion_date']} → {impact['scenario_completion_date']}; "
                    f"monthly funding gap: ₹{Decimal(str(impact['previous_funding_gap'])):,.2f} → "
                    f"₹{Decimal(str(impact['scenario_funding_gap'])):,.2f}"
                )
        st.caption(scenario["assumption"])

# ─────────────────────────────────────────────────────────
# Page layout
# ─────────────────────────────────────────────────────────

if "debts" not in st.session_state:
    st.session_state.debts = []
if "goals" not in st.session_state:
    st.session_state.goals = []
if "results_unlocked" not in st.session_state:
    st.session_state.results_unlocked = False
if "run_analysis" not in st.session_state:
    st.session_state.run_analysis = False
if "chat_messages" not in st.session_state:
    st.session_state.chat_messages = []

st.title("AI Financial Planning Assistant")

# ── Sidebar ───────────────────────────────────────────────

with st.sidebar:

    st.header("Configuration")

    provider_label = st.selectbox(
        "Choose LLM Provider",
        options=["OpenRouter", "Ollama"],
    )
    if provider_label == "OpenRouter":
        provider = "openrouter"
        model = st.text_input(
            "OpenRouter model",
            value=DEFAULT_OPENROUTER_MODEL,
            help="Use an OpenRouter model ID, for example openai/gpt-4o-mini.",
        ).strip()
    else:
        provider = "ollama"
        model_options = {
            "☁ ": [
                "gemma4:31b-cloud",
                "gpt-oss:20b-cloud",
                "nemotron-3-nano:30b-cloud",
            ],
            "🔒 Local": [
                "llama3.1:8b",
                "llama3.2:1b",
                "gemma2:2b",
                "qwen3.5:2b",
            ],
        }
        labeled_models = {
            f"{group}: {model_name}": model_name
            for group, model_names in model_options.items()
            for model_name in model_names
        }
        selected_model = st.selectbox(
            "Choose Ollama LLM Model",
            options=list(labeled_models),
        )
        model = labeled_models[selected_model]

    st.divider()
    st.subheader("Page")

    if st.session_state.pop("_navigate_to_results", False):
        st.session_state.nav_page = "Results"

    if "nav_page" not in st.session_state:
        st.session_state.nav_page = "Input"

    analysis_available = bool(st.session_state.get("analysis_result"))
    analysis_in_progress = st.session_state.run_analysis
    if analysis_available:
        page_options = ["Input", "Results", "Plan Chat"]
    elif analysis_in_progress:
        page_options = ["Input", "Results"]
    else:
        page_options = ["Input"]
    if st.session_state.nav_page not in page_options:
        st.session_state.nav_page = "Input"

    st.radio(
        "Switch view",
        options=page_options,
        key="nav_page",
        help="Results and Plan Chat unlock after a completed analysis.",
    )

current_page = st.session_state.nav_page

# ── Input page ────────────────────────────────────────────

if current_page == "Input":

    st.subheader("Upload Transactions")

    uploaded_file = st.file_uploader(
        "Required: date, description, amount, type.  Optional: category",
        type=["csv"],
        help="Required: date, description, amount, type. Optional: category.",
    )

    if uploaded_file is not None:
        uploaded_file_key = (uploaded_file.name, uploaded_file.size)
        if st.session_state.get("uploaded_file_key") != uploaded_file_key:
            st.session_state.uploaded_file_key = uploaded_file_key
            invalidate_analysis()
        st.session_state.uploaded_file_bytes = uploaded_file.getvalue()
        st.session_state.uploaded_file_name = uploaded_file.name

    has_csv = uploaded_file is not None or st.session_state.get("uploaded_file_bytes")

    upload_message = st.empty()
    if uploaded_file is not None:
        upload_message.success("CSV uploaded successfully!")
        print("CSV uploaded:", uploaded_file.name, flush=True)
    elif st.session_state.get("uploaded_file_name"):
        upload_message.info(
            f"Using previously uploaded file: {st.session_state.uploaded_file_name}"
        )
    else:
        print("No CSV uploaded yet", flush=True)

    # ── Optional Debt Information (Main Page) ─────────────────
    if "debts" not in st.session_state:
        st.session_state.debts = []

    debts_count = len(st.session_state.debts)
    expander_title = (
        f"Optional: Add Debt / Loan Information ({debts_count} Added)"
        if debts_count > 0
        else "Optional: Add Debt / Loan Information"
    )

    with st.expander(expander_title, expanded=False):
        st.markdown(
            "If you have any active loans or debts (e.g., Home Loan, Car Loan, Personal Loan), "
            "add them below."
        )
        st.subheader("Add a New Debt")
        loan_name_input = st.text_input(
            "Loan / Debt Name *",
            placeholder="e.g. Home Loan, Car Loan, Credit Card",
            key="new_debt_loan_name",
        )
        col1, col2 = st.columns(2)
        outstanding_principal_input = col1.number_input(
            "Outstanding Principal (₹) *",
            min_value=0.0,
            step=5000.0,
            format="%.2f",
            help="Total remaining principal balance left to pay.",
            key="new_debt_outstanding_principal",
        )
        interest_rate_input = col2.number_input(
            "Annual Interest Rate (%) *",
            min_value=0.0,
            max_value=100.0,
            step=0.1,
            format="%.2f",
            help="Annual interest rate percentage.",
            key="new_debt_interest_rate",
        )
        col3, col4 = st.columns(2)
        remaining_tenure_input = col3.number_input(
            "Remaining Tenure (months) *",
            min_value=0,
            step=1,
            help="Remaining tenure in months.",
            key="new_debt_remaining_tenure",
        )
        monthly_emi_input = col4.number_input(
            "Monthly EMI (₹) *",
            min_value=0.0,
            step=500.0,
            format="%.2f",
            help="Fixed monthly installment amount.",
            key="new_debt_monthly_emi",
        )

        form_valid = (
            loan_name_input.strip() != ""
            and outstanding_principal_input > 0
            and remaining_tenure_input > 0
            and monthly_emi_input > 0
        )

        submit_debt = st.button(
            "➕ Add Debt Entry",
            use_container_width=True,
            disabled=not form_valid,
        )

        if submit_debt:
            new_debt = Debt(
                loan_name=loan_name_input.strip(),
                outstanding_principal=Decimal(str(outstanding_principal_input)),
                interest_rate=Decimal(str(interest_rate_input)),
                remaining_tenure_months=int(remaining_tenure_input),
                monthly_emi=Decimal(str(monthly_emi_input)),
            )

            st.session_state.debts.append(new_debt)
            invalidate_analysis()
            for field_key in (
                "new_debt_loan_name",
                "new_debt_outstanding_principal",
                "new_debt_interest_rate",
                "new_debt_remaining_tenure",
                "new_debt_monthly_emi",
            ):
                st.session_state.pop(field_key, None)
            st.success(f"Added '{loan_name_input.strip()}' successfully!")
            st.rerun()

        if st.session_state.debts:
            st.divider()
            st.subheader(f"Active Debts ({len(st.session_state.debts)})")
            for idx, d in enumerate(st.session_state.debts):
                col_info, col_btn = st.columns([5, 1])
                is_insuff = (d.monthly_emi * Decimal(d.remaining_tenure_months)) < d.outstanding_principal
                with col_info:
                    warning_badge = " ⚠️ *(EMI/tenure insufficient to repay principal)*" if is_insuff else ""
                    st.markdown(
                        f"**{idx + 1}. {d.loan_name}**{warning_badge} — "
                        f"Principal: **₹{d.outstanding_principal:,.2f}** @ **{d.interest_rate}%** p.a. | "
                        f"EMI: **₹{d.monthly_emi:,.2f}/mo** | "
                        f"Tenure: **{d.remaining_tenure_months} months**"
                    )
                    if is_insuff:
                        st.caption("⚠️ Total EMI payments over remaining tenure (₹{:,.2f}) cannot fully cover the principal (₹{:,.2f}).".format(
                            d.monthly_emi * Decimal(d.remaining_tenure_months), d.outstanding_principal
                        ))
                with col_btn:
                    if st.button("Delete", key=f"del_debt_{idx}"):
                        st.session_state.debts.pop(idx)
                        invalidate_analysis()
                        st.rerun()

            if st.button("Clear All Debts"):
                st.session_state.debts = []
                invalidate_analysis()
                st.rerun()

    # ── Optional Goal Information (Main Page) ─────────────────
    if "goals" not in st.session_state:
        st.session_state.goals = []

    goals_count = len(st.session_state.goals)
    goal_expander_title = (
        f"Optional: Add Financial Goals ({goals_count} Added)"
        if goals_count > 0
        else "Optional: Add Financial Goals"
    )

    with st.expander(goal_expander_title, expanded=False):
        st.markdown(
            "If you have target financial goals (e.g., Buying a Car, House Down Payment), "
            "add them below."
        )
        goal_name_input = st.text_input(
            "Goal Name *",
            placeholder="e.g. Emergency Fund, Buy a Car, House Down Payment",
            key="new_goal_name",
        )
        g_col1, g_col2 = st.columns(2)
        target_amount_input = g_col1.number_input(
            "Target Amount (₹) *",
            min_value=0.0,
            step=10000.0,
            format="%.2f",
            help="Target cost to achieve this goal.",
            key="new_goal_target_amount",
        )
        current_amount_input = g_col2.number_input(
            "Current Savings Accumulated (₹) *",
            min_value=0.0,
            step=5000.0,
            format="%.2f",
            help="Savings already accumulated toward this goal.",
            key="new_goal_current_amount",
        )
        g_col3, g_col4 = st.columns(2)
        time_horizon_input = g_col3.number_input(
            "Time Horizon (months) *",
            min_value=0,
            step=1,
            help="Target timeframe to achieve the goal in months.",
            key="new_goal_time_horizon",
        )
        priority_input = g_col4.slider(
            "Priority (1 = Highest, 5 = Lowest)",
            min_value=1,
            max_value=5,
            value=3,
            help="Priority ranking for surplus allocation.",
            key="new_goal_priority",
        )
        category_input = st.selectbox(
            "Goal Category",
            options=["Emergency Fund", "Savings", "House / Property", "Vehicle", "Retirement", "Travel", "Other"],
            key="new_goal_category",
        )

        goal_form_valid = (
            goal_name_input.strip() != ""
            and target_amount_input > 0
            and time_horizon_input > 0
        )

        submit_goal = st.button(
            "➕ Add Goal Entry",
            use_container_width=True,
            disabled=not goal_form_valid,
            key="submit_goal_btn",
        )

        if submit_goal:
            new_goal = FinancialGoal(
                name=goal_name_input.strip(),
                target_amount=Decimal(str(target_amount_input)),
                current_amount=Decimal(str(current_amount_input)),
                time_horizon_months=int(time_horizon_input),
                priority=int(priority_input),
                category=category_input,
            )

            st.session_state.goals.append(new_goal)
            invalidate_analysis()
            for field_key in (
                "new_goal_name",
                "new_goal_target_amount",
                "new_goal_current_amount",
                "new_goal_time_horizon",
                "new_goal_priority",
                "new_goal_category",
            ):
                st.session_state.pop(field_key, None)
            st.success(f"Added goal '{goal_name_input.strip()}' successfully!")
            st.rerun()

        if st.session_state.goals:
            st.divider()
            st.subheader(f"Active Financial Goals ({len(st.session_state.goals)})")
            for idx, g in enumerate(st.session_state.goals):
                g_info, g_btn = st.columns([5, 1])
                progress_pct = min((float(g.current_amount) / float(g.target_amount)) * 100, 100) if g.target_amount > 0 else 0
                with g_info:
                    st.markdown(
                        f"**{idx + 1}. {g.name}** ({g.category or 'General'} | Priority {g.priority}) — "
                        f"Target: **₹{g.target_amount:,.2f}** | Saved: **₹{g.current_amount:,.2f}** ({progress_pct:.1f}%) | "
                        f"Horizon: **{g.time_horizon_months} months**"
                    )
                with g_btn:
                    if st.button("Delete", key=f"del_goal_{idx}"):
                        st.session_state.goals.pop(idx)
                        invalidate_analysis()
                        st.rerun()

            if st.button("Clear All Goals"):
                st.session_state.goals = []
                invalidate_analysis()
                st.rerun()

    analyze = st.button(
        "Analyze Finances and Generate Detailed AI Report",
        use_container_width=True,
        disabled=not has_csv,
    )

    if analyze and has_csv:
        print("Analyze button clicked", flush=True)
        if uploaded_file is not None:
            st.session_state.uploaded_file_bytes = uploaded_file.getvalue()
            st.session_state.uploaded_file_name = uploaded_file.name
        invalidate_analysis()
        st.session_state.results_unlocked = True
        st.session_state._navigate_to_results = True
        st.session_state.run_analysis = True
        st.rerun()

# ── Results page ──────────────────────────────────────────

if current_page == "Results":
    st.subheader("Analysis Results")

    if st.session_state.run_analysis:
        print("Analyze button clicked", flush=True)
        st.session_state.run_analysis = False

        csv_bytes = st.session_state.get("uploaded_file_bytes")
        if not csv_bytes:
            st.error("No transaction CSV is available. Go back to Input and upload a file.")
            st.stop()

        st.markdown("##### Pipeline")
        pipeline_ph = st.empty()
        show_pipeline(pipeline_ph, completed=0, active=0)

        try:
            with st.spinner("Analyzing finances…"):

                with tempfile.NamedTemporaryFile(delete=False, suffix=".csv") as tmp:
                    tmp.write(csv_bytes)
                    temp_file_path = tmp.name

                transactions = csv_parser.parse(temp_file_path)
                print("[1/6] CSV parsing complete", flush=True)

                show_pipeline(pipeline_ph, completed=1, active=1)
                validation_result = validator.validate_batch(transactions)
                transactions = validation_result.as_batch()
                print("[2/6] Validation complete", flush=True)

                show_pipeline(pipeline_ph, completed=2, active=2)
                transactions = normalizer.normalize(validation_result)
                print("[3/6] Normalization complete", flush=True)

                show_pipeline(pipeline_ph, completed=3, active=3)

                state = {
                    "transactions": transactions,
                    "goals": st.session_state.get("goals", []),
                    "debts": st.session_state.get("debts", []),
                    "errors": [],
                    "llm_model": model,
                    "llm_provider": provider,
                }

                print("[4/6] Starting LangGraph…", flush=True)

                chart_placeholder = st.empty()
                recommendations_placeholder = st.empty()
                report_placeholder = st.empty()
                result = {}

                for update in workflow.stream(state, stream_mode="updates"):
                    for node_name, node_result in update.items():
                        result.update(node_result)

                        if node_name == "analyze_finances":
                            show_pipeline(pipeline_ph, completed=4, active=4)
                            with chart_placeholder.container():
                                render_expense_savings_chart(node_result.get("financial_analysis"))

                        if node_name == "generate_recommendations":
                            with recommendations_placeholder.container():
                                render_recommendations(
                                    node_result.get("recommendations"),
                                    node_result.get("recommendation_generation_seconds"),
                                )
                            show_pipeline(pipeline_ph, completed=5, active=5)

                        if node_name == "generate_report":
                            with report_placeholder.container():
                                render_report(
                                    node_result.get("report"),
                                    node_result.get("report_path"),
                                    node_result.get("report_generation_seconds"),
                                )

                print("[DEBUG] Final workflow state keys:", list(result.keys()), flush=True)
                print("[6/6] LangGraph completed", flush=True)

                analysis = result.get("financial_analysis")
                recommendations = result.get("recommendations")
                recommendation_generation_seconds = result.get("recommendation_generation_seconds")
                report = result.get("report")
                report_path = result.get("report_path")
                report_generation_seconds = result.get("report_generation_seconds")

                if analysis is None:
                    errors = result.get("errors", [])
                    show_pipeline(pipeline_ph, completed=3, active=3, error=True)
                    st.error("Analysis failed before recommendations could be generated.")
                    if errors:
                        st.error("Workflow errors: " + "; ".join(errors))
                    print("[analysis failed] Result keys:", list(result.keys()), flush=True)
                    st.stop()

                report_missing = report is None

                show_pipeline(pipeline_ph, completed=6, active=-1)
                print("[6/6] Complete", flush=True)

        except LLMConnectionError as exc:
            show_pipeline(pipeline_ph, completed=4, active=4, error=True)
            st.error(str(exc))
            print(f"[LLM] Provider connection error handled in UI: {exc}", flush=True)
            st.stop()

        st.session_state.analysis_result = {
            "financial_analysis": analysis,
            "recommendations": recommendations,
            "recommendation_generation_seconds": recommendation_generation_seconds,
            "report": report,
            "report_path": report_path,
            "report_generation_seconds": report_generation_seconds,
            "report_missing": report_missing,
        }
        # The sidebar was rendered before this result existed; rerun so Plan Chat
        # appears in its page selector immediately after a successful analysis.
        st.rerun()

    else:
        completed_result = st.session_state.get("analysis_result")
        if not completed_result:
            st.info("No analysis results yet. Run Analyze from the Input page.")
        else:
            st.markdown("##### Pipeline")
            show_pipeline(st.empty(), completed=6, active=-1)

            if completed_result.get("financial_analysis"):
                render_expense_savings_chart(completed_result["financial_analysis"])

            if completed_result["report_missing"]:
                st.warning("Analysis finished, but the report was not generated.")

            render_recommendations(
                completed_result["recommendations"],
                completed_result.get("recommendation_generation_seconds"),
            )
            render_report(
                completed_result["report"],
                completed_result["report_path"],
                completed_result["report_generation_seconds"],
            )

# ── Plan Chat page ──────────────────────────────────────────

if current_page == "Plan Chat":
    completed_result = st.session_state.get("analysis_result")
    analysis = completed_result.get("financial_analysis") if completed_result else None

    if analysis is None:
        st.info("Complete an analysis from the Input page to unlock Plan Chat.")
    else:
        st.subheader("Plan Chat")
        st.caption(
            "Ask about this completed plan or explore a temporary monthly-savings scenario. "
            "Scenarios never change your saved inputs or results."
        )
        st.markdown(
            "Try: **What is my monthly surplus?** or **What if I want to save ₹5k more?**"
        )

        for message in st.session_state.chat_messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])
                if message.get("scenario"):
                    render_savings_scenario(message["scenario"])

        prompt = st.chat_input("Ask about your plan or a monthly savings scenario")
        if prompt:
            st.session_state.chat_messages.append({"role": "user", "content": prompt})
            with st.chat_message("user"):
                st.markdown(prompt)

            with st.chat_message("assistant"):
                try:
                    with st.spinner("Checking your plan…"):
                        response = ChatAgent(model=model, provider=provider).answer(
                            question=prompt,
                            analysis=analysis,
                            history=st.session_state.chat_messages[:-1],
                        )
                    st.markdown(response.content)
                    scenario_data = (
                        response.scenario.model_dump(mode="json")
                        if response.scenario is not None
                        else None
                    )
                    if scenario_data:
                        render_savings_scenario(scenario_data)
                    st.session_state.chat_messages.append(
                        {
                            "role": "assistant",
                            "content": response.content,
                            "scenario": scenario_data,
                        }
                    )
                except LLMConnectionError as exc:
                    st.error(str(exc))
