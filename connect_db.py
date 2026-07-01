from langchain_huggingface import HuggingFaceEmbeddings
import torch
from loguru import logger
from langchain_chroma import Chroma

import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CHROMA_PATH = os.path.join(SCRIPT_DIR, "shop_chroma_db")
COLLECTION_NAME = "shop_data"


def connect_to_chroma():
    """Подключение к существующей базе Chroma."""
    try:
        logger.info("Загрузка модели эмбеддингов...")
        embeddings = HuggingFaceEmbeddings(
            model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
            model_kwargs={"device": "cuda" if torch.cuda.is_available() else "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )

        chroma_db = Chroma(
            persist_directory=CHROMA_PATH,
            embedding_function=embeddings,
            collection_name=COLLECTION_NAME,
        )

        logger.success("Успешное подключение к базе Chroma")
        return chroma_db
    except Exception as e:
        logger.error(f"Ошибка подключения к Chroma: {e}")
        raise


def search_products(query: str, metadata_filter: dict = None, k: int = 4):
    """
    Поиск страниц по запросу и метаданным.

    Стратегия (гибридная + точное слово):
    1. Точное совпадение по metadata['word'] — если пользователь ввёл
       само слово (например "АБЫЗ"), ищем в метаданных.
    2. Семантический поиск по полю 'text' (определения/примеры).
       Запрашиваем много результатов (fetch_k >= 100), чтобы
       гарантированно получить все релевантные документы.
    3. Среди семантических результатов ищем точное вхождение
       подстроки query в page_content — это позволяет находить
       определения, содержащие искомое слово (например "Татарин"
       в тексте "Татарин. У абыза купила...").
    4. Формируем результат: точные по слову → точные по вхождению
       → семантические.

    Args:
        query (str): Текстовый запрос для поиска
        metadata_filter (dict): Опциональный фильтр по метаданным
        k (int): Количество результатов для возврата

    Returns:
        list: Список найденных документов с их метаданными
    """
    try:
        chroma_db = connect_to_chroma()

        query_stripped = query.strip()
        query_lower = query_stripped.lower()

        # Шаг 1: Точное совпадение по metadata['word']
        exact_word_match = None
        all_records = chroma_db.get(where={"word": query_stripped})
        if all_records and all_records["ids"]:
            exact_word_match = {
                "text": all_records["documents"][0],
                "metadata": all_records["metadatas"][0],
                "similarity_score": 0.0,  # точное совпадение по слову
            }

        # Шаг 2: Семантический поиск с запасом
        fetch_k = max(k * 10, 100)
        results = chroma_db.similarity_search_with_score(
            query, k=fetch_k, filter=metadata_filter
        )

        if not results and not exact_word_match:
            logger.warning(f"Не найдено результатов для запроса: {query}")
            return []

        # Шаг 3: Разделяем семантические результаты на точные по вхождению
        # и чисто семантические
        exact_substring_matches = []
        semantic_matches = []

        for doc, score in results:
            entry = {
                "text": doc.page_content,
                "metadata": doc.metadata,
                "similarity_score": score,
            }
            # Если это уже точное совпадение по слову — пропускаем
            if exact_word_match and doc.metadata.get("word", "") == query_stripped:
                continue
            # Проверяем точное вхождение подстроки в page_content
            if query_lower in doc.page_content.lower():
                exact_substring_matches.append(entry)
            else:
                semantic_matches.append(entry)

        # Сортируем по similarity_score (L2 distance)
        exact_substring_matches.sort(key=lambda x: x["similarity_score"])
        semantic_matches.sort(key=lambda x: x["similarity_score"])

        # Шаг 4: Собираем финальный результат
        final_results = []
        if exact_word_match:
            final_results.append(exact_word_match)

        # Добавляем точные по вхождению, сколько нужно
        remaining = k - len(final_results)
        if remaining > 0:
            if len(exact_substring_matches) >= remaining:
                final_results.extend(exact_substring_matches[:remaining])
            else:
                final_results.extend(exact_substring_matches)
                final_results.extend(semantic_matches[:k - len(final_results)])

        logger.info(
            f"Запрос '{query}': найдено {1 if exact_word_match else 0} по слову, "
            f"{len(exact_substring_matches)} по вхождению, "
            f"{len(semantic_matches)} семантических, "
            f"возвращено {len(final_results)}"
        )

        return final_results

    except Exception as e:
        logger.error(f"Ошибка при поиске: {e}")
        raise


if __name__ == "__main__":
    print("=== Поиск по слову 'АБЫЗ' (точное совпадение) ===")
    for i in search_products(query="группа детей"):
        print(i)
    # print()
    # print("=== Поиск по смыслу 'Татарин' (должен найти АБЫЗ) ===")
    # for i in search_products(query="Татарин"):
    #     print(i)
    # print()
    # print("=== Поиск по смыслу 'ругань' ===")
    # for i in search_products(query="ругань"):
    #     print(i)