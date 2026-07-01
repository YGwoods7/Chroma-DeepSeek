import requests
import json
import sys
import time
import re
from loguru import logger
from connect_db import search_products

# ==================== КОНСТАНТЫ ====================
API_KEY = "AQVN0zVUuYCgTwTuCFmh1iyuGcPh-rgU8UTObcX0"
FOLDER_ID = "b1g8d5v95fk9oo2l1qr3"
BASE_URL = "https://llm.api.cloud.yandex.net/v1"
MODEL = f"gpt://{FOLDER_ID}/deepseek-v32/latest"
TEMPERATURE = 0.7
MAX_TOKENS = 1000

# Стоп-слова, которые не нужно искать в словаре
STOP_WORDS = {
    "как", "сказать", "по", "вятски", "вятский", "вятская", "вятское",
    "это", "что", "такое", "кто", "где", "когда", "зачем", "почему",
    "перевести", "перевод", "означает", "значит", "слово", "слова",
    "на", "в", "о", "об", "от", "до", "из", "у", "с", "со", "к", "ко",
    "а", "но", "и", "да", "же", "бы", "ли", "не", "ни", "или", "либо",
    "то", "того", "тому", "тем", "том", "этого", "этому", "этим", "этом",
    "он", "она", "оно", "они", "я", "ты", "мы", "вы", "меня", "тебя",
    "себя", "нас", "вас", "мне", "тебе", "нам", "вам",
    "есть", "будет", "быть", "был", "была", "было", "были",
    "все", "всё", "весь", "вся", "всех", "всему", "всем",
    "ну", "вот", "вон", "тут", "там", "здесь", "туда", "сюда",
    "пожалуйста", "спасибо"
}


# ==================== КЛАСС АССИСТЕНТА ====================
class DialectAssistant:
    def __init__(self, api_key, folder_id, model):
        self.api_key = api_key
        self.folder_id = folder_id
        self.model = model
        self.conversation_history = []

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
6. Если пользователь спрашивает, как перевести фразу — разбери её на отдельные слова, найди каждое в базе и составь ответ, используя найденные слова.

Отвечай подробно, увлеченно и дружелюбно, проявляя уважение к языковому наследию и культуре Вятского края"""
        }

    def send_message(self, user_message, db_context=""):
        if db_context:
            full_message = f"""Запрос пользователя: {user_message}

Выгрузка из базы данных диалектного словаря вятских говоров:
{db_context}"""
        else:
            full_message = f"""Запрос пользователя: {user_message}

ВНИМАНИЕ: В предоставленной базе данных диалектного словаря вятских говоров слова по запросу "{user_message}" НЕ НАЙДЕНЫ. Следуя правилу №4, ты обязан сказать: "К сожалению, этого слова нет в предоставленной мне базе данных диалектного словаря". Не используй свои собственные знания для ответа."""

        self.conversation_history.append({"role": "user", "content": full_message})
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
            self.conversation_history.append({"role": "assistant", "content": assistant_message})
            return assistant_message
        except Exception as e:
            error_msg = f"Ошибка: {e}"
            print(error_msg, file=sys.stderr)
            if hasattr(e, 'response') and e.response is not None:
                print("Детали:", e.response.text, file=sys.stderr)
            return error_msg

    def clear_history(self):
        self.conversation_history = []
        print("История диалога очищена")


def format_db_result(result: dict, source_word: str = "") -> str:
    """
    Форматирует один результат из БД.
    Если указано source_word — показывает, по какому слову из запроса найден результат.
    """
    meta = result.get("metadata", {})
    word = meta.get("word", "")
    text = result.get("text", "")

    lines = []
    if source_word:
        lines.append(f"[Найдено по слову запроса: '{source_word}']")
    lines.append(f"Слово (в словаре): {word}")

    rod = meta.get("rod")
    if rod:
        lines.append(f"Род: {rod}")
    lines.append(f"Определение: {text}")

    regions = meta.get("regions", [])
    if regions:
        regions_str = ", ".join(regions)
        lines.append(f"Регионы употребления: {regions_str}")

    return "\n".join(lines)


def extract_keywords(query: str) -> list:
    """
    Извлекает ключевые слова из запроса:
    1. Приводит к нижнему регистру
    2. Разбивает на слова
    3. Удаляет стоп-слова
    4. Удаляет короткие слова (1-2 буквы)
    5. Возвращает уникальные слова в порядке появления
    """
    words = re.findall(r'[а-яёa-zа-яёa-zA-ZА-ЯЁ]+', query.lower())
    
    keywords = []
    for w in words:
        w_clean = w.strip()
        if len(w_clean) <= 2:
            continue
        if w_clean in STOP_WORDS:
            continue
        if w_clean not in keywords:
            keywords.append(w_clean)
    
    return keywords


# ==================== ВАРИАНТ 1: Побуквенный поиск + LLM ====================
def get_db_context_v1(query: str) -> str:
    """
    ВАРИАНТ 1 (ваш подход):
    1. Удаляем стоп-слова из запроса
    2. Каждое оставшееся слово ищем отдельно
       (сначала точное совпадение, потом по вхождению в текст)
    3. Все результаты склеиваем в единый контекст
    4. Передаём нейросети для составления ответа
    """
    keywords = extract_keywords(query)
    
    if not keywords:
        logger.warning(f"После фильтрации стоп-слов не осталось ключевых слов: {query}")
        # Если не осталось ключевых слов — используем оригинальный запрос
        return get_db_context_v1_fallback(query)
    
    logger.info(f"Извлечены ключевые слова: {keywords}")
    
    all_results = []
    seen_ids = set()  # для удаления дубликатов
    
    for kw in keywords:
        try:
            # Ищем каждое слово отдельно
            results = search_products(query=kw, k=3)
            
            for r in results:
                meta = r.get("metadata", {})
                doc_id = meta.get("id", "")
                
                if doc_id and doc_id not in seen_ids:
                    seen_ids.add(doc_id)
                    # Добавляем информацию, по какому слову нашли
                    all_results.append({
                        "result": r,
                        "source_word": kw
                    })
        except Exception as e:
            logger.error(f"Ошибка при поиске слова '{kw}': {e}")
    
    if not all_results:
        logger.warning(f"Ничего не найдено для ключевых слов: {keywords}")
        return ""
    
    # Форматируем результаты
    formatted_blocks = []
    for i, item in enumerate(all_results, 1):
        formatted_block = format_db_result(item["result"], item["source_word"])
        formatted_blocks.append(f"--- Результат {i} ---\n{formatted_block}")
    
    context_text = "\n\n".join(formatted_blocks)
    logger.info(f"Найдено {len(all_results)} уникальных результата(ов) для {len(keywords)} ключевых слов")
    
    return context_text


def get_db_context_v1_fallback(query: str) -> str:
    """Запасной вариант — если стоп-слова съели весь запрос, ищем исходную фразу."""
    try:
        results = search_products(query=query, k=4)
        if not results:
            return ""
        
        formatted_blocks = []
        for i, result in enumerate(results, 1):
            formatted_block = format_db_result(result)
            formatted_blocks.append(f"--- Результат {i} ---\n{formatted_block}")
        
        return "\n\n".join(formatted_blocks)
    except Exception as e:
        logger.error(f"Ошибка при fallback поиске: {e}")
        return ""


# ==================== ОСНОВНАЯ ПРОГРАММА ====================
def main():
    print("=" * 60)
    print("ВАРИАНТ 1: Побуквенный поиск + LLM сборка")
    print("Каждое слово запроса ищется отдельно в словаре")
    print("=" * 60)
    
    assistant = DialectAssistant(API_KEY, FOLDER_ID, MODEL)
    
    print("\nКоманды: 'очистить' - очистить историю, 'выход' - завершить программу")
    print("-" * 60)
    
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
        
        keywords = extract_keywords(user_input)
        print(f"\nИзвлечены ключевые слова: {keywords}")
        
        print("\nИщу каждое слово в базе данных вятских говоров...")
        db_context = get_db_context_v1(user_input)
        
        if db_context:
            print("Найдены данные. Формирую ответ диалектолога...")
        else:
            print("В базе данных ничего не найдено. Формирую ответ...")
        
        print("\nАссистент думает...")
        response = assistant.send_message(user_input, db_context)
        
        print("\nДиалектолог-ассистент:")
        print("-" * 40)
        print(response)
        print("-" * 40)


if __name__ == "__main__":
    main()