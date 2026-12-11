"""Lists the OpenAI models your API key can use, to choose OPENAI_EXTRACTION_MODEL.

    python -m scripts.list_openai_models

Needs OPENAI_API_KEY in backend/.env. Costs nothing (no model is called).
"""

from openai import OpenAI

from app.core.config import get_settings

# Embedding, audio, image and moderation models cannot read resumes.
_NOT_FOR_TEXT = ("embedding", "whisper", "tts", "dall-e", "image", "audio", "realtime", "moderation", "transcribe", "search")


def main() -> None:
    client = OpenAI(api_key=get_settings().require_openai_key())
    names = sorted(m.id for m in client.models.list())
    text_models = [n for n in names if not any(part in n for part in _NOT_FOR_TEXT)]
    print(f"{len(text_models)} text models available to this key:")
    for name in text_models:
        print(f"  {name}")
    print("\nPut the one you choose in backend/.env as OPENAI_EXTRACTION_MODEL=<name>")


if __name__ == "__main__":
    main()
