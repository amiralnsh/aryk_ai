from __future__ import annotations

import base64
import json
import logging
import mimetypes
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_TIMEOUT_SEC = 60
log = logging.getLogger("aryk.ai.gemini")


def _gemini_api_key() -> str:
    return (os.getenv("GEMINI_API_KEY", "") or "").strip()


def _gemini_model() -> str:
    return (os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL).strip()


def _gemini_api_url() -> str:
    return (os.getenv("GEMINI_API_URL", DEFAULT_GEMINI_API_URL) or DEFAULT_GEMINI_API_URL).strip()


def _gemini_timeout_sec() -> int:
    raw = (os.getenv("GEMINI_TIMEOUT_SEC", str(DEFAULT_GEMINI_TIMEOUT_SEC)) or "").strip()
    try:
        return max(15, min(int(raw), 180))
    except Exception:
        return DEFAULT_GEMINI_TIMEOUT_SEC


def gemini_is_enabled() -> bool:
    return bool(_gemini_api_key() and _gemini_model())


def _direct_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    return session


def _extract_json_block(text: str) -> Dict[str, Any]:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:].strip()

    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end != -1 and end > start:
        raw = raw[start : end + 1]

    return json.loads(raw)


def _call_gemini(parts: List[Dict[str, Any]], response_mime_type: str = "application/json") -> Dict[str, Any]:
    if not gemini_is_enabled():
        raise RuntimeError("Gemini is not configured. Set GEMINI_API_KEY and GEMINI_MODEL.")

    api_key = _gemini_api_key()
    model = _gemini_model()
    api_url = _gemini_api_url()
    url = f"{api_url}/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.25,
            "responseMimeType": response_mime_type,
        },
    }
    with _direct_session() as session:
        response = session.post(url, json=payload, timeout=_gemini_timeout_sec())
    response.raise_for_status()
    data = response.json()

    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {data}")

    content = (candidates[0].get("content") or {}).get("parts") or []
    if not content:
        raise RuntimeError(f"Gemini returned empty content: {data}")

    text = "".join(str(part.get("text") or "") for part in content)
    return {"text": text, "raw": data}


def _inline_image_part(photo_path: Path) -> Optional[Dict[str, Any]]:
    if not photo_path.exists():
        return None
    mime, _ = mimetypes.guess_type(str(photo_path))
    mime = mime or "image/jpeg"
    encoded = base64.b64encode(photo_path.read_bytes()).decode("ascii")
    return {
        "inlineData": {
            "mimeType": mime,
            "data": encoded,
        }
    }


def _fallback_report_analysis(text: str, has_photo: bool, cluster_reports_count: int) -> Dict[str, Any]:
    normalized = (text or "").lower()
    category = "other"
    priority = "medium"

    if any(word in normalized for word in ["засор", "мусор", "забит", "не уходит", "перекры"]):
        category = "blockage"
    elif any(word in normalized for word in ["перелив", "вода вышла", "затоп", "подтоп"]):
        category = "overflow"
        priority = "high"
    elif any(word in normalized for word in ["решет", "решёт", "крышк", "слом"]):
        category = "infrastructure"

    if any(word in normalized for word in ["сильно", "крит", "срочно", "затоп", "опас"]):
        priority = "high"
    if has_photo and priority == "medium":
        priority = "medium"
    if cluster_reports_count >= 3 and priority != "high":
        priority = "high"

    return {
        "category": category,
        "priority": priority,
        "summary": "AI fallback: обращение обработано без внешнего Gemini API, категория и приоритет определены по ключевым словам.",
        "recommended_action": "Проверить участок и уточнить состояние арыка на месте.",
        "confidence": 0.45,
        "duplicate_hint": cluster_reports_count > 1,
        "risk_signals": ["fallback_rules"],
        "source": "fallback",
    }


def _contains_any(text: str, phrases: List[str]) -> bool:
    return any(phrase in text for phrase in phrases)


def _fallback_submission_moderation(text: str, has_photo: bool) -> Dict[str, Any]:
    normalized = (text or "").lower()
    profanity_markers = [
        "бля", "бляд", "нах", "хер", "хуй", "пизд", "сука", "еб", "ёб",
        "fuck", "shit", "bitch",
    ]
    topic_markers = [
        "арык", "арык", "ливнев", "вода", "поток", "канал", "засор", "забит",
        "мусор", "решет", "решёт", "сток", "подтоп", "перелив", "не уходит",
    ]

    contains_profanity = _contains_any(normalized, profanity_markers)
    on_topic = _contains_any(normalized, topic_markers)

    if contains_profanity:
        return {
            "allowed": False,
            "reason_code": "profanity",
            "contains_profanity": True,
            "text_relevant": on_topic,
            "image_relevant": None if has_photo else True,
            "image_matches_text": None if has_photo else True,
            "contains_explicit_image": False,
            "user_message": (
                "Заявка не принята: в описании обнаружена нецензурная лексика. "
                "Пожалуйста, переформулируйте обращение в нейтральной форме."
            ),
            "confidence": 0.72,
            "source": "fallback",
        }

    if not on_topic:
        return {
            "allowed": False,
            "reason_code": "off_topic",
            "contains_profanity": False,
            "text_relevant": False,
            "image_relevant": None if has_photo else True,
            "image_matches_text": None if has_photo else True,
            "contains_explicit_image": False,
            "user_message": (
                "Заявка не принята: описание не похоже на сообщение о проблеме с арыком, "
                "ливневкой или водоотводом. Уточните проблему и отправьте новую заявку."
            ),
            "confidence": 0.63,
            "source": "fallback",
        }

    return {
        "allowed": True,
        "reason_code": "ok",
        "contains_profanity": False,
        "text_relevant": True,
        "image_relevant": True if not has_photo else None,
        "image_matches_text": True if not has_photo else None,
        "contains_explicit_image": False,
        "user_message": "Заявка прошла предварительную проверку.",
        "confidence": 0.55,
        "source": "fallback",
    }


def moderate_submission(
    *,
    text: str,
    lat: float,
    lon: float,
    created_at: str,
    photo_path: Optional[str] = None,
    address_line: str = "",
    district: str = "",
) -> Dict[str, Any]:
    has_photo = bool(photo_path)
    if not gemini_is_enabled():
        log.warning("Gemini disabled: using fallback moderation for submission.")
        return _fallback_submission_moderation(text, has_photo)

    prompt = f"""
Ты — AI-модератор платформы ARYK.AI. Проверь пользовательскую заявку перед регистрацией.

Нужно определить:
1. относится ли обращение к арыкам, ливневкам, водоотводу, засорам, подтоплениям или связанным проблемам городской арычной сети;
2. есть ли в тексте нецензурная, оскорбительная или неприемлемая лексика;
3. если приложено фото, относится ли оно к теме арыков/водоотвода;
4. если приложено фото, соответствует ли оно описанию пользователя;
5. если фото неприемлемо, явно не по теме или противоречит описанию, заявку нужно отклонить.

Верни только JSON такого вида:
{{
  "allowed": true,
  "reason_code": "ok|off_topic|profanity|image_off_topic|image_explicit|image_text_mismatch|unsafe",
  "text_relevant": true,
  "contains_profanity": false,
  "image_relevant": true,
  "image_matches_text": true,
  "contains_explicit_image": false,
  "user_message": "короткое сообщение пользователю на русском языке",
  "moderator_summary": "краткий вывод на русском языке для логов",
  "confidence": 0.0
}}

Контекст заявки:
- Дата: {created_at}
- Ближайший адрес: {address_line or 'адрес уточняется'}
- Район: {district or 'не определён'}
- Текст обращения: {text}
- Фото приложено: {"да" if has_photo else "нет"}

Правила:
- Если текст не по теме арыков или водоотвода, allowed=false.
- Если есть мат, агрессия или неприемлемая лексика, allowed=false.
- Если фото явно не относится к теме, содержит неприемлемый контент или противоречит описанию, allowed=false.
- Не будь слишком строгим к коротким, бытовым описаниям, если они по смыслу относятся к арыкам.
- user_message должен быть вежливым и понятным пользователю.
""".strip()

    parts: List[Dict[str, Any]] = [{"text": prompt}]
    if photo_path:
        image_part = _inline_image_part(Path(photo_path))
        if image_part:
            parts.append(image_part)

    try:
        result = _call_gemini(parts, response_mime_type="application/json")
        parsed = _extract_json_block(result["text"])
        parsed["allowed"] = bool(parsed.get("allowed"))
        parsed["source"] = "gemini"
        parsed["raw"] = result["raw"]
        log.info(
            "Gemini moderation completed successfully: allowed=%s reason=%s",
            parsed.get("allowed"),
            parsed.get("reason_code"),
        )
        return parsed
    except Exception as e:
        log.warning("Gemini moderation failed, using fallback: %s", e)
        return _fallback_submission_moderation(text, has_photo)


def assistant_chat_reply(*, message: str, history: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    user_message = (message or "").strip()
    if not user_message:
        raise ValueError("Empty assistant message")

    conversation = history or []
    trimmed_history: List[Dict[str, str]] = []
    for item in conversation[-10:]:
        role = str(item.get("role") or "").strip().lower()
        content = str(item.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            trimmed_history.append({"role": role, "content": content[:4000]})

    fallback_text = (
        "Сейчас Gemini недоступен. Попробуйте повторить запрос чуть позже. "
        "Если вопрос связан с ARYK.AI, я могу помочь после восстановления соединения с моделью."
    )

    if not gemini_is_enabled():
        log.warning("Gemini disabled: assistant chat using fallback response.")
        return {"reply": fallback_text, "source": "fallback"}

    lines = [
        "Ты — ИИ-ассистент платформы ARYK.AI.",
        "Отвечай на русском языке.",
        "Помогай по проекту ARYK.AI, по обращениям, маршрутам, предиктивности, AI-модерации и работе платформы.",
        "Если вопрос общий, отвечай просто как полезный чат-ассистент.",
        "Отвечай ясно, доброжелательно и без лишней воды.",
        "",
        "История диалога:",
    ]
    if trimmed_history:
        for item in trimmed_history:
            speaker = "Пользователь" if item["role"] == "user" else "Ассистент"
            lines.append(f"{speaker}: {item['content']}")
    else:
        lines.append("Диалог только начинается.")
    lines += ["", f"Пользователь: {user_message}", "", "Ассистент:"]
    prompt = "\n".join(lines)

    try:
        result = _call_gemini([{"text": prompt}], response_mime_type="text/plain")
        reply = (result["text"] or "").strip()
        if not reply:
            reply = fallback_text
        log.info("Gemini assistant chat completed successfully.")
        return {"reply": reply, "source": "gemini"}
    except Exception as e:
        log.warning("Gemini assistant chat failed, using fallback: %s", e)
        return {"reply": fallback_text, "source": "fallback"}


def analyze_report(
    *,
    text: str,
    lat: float,
    lon: float,
    created_at: str,
    cluster_reports_count: int,
    cluster_status: str,
    photo_path: Optional[str] = None,
    address_line: str = "",
    district: str = "",
) -> Dict[str, Any]:
    has_photo = bool(photo_path)
    if not gemini_is_enabled():
        log.warning("Gemini disabled: using fallback analysis for report text.")
        return _fallback_report_analysis(text, has_photo, cluster_reports_count)

    prompt = f"""
Ты — AI-аналитик городской платформы мониторинга арычной системы ARYK.AI.
Твоя задача — сделать первичный разбор одного обращения жителя.

Верни только JSON следующего вида:
{{
  "category": "blockage|overflow|infrastructure|garbage|other",
  "priority": "low|medium|high|critical",
  "summary": "краткая сводка на русском языке, 1-2 предложения",
  "recommended_action": "что должна сделать коммунальная бригада",
  "confidence": 0.0,
  "duplicate_hint": true,
  "risk_signals": ["список ключевых факторов"]
}}

Контекст обращения:
- Дата: {created_at}
- Ближайший адрес: {address_line or 'адрес уточняется'}
- Район: {district or 'не определён'}
- Статус текущего инцидента: {cluster_status}
- Количество обращений в этом инциденте: {cluster_reports_count}
- Текст обращения: {text}
- Фото приложено: {"да" if has_photo else "нет"}

Правила:
- summary и recommended_action должны быть на русском языке.
- В summary по возможности ссылайся на адрес и район, а не на координаты.
- confidence — число от 0 до 1.
- duplicate_hint = true, если обращение похоже на уже существующую повторяющуюся проблему.
- risk_signals — короткие признаки, почему назначен такой приоритет.
""".strip()

    parts: List[Dict[str, Any]] = [{"text": prompt}]
    if photo_path:
        image_part = _inline_image_part(Path(photo_path))
        if image_part:
            parts.append(image_part)

    try:
        result = _call_gemini(parts, response_mime_type="application/json")
        parsed = _extract_json_block(result["text"])
        parsed["source"] = "gemini"
        parsed["raw"] = result["raw"]
        log.info("Gemini analysis completed successfully.")
        return parsed
    except Exception as e:
        log.warning("Gemini analyze_report failed, using fallback: %s", e)
        return _fallback_report_analysis(text, has_photo, cluster_reports_count)


def generate_report_markdown(report_payload: Dict[str, Any]) -> Dict[str, Any]:
    summary_fallback = _fallback_report_markdown(report_payload)
    if not gemini_is_enabled():
        log.warning("Gemini disabled: generating fallback markdown report.")
        return {"markdown": summary_fallback, "source": "fallback"}

    prompt = (
        "Ты готовишь официальный аналитический отчет платформы ARYK.AI для коммунальных служб города.\n"
        "Нужно написать отчет в Markdown на русском языке.\n"
        "Структура:\n"
        "# Заголовок\n"
        "## Краткая сводка\n"
        "## Ключевые показатели\n"
        "## Статистика по районам\n"
        "## Наблюдения по обращениям\n"
        "## Проблемные участки\n"
        "## Практические рекомендации\n"
        "В проблемных участках и наблюдениях ссылайся на адреса и районы, а не на географические координаты.\n"
        "Используй только переданные данные и не выдумывай факты.\n\n"
        f"Данные для отчета:\n{json.dumps(report_payload, ensure_ascii=False, indent=2)}"
    )

    try:
        result = _call_gemini([{"text": prompt}], response_mime_type="text/plain")
        markdown = (result["text"] or "").strip()
        log.info("Gemini report generation completed successfully.")
        return {"markdown": markdown or summary_fallback, "source": "gemini"}
    except Exception as e:
        log.warning("Gemini report generation failed, using fallback: %s", e)
        return {"markdown": summary_fallback, "source": "fallback"}


def _fallback_report_markdown(report_payload: Dict[str, Any]) -> str:
    period = report_payload.get("period") or {}
    metrics = report_payload.get("metrics") or {}
    incidents = report_payload.get("top_incidents") or []
    district_stats = report_payload.get("district_stats") or []

    lines = [
        "# AI-отчет ARYK.AI",
        "",
        "## Краткая сводка",
        f"Период: {period.get('from', '—')} — {period.get('to', '—')}",
        f"Всего обращений: {metrics.get('reports_total', 0)}",
        f"Инцидентов: {metrics.get('incidents_total', 0)}",
        "",
        "## Ключевые показатели",
        f"- Новых инцидентов: {metrics.get('open_total', 0)}",
        f"- В работе: {metrics.get('in_progress_total', 0)}",
        f"- Решенных: {metrics.get('resolved_total', 0)}",
        f"- AI-обработано обращений: {metrics.get('ai_processed_total', 0)}",
        "",
        "## Проблемные участки",
    ]

    if not incidents:
        lines.append("- За выбранный период существенных повторяющихся участков не выявлено.")
    else:
        for item in incidents[:10]:
            lines.append(
                f"- Инцидент #{item.get('cluster_id')} | {item.get('address_line') or 'адрес уточняется'} | "
                f"{item.get('district') or 'Район не определён'} | Статус: {item.get('status')} | "
                f"Репортов: {item.get('reports_count')} | "
                f"AI: {item.get('ai_summary') or 'нет AI-резюме'}"
            )

    lines += [
        "",
        "## Статистика по районам",
    ]
    if not district_stats:
        lines.append("- За выбранный период нет данных по районам.")
    else:
        for item in district_stats:
            lines.append(
                f"- {item.get('district')}: обращений {item.get('reports_total', 0)}, "
                f"инцидентов {item.get('incidents_total', 0)}, "
                f"новых {item.get('open_total', 0)}, "
                f"в работе {item.get('in_progress_total', 0)}, "
                f"решённых {item.get('resolved_total', 0)}"
            )

    lines += [
        "",
        "## Практические рекомендации",
        "- Проверить участки с повторными обращениями и высоким приоритетом.",
        "- Сверить маршруты бригад с текущими открытыми инцидентами.",
        "- Использовать прогноз предиктивного раздела для профилактических выездов.",
    ]
    return "\n".join(lines)


def enrich_predictions(predictions_payload: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    if not predictions_payload:
        return {}

    if not gemini_is_enabled():
        log.warning("Gemini disabled: using fallback prediction enrichment.")
        return {
            item["section_key"]: {
                "possible_issue": item.get("possible_issue") or "Повышенный риск засора из-за сочетания погоды и истории обращений.",
                "ai_summary": "AI fallback: риск рассчитан по локальным правилам без внешнего вызова Gemini.",
                "prevention_actions": [
                    "Проверить участок профилактически",
                    "Очистить потенциальные места накопления мусора",
                    "Подготовить бригаду к возможному ухудшению после осадков",
                ],
            }
            for item in predictions_payload
        }

    prompt = f"""
Ты — AI-аналитик городской арычной системы. Нужно обогатить прогнозы риска по участкам.

Верни только JSON-массив объектов вида:
[
  {{
    "section_key": "section-id",
    "possible_issue": "какая проблема наиболее вероятна",
    "ai_summary": "почему участок попал в зону риска",
    "prevention_actions": ["рекомендация 1", "рекомендация 2", "рекомендация 3"]
  }}
]

Используй только эти входные данные:
{json.dumps(predictions_payload, ensure_ascii=False, indent=2)}
""".strip()

    try:
        result = _call_gemini([{"text": prompt}], response_mime_type="application/json")
        raw = result["text"].strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            if raw.lower().startswith("json"):
                raw = raw[4:].strip()
        parsed = json.loads(raw)
        out: Dict[str, Dict[str, Any]] = {}
        for item in parsed:
            key = str(item.get("section_key") or "")
            if key:
                out[key] = item
        log.info("Gemini prediction enrichment completed successfully.")
        return out
    except Exception as e:
        log.warning("Gemini prediction enrichment failed, using fallback: %s", e)
        return {
            item["section_key"]: {
                "possible_issue": item.get("possible_issue") or "Повышенный риск засора.",
                "ai_summary": "Gemini недоступен, поэтому рекомендации сформированы локально.",
                "prevention_actions": [
                    "Организовать профилактический осмотр",
                    "Проверить решетки и места скопления мусора",
                    "Подготовить технику к возможному росту уровня воды",
                ],
            }
            for item in predictions_payload
        }


def summarize_prediction_days(days_payload: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    if not days_payload:
        return {}

    if not gemini_is_enabled():
        log.warning("Gemini disabled: using fallback day summaries for predictions.")
        out: Dict[str, Dict[str, Any]] = {}
        for item in days_payload:
            sections = item.get("sections") or []
            if sections:
                out[item["date"]] = {
                    "summary": "Ожидаются локальные риски на отдельных участках арычной сети, стоит усилить мониторинг и профилактический объезд.",
                    "headline": "Есть участки повышенного риска.",
                }
            else:
                out[item["date"]] = {
                    "summary": "По текущим погодным данным существенных проблем с арыками в этот день не ожидается.",
                    "headline": "Существенных рисков не ожидается.",
                }
        return out

    prompt = f"""
Ты — AI-аналитик городской системы мониторинга арыков. На основе погодных данных и списка проблемных участков по дням
сформируй краткий прогноз по каждому дню.

Верни только JSON-массив объектов вида:
[
  {{
    "date": "YYYY-MM-DD",
    "headline": "короткий вывод на русском",
    "summary": "1-3 предложения на русском: ожидаются ли проблемы, какие риски и что важно диспетчеру"
  }}
]

Если на день проблемных участков нет, так и напиши явно.

Данные:
{json.dumps(days_payload, ensure_ascii=False, indent=2)}
""".strip()

    try:
        result = _call_gemini([{"text": prompt}], response_mime_type="application/json")
        raw = result["text"].strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            if raw.lower().startswith("json"):
                raw = raw[4:].strip()
        parsed = json.loads(raw)
        out = {}
        for item in parsed:
            key = str(item.get("date") or "")
            if key:
                out[key] = {
                    "headline": item.get("headline") or "",
                    "summary": item.get("summary") or "",
                }
        log.info("Gemini day prediction summary completed successfully.")
        return out
    except Exception as e:
        log.warning("Gemini day prediction summary failed, using fallback: %s", e)
        out = {}
        for item in days_payload:
            sections = item.get("sections") or []
            if sections:
                out[item["date"]] = {
                    "summary": "Ожидаются локальные риски на отдельных участках арычной сети, рекомендуется профилактический контроль.",
                    "headline": "Есть участки повышенного риска.",
                }
            else:
                out[item["date"]] = {
                    "summary": "По текущим погодным данным существенных проблем с арыками в этот день не ожидается.",
                    "headline": "Существенных рисков не ожидается.",
                }
        return out


def iso_now() -> str:
    return datetime.utcnow().isoformat()
