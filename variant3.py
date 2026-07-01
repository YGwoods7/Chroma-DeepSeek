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

# Стоп-символы и шумовые слова, которые могут быть в определениях
NOISE_WORDS = {
    "бран", "неодобр", "одобр", "перен", "устар", "прост",
    "обл", "диал", "разг", "книжн", "спец", "бот", "зоол",
    "мед", "муз", "тех", "физ", "хим", "биол", "ист",
    "рел", "миф", "фольк", "нар", "поэт"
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


def format_db_result(result: dict, source_info: str = "") -> str:
    """
    Форматирует один результат из БД.
    source_info — откуда найден результат (этап 1, этап 2, слово и т.д.)
    """
    meta = result.get("metadata", {})
    word = meta.get("word", "")
    text = result.get("text", "")

    lines = []
    if source_info:
        lines.append(f"[{source_info}]")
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
    Извлекает ключевые слова из запроса.
    Версия с повышенной точностью: дополнительно фильтрует шумовые слова.
    """
    words = re.findall(r'[а-яёa-zA-ZА-ЯЁ]+', query.lower())
    
    keywords = []
    for w in words:
        w_clean = w.strip()
        if len(w_clean) <= 2:
            continue
        if w_clean in STOP_WORDS:
            continue
        if w_clean in NOISE_WORDS:
            continue
        if w_clean not in keywords:
            keywords.append(w_clean)
    
    return keywords


def generate_short_ngrams(words: list, max_n: int = 2) -> list:
    """
    Генерирует короткие n-граммы (1-граммы и 2-граммы).
    Для этапа 2: только 1 и 2 слова.
    """
    ngrams = []
    for n in range(1, max_n + 1):
        for i in range(len(words) - n + 1):
            ngram = " ".join(words[i:i + n])
            ngrams.append(ngram)
    
    seen = set()
    unique = []
    for ng in ngrams:
        if ng not in seen:
            seen.add(ng)
            unique.append(ng)
    return unique


# ==================== ВАРИАНТ 3: Двухэтапный гибрид ====================
def get_db_context_v3(query: str) -> str:
    """
    ВАРИАНТ 3: Двухэтапный гибрид (рекомендуемый).
    
    ЭТАП 1 — Целостный семантический поиск:
      - Исходный запрос целиком отправляется в векторный поиск
      - Может найти слова, семантически близкие ко всей фразе
      - Результаты: до 4-х, с пометкой "Этап 1: семантический поиск по фразе"
    
    ЭТАП 2 — Покомпонентный точный поиск:
      - Из запроса извлекаются ключевые слова (удаляются стоп-слова)
      - Генерируются короткие n-граммы (1-2 слова)
      - Каждая n-грамма ищется отдельно с приоритетом:
        a) Точное совпадение по metadata['word']
        b) Точное вхождение подстроки в text
        c) Семантический поиск по одному слову (более точный, чем по фразе)
      - Результаты: до 3-х на каждую n-грамму
    
    ОБЪЕДИНЕНИЕ:
      - Все результаты из этапов 1 и 2 объединяются
      - Удаляются дубликаты (по id)
      - Сортировка: точные совпадения по слову → точные вхождения → семантические
      - Внутри каждой группы: сначала результаты из этапа 2 (покомпонентные),
        потом из этапа 1 (целостные)
    """
    
    # ========== ЭТАП 1: Целостный семантический поиск ==========
    logger.info(f"--- ЭТАП 1: Семантический поиск по фразе '{query}' ---")
    stage1_results = []
    stage1_seen_ids = set()
    
    try:
        # Ищем исходную фразу, много результатов (k=6) для лучшего покрытия
        phrase_results = search_products(query=query, k=6)
        
        for r in phrase_results:
            meta = r.get("metadata", {})
            doc_id = meta.get("id", "")
            if doc_id and doc_id not in stage1_seen_ids:
                stage1_seen_ids.add(doc_id)
                stage1_results.append({
                    "result": r,
                    "source": "Этап 1: семантический поиск по фразе",
                    "match_type": "семантический (по фразе)",
                    "priority": 3  # низкий приоритет
                })
        
        logger.info(f"Этап 1: найдено {len(stage1_results)} результата(ов)")
    except Exception as e:
        logger.error(f"Ошибка на этапе 1: {e}")
    
    # ========== ЭТАП 2: Покомпонентный точный поиск ==========
    keywords = extract_keywords(query)
    logger.info(f"--- ЭТАП 2: Покомпонентный поиск, ключевые слова: {keywords} ---")
    
    stage2_results = []
    stage2_seen_ids = set()
    
    if keywords:
        # Генерируем короткие n-граммы (1 и 2 слова)
        ngrams = generate_short_ngrams(keywords, max_n=2)
        logger.info(f"N-граммы для этапа 2: {ngrams}")
        
        # Сортируем: сначала 2-граммы (более точные), потом 1-граммы
        ngrams_sorted = sorted(ngrams, key=lambda x: -len(x.split()))
        
        for ngram in ngrams_sorted:
            try:
                # Ищем n-грамму с k=3 (меньше, т.к. поиск более точный)
                ngram_results = search_products(query=ngram, k=3)
                
                for r in ngram_results:
                    meta = r.get("metadata", {})
                    doc_id = meta.get("id", "")
                    
                    if doc_id and doc_id not in stage2_seen_ids:
                        stage2_seen_ids.add(doc_id)
                        
                        # Определяем тип совпадения для сортировки
                        word_in_dict = meta.get("word", "").lower()
                        doc_text = r.get("text", "").lower()
                        ngram_lower = ngram.lower()
                        
                        # Точное совпадение по слову
                        if (ngram_lower == word_in_dict or 
                            word_in_dict.startswith(ngram_lower + ":") or 
                            word_in_dict.startswith(ngram_lower + " ○") or
                            word_in_dict.startswith(ngram_lower + " △")):
                            match_type = "точное совпадение по слову"
                            priority = 0
                        # Точное вхождение в текст определения
                        elif ngram_lower in doc_text:
                            match_type = "точное вхождение в текст"
                            priority = 1
                        else:
                            match_type = "семантический (по слову)"
                            priority = 2
                        
                        stage2_results.append({
                            "result": r,
                            "source": f"Этап 2: поиск по '{ngram}'",
                            "match_type": match_type,
                            "priority": priority
                        })
            except Exception as e:
                logger.error(f"Ошибка при поиске n-граммы '{ngram}' на этапе 2: {e}")
    
    logger.info(f"Этап 2: найдено {len(stage2_results)} результата(ов)")
    
    # ========== ОБЪЕДИНЕНИЕ РЕЗУЛЬТАТОВ ==========
    # Собираем все результаты
    all_results = stage2_results + stage1_results
    
    # Удаляем дубликаты: если слово было найдено на этапе 2 (точнее),
    # то удаляем его из результатов этапа 1
    stage2_ids = {r["result"]["metadata"]["id"] for r in stage2_results if r["result"].get("metadata", {}).get("id")}
    
    final_results = list(stage2_results)  # все результаты этапа 2
    for r in stage1_results:
        doc_id = r["result"].get("metadata", {}).get("id", "")
        if doc_id not in stage2_ids:
            final_results.append(r)
    
    if not final_results:
        logger.warning(f"Ничего не найдено для запроса: {query}")
        return ""
    
    # Сортировка: сначала по приоритету (0=точное слово, 1=точное вхождение, 2=семантика по слову, 3=семантика по фразе)
    final_results.sort(key=lambda x: x["priority"])
    
    # Форматируем результаты
    formatted_blocks = []
    for i, item in enumerate(final_results, 1):
        source_label = f"{item['source']} ({item['match_type']})"
        formatted_block = format_db_result(item["result"], source_label)
        formatted_blocks.append(f"--- Результат {i} ---\n{formatted_block}")
    
    # Добавляем сводку: какие слова из запроса были найдены
    found_words_info = []
    for item in final_results:
        if item["priority"] <= 1:  # только точные совпадения
            meta = item["result"].get("metadata", {})
            found_words_info.append(meta.get("word", ""))
    
    summary = ""
    if found_words_info:
        summary = "\n\n=== Сводка найденных слов ===\n"
        summary += f"По запросу '{query}' найдены слова из словаря: {', '.join(set(found_words_info))}"
    
    context_text = "\n\n".join(formatted_blocks) + summary
    
    logger.info(
        f"Всего результатов: {len(final_results)} "
        f"(этап 1: {len(stage1_results)}, этап 2: {len(stage2_results)})"
    )
    
    return context_text


# ==================== ОСНОВНАЯ ПРОГРАММА ====================
def main():
    print("=" * 60)
    print("ВАРИАНТ 3: Двухэтапный гибрид (рекомендуемый)")
    print("Этап 1: семантический поиск по фразе целиком")
    print("Этап 2: точный поиск по каждому слову отдельно")
    print("= Финальное объединение результатов")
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
        
        print("\nЗапускаю двухэтапный поиск...")
        print("  Этап 1: семантический поиск по фразе...")
        print(f"  Этап 2: поиск по отдельным словам: {keywords}")
        
        db_context = get_db_context_v3(user_input)
        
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