import docx
import json
import re

# ⚙️ НАСТРОЙКИ ФИЛЬТРОВ
EXCLUDE_LIST = {"СРНГ"}           # Слова/аббревиатуры для пропуска
REFERENCE_LETTER = "А"            # Опорная буква (пустая строка = отключить фильтр)

# 🌍 СПИСОК РЕГИОНОВ
KNOWN_REGIONS = {
    "клм.", "млм.", "лбж.", "урж.", "кчп.", "вкм.", "афн.", "нгр.", "тжн.", "яр.", 
    "ктл.", "орч.", "орл.", "арб.", "шбл.", "свт.", "зв.", "бхл.", "кмн.", "нм.", 
    "ун.", "слб.", "бгр.", "лз.", "флн.", "дрв.", "пдс.", "мрш.", "ккн."
}

# ♂️♀️📝 КАРТА РОДОВ И ЧАСТЕЙ РЕЧИ
GENDER_MAP = {
    "м.": "мужской род",
    "ж.": "женский род",
    "ср.": "средний род",
    "мн.": "множественное число",
    "м. и ж.": "мужской и женский род",
    "м., ж.": "мужской и женский род",
    "ж., м.": "мужской и женский род",
    "част.": "частица",
    "союз.": "союз",
    "част. и союз.": "частица и союз",
    "част., союз.": "частица и союз",
    "союз., част.": "частица и союз",
    "нареч.": "наречие",
    "междом.": "междометие"
}

# 📌 МАРКЕРЫ ФРАЗЕОЛОГИЗМОВ
PHRASE_MARKERS = re.compile(r'[■●◆★○]')

def clean_text(text, exclude_set):
    for word in exclude_set:
        pattern = r'\b' + re.escape(word) + r'\b'
        text = re.sub(pattern, '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def extract_rod_and_prefix(text):
    scan_limit = min(len(text), 60)
    early_text = text[:scan_limit]

    tags_sorted = sorted(GENDER_MAP.keys(), key=len, reverse=True)
    tags_pattern = '|'.join(r'(?<![а-яёa-zA-Z0-9])' + re.escape(t) + r'(?![а-яёa-zA-Z0-9])' for t in tags_sorted)

    pattern = re.compile(
        r'^[\s,;]*(?P<prefix>[а-яёa-zA-Z0-9-]+(?:\s+[а-яёa-zA-Z0-9-]+)*)\s*,?\s*(?P<tag>' + tags_pattern + r')'
        r'|^\s*,?\s*(?P<tag2>' + tags_pattern + r')',
        re.IGNORECASE
    )
    match = pattern.search(early_text)

    if match:
        prefix = (match.group('prefix') or '').strip()
        tag = (match.group('tag') or match.group('tag2') or '').strip()
        normalized = re.sub(r'\s+', ' ', tag.lower())
        rod_value = GENDER_MAP.get(normalized)

        if rod_value:
            remaining = text[match.end():].strip()
            return rod_value, prefix if prefix else None, remaining

    return None, None, text

def extract_regions(text, known_regions):
    found = []
    sorted_regions = sorted(known_regions, key=len, reverse=True)
    
    for region in sorted_regions:
        pattern = re.compile(r'(?<![а-яА-Яa-zA-Z0-9])' + re.escape(region) + r'(?![а-яА-Яa-zA-Z0-9])', re.IGNORECASE)
        matches = list(pattern.finditer(text))
        if matches:
            found.extend([region.lower() for _ in matches])
            text = pattern.sub('', text)

    found = list(dict.fromkeys(found))
    text = re.sub(r'\s*([.,;:]+)\s*', r'\1 ', text)
    text = re.sub(r'\s{2,}', ' ', text).strip()
    text = re.sub(r'^[.,;:]+', '', text).strip()
    text = re.sub(r'[.,;:]+$', '', text).strip()
    text = re.sub(r'([.,;:]+)\s*\1+', r'\1', text)
    text = re.sub(r'\s*([.,;:])\s*', r'\1 ', text).strip()

    if not text or all(c in " ,.;:" for c in text):
        text = ""
    return found, text

def parse_definitions(text, exclude_set, known_regions):
    definitions = []
    if not text.strip():
        return definitions

    split_pattern = r'((?:^|\s)\d+\.\s*)'
    parts = re.split(split_pattern, text)

    current_num = None
    current_content = []

    for part in parts:
        part_stripped = part.strip()
        if not part_stripped:
            continue

        num_match = re.match(r'(?:^|\s)(\d+)\.\s*', part)
        if num_match:
            if current_content:
                raw_content = ''.join(current_content).strip()
                regions, cleaned_content = extract_regions(raw_content, known_regions)
                cleaned_content = clean_text(cleaned_content, exclude_set)
                if cleaned_content or regions:
                    definitions.append({"num": current_num, "regions": regions, "content": cleaned_content})
            current_num = int(num_match.group(1))
            current_content = []
        else:
            current_content.append(part)

    if current_content:
        raw_content = ''.join(current_content).strip()
        regions, cleaned_content = extract_regions(raw_content, known_regions)
        cleaned_content = clean_text(cleaned_content, exclude_set)
        if cleaned_content or regions:
            definitions.append({"num": current_num, "regions": regions, "content": cleaned_content})

    return definitions

def extract_caps_to_json(docx_path, json_path, unique_only=True):
    try:
        doc = docx.Document(docx_path)
    except Exception as e:
        print(f"❌ Ошибка при открытии файла: {e}")
        return

    full_text_parts = []
    for para in doc.paragraphs:
        full_text_parts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    full_text_parts.append(para.text)
                    
    document_text = "\n".join(full_text_parts)
    
    word_pattern = r'[а-яёa-zA-ZА-ЯЁ]+(?:-[а-яёa-zA-ZА-ЯЁ]+)*'
    all_words = []
    for match in re.finditer(word_pattern, document_text):
        all_words.append({'word': match.group(), 'start': match.start(), 'end': match.end()})
    
    valid_words = []
    ref_upper = REFERENCE_LETTER.strip().upper() if REFERENCE_LETTER else ""
    
    for w in all_words:
        word = w['word']
        letters_only = word.replace('-', '')
        if not letters_only.isalpha(): continue
        if not letters_only.isupper(): continue
        if len(letters_only) <= 1: continue
        if word in EXCLUDE_LIST: continue
        if ref_upper and not word.startswith(ref_upper): continue
        valid_words.append(w)
    
    result = []
    seen = set()
    consumed_indices = set()
    entry_id = 1
    
    for i, w in enumerate(valid_words):
        if i in consumed_indices:
            continue

        word = w['word']
        if unique_only and word in seen:
            continue
        seen.add(word)
        
        text_to_save = word
        metadata_start = w['end']
        
        remaining = document_text[w['end']:]
        special_pattern = re.compile(r':\s*○\s*КАК\s+' + re.escape(word), re.IGNORECASE)
        sp_match = special_pattern.match(remaining)
        if sp_match:
            metadata_start = w['end'] + sp_match.end()
            text_to_save = document_text[w['start']:metadata_start].strip()
            
        next_start = len(document_text)
        in_phrase = False
        phrase_trigger_pos = -1
        
        for j in range(i + 1, len(valid_words)):
            cand = valid_words[j]
            if cand['start'] < metadata_start:
                continue

            preceding = document_text[max(0, cand['start']-15):cand['start']]
            if PHRASE_MARKERS.search(preceding):
                in_phrase = True
                phrase_trigger_pos = cand['start']

            if in_phrase:
                if cand['start'] - phrase_trigger_pos > 200:
                    in_phrase = False
                else:
                    continue

            if cand['word'] != word:
                next_start = cand['start']
                break
                
        metadata_raw = document_text[metadata_start:next_start]
        
        for k in range(i + 1, len(valid_words)):
            cand = valid_words[k]
            if cand['start'] >= next_start:
                break
            if metadata_start <= cand['start'] < next_start:
                consumed_indices.add(k)

        rod_value, prefix_text, metadata_for_parsing = extract_rod_and_prefix(metadata_raw)
        if prefix_text:
            text_to_save = f"{text_to_save}, {prefix_text}"
        
        definitions = parse_definitions(metadata_for_parsing.strip(), EXCLUDE_LIST, KNOWN_REGIONS)
        
        all_content_parts = []
        all_regions_list = []
        for d in definitions:
            if d.get("content"):
                all_content_parts.append(d["content"])
            if d.get("regions"):
                all_regions_list.extend(d["regions"])
                
        unique_regions = list(dict.fromkeys(all_regions_list))
        combined_content = " ".join(all_content_parts).strip()
        
        # 🧹 Очистка текста описания от ведущих знаков препинания
        combined_content = combined_content.lstrip(".,;: ")
        combined_content = re.sub(r'\s+', ' ', combined_content)
        
        # ✅ ТЕПЕРЬ В text ТОЛЬКО ОПИСАНИЕ, БЕЗ СЛОВА
        final_text = combined_content if combined_content else ""
            
        # 📦 METADATA (слово перенесено сюда)
        metadata_obj = {
            "id": str(entry_id),
            "word": text_to_save
        }
        if rod_value:
            metadata_obj["rod"] = rod_value
        metadata_obj["regions"] = unique_regions
        
        result.append({
            "text": final_text,
            "metadata": metadata_obj
        })
        entry_id += 1

    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"✅ Готово! Найдено {len(result)} слов(а). Файл сохранён: {json_path}")

if __name__ == "__main__":
    INPUT_DOCX  = "А.docx"
    OUTPUT_JSON = "caps_words.json"
    extract_caps_to_json(INPUT_DOCX, OUTPUT_JSON, unique_only=True)