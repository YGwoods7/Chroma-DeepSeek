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

# Стоп-слова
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


def format_db_result(result: dict, source_ngram: str = "") -> str:
    """
    Форматирует один результат из БД.
    Если указано source_ngram — показывает, по какой n-грамме найден результат.
    """
    meta = result.get("metadata", {})
    word = meta.get("word", "")
    text = result.get("text", "")

    lines = []
    if source_ngram:
        lines.append(f"[Найдено по n-грамме: '{source_ngram}']")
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


def extract_meaningful_words(query: str) -> list:
    """Извлекает значимые слова из запроса (убирает стоп-слова и короткие слова)."""
    words = re.findall(r'[а-яёa-zA-ZА-ЯЁ]+', query.lower())
    
    meaningful = []
    for w in words:
        w_clean = w.strip()
        if len(w_clean) <= 2:
            continue
        if w_clean in STOP_WORDS:
            continue
        if w_clean not in meaningful:
            meaningful.append(w_clean)
    
    return meaningful


def generate_ngrams(words: list, max_n: int = 3) -> list:
    """
    Генерирует все n-граммы из списка слов от 1 до max_n.
    
    Пример для words = ["грузный", "татарин"]:
    - 1-граммы: "грузный", "татарин"
    - 2-граммы: "грузный татарин"
    
    Пример для words = ["как", "сказать", "грузный", "татарин"] (после удаления стоп-слов: ["грузный", "татарин"]):
    - 1-граммы: "грузный", "татарин"
    - 2-граммы: "грузный татарин"
    """
    ngrams = []
    
    for n in range(1, max_n + 1):
        for i in range(len(words) - n + 1):
            ngram = " ".join(words[i:i + n])
            ngrams.append(ngram)
    
    # Удаляем дубликаты, сохраняя порядок
    seen = set()
    unique_ngrams = []
    for ng in ngrams:
        if ng not in seen:
            seen.add(ng)
            unique_ngrams.append(ng)
    
    return unique_ngrams


# ==================== ВАРИАНТ 2: N-грамный поиск ====================
def get_db_context_v2(query: str) -> str:
    """
    ВАРИАНТ 2: N-грамный поиск.
    
    Стратегия:
    1. Извлекаем значимые слова из запроса (без стоп-слов)
    2. Генерируем все n-граммы (1-граммы, 2-граммы, 3-граммы)
    3. Каждую n-грамму ищем в БД:
       - Сначала точное совпадение по metadata['word']
       - Потом точное вхождение подстроки в text
       - Потом семантический поиск
    4. Собираем все уникальные результаты
    5. Сортируем: точные совпадения → точные вхождения → семантические
    
    Преимущество: находит устойчивые выражения типа "КАК АГАЛАК",
    если пользователь ввёл "как агалак" (2-грамма "как агалак" найдёт
    слово "АГАЛАК: ○ КАК АГАЛАК" через точное вхождение).
    """
    meaningful_words = extract_meaningful_words(query)
    
    if not meaningful_words:
        logger.warning(f"После фильтрации не осталось значимых слов: {query}")
        return fallback_search(query)
    
    # Генерируем n-граммы (макс. 3 слова)
    ngrams = generate_ngrams(meaningful_words, max_n=3)
    logger.info(f"Значимые слова: {meaningful_words}")
    logger.info(f"Сгенерированы n-граммы ({len(ngrams)} шт.): {ngrams}")
    
    # Ищем каждую n-грамму в БД
    all_results = []  # список словарей {result, source_ngram, match_type}
    seen_ids = set()
    
    # Приоритет: сначала ищем длинные n-граммы (они точнее)
    # Сортируем по убыванию длины (n-граммы из большего числа слов идут первыми)
    ngrams_sorted = sorted(ngrams, key=lambda x: -len(x.split()))
    
    for ngram in ngrams_sorted:
        try:
            results = search_products(query=ngram, k=3)
            
            for r in results:
                meta = r.get("metadata", {})
                doc_id = meta.get("id", "")
                
                if doc_id and doc_id not in seen_ids:
                    seen_ids.add(doc_id)
                    
                    # Определяем тип совпадения
                    word_in_dict = meta.get("word", "").lower()
                    doc_text = r.get("text", "").lower()
                    ngram_lower = ngram.lower()
                    
                    if ngram_lower == word_in_dict or word_in_dict.startswith(ngram_lower + ":") or word_in_dict.startswith(ngram_lower + " ○"):
                        match_type = "точное совпадение по слову"
                    elif ngram_lower in doc_text:
                        match_type = "точное вхождение в текст"
                    else:
                        match_type = "семантическое совпадение"
                    
                    all_results.append({
                        "result": r,
                        "source_ngram": ngram,
                        "match_type": match_type
                    })
        except Exception as e:
            logger.error(f"Ошибка при поиске n-граммы '{ngram}': {e}")
    
    if not all_results:
        logger.warning(f"Ничего не найдено для n-грамм: {ngrams}")
        return fallback_search(query)
    
    # Сортируем: сначала точные совпадения по слову, потом по вхождению, потом семантические
    priority = {"точное совпадение по слову": 0, "точное вхождение в текст": 1, "семантическое совпадение": 2}
    all_results.sort(key=lambda x: (priority.get(x["match_type"], 99), x["source_ngram"]))
    
    # Форматируем результаты
    formatted_blocks = []
    for i, item in enumerate(all_results, 1):
        formatted_block = format_db_result(item["result"], item["source_ngram"])
        formatted_blocks.append(
            f"--- Результат {i} ({item['match_type']}) ---\n{formatted_block}"
        )
    
    context_text = "\n\n".join(formatted_blocks)
    logger.info(
        f"Найдено {len(all_results)} уникальных результата(ов) "
        f"по {len(ngrams)} n-граммам"
    )
    
    return context_text


def fallback_search(query: str) -> str:
    """Запасной вариант — ищем исходную фразу целиком."""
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
    print("ВАРИАНТ 2: N-грамный поиск")
    print("Генерирует все n-граммы из запроса и ищет каждую")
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
        
        meaningful_words = extract_meaningful_words(user_input)
        ngrams = generate_ngrams(meaningful_words, max_n=3)
        
        print(f"\nЗначимые слова: {meaningful_words}")
        print(f"N-граммы: {ngrams}")
        
        print("\nИщу n-граммы в базе данных вятских говоров...")
        db_context = get_db_context_v2(user_input)
        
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