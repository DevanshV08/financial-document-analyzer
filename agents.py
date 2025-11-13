## Importing libraries and files
import os
from dotenv import load_dotenv
from loguru import logger

load_dotenv()

from crewai import Agent, LLM

from tools import FinancialDocumentTool, search_tool


def _build_llm() -> LLM | None:
    """Instantiate CrewAI's LLM wrapper using env-configured provider."""
    provider = (os.getenv("LLM_PROVIDER") or "openai").strip().lower()
    model = os.getenv("LLM_MODEL") or "gpt-4o-mini"
    extra_kwargs: dict[str, str] = {}

    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            logger.warning("GEMINI_API_KEY missing; CrewAI will fall back to default LLM.")
            return None
        # LiteLLM handles the Gemini endpoint; base_url is not required
        if not model.startswith("gemini/"):
            model = f"gemini/{model}"
        return LLM(model=model, api_key=api_key, **extra_kwargs)

    # Default to OpenAI-compatible models (via LiteLLM)
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        logger.warning("OPENAI_API_KEY missing; CrewAI will fall back to default LLM.")
        return None
    base = os.getenv("OPENAI_BASE")
    if base:
        extra_kwargs["base_url"] = base
    return LLM(model=model, api_key=api_key, **extra_kwargs)


llm = _build_llm()

# Creating an Experienced Financial Analyst agent
financial_analyst = Agent(
    role="Senior Financial Analyst",
    goal=(
        "Read the provided financial document using the supplied tool and produce factual KPIs, risks, and insights "
        "that directly cite the document text."
    ),
    verbose=True,
    memory=True,
    backstory=(
        "You are a detail-oriented analyst with public markets experience. "
        "You always ground commentary in the PDF contents, quote concrete figures, and avoid speculation. "
        "If information is missing from the document, you explicitly state that instead of guessing."
    ),
    tools=[FinancialDocumentTool.crewai_tool],
    llm=llm,
    max_iter=2,
    max_rpm=2,
    allow_delegation=True  # Allow delegation to other specialists
)

# Creating a document verifier agent
verifier = Agent(
    role="Financial Document Verifier",
    goal=(
        "Confirm whether the provided file is a financial/reporting document by sampling its text via the tool. "
        "Call out if the content is not financial or if the file could not be read."
    ),
    verbose=True,
    memory=True,
    backstory=(
        "You previously worked in financial compliance and are trained to verify filings before they go to regulators. "
        "You document evidence for every conclusion and flag anything suspicious or unreadable."
    ),
    llm=llm,
    max_iter=2,
    max_rpm=2,
    allow_delegation=True
)


investment_advisor = Agent(
    role="Portfolio Strategist",
    goal=(
        "Translate the document's quantitative/qualitative findings into grounded investment considerations. "
        "Highlight opportunities, downside scenarios, and necessary diligence steps."
    ),
    verbose=True,
    backstory=(
        "You manage multi-asset portfolios and frame recommendations with clear rationale, timeframe, and risk controls. "
        "You never recommend products that are not justified by the document and macro context."
    ),
    llm=llm,
    max_iter=2,
    max_rpm=2,
    allow_delegation=False
)


risk_assessor = Agent(
    role="Risk Assessment Lead",
    goal=(
        "Extract the principal risk factors, mitigation plans, and monitoring metrics described in the document. "
        "Do not invent risks—cite what you read or state when data is missing."
    ),
    verbose=True,
    backstory=(
        "You supported audit, treasury, and enterprise risk teams. "
        "You map each risk to likelihood, impact, and evidence from filings."
    ),
    llm=llm,
    max_iter=2,
    max_rpm=2,
    allow_delegation=False
)
