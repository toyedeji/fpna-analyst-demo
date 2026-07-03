"""Pod-side extraction: turn a raw operational email into a structured signal.
Single Anthropic key lives here (per the agreed design). If no key is set, returns
an empty extraction so ingestion still succeeds — the raw email is stored regardless."""
import os, json

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")
SCHEMA = """Return ONLY JSON: {"plant": one of [PLT-NA,PLT-EU,PLT-AP,ALL,null],
"line": one of [STD,EVP,ALL,null], "driver": one of
[volume,price,mix,battery,freight,labor,treasury,null],
"direction": one of [favorable,unfavorable,context], "est_units": integer or null,
"confidence": one of [High,Medium,Low]}"""

def extract_signal(subject: str, body: str) -> dict:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return {}
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=key)
        msg = client.messages.create(
            model=MODEL, max_tokens=300,
            system="You map operational emails to FP&A driver signals. " + SCHEMA,
            messages=[{"role": "user", "content": f"Subject: {subject}\n\n{body}"}],
        )
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        text = text[text.find("{"): text.rfind("}") + 1]
        return json.loads(text)
    except Exception as e:
        return {"error": str(e)}
