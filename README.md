# Meridian

Meridian is a personal investment dashboard that brings holdings from multiple brokerages into one view. **FINN** is its built-in AI assistant for exploring portfolio questions and reviewing investment ideas.

## Application Preview

![Meridian Dashboard](Meridian_screenshots/dashboard.png.png)

<details>
<summary><strong>Explore More Features</strong></summary>

### FINN — Portfolio Analysis

Review investment concentration, portfolio changes, and potential risks across multiple accounts.

![FINN Portfolio Review](Meridian_screenshots/finn.png.png)

### Performance Tracking

Visualize historical portfolio values across individual holdings, accounts, and customizable time periods.

![Performance Dashboard](Meridian_screenshots/performance.png.png)

### What-If Calculator

Simulate portfolio rebalancing, stock price changes, and long-term investment growth.

![What-If Calculator](Meridian_screenshots/scenarios.png.png)

</details>

---

## Why I Built It

I had investments spread across multiple investing platforms, including Fidelity and Robinhood. Each app could tell me what I owned there, but answering a simple question like “How much of my money is tied to one company?” meant switching between apps and doing the math myself.

Owning some of the same stocks through an index fund made that harder.

I built Meridian so I could see where I stand across accounts, understand how diversified I am, and compare changes to my investment strategy before putting money on the line.

---

## Key Features

- **Portfolio Consolidation** – Can enter holdings manually, import a compatible CSV file, or connect brokerage accounts through SnapTrade which automatically draws information from your brokerage account and imports them to Meridian.

- **Investment Exposure Analysis** – See direct stock positions alongside exposure through funds. Meridian will flag gaps when fund holdings are incomplete.

- **Performance Tracking** – View balance history across all accounts, a single account, or an individual holding. Confirm deposits and withdrawals between snapshots to estimate returns separately from balance changes.

- **What-If Calculator** – This features allows you yo model a rebalance in your portfolio, change a stock price, or project growth with recurring contributions.

- **Automated Synchronization** – Can schedule daily portfolio updates through Windows Task Scheduler, even when the dashboard is closed.



---

## Meet FINN

**FINN** stands for *Financial Intelligence Navigating Network*.

FINN is Meridian's integrated AI assistant, designed to help users better understand their investments, identify potential risks, and explore financial decisions.

### Current Capabilities

- **Portfolio Analysis** – Look up holdings, cash balances, and sector allocations locally.
- **AI Conversations** – An optional Groq integration provides language-model responses to financial questions.
- **Weekly Market Research** – Screen stocks using public market and financial data, highlight changes worth reviewing, and display the evidence behind each score.
- **Watchlist and Performance Tracking** – Monitor investment ideas and compare simulated purchases against the S&P 500 over time.
- **Personalization** – Configure investment preferences, portfolio context, and AI usage settings.

Python handles the underlying portfolio calculations in an attempt to maximize use of tokens. FINN can explain results and suggest questions to investigate.

---

## How I Built It

Meridian started as a simple tool for checking exposure to individual companies. I expanded it into a local web application with a browser dashboard, persistent portfolio history, brokerage synchronization, and an integrated AI assistant.

### Technology Stack

| Technology | Purpose |
| --- | --- |
| Python | Backend development and financial calculations |
| HTML, CSS, JavaScript | Dashboard and user interface |
| SQLite | Local data storage and portfolio history |
| SnapTrade API | Read-only brokerage integration |
| Groq API | Large language model integration |
| Windows Task Scheduler | Automated daily synchronization |
| Git and GitHub | Version control and project management |
| OpenAI Codex | AI-assisted software development |

<details>
<summary><strong>System Architecture and Source Code</strong></summary>

| Component | How It Works |
| --- | --- |
| [Dashboard](meridian/web/) | HTML, CSS, and JavaScript display holdings, charts, and interactive scenarios. |
| [Python Server](meridian/server.py) | A local HTTP API connects the dashboard to portfolio calculations, saved data, and FINN. |
| [Portfolio Calculations](meridian/exposure.py) | Python tracks money in integer cents and combines direct and indirect exposure. |
| [History](meridian/history.py) | SQLite stores snapshots so the dashboard can compare holdings across dates. |
| [Brokerage Sync](meridian/sync.py) | SnapTrade supplies read-only account data. Windows Task Scheduler can run daily syncs while the dashboard is closed. |
| [FINN](meridian/finn.py) | Local portfolio tools work alongside an optional Groq integration and market research tools. |
| [Language Model Integration](meridian/language.py) | Handles communication with Groq and FINN's language model instructions. |
| [Research](meridian/research.py) | Coordinates market research and investment reviews. |

</details>

---

## Development Approach and Use of AI

Meridian is a personal project developed using AI-assisted software engineering with OpenAI Codex.

I identified the problem, defined the product requirements, selected features, and directed the development process.

**OpenAI Codex generated much of the implementation.**

My responsibilities throughout the project have included:

- Identifying problems and designing potential solutions.
- Defining product requirements and development priorities.
- Configuring external APIs and brokerage connections.
- Verifying synchronized holdings across three investment accounts.
- Running automated tests and validating functionality.
- Evaluating AI-generated responses and identifying limitations.
- Reviewing the application's design and requesting improvements.

I am actively studying the underlying code and architecture to strengthen my software engineering skills and independently maintain and extend the application.

### What I've Learned

One important lesson came from testing FINN's AI integration.

While testing FINN's productivity and features through asking questions in the chatbot. It returned general investment advice without referring to my actual holdings or asking about my financial goals. I then made changes to the backend of FINN to make it much more of a personal helpful assistant.

This experience helped me understand the importance of context management, prompt design, user personalization, and evaluating AI outputs beyond whether an API request succeeds between with the LLM model.

---

## Getting Started

Meridian can be explored using fictional financial data without connecting a brokerage account or providing an AI API key.

<details>
<summary><strong>Installation and Setup Instructions</strong></summary>

### Requirements

- Python 3.14
- Windows PowerShell
- Git (optional)

### 1. Clone the Repository

```powershell
git clone https://github.com/bybeemark/meridian.git
cd meridian
```

Alternatively, download and extract the repository as a ZIP file.

### 2. Create a Virtual Environment

```powershell
python -m venv .venv
```

### 3. Install Dependencies

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 4. Launch Meridian

```powershell
.\.venv\Scripts\python.exe -m meridian
```

Open the local address displayed in your terminal, usually:

```text
http://127.0.0.1:8765
```

A fresh installation starts with a fictional example portfolio.

Press `Ctrl + C` in the terminal to stop the server.

</details>

<details>
<summary><strong>Testing and Sample Data</strong></summary>

### Preview the Sample Portfolio

```powershell
.\.venv\Scripts\python.exe -m meridian legacy/sample.csv
```

### Run Automated Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

The Python test suite contains 89 automated tests.

Tests use fictional data and simulated provider responses. They do not verify live brokerage or AI connections.

</details>

---

## Privacy and Security

Meridian is designed as a locally hosted, single-user application.

- Personal financial information is stored locally.
- Brokerage connections use read-only access.
- API credentials are excluded from the public repository.
- The public repository includes fictional sample data.
- AI portfolio context sharing is configurable.
- Automated trading is disabled.

---

## Future Development

Meridian is an ongoing project. My long-term goal is to develop it into a more intelligent, personalized financial management platform that an be a product open to thousands of users.

### Planned Features

- [ ] Improve FINN's understanding of individual financial goals.
- [ ] Incorporate investment timelines and risk tolerance into AI responses.
- [ ] Improve personalized portfolio diversification analysis.
- [ ] Expand automated financial reports and market monitoring.
- [ ] Improve AI response evaluation and reliability.
- [ ] Introduce voice-based interaction with FINN.
- [ ] Expand portfolio analytics and visualization.
- [ ] Explore additional financial account integrations.

### Long-Term Vision

I want to create a financial platform where users can understand their entire investment portfolio, explore potential strategies, and interact with an AI assistant that understands their individual financial situation.

Meridian also serves as a hands-on learning environment for my development in software engineering, API integration, automation, and applied artificial intelligence.

---

## About the Developer

**Mark Bybee**

Computer Science student at Brigham Young University with an interest in:

- AI Solutions Engineering
- Forward Deployed Engineering
- Software Engineering
- Applied Artificial Intelligence
- Business Process Automation

I enjoy identifying real-world problems and exploring how software and artificial intelligence can solve them.

[GitHub Profile](https://github.com/bybeemark)

---

*Meridian is a personal educational project. It is not intended to provide professional financial advice.*
