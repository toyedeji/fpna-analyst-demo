"""Narration layer (to expand). Generates driver stories / commentary over engine
numbers via Anthropic. NEVER recomputes figures — it only explains what engine.py
produced. Guarded: returns the deterministic fallback string if no API key is set."""
import os

def narrate(layer: str, facts: dict) -> str:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return facts.get("story", "")
    try:
        import anthropic
        c = anthropic.Anthropic(api_key=key)
        m = c.messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6"),
            max_tokens=220,
            system=("You are an FP&A analyst. Explain the numbers given as-is. "
                    "Do not invent or recompute any figure. 2-3 sentences, CFO tone."),
            messages=[{"role": "user", "content": f"Layer: {layer}\nFacts: {facts}"}],
        )
        return "".join(b.text for b in m.content if b.type == "text").strip()
    except Exception:
        return facts.get("story", "")
