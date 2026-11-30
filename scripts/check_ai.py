"""Check that Rafiq's AI (Gemini) is switched on and answering. Prints no secrets.

    docker compose exec worker python scripts/check_ai.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main() -> int:
    import os

    from app.agent.intent import classify
    from app.agent.llm import get_intent_model
    from app.config import get_settings

    s = get_settings()
    print(f"LLM_ENABLED={s.llm_enabled}  INTENT_AI_ENABLED={s.intent_ai_enabled}  model={s.llm_main_model}  "
          f"GOOGLE_API_KEY set={'yes' if os.environ.get('GOOGLE_API_KEY') else 'NO'}")
    if not s.llm_enabled:
        print("AI is OFF. Set LLM_ENABLED=true in .env, then: docker compose up -d")
        return 1
    if not os.environ.get("GOOGLE_API_KEY"):
        print("No GOOGLE_API_KEY in .env. Add it, then: docker compose up -d")
        return 1
    from app.agent.llm import get_doc_model, get_main_model

    ok = True
    for use, getter in (("intent (understanding messages)", get_intent_model),
                        ("main (translation, voice notes)", get_main_model),
                        ("documents (reading offers and contracts)", get_doc_model)):
        model = getter()
        if model is None:
            print(f"✗ {use}: could not build the model (check LLM_MAIN_MODEL)")
            ok = False
            continue
        try:
            await asyncio.wait_for(model.ainvoke("Reply with the single word OK."), 45)
            print(f"✓ {use}: works")
        except Exception as e:  # noqa: BLE001
            print(f"✗ {use}: FAILED: {type(e).__name__}: {str(e)[:300]}")
            ok = False
    if not ok:
        print("Common causes: wrong or expired GOOGLE_API_KEY, model name not available to your key, a thinking level "
              "the model doesn't support (LLM_THINKING_LEVEL / INTENT_THINKING_LEVEL), no internet from the worker, "
              "or today's AI budget used up (see /ops).")
        return 1
    label = await classify("how do i tell my boss to pay me", get_intent_model(), timeout=20)
    print(f"AI works. Test question understood as: {label}  (expected: employer_letter)")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
