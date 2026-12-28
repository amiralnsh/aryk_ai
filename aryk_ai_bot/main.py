import logging
import os
import json
import threading
import time
import asyncio
from contextlib import suppress
import serial   # pip install pyserial
import sqlite3
import shutil
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo  # стандартная библиотека Python 3.9+

from dotenv import load_dotenv
from langdetect import detect, DetectorFactory
from PIL import Image
import imagehash

from telegram import (
    Update,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

from utils import guess_lang, haversine_m, normalize_text
from planner import plan_routes
from gemini_service import analyze_report as gemini_analyze_report, moderate_submission as gemini_moderate_submission
from report_service import ensure_report_tables, generate_report_export
from prediction_service import ensure_prediction_tables, rebuild_predictions
from weather_service import ensure_weather_tables
from address_service import backfill_missing_addresses, ensure_address_columns, ensure_geocode_tables, reverse_geocode

# -------------------- ЛОГИ --------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("aryk.ai.bot")

# -------------------- КОНФИГ --------------------
DetectorFactory.seed = 0
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
def _parse_int_list(s: str):
    out = []
    for part in (s or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(int(part))   # ✅ поддерживает -100... тоже
        except Exception:
            pass
    return out

ADMIN_USER_IDS = _parse_int_list(os.getenv("ADMIN_USER_IDS", ""))
ADMIN_CHAT_IDS = _parse_int_list(os.getenv("ADMIN_CHAT_IDS", ""))

DB_PATH = os.getenv("DATABASE", "aryk_ai.db")
MEDIA_DIR = Path(os.getenv("MEDIA_DIR", "media"))
EXPORTS_DIR = Path(os.getenv("EXPORTS_DIR", "exports"))
APP_LOOP = None
SERIAL_THREAD_STARTED = False
PUBLIC_MEDIA_PREFIX = os.getenv("PUBLIC_MEDIA_PREFIX", "/media").rstrip("/")
SERIAL_PORT = os.getenv("SERIAL_PORT", "").strip()
SERIAL_BAUD = int(os.getenv("SERIAL_BAUD", "9600"))

LEVEL_HIGH_MM = int(os.getenv("LEVEL_HIGH_MM", "25"))  # 2.5 см
LEVEL_LOW_MM  = int(os.getenv("LEVEL_LOW_MM",  "10"))  # 1.0 см

WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").strip()
WEBHOOK_LISTEN = os.getenv("WEBHOOK_LISTEN", "0.0.0.0")
WEBHOOK_PORT = int(os.getenv("WEBHOOK_PORT", "8443"))
MODE = os.getenv("MODE", "polling").lower()

OSRM_URL = os.getenv("OSRM_URL", "").strip() or None

# Локальное время
ASTANA_TZ = ZoneInfo("Asia/Almaty")

# Состояния диалога
ASK_LOCATION, ASK_PHOTO, ASK_TEXT = range(3)

# Состояние алертов по сенсорам: {'sensor_id': 'low'|'high'}
_alert_state = {}

AUTO_SENSOR_LAT = 43.241888
AUTO_SENSOR_LON = 76.951723
AUTO_SENSOR_ADDRESS = "проспект Абая, 8"
AUTO_SENSOR_DISTRICT = "Медеуский район"
AUTO_SENSOR_MATCH_RADIUS_M = 180
AUTO_SENSOR_CLUSTER_HOURS = 48

# -------------------- ВРЕМЕННЫЕ УТИЛИТЫ --------------------
def _iso_utc_to_astana_str(iso_s: str) -> str:
    """Преобразовать ISO-строку (UTC, без tz) в строку по Астане 'YYYY-MM-DD HH:MM'."""
    try:
        dt_naive = datetime.fromisoformat(iso_s)
        dt_aware = dt_naive.replace(tzinfo=timezone.utc).astimezone(ASTANA_TZ)
        return dt_aware.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_s or ""

def _now_astana_str() -> str:
    return datetime.now(ASTANA_TZ).strftime("%Y-%m-%d %H:%M")

# -------------------- ПРОЧИЕ УТИЛИТЫ --------------------
def make_2gis_url(lat: float, lon: float, zoom: int = 18, city_slug: str = "almaty", domain: str = "2gis.kz") -> str:
    return f"https://{domain}/{city_slug}?m={lon:.6f},{lat:.6f}/{zoom}"

def status_human(status: str) -> str:
    return {"open": "🆕 открыт", "in_progress": "🔧 в работе", "resolved": "✅ решён"}.get(status, status)

# -------------------- ФАЙЛЫ / МЕДИА --------------------
def ensure_media_dirs():
    (MEDIA_DIR / "tmp").mkdir(parents=True, exist_ok=True)
    (MEDIA_DIR / "reports").mkdir(parents=True, exist_ok=True)
    (EXPORTS_DIR / "reports").mkdir(parents=True, exist_ok=True)

def _report_rel_path(filename: str) -> str:
    # Храним в БД относительный путь (например, reports/123.jpg).
    return str(Path("reports") / filename)


def _report_abs_path_from_rel(rel_path: str | None) -> Path | None:
    if not rel_path:
        return None
    path = MEDIA_DIR / Path(rel_path)
    return path if path.exists() else None

async def download_photo_to_tmp(bot, file_id: str, user_id: int) -> Path:
    ensure_media_dirs()
    tg_file = await bot.get_file(file_id)
    ext = ".jpg"
    try:
        if tg_file.file_path and "." in tg_file.file_path:
            ext = "." + tg_file.file_path.split("?")[0].split(".")[-1]
            if len(ext) > 6:
                ext = ".jpg"
    except Exception:
        ext = ".jpg"
    tmp_name = f"{user_id}_{int(time.time()*1000)}_{uuid.uuid4().hex[:8]}{ext}"
    tmp_path = MEDIA_DIR / "tmp" / tmp_name
    await tg_file.download_to_drive(custom_path=str(tmp_path))
    return tmp_path

def compute_phash_from_file(path: Path) -> str:
    try:
        img = Image.open(path).convert("RGB")
        return str(imagehash.phash(img))
    except Exception:
        return ""

# -------------------- БАЗА ДАННЫХ --------------------
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_source_columns(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    for table_name, required in {
        "clusters": [
            ("source_type", "ALTER TABLE clusters ADD COLUMN source_type TEXT DEFAULT 'manual'"),
        ],
        "reports": [
            ("source_type", "ALTER TABLE reports ADD COLUMN source_type TEXT DEFAULT 'manual'"),
            ("auto_sensor_id", "ALTER TABLE reports ADD COLUMN auto_sensor_id TEXT"),
        ],
    }.items():
        cur.execute(f"PRAGMA table_info({table_name})")
        cols = {row[1] for row in cur.fetchall()}
        for name, sql in required:
            if name not in cols:
                cur.execute(sql)
    conn.commit()

def init_db():
    conn = db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS clusters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            centroid_lat REAL,
            centroid_lon REAL,
            first_report_at TEXT,
            last_report_at TEXT,
            district TEXT,
            address_line TEXT,
            source_type TEXT DEFAULT 'manual',
            status TEXT DEFAULT 'open',
            reports_count INTEGER DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            text TEXT,
            lang TEXT,
            lat REAL,
            lon REAL,
            photo_file_id TEXT,
            phash TEXT,
            photo_paths TEXT,
            address_line TEXT,
            district TEXT,
            source_type TEXT DEFAULT 'manual',
            auto_sensor_id TEXT,
            ai_category TEXT,
            ai_priority TEXT,
            ai_summary TEXT,
            ai_recommended_action TEXT,
            ai_confidence REAL,
            ai_duplicate_hint INTEGER,
            ai_status TEXT,
            ai_error TEXT,
            ai_raw_json TEXT,
            ai_processed_at TEXT,
            created_at TEXT,
            cluster_id INTEGER,
            FOREIGN KEY(cluster_id) REFERENCES clusters(id)
        )
    """)
    # VRP
    cur.execute("""
        CREATE TABLE IF NOT EXISTS crews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            depot_lat REAL,
            depot_lon REAL,
            shift_start TEXT,
            shift_end TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS crew_routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crew_id INTEGER,
            planned_at TEXT,
            seq INTEGER,
            cluster_id INTEGER,
            eta_start TEXT,
            travel_sec INTEGER,
            service_sec INTEGER
        )
    """)

    ensure_report_tables(conn)
    ensure_weather_tables(conn)
    ensure_prediction_tables(conn)
    ensure_geocode_tables(conn)
    ensure_address_columns(conn)
    ensure_source_columns(conn)
    try:
        backfill_missing_addresses(conn)
    except Exception as e:
        log.warning(f"Address backfill warning: {e}")

    # --- миграции (на случай старой БД) ---
    try:
        cur.execute("PRAGMA table_info(reports)")
        cols = {row[1] for row in cur.fetchall()}
        if 'photo_paths' not in cols:
            cur.execute("ALTER TABLE reports ADD COLUMN photo_paths TEXT")
        for name, sql in [
            ("ai_category", "ALTER TABLE reports ADD COLUMN ai_category TEXT"),
            ("ai_priority", "ALTER TABLE reports ADD COLUMN ai_priority TEXT"),
            ("ai_summary", "ALTER TABLE reports ADD COLUMN ai_summary TEXT"),
            ("ai_recommended_action", "ALTER TABLE reports ADD COLUMN ai_recommended_action TEXT"),
            ("ai_confidence", "ALTER TABLE reports ADD COLUMN ai_confidence REAL"),
            ("ai_duplicate_hint", "ALTER TABLE reports ADD COLUMN ai_duplicate_hint INTEGER"),
            ("ai_status", "ALTER TABLE reports ADD COLUMN ai_status TEXT"),
            ("ai_error", "ALTER TABLE reports ADD COLUMN ai_error TEXT"),
            ("ai_raw_json", "ALTER TABLE reports ADD COLUMN ai_raw_json TEXT"),
            ("ai_processed_at", "ALTER TABLE reports ADD COLUMN ai_processed_at TEXT"),
        ]:
            if name not in cols:
                cur.execute(sql)
        ensure_source_columns(conn)
        cur.execute("UPDATE reports SET ai_status='pending' WHERE ai_status IS NULL")
    except Exception as e:
        log.warning(f"DB migration warning: {e}")

    conn.commit()
    conn.close()

# -------------------- ВСПОМОГАТЕЛЬНОЕ --------------------
def infer_district(lat: float, lon: float) -> str:
    # Заглушка: при необходимости можно заменить реальной геокодировкой
    return ""


def _resolve_address_sync(lat: float, lon: float) -> dict:
    conn = db()
    try:
        return reverse_geocode(conn=conn, lat=float(lat), lon=float(lon))
    finally:
        conn.close()

def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_USER_IDS


def _find_recent_cluster(
    cur: sqlite3.Cursor,
    *,
    lat: float,
    lon: float,
    radius_m: float,
    since_dt: datetime,
) -> sqlite3.Row | None:
    cur.execute("SELECT * FROM clusters WHERE status!='resolved'")
    clusters = cur.fetchall()
    chosen_cluster, min_dist = None, 1e12
    for cl in clusters:
        last_ts = datetime.fromisoformat(cl["last_report_at"]) if cl["last_report_at"] else None
        if last_ts and last_ts < since_dt:
            continue
        dist = haversine_m(lat, lon, cl["centroid_lat"], cl["centroid_lon"])
        if dist < radius_m and dist < min_dist:
            min_dist = dist
            chosen_cluster = cl
    return chosen_cluster


def _register_sensor_incident(sensor_id: str, level_mm: float) -> dict:
    conn = db()
    cur = conn.cursor()
    ensure_source_columns(conn)

    now_utc = datetime.utcnow()
    chosen_cluster = _find_recent_cluster(
        cur,
        lat=AUTO_SENSOR_LAT,
        lon=AUTO_SENSOR_LON,
        radius_m=AUTO_SENSOR_MATCH_RADIUS_M,
        since_dt=now_utc - timedelta(hours=AUTO_SENSOR_CLUSTER_HOURS),
    )

    if chosen_cluster is None:
        cur.execute(
            """
            INSERT INTO clusters (
                centroid_lat, centroid_lon, first_report_at, last_report_at,
                district, address_line, source_type, status, reports_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', 0)
            """,
            (
                AUTO_SENSOR_LAT,
                AUTO_SENSOR_LON,
                now_utc.isoformat(),
                now_utc.isoformat(),
                AUTO_SENSOR_DISTRICT,
                AUTO_SENSOR_ADDRESS,
                "automatic",
            ),
        )
        cluster_id = int(cur.lastrowid)
        new_cluster = True
    else:
        cluster_id = int(chosen_cluster["id"])
        cur.execute(
            """
            UPDATE clusters
            SET last_report_at=?, reports_count=reports_count+1, address_line=?, district=?, source_type=?, status='open'
            WHERE id=?
            """,
            (now_utc.isoformat(), AUTO_SENSOR_ADDRESS, AUTO_SENSOR_DISTRICT, "automatic", cluster_id),
        )
        new_cluster = False

    auto_text = (
        f"Автоматическая фиксация критического уровня воды от Arduino-макета. "
        f"Сенсор: {sensor_id}. Зафиксированный уровень: {level_mm:.1f} мм."
    )
    auto_summary = (
        f"Инцидент автоматически зафиксирован датчиком уровня воды на участке {AUTO_SENSOR_ADDRESS}. "
        f"Уровень {level_mm:.1f} мм превышает критический порог."
    )
    auto_action = (
        "Срочно проверить участок, убедиться в проходимости арыка и устранить препятствия для стока воды."
    )
    raw_json = {
        "source": "automatic_sensor",
        "sensor_id": sensor_id,
        "level_mm": level_mm,
        "category": "overflow",
        "priority": "high",
    }
    cur.execute(
        """
        INSERT INTO reports (
            user_id, username, text, lang, lat, lon, photo_file_id, phash, photo_paths,
            address_line, district, source_type, auto_sensor_id,
            ai_category, ai_priority, ai_summary, ai_recommended_action,
            ai_confidence, ai_duplicate_hint, ai_status, ai_error, ai_raw_json, ai_processed_at,
            created_at, cluster_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            0,
            f"sensor:{sensor_id}",
            auto_text,
            "ru",
            AUTO_SENSOR_LAT,
            AUTO_SENSOR_LON,
            None,
            None,
            None,
            AUTO_SENSOR_ADDRESS,
            AUTO_SENSOR_DISTRICT,
            "automatic",
            sensor_id,
            "overflow",
            "high",
            auto_summary,
            auto_action,
            1.0,
            0 if new_cluster else 1,
            "auto",
            None,
            json.dumps(raw_json, ensure_ascii=False),
            now_utc.isoformat(),
            now_utc.isoformat(),
            cluster_id,
        ),
    )
    report_id = int(cur.lastrowid)

    if new_cluster:
        cur.execute("UPDATE clusters SET reports_count=1 WHERE id=?", (cluster_id,))

    conn.commit()
    conn.close()
    return {
        "cluster_id": cluster_id,
        "report_id": report_id,
        "new_cluster": new_cluster,
        "address_line": AUTO_SENSOR_ADDRESS,
        "district": AUTO_SENSOR_DISTRICT,
        "lat": AUTO_SENSOR_LAT,
        "lon": AUTO_SENSOR_LON,
    }


def _load_report_ai_context(report_id: int) -> dict | None:
    conn = db()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT
            r.id,
            r.text,
            r.lat,
            r.lon,
            r.created_at,
            r.photo_paths,
            r.address_line,
            r.district,
            c.id as cluster_id,
            c.reports_count,
            c.status
        FROM reports r
        JOIN clusters c ON c.id = r.cluster_id
        WHERE r.id=?
        """,
        (report_id,),
    )
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def _store_report_ai_analysis(report_id: int, analysis: dict) -> None:
    conn = db()
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE reports
        SET
            ai_category=?,
            ai_priority=?,
            ai_summary=?,
            ai_recommended_action=?,
            ai_confidence=?,
            ai_duplicate_hint=?,
            ai_status=?,
            ai_error=?,
            ai_raw_json=?,
            ai_processed_at=?
        WHERE id=?
        """,
        (
            analysis.get("category"),
            analysis.get("priority"),
            analysis.get("summary"),
            analysis.get("recommended_action"),
            float(analysis.get("confidence") or 0.0),
            1 if analysis.get("duplicate_hint") else 0,
            "done",
            None,
            json.dumps(analysis, ensure_ascii=False),
            datetime.utcnow().isoformat(),
            report_id,
        ),
    )
    conn.commit()
    conn.close()
    log.info(
        "AI analysis stored for report #%s: source=%s category=%s priority=%s",
        report_id,
        analysis.get("source", "unknown"),
        analysis.get("category"),
        analysis.get("priority"),
    )


def _mark_report_ai_error(report_id: int, error_text: str) -> None:
    conn = db()
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE reports
        SET ai_status=?, ai_error=?, ai_processed_at=?
        WHERE id=?
        """,
        ("error", error_text[:500], datetime.utcnow().isoformat(), report_id),
    )
    conn.commit()
    conn.close()


def _moderate_submission_sync(
    text: str,
    lat: float,
    lon: float,
    photo_path: str | None,
    address_line: str | None,
    district: str | None,
) -> dict:
    return gemini_moderate_submission(
        text=text,
        lat=float(lat or 0.0),
        lon=float(lon or 0.0),
        created_at=datetime.utcnow().isoformat(),
        photo_path=photo_path,
        address_line=address_line,
        district=district,
    )


def _cleanup_user_submission_context(context: ContextTypes.DEFAULT_TYPE) -> None:
    tmp_path = context.user_data.pop("tmp_photo_path", None)
    if tmp_path:
        try:
            Path(tmp_path).unlink(missing_ok=True)
        except Exception:
            pass
    for k in ("lat", "lon", "photo_file_id", "phash", "photo_paths", "flow_active"):
        context.user_data.pop(k, None)


def _analyze_report_sync(report_id: int) -> dict:
    context_data = _load_report_ai_context(report_id)
    if not context_data:
        raise RuntimeError(f"Report #{report_id} not found for AI analysis")

    photo_rel = None
    try:
        photo_paths = json.loads(context_data.get("photo_paths") or "[]")
        if isinstance(photo_paths, list) and photo_paths:
            photo_rel = str(photo_paths[0])
    except Exception:
        photo_rel = None

    photo_abs = _report_abs_path_from_rel(photo_rel)
    analysis = gemini_analyze_report(
        text=context_data.get("text") or "",
        lat=float(context_data.get("lat") or 0.0),
        lon=float(context_data.get("lon") or 0.0),
        created_at=context_data.get("created_at") or "",
        cluster_reports_count=int(context_data.get("reports_count") or 1),
        cluster_status=context_data.get("status") or "open",
        photo_path=str(photo_abs) if photo_abs else None,
        address_line=context_data.get("address_line") or "",
        district=context_data.get("district") or "",
    )
    _store_report_ai_analysis(report_id, analysis)
    return analysis


async def _post_report_ai_summary(context: ContextTypes.DEFAULT_TYPE, report_id: int, cluster_id: int, analysis: dict) -> None:
    priority = str(analysis.get("priority") or "medium")
    text = (
        f"🤖 AI-разбор обращения\n"
        f"Инцидент #{cluster_id}, репорт #{report_id}\n"
        f"Категория: {analysis.get('category') or 'other'}\n"
        f"Приоритет: {priority}\n"
        f"Сводка: {analysis.get('summary') or '—'}\n"
        f"Рекомендация: {analysis.get('recommended_action') or '—'}"
    )

    if priority not in {"high", "critical"}:
        return

    for admin_id in ADMIN_CHAT_IDS:
        with suppress(Exception):
            await context.bot.send_message(chat_id=admin_id, text=text)


async def _run_report_ai_pipeline(context: ContextTypes.DEFAULT_TYPE, report_id: int, cluster_id: int) -> None:
    try:
        analysis = await asyncio.to_thread(_analyze_report_sync, report_id)
        await _post_report_ai_summary(context, report_id, cluster_id, analysis)
    except Exception as e:
        log.error(f"AI analysis failed for report #{report_id}: {e}")
        await asyncio.to_thread(_mark_report_ai_error, report_id, str(e))

# -------------------- ДИАЛОГ: /start -> location -> photo -> text --------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["flow_active"] = True
    kb = ReplyKeyboardMarkup(
        [[KeyboardButton("📍 Отправить геолокацию", request_location=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    await update.message.reply_text(
        "Сәлем! / Здравствуйте!\n\n"
        "Это ARYK.AI. Я принимаю сообщения о засорах арыков и ливнёвых решёток.\n\n"
        "Как это работает:\n"
        "1. Отправьте геолокацию кнопкой ниже.\n"
        "2. Пришлите фото участка или пропустите шаг.\n"
        "3. Коротко опишите проблему.\n\n"
        "Если захотите остановить ввод, используйте /cancel.",
        reply_markup=kb,
    )
    return ASK_LOCATION

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    _cleanup_user_submission_context(context)

    await update.message.reply_text(
        "Ввод остановлен. Когда будете готовы, снова нажмите /start.",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ConversationHandler.END

async def got_location(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message and update.message.location:
        context.user_data["lat"] = update.message.location.latitude
        context.user_data["lon"] = update.message.location.longitude
        await update.message.reply_text(
            "Геопозиция получена.\n\nТеперь отправьте фото участка, чтобы диспетчеру было проще оценить ситуацию. Если фото нет, нажмите «Пропустить фото».",
            reply_markup=ReplyKeyboardMarkup([["Пропустить фото"]], resize_keyboard=True, one_time_keyboard=True),
        )
        return ASK_PHOTO
    await update.message.reply_text("Не удалось получить геолокацию. Попробуйте ещё раз кнопкой ниже.")
    return ASK_LOCATION

async def got_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Пользователь нажал "пропустить"
    if update.message and update.message.text and update.message.text.lower().startswith("пропустить"):
        tmp_path = context.user_data.pop("tmp_photo_path", None)
        if tmp_path:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except Exception:
                pass
        context.user_data["photo_file_id"] = None
        context.user_data["phash"] = None
        context.user_data["photo_paths"] = None
        await update.message.reply_text(
            "Хорошо, продолжаем без фото.\n\nОпишите проблему в 1-2 предложениях: что случилось и что видно на месте.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return ASK_TEXT

    # Пользователь прислал фото
    if update.message and update.message.photo:
        photo = update.message.photo[-1]  # самое большое
        file_id = photo.file_id
        context.user_data["photo_file_id"] = file_id

        try:
            tmp_path = await download_photo_to_tmp(context.bot, file_id, update.effective_user.id)
            context.user_data["tmp_photo_path"] = str(tmp_path)
            ph = compute_phash_from_file(tmp_path)
            context.user_data["phash"] = ph or None
        except Exception as e:
            log.warning(f"Photo download failed: {e}")
            context.user_data["tmp_photo_path"] = None
            context.user_data["phash"] = None

        await update.message.reply_text(
            "Фото принято.\n\nТеперь коротко опишите проблему: например, вода не уходит, мусор перекрыл поток или решётка забита.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return ASK_TEXT

    await update.message.reply_text("Не вижу фото. Пришлите изображение участка или нажмите «Пропустить фото».")
    return ASK_PHOTO

async def got_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = normalize_text(update.message.text or "")
    if not user_text:
        await update.message.reply_text("Нужно короткое описание проблемы. Достаточно 1-2 предложений.")
        return ASK_TEXT

    try:
        lang = detect(user_text)
    except Exception:
        lang = guess_lang(user_text)

    lat = context.user_data.get("lat")
    lon = context.user_data.get("lon")
    photo_file_id = context.user_data.get("photo_file_id")
    phash = context.user_data.get("phash")
    tmp_photo_path = context.user_data.get("tmp_photo_path")

    if lat is None or lon is None:
        await update.message.reply_text("Не вижу координаты. Запустите /start ещё раз и отправьте геолокацию кнопкой.")
        return ConversationHandler.END

    location_info = await asyncio.to_thread(_resolve_address_sync, lat, lon)
    report_address_line = location_info.get("address_line") or "Адрес уточняется"
    report_district = location_info.get("district") or infer_district(lat, lon)

    await update.message.reply_text(
        "Обрабатываю заявку и проверяю описание с фото через AI. Это может занять несколько секунд..."
    )

    moderation = await asyncio.to_thread(
        _moderate_submission_sync,
        user_text,
        lat,
        lon,
        str(tmp_photo_path) if tmp_photo_path else None,
        report_address_line,
        report_district,
    )
    if not moderation.get("allowed", True):
        log.info(
            "Submission rejected by moderation: user_id=%s source=%s reason=%s",
            update.effective_user.id if update.effective_user else None,
            moderation.get("source", "unknown"),
            moderation.get("reason_code", "unknown"),
        )
        _cleanup_user_submission_context(context)
        await update.message.reply_text(
            (
                moderation.get("user_message")
                or "Заявка не прошла предварительную проверку и не была зарегистрирована."
            )
            + "\n\nЗаявка не зарегистрирована. Если хотите, отправьте новое корректное обращение через /start.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return ConversationHandler.END

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Храним в UTC (naive), показываем по Астане
    now_utc = datetime.utcnow()
    time_window = now_utc - timedelta(hours=6)

    ensure_source_columns(conn)
    chosen_cluster = _find_recent_cluster(
        cur,
        lat=lat,
        lon=lon,
        radius_m=120,
        since_dt=time_window,
    )

    district = report_district

    if chosen_cluster is None:
        cur.execute(
            "INSERT INTO clusters (centroid_lat, centroid_lon, first_report_at, last_report_at, district, address_line, source_type, status, reports_count) "
            "VALUES (?, ?, ?, ?, ?, ?, 'manual', 'open', 0)",
            (lat, lon, now_utc.isoformat(), now_utc.isoformat(), district, report_address_line),
        )
        cluster_id = cur.lastrowid
        new_cluster = True
        cluster_address_line = report_address_line
        cluster_district = district
    else:
        cluster_id = chosen_cluster["id"]
        new_lat = (chosen_cluster["centroid_lat"] * chosen_cluster["reports_count"] + lat) / (chosen_cluster["reports_count"] + 1)
        new_lon = (chosen_cluster["centroid_lon"] * chosen_cluster["reports_count"] + lon) / (chosen_cluster["reports_count"] + 1)
        cluster_location = await asyncio.to_thread(_resolve_address_sync, new_lat, new_lon)
        cluster_address_line = cluster_location.get("address_line") or chosen_cluster["address_line"] or report_address_line
        cluster_district = cluster_location.get("district") or chosen_cluster["district"] or district
        cluster_source_type = chosen_cluster["source_type"] or "manual"
        cur.execute(
            "UPDATE clusters SET centroid_lat=?, centroid_lon=?, last_report_at=?, reports_count=reports_count+1, address_line=?, district=?, source_type=? WHERE id=?",
            (new_lat, new_lon, now_utc.isoformat(), cluster_address_line, cluster_district, cluster_source_type, cluster_id),
        )
        new_cluster = False

    cur.execute(
        "INSERT INTO reports (user_id, username, text, lang, lat, lon, photo_file_id, phash, photo_paths, address_line, district, source_type, ai_status, created_at, cluster_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            update.effective_user.id,
            update.effective_user.username or "",
            user_text,
            lang,
            lat,
            lon,
            photo_file_id,
            phash,
            None,
            report_address_line,
            report_district,
            "manual",
            "pending",
            now_utc.isoformat(),
            cluster_id,
        ),
    )
    report_id = cur.lastrowid
    # Если есть скачанное фото во временной папке — переносим в reports/ и записываем путь в БД
    photo_paths = None
    if tmp_photo_path:
        try:
            ensure_media_dirs()
            src = Path(tmp_photo_path)
            if src.exists():
                ext = src.suffix or ".jpg"
                dst_name = f"{report_id}{ext}"
                dst = MEDIA_DIR / "reports" / dst_name
                shutil.move(str(src), str(dst))
                rel = _report_rel_path(dst_name)
                photo_paths = json.dumps([rel], ensure_ascii=False)
                cur.execute("UPDATE reports SET photo_paths=? WHERE id=?", (photo_paths, report_id))
        except Exception as e:
            log.warning(f"Saving photo to disk failed: {e}")

    if new_cluster:
        cur.execute("UPDATE clusters SET reports_count=1 WHERE id=?", (cluster_id,))

    conn.commit()
    conn.close()

    # Уведомляем админов
    ts_local = _now_astana_str()
    cl_url = make_2gis_url(lat, lon)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🗺 Открыть в 2GIS", url=cl_url)]])

    caption = (
        f"🚨 Новый сигнал в ARYK.AI\n"
        f"Инцидент: #{cluster_id} ({'новый' if new_cluster else 'добавлен к существующему'})\n"
        f"Время: {ts_local}\n"
        f"Адрес: {report_address_line}\n"
        f"Район: {report_district or 'не определён'}\n"
        f"Описание: {user_text}\n"
        f"Источник: Telegram-бот"
    )

    for admin_id in ADMIN_CHAT_IDS:
        try:
            if photo_file_id:
                await context.bot.send_photo(chat_id=admin_id, photo=photo_file_id, caption=caption, reply_markup=kb)
            else:
                await context.bot.send_message(chat_id=admin_id, text=caption, reply_markup=kb)
        except Exception as e:
            log.error(f"Admin notify failed for {admin_id}: {e}")

    await update.message.reply_text(
        f"Сообщение принято.\n\n"
        f"Ваш репорт сохранён как инцидент #{cluster_id}.\n"
        f"Адрес: {report_address_line}\n"
        f"Район: {report_district or 'не определён'}.\n"
        f"Ответственные уже получили уведомление. Когда статус изменится, я сообщу вам здесь."
    )

    _cleanup_user_submission_context(context)

    context.application.create_task(_run_report_ai_pipeline(context, report_id, cluster_id))

    return ConversationHandler.END

# -------------------- СЕНСОРЫ (Serial) --------------------
async def _send_level_alert(bot, sensor_id: str, level_mm: float, incident_info: dict | None = None):
    ts_local = _now_astana_str()
    text = (
        f"⚠️ Тревога по уровню воды\n"
        f"Сенсор: {sensor_id}\n"
        f"Факт: {level_mm:.1f} мм\n"
        f"Порог: > {LEVEL_HIGH_MM} мм\n"
        f"Время: {ts_local}"
    )
    if incident_info:
        text += (
            f"\nИнцидент #{incident_info.get('cluster_id')} зарегистрирован автоматически"
            f"\nАдрес: {incident_info.get('address_line')}"
            f"\nРайон: {incident_info.get('district')}"
            f"\nСсылка: {make_2gis_url(incident_info.get('lat'), incident_info.get('lon'))}"
        )
    for admin_id in ADMIN_CHAT_IDS:
        try:
            await bot.send_message(chat_id=admin_id, text=text)
        except Exception as e:
            log.error(f"Sensor alert send failed: {e}")

def _serial_worker(app):
    if not SERIAL_PORT:
        log.info("SERIAL_PORT not set; serial worker disabled.")
        return
    try:
        ser = serial.Serial(SERIAL_PORT, SERIAL_BAUD, timeout=1)
        log.info(f"Serial connected: {SERIAL_PORT} @ {SERIAL_BAUD}")
    except Exception as e:
        log.error(f"Serial open failed: {e}")
        return

    buf = b""
    while True:
        try:
            chunk = ser.read(128)
            if chunk:
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    s = line.decode("utf-8", errors="ignore").strip()
                    if not s:
                        continue

                    sensor_id = "default"
                    level_mm = None

                    # Пытаемся разобрать JSON
                    try:
                        obj = json.loads(s)
                        sensor_id = str(obj.get("sensor", "default"))
                        level_mm = float(obj.get("level_mm"))
                    except Exception:
                        # fallback: просто число
                        try:
                            level_mm = float(s)
                        except Exception:
                            level_mm = None

                    if level_mm is None:
                        continue

                    state = _alert_state.get(sensor_id, "low")
                    if state != "high" and level_mm >= LEVEL_HIGH_MM:
                        _alert_state[sensor_id] = "high"
                        incident_info = None
                        try:
                            incident_info = _register_sensor_incident(sensor_id, level_mm)
                            log.info(
                                "Automatic sensor incident registered: sensor=%s cluster=%s report=%s",
                                sensor_id,
                                incident_info.get("cluster_id"),
                                incident_info.get("report_id"),
                            )
                        except Exception as e:
                            log.error(f"Automatic sensor incident registration failed: {e}")

                        global APP_LOOP
                        loop = APP_LOOP
                        if loop is None:
                            log.error("APP_LOOP is None; bot loop not ready yet. Alert skipped.")
                        else:
                            fut = asyncio.run_coroutine_threadsafe(
                                _send_level_alert(app.bot, sensor_id, level_mm, incident_info),
                                loop
                            )

                            def _done(f):
                                try:
                                    f.result()
                                except Exception as e:
                                    log.error(f"Sensor alert task failed: {e}")

                            fut.add_done_callback(_done)

                    elif state == "high" and level_mm <= LEVEL_LOW_MM:
                        _alert_state[sensor_id] = "low"


        except Exception as e:
            log.error(f"Serial worker error: {e}")
            time.sleep(1)

# -------------------- АДМИН-КОМАНДЫ --------------------
async def myid(update, context):
    user = update.effective_user
    chat = update.effective_chat

    user_id = user.id if user else None
    chat_id = chat.id if chat else None
    chat_type = chat.type if chat else None
    chat_title = getattr(chat, "title", None)

    text = (
        f"👤 user_id: {user_id}\n"
        f"💬 chat_id: {chat_id}\n"
        f"🏷 chat_type: {chat_type}\n"
    )
    if chat_title:
        text += f"📛 chat_title: {chat_title}\n"

    await update.message.reply_text(text)


async def clusters_today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    days = 1
    if context.args and context.args[0].isdigit():
        days = int(context.args[0])

    since = datetime.utcnow() - timedelta(days=days)

    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM clusters WHERE last_report_at >= ? ORDER BY last_report_at DESC", (since.isoformat(),))
    rows = cur.fetchall()
    conn.close()

    if not rows:
        await update.message.reply_text("За выбранный период активность по инцидентам не найдена.")
        return

    lines = [f"Сводка по инцидентам за последние {days} дн.:"]
    for r in rows[:50]:
        lines.append(
            f"#{r['id']} — {status_human(r['status'])} — {r['address_line'] or 'адрес уточняется'}"
            f"{' — ' + r['district'] if r['district'] else ''} — репортов: {r['reports_count']} — "
            f"посл.: {_iso_utc_to_astana_str(r['last_report_at'])}"
        )
    await update.message.reply_text("\n".join(lines))

async def cluster_detail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Использование: /cluster <id>")
        return
    try:
        cid = int(context.args[0])
    except Exception:
        await update.message.reply_text("ID должен быть числом.")
        return

    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM clusters WHERE id=?", (cid,))
    cl = cur.fetchone()
    if not cl:
        conn.close()
        await update.message.reply_text("Инцидент с таким ID не найден.")
        return

    cur.execute("SELECT * FROM reports WHERE cluster_id=? ORDER BY created_at DESC LIMIT 5", (cid,))
    reps = cur.fetchall()
    conn.close()

    text_lines = [
        f"Карточка инцидента #{cl['id']}",
        f"Статус: {status_human(cl['status'])}",
        f"Репортов: {cl['reports_count']}",
        f"Создан: {_iso_utc_to_astana_str(cl['first_report_at'])}",
        f"Обновлён: {_iso_utc_to_astana_str(cl['last_report_at'])}",
        f"Адрес: {cl['address_line'] or 'адрес уточняется'}",
        f"Район: {cl['district'] or 'не определён'}",
        "",
        "Последние репорты:"
    ]
    for r in reps:
        text_lines.append(f"- {_iso_utc_to_astana_str(r['created_at'])}: {r['text'][:120]}")
    await update.message.reply_text("\n".join(text_lines))

async def set_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if len(context.args) < 2:
        await update.message.reply_text("Использование: /status <cluster_id> <open|in_progress|resolved>")
        return
    try:
        cid = int(context.args[0])
    except Exception:
        await update.message.reply_text("cluster_id должен быть числом.")
        return
    new_status = context.args[1].strip().lower()
    if new_status not in ("open", "in_progress", "resolved"):
        await update.message.reply_text("Статус должен быть open / in_progress / resolved")
        return

    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM clusters WHERE id=?", (cid,))
    cl = cur.fetchone()
    if not cl:
        conn.close()
        await update.message.reply_text("Инцидент не найден.")
        return

    cur.execute("UPDATE clusters SET status=? WHERE id=?", (new_status, cid))
    conn.commit()

    # уведомляем всех пользователей, кто отправлял репорты
    cur.execute("SELECT DISTINCT user_id FROM reports WHERE cluster_id=?", (cid,))
    user_ids = [r[0] for r in cur.fetchall()]
    conn.close()

    for uid in user_ids:
        try:
            await context.bot.send_message(
                chat_id=uid,
                text=f"Обновление по вашему обращению: инцидент #{cid} теперь имеет статус {status_human(new_status)}."
            )
        except Exception:
            pass

    await update.message.reply_text(f"Статус обновлён: инцидент #{cid} -> {status_human(new_status)}")

async def del_cluster(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Использование: /delcluster <id>")
        return
    try:
        cid = int(context.args[0])
    except Exception:
        await update.message.reply_text("ID должен быть числом.")
        return

    conn = db()
    cur = conn.cursor()
    cur.execute("DELETE FROM reports WHERE cluster_id=?", (cid,))
    cur.execute("DELETE FROM clusters WHERE id=?", (cid,))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"Инцидент #{cid} удалён.")

# -------------------- VRP / БРИГАДЫ --------------------
async def addcrew(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if len(context.args) < 3:
        await update.message.reply_text("Использование: /addcrew <name> <lat> <lon>")
        return
    name = context.args[0]
    try:
        lat = float(context.args[1])
        lon = float(context.args[2])
    except Exception:
        await update.message.reply_text("lat/lon должны быть числами.")
        return

    conn = db()
    cur = conn.cursor()
    cur.execute("INSERT INTO crews (name, depot_lat, depot_lon) VALUES (?, ?, ?)", (name, lat, lon))
    conn.commit()
    crew_id = cur.lastrowid
    conn.close()
    await update.message.reply_text(f"Бригада добавлена: #{crew_id} — {name}")

async def setdepot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if len(context.args) < 3:
        await update.message.reply_text("Использование: /setdepot <crew_id> <lat> <lon>")
        return
    try:
        crew_id = int(context.args[0])
        lat = float(context.args[1])
        lon = float(context.args[2])
    except Exception:
        await update.message.reply_text("crew_id — число, lat/lon — числа.")
        return

    conn = db()
    cur = conn.cursor()
    cur.execute("UPDATE crews SET depot_lat=?, depot_lon=? WHERE id=?", (lat, lon, crew_id))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"Депо для бригады #{crew_id} обновлено.")

async def crews_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT id, name, depot_lat, depot_lon FROM crews ORDER BY id ASC")
    rows = cur.fetchall()
    conn.close()

    if not rows:
        await update.message.reply_text("Бригад пока нет. Добавьте первую через /addcrew <name> <lat> <lon>.")
        return

    lines = ["Список бригад ARYK.AI:"]
    for r in rows:
        lines.append(f"#{r['id']} — {r['name']} — депо: {r['depot_lat']:.6f}, {r['depot_lon']:.6f}")
    await update.message.reply_text("\n".join(lines))

async def delcrew(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Использование: /delcrew <crew_id>")
        return
    try:
        crew_id = int(context.args[0])
    except Exception:
        await update.message.reply_text("crew_id должен быть числом.")
        return

    conn = db()
    cur = conn.cursor()

    cur.execute("SELECT id, name FROM crews WHERE id=?", (crew_id,))
    crew = cur.fetchone()
    if not crew:
        conn.close()
        await update.message.reply_text("Бригада не найдена.")
        return

    # Сначала удаляем маршруты, затем бригаду
    cur.execute("DELETE FROM crew_routes WHERE crew_id=?", (crew_id,))
    cur.execute("DELETE FROM crews WHERE id=?", (crew_id,))
    conn.commit()
    conn.close()

    await update.message.reply_text(f"Бригада удалена: #{crew_id} — {crew['name']}")



async def planroutes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    hours = 24
    service_min = 10
    if len(context.args) >= 1:
        try:
            hours = int(context.args[0])
        except Exception:
            pass
    if len(context.args) >= 2:
        try:
            service_min = int(context.args[1])
        except Exception:
            pass

    try:
        res = plan_routes(
            DB_PATH,
            osrm_url=OSRM_URL,
            planning_hours=hours,
            service_min=service_min,
            max_age_hours=hours,   # <-- твой вариант 1: окно по давности = первому аргументу
        )

        # Подтянем имена бригад, чтобы сообщение было человеко-понятным
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("SELECT id, name FROM crews")
        crew_names = {int(r[0]): (r[1] or f"Crew {r[0]}") for r in cur.fetchall()}
        conn.close()

        total = sum(len(v) for v in (res or {}).values())
        lines = [
            "✅ Маршруты построены",
            f"🕒 Окно инцидентов: последние {hours} ч",
            f"🧰 Время на инцидент: {service_min} мин",
            f"📌 Назначено инцидентов: {total}",
            "",
            "Распределение по бригадам:",
        ]

        if not res:
            lines.append("— нет данных для маршрутизации.")
        else:
            for crew_id in sorted(res.keys(), key=lambda x: int(x)):
                cid_list = res[crew_id] or []
                name = crew_names.get(int(crew_id), f"Crew {crew_id}")

                if cid_list:
                    shown = ", ".join(f"#{cid}" for cid in cid_list[:15])
                    tail = f" …(+{len(cid_list)-15})" if len(cid_list) > 15 else ""
                    lines.append(f"• #{crew_id} ({name}): {len(cid_list)} — {shown}{tail}")
                else:
                    lines.append(f"• #{crew_id} ({name}): 0")

        lines += [
            "",
            "ℹ️ Подробный маршрут: /route <crew_id>",
            "🗺 Веб-панель: http://localhost:8000/",
        ]

        await update.message.reply_text("\n".join(lines))

    except Exception as e:
        await update.message.reply_text(f"Ошибка планирования: {e}")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id

    user_help = (
        "🤖 ARYK.AI — справка\n\n"
        "Пользовательские команды:\n"
        "• /start — отправить обращение (гео -> фото -> описание)\n"
        "• /cancel — остановить текущий ввод\n"
        "• /myid — показать ваш user_id и chat_id\n"
    )

    admin_help = (
        "\n👮 Админ-команды:\n"
        "Инциденты:\n"
        "• /clusters_today [days] — список инцидентов за период\n"
        "• /cluster <id> — карточка инцидента и последние репорты\n"
        "• /status <cluster_id> <open|in_progress|resolved> — сменить статус инцидента\n"
        "• /delcluster <id> — удалить инцидент и его репорты\n\n"
        "Бригады и маршруты:\n"
        "• /addcrew <name> <lat> <lon> — добавить бригаду и депо\n"
        "• /setdepot <crew_id> <lat> <lon> — изменить депо\n"
        "• /crews — список существующих бригад\n"
        "• /delcrew <crew_id> — удалить бригаду (и её маршруты)\n"
        "• /plan_routes [hours] [service_min] — построить маршруты\n"
        "• /route <crew_id> — показать последний маршрут бригады\n"
        "• /ai_report [days] — сформировать AI-отчёт в Markdown\n"
        "• /predict_risks [days] — пересчитать прогноз рисков\n"
    )

    if is_admin(uid):
        await update.message.reply_text(user_help + admin_help)
    else:
        await update.message.reply_text(user_help + "\n(Админ-команды доступны только администраторам.)")


async def showroute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Использование: /route <crew_id>")
        return
    try:
        crew_id = int(context.args[0])
    except Exception:
        await update.message.reply_text("crew_id должен быть числом.")
        return

    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM crews WHERE id=?", (crew_id,))
    crew = cur.fetchone()
    if not crew:
        conn.close()
        await update.message.reply_text("Бригада не найдена.")
        return

    cur.execute("SELECT planned_at FROM crew_routes WHERE crew_id=? ORDER BY planned_at DESC LIMIT 1", (crew_id,))
    latest = cur.fetchone()
    if not latest:
        conn.close()
        await update.message.reply_text("Маршрут не найден. Сначала запустите /plan_routes")
        return

    planned_at = latest["planned_at"]
    cur.execute(
        "SELECT * FROM crew_routes WHERE crew_id=? AND planned_at=? ORDER BY seq ASC",
        (crew_id, planned_at)
    )
    routes = cur.fetchall()

    if not routes:
        conn.close()
        await update.message.reply_text("Маршрут не найден. Сначала запустите /plan_routes")
        return

    lines = [
        f"Маршрут для бригады #{crew_id} ({crew['name']})",
        f"План: {_iso_utc_to_astana_str(planned_at)}",
        f"Депо: {crew['depot_lat']:.6f}, {crew['depot_lon']:.6f}",
        ""
    ]
    for idx, r in enumerate(routes, start=1):
        cur.execute("SELECT centroid_lat, centroid_lon, address_line, district FROM clusters WHERE id=?", (r["cluster_id"],))
        cl = cur.fetchone()
        link = make_2gis_url(cl["centroid_lat"], cl["centroid_lon"]) if cl else make_2gis_url(crew["depot_lat"], crew["depot_lon"])
        address_text = (
            f"{cl['address_line'] or 'адрес уточняется'}"
            f"{' — ' + cl['district'] if cl and cl['district'] else ''}"
            if cl
            else "адрес уточняется"
        )
        lines.append(
            f"{idx}. Инцидент #{r['cluster_id']} — {address_text} — ETA: {_iso_utc_to_astana_str(r['eta_start'])} — {link}"
        )
    conn.close()
    await update.message.reply_text("\n".join(lines))


async def ai_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    days = 7
    if context.args:
        try:
            days = max(1, min(int(context.args[0]), 365))
        except Exception:
            pass

    period_to = datetime.utcnow()
    period_from = period_to - timedelta(days=days)

    await update.message.reply_text("Генерирую AI-отчёт по обращениям. Это может занять несколько секунд.")

    try:
        result = await asyncio.to_thread(
            generate_report_export,
            db_path=DB_PATH,
            export_dir=EXPORTS_DIR / "reports",
            period_from=period_from.isoformat(),
            period_to=period_to.isoformat(),
        )
    except Exception as e:
        await update.message.reply_text(f"Не удалось сформировать отчёт: {e}")
        return

    caption = (
        f"AI-отчёт готов.\n"
        f"Период: {period_from.strftime('%Y-%m-%d')} — {period_to.strftime('%Y-%m-%d')}\n"
        f"Источник: {result.get('source', 'fallback')}\n"
        f"Кратко: {result.get('summary') or 'сводка сформирована'}"
    )
    try:
        with open(result["file_path"], "rb") as fh:
            await update.message.reply_document(
                document=fh,
                filename=result.get("filename") or Path(result["file_path"]).name,
                caption=caption,
            )
    except Exception as e:
        await update.message.reply_text(f"Отчёт создан, но отправить файл не получилось: {e}")


async def predict_risks_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    days = 10
    if context.args:
        try:
            days = max(3, min(int(context.args[0]), 16))
        except Exception:
            pass

    await update.message.reply_text("Пересчитываю прогноз рисков по погоде и истории обращений.")

    try:
        predictions = await asyncio.to_thread(rebuild_predictions, DB_PATH, days)
    except Exception as e:
        await update.message.reply_text(f"Не удалось пересчитать прогноз: {e}")
        return

    if not predictions:
        await update.message.reply_text("Прогноз пока пуст: не хватает активных участков или погодных данных.")
        return

    lines = [f"Предиктивный прогноз обновлён. Горизонт: {days} дн.", ""]
    risky_sections = []
    for day in predictions:
        for section in day.get("sections") or []:
            risky_sections.append((day.get("date"), section))
    for risk_date, item in risky_sections[:5]:
        lines.append(
            f"• {item.get('address_line') or ('Участок #' + str(item.get('source_cluster_id')))}"
            f"{' | ' + item.get('district') if item.get('district') else ''} | "
            f"{item.get('risk_level')} | {risk_date} | score {item.get('risk_score')}"
        )
    if not risky_sections:
        lines.append("• Существенных проблемных участков по текущему прогнозу не ожидается.")
    lines.append("")
    lines.append("Подробности доступны в веб-платформе ARYK.AI.")
    await update.message.reply_text("\n".join(lines))

# -------------------- СБОРКА ПРИЛОЖЕНИЯ --------------------
def build_app():
    init_db()
    ensure_media_dirs()
    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .post_init(_post_init)
        .build()
    )


    # Диалоговый сценарий
    conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            ASK_LOCATION: [MessageHandler(filters.LOCATION, got_location)],
            ASK_PHOTO: [
                MessageHandler(filters.PHOTO, got_photo),
                MessageHandler(filters.TEXT & ~filters.COMMAND, got_photo),
            ],
            ASK_TEXT: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_text)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )
    app.add_handler(conv)

    # Админ-команды
    app.add_handler(CommandHandler("myid", myid))
    app.add_handler(CommandHandler("clusters_today", clusters_today))
    app.add_handler(CommandHandler("cluster", cluster_detail))
    app.add_handler(CommandHandler("status", set_status))
    app.add_handler(CommandHandler("delcluster", del_cluster))
    app.add_handler(CommandHandler("help", help_cmd))

    # VRP-команды
    app.add_handler(CommandHandler("addcrew", addcrew))
    app.add_handler(CommandHandler("setdepot", setdepot))
    app.add_handler(CommandHandler("plan_routes", planroutes))
    app.add_handler(CommandHandler("route", showroute))
    app.add_handler(CommandHandler("delcrew", delcrew))
    app.add_handler(CommandHandler("crews", crews_list))
    app.add_handler(CommandHandler("ai_report", ai_report))
    app.add_handler(CommandHandler("predict_risks", predict_risks_cmd))


    return app


async def _post_init(app):
    global APP_LOOP, SERIAL_THREAD_STARTED
    APP_LOOP = asyncio.get_running_loop()

    if SERIAL_THREAD_STARTED:
        log.warning("Serial worker already started; skipping.")
        return

    SERIAL_THREAD_STARTED = True
    threading.Thread(target=_serial_worker, args=(app,), daemon=True).start()
    log.info("Serial worker started.")


# -------------------- ЗАПУСК --------------------
def run_polling():
    app = build_app()

    app.run_polling(drop_pending_updates=True)

def run_webhook():
    if not WEBHOOK_URL:
        raise SystemExit("WEBHOOK_URL is required in webhook mode")

    app = build_app()

    app.run_webhook(
        listen=WEBHOOK_LISTEN,
        port=WEBHOOK_PORT,
        webhook_url=WEBHOOK_URL,
        drop_pending_updates=True,
    )

if __name__ == "__main__":
    if not BOT_TOKEN or BOT_TOKEN.endswith("REPLACE_ME"):
        raise SystemExit("Please set BOT_TOKEN in .env")

    if MODE == "webhook":
        run_webhook()
    else:
        run_polling()
