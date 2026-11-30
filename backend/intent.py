"""Turn a transcribed sentence into a structured payment intent using OpenAI."""
from enum import Enum

from openai import OpenAI
from pydantic import BaseModel, Field

from . import config


class Action(str, Enum):
    send_money = "send_money"
    request_money = "request_money"
    check_balance = "check_balance"
    unknown = "unknown"


class Intent(BaseModel):
    action: Action = Field(description="What the user wants to do.")
    amount: float | None = Field(description="Amount in rupees as a number, or null if not said.")
    currency: str = Field(description="Always 'INR' unless the user clearly says another currency.")
    recipient: str | None = Field(description="Name, phone number or UPI ID of the other person, or null.")
    note: str | None = Field(description="Purpose of payment if mentioned (e.g. 'rent', 'dinner'), else null.")
    needs_clarification: bool = Field(description="True if something required for the action is missing or unclear.")
    clarification_question: str | None = Field(description="Short question to ask the user if clarification is needed, else null.")
    confidence: float = Field(description="0 to 1: how sure you are about this interpretation.")
    summary: str = Field(description="One short English sentence describing the instruction, e.g. 'Send ₹500 to Ramesh'.")


SYSTEM_PROMPT = """You extract payment intents for AwaazPay, a voice-based UPI payments app in India.
The text comes from speech recognition and may be English, Hindi (Devanagari or romanized) or Hinglish,
and may contain recognition mistakes. Interpret it the way an Indian user would mean it.

Rules:
- "bhejo", "send", "pay", "de do", "transfer" -> send_money
- "maango", "request", "le lo", "collect" -> request_money
- "balance", "kitna paisa hai" -> check_balance
- Anything else -> unknown
- Convert spoken numbers to digits: "paanch sau" = 500, "do hazaar" = 2000, "1.5 lakh" = 150000.
- For send_money and request_money, both amount and recipient are required; if either is missing set
  needs_clarification=true and ask for it in clarification_question (in the same language the user spoke).
- Write the recipient name in English letters.
- Never invent an amount or a recipient that was not said."""


_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if not config.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not set. Add it to the .env file.")
    if _client is None:
        _client = OpenAI(api_key=config.OPENAI_API_KEY)
    return _client


def extract_intent(text: str) -> Intent:
    response = _get_client().responses.parse(
        model=config.OPENAI_MODEL,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        text_format=Intent,
    )
    return response.output_parsed
