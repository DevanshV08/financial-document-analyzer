## Importing libraries and files
from crewai import Task

from agents import financial_analyst, verifier
from tools import search_tool, FinancialDocumentTool

## Creating a task to help solve user's query
analyze_financial_document = Task(
    description=(
        "User request: {query}\n"
        "Document path: {document_path}\n"
        "You are given this path to the PDF; do not invent other paths. "
        "1. Call `read_financial_document` with that path to load the text (do not invent other paths).\n"
        "2. Summarize the company's performance, major operating highlights, and forward-looking guidance directly from the text.\n"
        "3. If the file cannot be read, clearly state the error and stop.\n"
        "Respond with concise paragraphs plus bullet KPIs."
    ),
    expected_output=(
        "Structured response containing:\n"
        "- Executive summary grounded in the PDF\n"
        "- Bullet KPIs with actual figures/units\n"
        "- Mention of gaps if data not present"
    ),
    agent=financial_analyst,
    tools=[FinancialDocumentTool.crewai_tool],
    async_execution=False,
)

## Creating an investment analysis task
investment_analysis = Task(
    description=(
        "User request: {query}\n"
        "Document path: {document_path}\n"
        "Using this document, extract the most relevant financial drivers and translate them "
        "into investment considerations. Clearly separate bullish, bearish, and monitoring points. "
        "All statements must cite numbers or quotes from the PDF."
    ),
    expected_output=(
        "Three sections: Opportunities, Risks/Downside, Monitoring/Next Steps. "
        "Each bullet references the underlying metric or management commentary."
    ),
    agent=financial_analyst,
    tools=[FinancialDocumentTool.crewai_tool],
    async_execution=False,
)

## Creating a risk assessment task
risk_assessment = Task(
    description=(
        "Document path: {document_path}\n"
        "Read the PDF and list the top operational, financial, and strategic risks discussed. "
        "Add impact/likelihood notes only if mentioned in the document. Do not fabricate new risks."
    ),
    expected_output=(
        "Table-like text with columns: Risk, Evidence (quote/metric), Mitigation (if provided). "
        "Include 'Not stated' if the document omits mitigation."
    ),
    agent=financial_analyst,
    tools=[FinancialDocumentTool.crewai_tool],
    async_execution=False,
)


verification = Task(
    description=(
        "Document path: {document_path}\n"
        "Confirm whether this file is a financial/earnings document. "
        "Open it with the tool, skim the first few pages, and describe what content you observed. "
        "If not financial, explain why. If unreadable, report the error."
    ),
    expected_output=(
        "One paragraph describing the evidence (e.g., mentions of revenue, balance sheet, etc.) and a verdict "
        "of 'financial' or 'not financial'."
    ),
    agent=financial_analyst,
    tools=[FinancialDocumentTool.crewai_tool],
    async_execution=False
)
