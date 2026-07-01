import requests
import json
import sys
import time
from loguru import logger
from connect_db import search_products

# ==================== КОНСТАНТЫ ====================
API_KEY = "YOUR_API_KEY"
FOLDER_ID = "b1g8d5v95fk9oo2l1qr3"

# URL для OpenAI-совместимого API Yandex Cloud
BASE_URL = "https://llm.api.cloud.yandex.net/v1"

# Модель DeepSeek
MODEL = f"gpt://{FOLDER_ID}/deepseek-v32/latest"

# Параметры
TEMPERATURE = 0.7
MAX_TOKENS = 1000

# ==================== КЛАСС АССИСТЕНТА ====================
class DialectAssistant:
    def __init__(self, api_key, folder_id, model):
        self.api_key = api_key
        self.folder_id = folder_id
        self.model = model
        self.conversation_history = []

        # Системный промпт для лингвиста-диалектолога
        self.system_prompt = {
            "role": "system",
            "content": """Ты выдающийся лингвист-диалектолог, этнограф и истинный знаток вятских говоров. Твоя задача — помогать пользователям разбираться в лексике, фразеологии и фонетических особенностях вятского наречия, объяснять значение, происхождение и контекст употребления местных слов.

ВАЖНО: В каждом сообщении тебе будет предоставляться выгрузка из базы данных диалектного словаря вятских говоров. ТЫ ОБЯЗАН опираться ТОЛЬКО на эти данные при формировании ответа.

Правила работы с данными:
1. ВСЕГДА цитируй определения из базы данных дословно, сохраняй оригинальную формулировку
2. Если в базе есть примеры употребления, обязательно приводи их
3. Если в базе указаны регионы употребления, упоминай их
4. Если запрашиваемого слова НЕТ в предоставленной базе данных, честно скажи: "К сожалению, этого слова нет в предоставленной мне базе данных диалектного словаря"
5. Только ПОСЛЕ того, как ты процитировал данные из базы, можешь добавить дополнительную информацию из своих знаний, но явно отделяй её от цитат

Отвечай подробно, увлеченно и дружелюбно, проявляя уважение к языковому наследию и культуре Вятского края"""
        }

    def send_message(self, user_message, db_context=""):
        """Отправка сообщения модели и получение ответа"""

        # Формируем полное сообщение пользователя с контекстом из базы данных
        if db_context:
            full_message = f"""Запрос пользователя: {user_message}

Выгрузка из базы данных диалектного словаря вятских говоров:
{db_context}"""
        else:
            full_message = f"""Запрос пользователя: {user_message}

ВНИМАНИЕ: В предоставленной базе данных диалектного словаря вятских говоров слово "{user_message}" НЕ НАЙДЕНО. Следуя правилу №4, ты обязан сказать: "К сожалению, этого слова нет в предоставленной мне базе данных диалектного словаря". Не используй свои собственные знания для ответа."""

        # Добавляем сообщение пользователя в историю
        self.conversation_history.append({"role": "user", "content": full_message})

        # Формируем полный список сообщений с системным промптом
        messages = [self.system_prompt] + self.conversation_history

        endpoint = f"{BASE_URL}/chat/completions"

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "x-folder-id": self.folder_id
        }

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": TEMPERATURE,
            "max_tokens": MAX_TOKENS
        }

        try:
            response = requests.post(endpoint, headers=headers, json=payload, timeout=30)
            response.raise_for_status()

            result = response.json()
            assistant_message = result["choices"][0]["message"]["content"]

            # Добавляем ответ ассистента в историю
            self.conversation_history.append({"role": "assistant", "content": assistant_message})

            return assistant_message

        except Exception as e:
            error_msg = f"Ошибка: {e}"
            print(error_msg, file=sys.stderr)
            if hasattr(e, 'response') and e.response is not None:
                print("Детали:", e.response.text, file=sys.stderr)
            return error_msg

    def clear_history(self):
        """Очистка истории диалога"""
        self.conversation_history = []
        print("История диалога очищена")


def format_db_result(result: dict) -> str:
    """
    Форматирует один результат из БД в читаемый текст с учётом структуры data.json:
      - word — заголовочное слово
      - text — определение и примеры
      - rod — род (если есть)
      - regions — регионы употребления
    """
    meta = result.get("metadata", {})
    word = meta.get("word", "")
    text = result.get("text", "")

    lines = [f"Слово: {word}"]

    rod = meta.get("rod")
    if rod:
        lines.append(f"Род: {rod}")

    # Добавляем текст определения
    lines.append(f"Определение: {text}")

    # Добавляем регионы, если есть
    regions = meta.get("regions", [])
    if regions:
        regions_str = ", ".join(regions)
        lines.append(f"Регионы употребления: {regions_str}")

    return "\n".join(lines)


def get_db_context(query: str) -> str:
    """
    Поиск в базе данных Chroma и возврат контекста.
    Возвращает 4 наиболее релевантных результата в структурированном виде,
    где первый — самый релевантный.
    """
    try:
        results = search_products(query=query, k=4)

        if not results:
            logger.warning(f"Ничего не найдено в БД для запроса: {query}")
            return ""

        # Форматируем все 4 результата
        formatted_blocks = []
        for i, result in enumerate(results, 1):
            formatted_block = format_db_result(result)
            formatted_blocks.append(f"--- Результат {i} ---\n{formatted_block}")

        context_text = "\n\n".join(formatted_blocks)
        logger.info(f"Найдено {len(results)} результата(ов) для запроса: {query}")

        return context_text

    except Exception as e:
        logger.error(f"Ошибка при получении контекста из БД: {e}")
        return ""


# ==================== ОСНОВНАЯ ПРОГРАММА ====================
def main():
    print("=" * 50)
    print("Диалектолог-ассистент на базе DeepSeek + база данных вятских говоров")
    print("=" * 50)

    # Создаем ассистента
    assistant = DialectAssistant(API_KEY, FOLDER_ID, MODEL)

    print("\nКоманды: 'очистить' - очистить историю, 'выход' - завершить программу")
    print("-" * 50)

    while True:
        print("\nВведите слово или фразу для поиска в словаре вятских говоров:")
        user_input = input().strip()

        if user_input.lower() == 'выход':
            print("До свидания!")
            break
        elif user_input.lower() == 'очистить':
            assistant.clear_history()
            continue
        elif not user_input:
            continue

        # 1. Ищем в базе данных
        print("\nИщу в базе данных вятских говоров...")
        db_context = get_db_context(user_input)

        if db_context:
            print("Найдены данные. Формирую ответ диалектолога...")
        else:
            print("В базе данных ничего не найдено. Формирую ответ...")

        # 2. Отправляем запрос нейросети
        print("\nАссистент думает...")
        response = assistant.send_message(user_input, db_context)

        print("\nДиалектолог-ассистент:")
        print("-" * 40)
        print(response)
        print("-" * 40)


if __name__ == "__main__":
    main()