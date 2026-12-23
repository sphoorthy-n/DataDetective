from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from config.settings import settings


def get_llm() -> BaseChatModel:
    return init_chat_model(
        settings.llm_model, model_provider=settings.llm_provider, temperature=0
    )


if __name__ == "__main__":
    reply = get_llm().invoke("Reply with the single word: connected")
    print(f"{settings.llm_provider}/{settings.llm_model}: {reply.text.strip()}")
