<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/qwed-lockup-white.svg">
    <img src="assets/qwed-lockup.svg" alt="QWED" height="56">
  </picture>
</div>

# QWED-Finance 🏦

**Deterministic verification middleware for banking and financial AI.**

[![Verified by QWED](https://img.shields.io/badge/Verified_by-QWED-00C853?style=flat&logo=checkmarx)](https://github.com/QWED-AI/qwed-finance)
[![GitHub Developer Program](https://img.shields.io/badge/GitHub_Developer_Program-Member-4c1?style=flat&logo=github)](https://github.com/QWED-AI)
[![Secured by Snyk](https://img.shields.io/badge/Secured_by-Snyk-4C3DBC?style=flat&logo=snyk&logoColor=white)](https://snyk.io/test/github/QWED-AI/qwed-finance)
[![Docs by Mintlify](https://img.shields.io/badge/Docs_by-Mintlify-0f1117?style=flat&logo=mintlify&logoColor=white)](https://docs.qwedai.tech)
[![PyPI](https://img.shields.io/pypi/v/qwed-finance?color=blue)](https://pypi.org/project/qwed-finance/)
[![npm](https://img.shields.io/npm/v/@qwed-ai/finance?color=red)](https://www.npmjs.com/package/@qwed-ai/finance)
[![License](https://img.shields.io/badge/License-Apache%202.0-green.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

> Part of the [QWED Ecosystem](https://github.com/QWED-AI) - Verification Infrastructure for AI

---

## 🎯 What is QWED-Finance?

QWED-Finance is a **middleware layer** that applies QWED's deterministic verification to banking and financial calculations. It ensures AI-generated financial outputs are mathematically correct before they reach production.

### Key Features

| Feature | Description |
|---------|-------------|
| **NPV/IRR Verification** | Validate net present value and internal rate of return calculations |
| **Loan Amortization** | Verify payment schedules and interest calculations |
| **Compound Interest** | Check compound interest formulas with precision |
| **Currency Safety** | Prevent floating-point errors in money calculations |
| **ISO 20022 Schemas** | Built-in support for banking message standards |

---

## 💡 What QWED-Finance Is (and Isn't)

### ✅ QWED-Finance IS:
- **Verification middleware** that checks LLM-generated financial outputs
- **Deterministic** — uses symbolic math (SymPy) and formal proofs (Z3)
- **Open source** — integrate into any fintech workflow, no vendor lock-in
- **A safety layer** — catches calculation errors before they cause real losses

### ❌ QWED-Finance is NOT:
- ~~A trading platform~~ — use Bloomberg or Refinitiv for that
- ~~A market data provider~~ — use AlphaSense or FactSet for that
- ~~An analytics dashboard~~ — use Koyfin or Morningstar for that
- ~~A replacement for risk models~~ — we just verify their outputs

> **Think of QWED-Finance as the "unit test" for AI-generated financial calculations.**
> 
> Bloomberg provides data. AlphaSense analyzes. **QWED verifies the math.**

---

## 🆚 How We're Different from Financial AI Platforms

| Aspect | Bloomberg / Refinitiv / AlphaSense | QWED-Finance |
|--------|-------------------------------------|--------------|
| **Approach** | Probabilistic AI analytics | Deterministic symbolic verification |
| **Output** | "NPV is approximately $180.42" | `VERIFIED: NPV = $180.42 ✓` (with proof) |
| **Accuracy** | ~95% (estimation, approximation) | 100% mathematical certainty |
| **Tech** | ML models, LLMs | SymPy + Z3 SMT Solver |
| **Model** | $20k+/year enterprise SaaS | Free (Apache 2.0 License) |
| **Data** | Proprietary market data | Your data, verified locally |

### Use Together (Best Practice)
```
┌──────────────┐     ┌───────────────┐     ┌──────────────┐
│  Bloomberg   │ ──► │ QWED-Finance  │ ──► │   Verified   │
│ (AI outputs) │     │   (verifies)  │     │   Output     │
└──────────────┘     └───────────────┘     └──────────────┘
```

---

## 🛡️ The Ten Guards

### 1. Compliance Guard (Z3-Powered)
**KYC/AML regulatory verification with formal boolean logic proofs.**

```python
from qwed_finance import ComplianceGuard

guard = ComplianceGuard()

# Verify AML flagging decision
result = guard.verify_aml_flag(
    amount=15000,        # Over $10k threshold
    country_code="US",
    llm_flagged=True     # LLM flagged it
)
# result.compliant = True ✅
```

**Supports:**
- AML/CTR threshold checks (BSA/FinCEN)
- KYC completion verification
- Transaction limit enforcement
- OFAC sanctions screening

### 2. Calendar Guard (Day Count Conventions)
**Deterministic day counting for interest accrual - no date hallucinations.**

```python
from qwed_finance import CalendarGuard, DayCountConvention
from datetime import date

guard = CalendarGuard()

# Verify 30/360 day count
result = guard.verify_day_count(
    start_date=date(2026, 1, 1),
    end_date=date(2026, 7, 1),
    llm_days=180,
    convention=DayCountConvention.THIRTY_360
)
# result.verified = True ✅
```

**Supports:**
- 30/360 (Corporate bonds)
- Actual/360 (T-Bills)
- Actual/365 (UK gilts)
- Business day verification

### 3. Derivatives Guard (Black-Scholes)
**Options pricing and margin verification using pure calculus.**

```python
from qwed_finance import DerivativesGuard, OptionType

guard = DerivativesGuard()

# Verify Black-Scholes call price
result = guard.verify_black_scholes(
    spot_price=100,
    strike_price=105,
    time_to_expiry=0.25,   # 3 months
    risk_free_rate=0.05,
    volatility=0.20,
    option_type=OptionType.CALL,
    llm_price="$3.50"
)
# result.greeks = {"delta": "0.4502", "gamma": "0.0389", ...}  # Decimal-quantized strings
```

### 4. Message Guard (ISO 20022 / SWIFT)
**Validate LLM-generated banking messages conform to industry standards.**

```python
from qwed_finance import MessageGuard, MessageType

guard = MessageGuard()

# Verify ISO 20022 pacs.008 message
result = guard.verify_iso20022_xml(
    xml_string=llm_generated_xml,
    msg_type=MessageType.PACS_008
)
# result.valid = True/False with detailed errors

# Verify IBAN checksum
iban_result = guard.verify_iban(
    iban="DE89370400440532013000",
    llm_says_valid=True
)
# Uses MOD 97 checksum - 100% deterministic
```

**Supports:**
- ISO 20022: pacs.008, pacs.002, camt.053, camt.054, pain.001
- SWIFT MT: MT103, MT202, MT940, MT950
- BIC/IBAN validation with MOD 97 checksum

### 5. Query Guard (SQL Safety)
**Prevent LLM-generated SQL from mutating data or accessing restricted tables.**

```python
from qwed_finance import QueryGuard

guard = QueryGuard(allowed_tables={"accounts", "transactions"}, dialect="postgres")

# Verify query is read-only
result = guard.verify_readonly_safety(
    sql_query="SELECT * FROM accounts WHERE balance > 10000"
)
# result.safe = True ✅

# Verify it reads only the allowed tables
result = guard.verify_table_access(
    sql_query="SELECT id FROM secret.accounts"  # not the table "accounts"
)
# result.safe = False ❌

# Block mutation attempts
result = guard.verify_readonly_safety(
    sql_query="DROP TABLE accounts;"  # LLM hallucinated this
)
# result.safe = False, result.risk_level = CRITICAL ❌
```

The guard admits what it knows and refuses the rest:

- **One `SELECT`** (with joins, `WITH`, subqueries, `UNION`). Every other
  statement, a second statement, `SELECT INTO` and `FOR UPDATE` are refused.
- **Known functions only**, such as `SUM`, `LOWER` or `DATE_TRUNC`. An
  unknown function is refused, because it could write, read a file or wait.
- **Tables by full name.** `accounts` in the allow-list is not
  `secret.accounts`; list `"public.accounts"` if queries name the schema. An
  empty allow-list allows no table.
- **Restricted columns** (`verify_column_access`). Naming one is refused, and
  so is a read that could reach one unnamed: `SELECT *` from a table, a whole
  row, `NATURAL JOIN`, a path into a JSON value, another name of the table's key
  (`rowid` in SQLite, `_rowid` in MySQL), or a search of a whole SQLite full-text
  table. `COUNT(*)` is fine. To use a restricted name as an alias, write `AS`:
  `SELECT NULL AS ssn`. If the restricted name is also a word of SQL, such as
  `date` or `text`, a query that uses the word in a way that may be the column is
  refused.
- **User input** (`verify_no_injection`) must lie inside one string or be a
  number. If your application passes it separately, as a query parameter, say
  so with `bound=True`: the query's text cannot show what is bound to a `?`.
  Check every input: two that look harmless can change the query together.

Set `dialect` to the database that runs the query: `"postgres"` (default),
`"mysql"` (also MariaDB) or `"sqlite"`. Text that these databases read in
different ways, such as a backslash in a string or a number glued to a word
(`1e1FROM users`), is refused. For SQLite so is `::`: write `CAST(x AS TEXT)`.

**Not covered:** how much a query costs to run, what a hint (`/*+ ... */`) asks
of the server, functions that your database
defines itself under the name of a built-in one (with `dialect="mysql"` on
MariaDB, that includes `ANY_VALUE` and `GROUPING`, which only MySQL has built
in), a function of your own that takes a whole row and is called as `t.func`,
restricted data inside a JSON column that is read whole (restrict that
column), and restricted data that a view or another table holds under a different
column name (leave it off the allow-list, or restrict that name too). Give the
database user read-only rights as well: the guard is one layer, not the only one.

### 6. Cross Guard (Multi-Layer Verification)
**Combine multiple guards for comprehensive verification.**

```python
from qwed_finance import CrossGuard

guard = CrossGuard()

# SWIFT message + Sanctions check
result = guard.verify_swift_with_sanctions(
    mt_string=llm_mt103_message,
    sanctions_list=["SANCTIONED CORP", "BLOCKED ENTITY"]
)
# Validates MT format AND scans for sanctioned entities

# SQL + PII protection
result = guard.verify_query_with_pii_protection(
    sql_query="SELECT id, name FROM customers",  # SELECT * would be refused
    allowed_tables=["customers", "orders"],
    pii_columns=["ssn", "password", "credit_card"]
)
```

### 7. Bond Guard (NEW in v2.0) 🆕
**Yield and duration calculations for fixed income verification.**

```python
from qwed_finance import BondGuard

guard = BondGuard()

# Verify YTM calculation
result = guard.verify_ytm(
    face_value=1000,
    coupon_rate=0.05,     # 5% annual coupon
    price=950,            # Trading at discount
    years_to_maturity=10,
    llm_ytm="5.73%"       # LLM's answer
)
# Uses Newton-Raphson solver - 100% deterministic

# Verify Duration
result = guard.verify_duration(
    face_value=1000,
    coupon_rate=0.05,
    ytm=0.06,
    years_to_maturity=10,
    llm_duration="7.8 years"
)

# Verify Convexity
result = guard.verify_convexity(
    face_value=1000,
    coupon_rate=0.05,
    ytm=0.06,
    years_to_maturity=10,
    llm_convexity="68.5"
)
```

**Supports:**
- Yield to Maturity (YTM) - Newton-Raphson solver
- Macaulay Duration
- Modified Duration
- Convexity
- Accrued Interest
- Dirty Price

### 8. FX Guard (NEW in v2.0) 🆕
**Foreign exchange rate verification using Interest Rate Parity.**

```python
from qwed_finance import FXGuard

guard = FXGuard()

# Verify Forward Rate (Interest Rate Parity)
result = guard.verify_forward_rate(
    spot_rate=1.10,          # EUR/USD spot
    domestic_rate=0.05,      # USD rate
    foreign_rate=0.02,       # EUR rate
    days=90,                 # 90-day forward
    llm_forward="1.1081"     # LLM's answer
)
# Formula: F = S × (1 + rd × T) / (1 + rf × T)

# Verify Cross Rate Triangulation
result = guard.verify_cross_rate(
    rate_a_b=1.10,           # EUR/USD
    rate_b_c=150.0,          # USD/JPY
    llm_rate_a_c="165.00",   # EUR/JPY
    pair_a="EUR", pair_b="USD", pair_c="JPY"
)

# Verify NDF Settlement
result = guard.verify_ndf_settlement(
    notional=1000000,
    contract_rate=1.10,
    fixing_rate=1.12,
    llm_settlement="$17,857.14"
)
```

**Supports:**
- Forward Rate (IRP)
- Cross Rate Triangulation
- Swap Points
- NDF Settlement
- Currency Conversion
- Triangular Arbitrage Detection

### 9. Risk Guard (NEW in v2.0) 🆕
**Portfolio risk metrics verification - VaR, Beta, Sharpe.**

```python
from qwed_finance import RiskGuard

guard = RiskGuard()

# Verify VaR (Parametric)
result = guard.verify_var(
    portfolio_value=1000000,
    daily_volatility=0.02,    # 2% daily vol
    confidence_level=0.95,    # 95% confidence
    holding_period_days=1,
    llm_var="$32,900"         # LLM's answer
)
# Formula: VaR = P × σ × z × √t

# Verify Sharpe Ratio
result = guard.verify_sharpe_ratio(
    portfolio_return=0.12,    # 12% annual return
    risk_free_rate=0.03,      # 3% risk-free
    portfolio_volatility=0.15,
    llm_sharpe="0.60"
)

# Verify Beta
result = guard.verify_beta(
    asset_returns=[0.02, -0.01, 0.03, 0.01, -0.02],
    market_returns=[0.01, -0.005, 0.02, 0.005, -0.01],
    llm_beta="1.45"
)

# Verify Maximum Drawdown
result = guard.verify_max_drawdown(
    portfolio_values=[100, 110, 105, 95, 100, 98],
    llm_max_dd="-13.64%"
)
```

**Supports:**
- Value at Risk (Parametric VaR)
- Portfolio Beta
- Sharpe Ratio
- Sortino Ratio
- Maximum Drawdown
- Expected Shortfall (CVaR)
- Information Ratio

### 10. ISO Guard (Banking Schema Validation)
**Validate AI-generated payment messages against ISO 20022 JSON schemas.**

```python
from qwed_finance import ISOGuard

guard = ISOGuard()

# Verify ISO 20022 pacs.008 payment message
result = guard.verify_payment_message({
    "MsgId": "MSG001",
    "CreDtTm": "2026-01-15T10:30:00Z",
    "NbOfTxs": 1,
    "TtlIntrBkSttlmAmt": {"amount": 50000.00, "currency": "USD"}
})
# result.verified = True  ✅
# result.standard = "ISO 20022"
```

---


## 🚀 Quick Start

### Installation

```bash
pip install qwed-finance
```

### Usage

```python
from qwed_finance import FinanceVerifier

verifier = FinanceVerifier()

# Verify NPV calculation
result = verifier.verify_npv(
    cashflows=[-1000, 300, 400, 400, 300],
    rate=0.10,
    llm_output="$180.42"
)

if result.verified:
    print(f"✅ Correct: {result.computed_value}")
else:
    print(f"❌ Wrong: LLM said {result.llm_value}, actual is {result.computed_value}")
```

---

## 📊 Supported Verifications

### 1. Time Value of Money

```python
# Net Present Value
verifier.verify_npv(cashflows, rate, llm_output)

# Internal Rate of Return
verifier.verify_irr(cashflows, llm_output)

# Future Value
verifier.verify_fv(principal, rate, periods, llm_output)

# Present Value
verifier.verify_pv(future_value, rate, periods, llm_output)
```

### 2. Loan Calculations

```python
# Monthly Payment
verifier.verify_monthly_payment(principal, annual_rate, months, llm_output)

# Amortization Schedule
verifier.verify_amortization_schedule(principal, rate, months, llm_schedule)

# Total Interest Paid
verifier.verify_total_interest(principal, rate, months, llm_output)
```

### 3. Interest Calculations

```python
# Compound Interest
verifier.verify_compound_interest(
    principal=10000,
    rate=0.05,
    periods=10,
    compounding="annual",  # "monthly", "quarterly", "daily"
    llm_output="$16,288.95"
)

# Simple Interest
verifier.verify_simple_interest(principal, rate, time, llm_output)
```

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────┐
│              YOUR APPLICATION                    │
└─────────────────────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────┐
│              QWED-FINANCE                        │
│  ┌─────────────┐  ┌─────────────┐               │
│  │   Finance   │  │   Banking   │               │
│  │  Verifier   │  │   Schemas   │               │
│  └─────────────┘  └─────────────┘               │
└─────────────────────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────┐
│           QWED-VERIFICATION (Core)               │
│  ┌─────────┐  ┌─────────┐  ┌─────────┐         │
│  │  Math   │  │  Logic  │  │ Schema  │         │
│  │ (SymPy) │  │  (Z3)   │  │ (JSON)  │         │
│  └─────────┘  └─────────┘  └─────────┘         │
└─────────────────────────────────────────────────┘
```

---

## 🔒 Why Deterministic?

Financial calculations must be **exact**. AI hallucinations in banking can cause:

- 💸 Wrong loan payments
- 📉 Incorrect investment projections
- ⚖️ Regulatory violations
- 🏦 Customer trust issues

QWED-Finance uses **SymPy** (symbolic math) instead of floating-point arithmetic, ensuring:

```python
# Floating-point problem
>>> 0.1 + 0.2
0.30000000000000004

# QWED-Finance (SymPy)
>>> verifier.add_money("$0.10", "$0.20")
"$0.30"  # Exact!
```

> 📖 **See [Determinism Guarantee](https://docs.qwedai.tech/docs/engines/overview#deterministic-first-philosophy)** for how QWED ensures 100% reproducible verification.

## 🔒 Security & Privacy

> **Your financial data never leaves your machine.**

| Concern | QWED-Finance Approach |
|---------|----------------------|
| **Data Transmission** | ❌ No API calls, no cloud processing |
| **Storage** | ❌ Nothing stored, pure computation |
| **Dependencies** | ✅ Local-only (SymPy, mpmath, Z3, SQLGlot) |
| **Audit Trail** | ✅ Cryptographic receipts, fully reproducible |

**Signing the audit trail.** Every receipt is HMAC-SHA256-signed as it
enters the audit log, and `AuditLog.export_json()` emits a signed
envelope that detects tampering, truncation and reordering. Set
`QWED_RECEIPT_SIGNING_KEY` (hex-encoded, at least 32 bytes) to enable it —
generate one with `python -c "import secrets; print(secrets.token_hex(32))"`.
To rotate keys, set `QWED_RECEIPT_SIGNING_KEY` to the new key and keep the
retired one in `QWED_RECEIPT_VERIFICATION_KEYS` (comma-separated) while
evidence signed under it must still verify. A malformed or too-short key
fails loudly when the audit log is initialized rather than signing
nothing; an unset key leaves exports explicitly unsigned. To disable
signing, unset both variables — leaving only
`QWED_RECEIPT_VERIFICATION_KEYS` set raises instead of silently
producing unsigned exports. Both variables are read when an `AuditLog` is
constructed, so a rotation takes effect for new logs: restart the
process or recreate the log, and export any evidence you still need
from an in-memory log before replacing it.

**Perfect for:**
- Banks with strict data residency requirements
- Transactions containing PII (SSN, account numbers)
- SOC 2 / PCI-DSS compliant environments
- Air-gapped trading systems

---

## ❓ FAQ

<details>
<summary><b>Is QWED-Finance free?</b></summary>

Yes! QWED-Finance is open source under the Apache 2.0 license. Use it in commercial fintech products, modify it, distribute it - no restrictions.
</details>

<details>
<summary><b>Does it handle floating-point precision issues?</b></summary>

Yes! QWED-Finance uses SymPy for symbolic mathematics, avoiding the classic `0.1 + 0.2 = 0.30000000000000004` problem. All monetary calculations are exact.
</details>

<details>
<summary><b>Can it verify Black-Scholes calculations?</b></summary>

Yes! The DerivativesGuard includes full Black-Scholes implementation with Greeks (delta, gamma, theta, vega, rho). All calculations use symbolic math for precision.
</details>

<details>
<summary><b>Does it support ISO 20022?</b></summary>

Yes! MessageGuard validates ISO 20022 XML messages (pacs.008, camt.053, pain.001) and legacy SWIFT MT formats (MT103, MT202, MT940).
</details>

<details>
<summary><b>Can I use it to prevent SQL injection in AI agents?</b></summary>

It helps. QueryGuard refuses a query in which the user's input is anything other than one string or one number, unless you say it is bound as a parameter, and it admits only a read-only `SELECT` over the tables you allow. Pass user input as query parameters and give the database user read-only rights as well.
</details>

<details>
<summary><b>How fast is verification?</b></summary>

Typically <5ms for simple calculations, <50ms for complex derivatives pricing. The symbolic engine is highly optimized.
</details>

---

## 🗺️ Roadmap

### ✅ Released (v1.0.0)
- [x] FinanceVerifier: NPV, IRR, FV, PV calculations
- [x] ComplianceGuard: KYC/AML verification (Z3)
- [x] CalendarGuard: Day count conventions
- [x] DerivativesGuard: Black-Scholes, Greeks
- [x] MessageGuard: ISO 20022, SWIFT MT, IBAN/BIC
- [x] QueryGuard: SQL safety, PII protection
- [x] CrossGuard: Multi-layer verification
- [x] Verification Receipts with audit trail
- [x] TypeScript/npm SDK (@qwed-ai/finance)

### ✅ Released (v2.0.0)
- [x] BondGuard: YTM, Duration, Convexity verification
- [x] FXGuard: Forward rates, Cross rates, NDF settlement
- [x] RiskGuard: VaR, Beta, Sharpe, Sortino, Max Drawdown
- [x] `verification_mode` field (SYMBOLIC/HEURISTIC)

### ✅ Released (v2.1.0)
- [x] Security audit: Fail-closed enforcement in OpenResponses integration
- [x] AML high-risk country list unified across all paths
- [x] Rate parsing heuristic removed (fail-closed, returns Decimal)
- [x] Float→Decimal/mpmath migration for BondGuard, DerivativesGuard, RiskGuard
- [x] 150 tests (including 23 float contamination + N-04 regression)

### ✅ Released (v3.0.0)
- [x] HMAC receipt signatures: all 15 fields, verifier-held key, no default
- [x] npm SDK bridge hardened: JSON argv transport, hostile inputs fail closed (CVSS 9.8 / 9.0)
- [x] AML: canonical country codes, declared amount constraints enforced
- [x] Sanctions: full party-field screening, shared normalized matcher
- [x] Fail-closed amounts: ISO ambiguity, UCP payments, Sortino edge cases
- [x] 412 tests (including HMAC signature known-answer vectors)

### ✅ Released (v3.0.1)
- [x] Security: ISO 20022 business rules judge the parsed XML tree, not a regex view (GHSA-mrrj-6m2q-jch9)
- [x] Security: sanctions screening folds in-word punctuation, diacritics and look-alike letters (GHSA-mv2c-jwm9-pfrq)
- [x] Security: QueryGuard rejects MySQL/MariaDB executable comments (GHSA-q8r4-6gpp-5fx2)
- [x] 497 tests

### 🚧 In Progress
- [ ] More regulatory frameworks (MiFID II, Basel III)
- [ ] Credit risk models (PD, LGD, EAD)

### 🔮 Planned
- [ ] Real-time market data validation
- [ ] Integration with OpenBB Terminal
- [ ] VS Code extension for trading desk

---

## 📦 Related Packages

| Package | Description |
|---------|-------------|
| [qwed-verification](https://github.com/QWED-AI/qwed-verification) | Core verification engine |
| [qwed-legal](https://github.com/QWED-AI/qwed-legal) | Legal contract verification |
| [qwed-tax](https://github.com/QWED-AI/qwed-tax) | Tax calculation verification |
| [qwed-ucp](https://github.com/QWED-AI/qwed-ucp) | E-commerce verification |
| [qwed-mcp](https://github.com/QWED-AI/qwed-mcp) | Claude Desktop integration |

---

## 🤖 GitHub Action for CI/CD

Automatically verify your banking AI agents in your CI/CD pipeline!

### Quick Setup

1. Create `.github/workflows/qwed-verify.yml` in your repo:

```yaml
name: QWED Finance Verification

on: [push, pull_request]

jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      
      - uses: QWED-AI/qwed-finance@v3.0.1
        with:
          test-script: tests/verify_agent.py
```

2. Create your verification script `tests/verify_agent.py`:

```python
from qwed_finance import ComplianceGuard, OpenResponsesIntegration

def test_aml_compliance():
    guard = ComplianceGuard()
    result = guard.verify_aml_flag(
        amount=15000,
        country_code="US",
        llm_flagged=True
    )
    assert result.compliant, f"AML check failed!"
    print("✅ Verification passed!")

if __name__ == "__main__":
    test_aml_compliance()
```

3. Commit and push - the action runs automatically! 🚀

### Action Inputs

| Input | Required | Default | Description |
|-------|----------|---------|-------------|
| `test-script` | ✅ | - | Path to your Python test script |
| `python-version` | ❌ | `3.11` | Python version to use |
| `fail-on-violation` | ❌ | `true` | Fail workflow on verification failure |

### Blocking Merges

To block PRs that fail verification, add this to your branch protection rules:
- Settings → Branches → Add Rule
- Check "Require status checks to pass"
- Select "verify" job

---

## 🏅 Add "Verified by QWED" Badge

Show that your project uses QWED verification! Choose the badge that matches your use case:

### Badge Variants

| Badge | Use Case | Markdown |
|-------|----------|----------|
| [![Verified by QWED](https://img.shields.io/badge/Verified_by-QWED-00C853?style=flat&logo=checkmarx)](https://github.com/QWED-AI/qwed-finance) | **General** - Any QWED-Finance integration | See below |
| [![100% Deterministic](https://img.shields.io/badge/100%25_Deterministic-QWED-0066CC?style=flat&logo=checkmarx)](https://docs.qwedai.tech/docs/engines/overview#deterministic-first-philosophy) | **FinanceVerifier/BondGuard** - Symbolic math only | See below |
| [![AI + Verification](https://img.shields.io/badge/AI_%2B_Verification-QWED-9933CC?style=flat&logo=checkmarx)](https://docs.qwedai.tech/docs/engines/overview#deterministic-first-philosophy) | **ComplianceGuard** - Z3 + LLM hybrid | See below |

### Markdown Code

**General Badge:**
```markdown
[![Verified by QWED](https://img.shields.io/badge/Verified_by-QWED-00C853?style=flat&logo=checkmarx)](https://github.com/QWED-AI/qwed-finance)
```

**100% Deterministic (for FinanceVerifier, CalendarGuard, BondGuard, FXGuard):**
```markdown
[![100% Deterministic](https://img.shields.io/badge/100%25_Deterministic-QWED-0066CC?style=flat&logo=checkmarx)](https://docs.qwedai.tech/docs/engines/overview#deterministic-first-philosophy)
```

**AI + Verification (for ComplianceGuard with Z3):**
```markdown
[![AI + Verification](https://img.shields.io/badge/AI_%2B_Verification-QWED-9933CC?style=flat&logo=checkmarx)](https://docs.qwedai.tech/docs/engines/overview#deterministic-first-philosophy)
```

---

## 📄 License

Apache 2.0 - See [LICENSE](LICENSE)

Redistributions keep the attribution in [NOTICE](https://github.com/QWED-AI/qwed-finance/blob/main/NOTICE), and [TRADEMARKS.md](https://github.com/QWED-AI/qwed-finance/blob/main/TRADEMARKS.md) says how the QWED name and logo may be used.

---

## 🤝 Contributing

Contributions welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) first.

---

<div align="center">

**Built with ❤️ by [QWED-AI](https://github.com/QWED-AI)**

[![Twitter](https://img.shields.io/badge/Twitter-@rahuldass29-1DA1F2?style=flat&logo=twitter)](https://x.com/rahuldass29)

<a href="https://snyk.io/test/github/QWED-AI/qwed-finance"><img src="https://snyk.io/test/github/QWED-AI/qwed-finance/badge.svg" alt="Known Vulnerabilities" /></a>

</div>
