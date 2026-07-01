import time
import json
import os
import shutil
from langchain_huggingface import HuggingFaceEmbeddings
import torch
from loguru import logger
from langchain_chroma import Chroma

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CHROMA_PATH = os.path.join(SCRIPT_DIR, "shop_chroma_db")
COLLECTION_NAME = "shop_data"
DATA_FILE = os.path.join(SCRIPT_DIR, "data.json")


def load_data_from_json(file_path):
    """Загрузка данных из JSON файла."""
    try:
        logger.info(f"Загрузка данных из файла {file_path}...")
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        logger.info(f"Успешно загружено {len(data)} записей.")
        return data
    except FileNotFoundError:
        logger.error(f"Файл {file_path} не найден в директории скрипта.")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Ошибка декодирования JSON файла: {e}")
        raise


def prepare_metadata(metadata):
    """Подготовка метаданных для Chroma DB."""
    prepared = {}
    for key, value in metadata.items():
        if isinstance(value, (str, int, float, bool)):
            prepared[key] = value
        elif value is None:
            prepared[key] = ""
        else:
            prepared[key] = json.dumps(value, ensure_ascii=False)
    return prepared


def prepare_document(item):
    """
    Подготовка документа для Chroma DB.

    Поле 'text' из JSON содержит только определения и примеры.
    Именно оно векторизуется для семантического поиска.

    Само слово ('word') хранится в metadata и НЕ векторизуется.
    """
    return str(item["text"]).strip()


def validate_item(item, index):
    """Проверка минимально необходимой структуры записи из data.json."""
    if not isinstance(item, dict):
        raise ValueError(f"Запись #{index} должна быть объектом JSON")
    if not item.get("text"):
        raise ValueError(f"В записи #{index} отсутствует непустое поле 'text'")
    metadata = item.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError(f"В записи #{index} отсутствует объект 'metadata'")
    if not metadata.get("id"):
        raise ValueError(f"В записи #{index} отсутствует metadata.id")
    if not metadata.get("word"):
        raise ValueError(f"В записи #{index} отсутствует metadata.word")


def generate_chroma_db():
    try:
        start_time = time.time()

        shop_data = load_data_from_json(DATA_FILE)

        for index, item in enumerate(shop_data, start=1):
            validate_item(item, index)

        ids = [str(item["metadata"]["id"]) for item in shop_data]
        if len(ids) != len(set(ids)):
            raise ValueError("В data.json найдены повторяющиеся metadata.id")

        logger.info("Загрузка модели эмбеддингов...")
        embeddings = HuggingFaceEmbeddings(
            model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
            model_kwargs={"device": "cuda" if torch.cuda.is_available() else "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
        logger.info(f"Модель загружена за {time.time() - start_time:.2f} сек")

        logger.info("Создание Chroma DB...")

        if os.path.exists(CHROMA_PATH):
            logger.warning(f"Удаление старой Chroma DB: {CHROMA_PATH}")
            shutil.rmtree(CHROMA_PATH)

        # documents — определения/примеры (векторизуется)
        documents = [prepare_document(item) for item in shop_data]

        # metadatas — структурированные поля, включая word (НЕ векторизуются)
        metadatas = []
        for item in shop_data:
            metadata = dict(item["metadata"])
            # В metadata уже есть:
            #   "word" — само слово (для точного поиска)
            #   "id", "rod", "regions" — структурированные данные
            metadatas.append(prepare_metadata(metadata))

        chroma_db = Chroma.from_texts(
            texts=documents,
            embedding=embeddings,
            ids=ids,
            metadatas=metadatas,
            persist_directory=CHROMA_PATH,
            collection_name=COLLECTION_NAME,
        )
        logger.info(f"Chroma DB создана за {time.time() - start_time:.2f} сек")
        logger.success(f"Создано документов: {len(documents)}. Путь: {CHROMA_PATH}")

        return chroma_db
    except Exception as e:
        logger.error(f"Ошибка: {e}")
        raise


if __name__ == "__main__":
    start = time.perf_counter()
    generate_chroma_db()
    end = time.perf_counter()
    print(f"Время выполнения: {end - start:.6f} секунд")