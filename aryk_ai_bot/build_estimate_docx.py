# -*- coding: utf-8 -*-
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape
import re


BASE_DIR = Path(__file__).resolve().parent
OUT_ASCII = BASE_DIR / "ARYK_AI_estimate_one_brigade_2026.docx"
OUT_RU = BASE_DIR / "Смета_ARYK_AI_1_бригада_2026.docx"

USD_TO_KZT = Decimal("490")
VAT_2026 = Decimal("1.16")


def money(value: Decimal | int | float) -> str:
    rounded = Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return f"{int(rounded):,}".replace(",", " ") + " ₸"


def tenge(value: Decimal | int | float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


controller_unit = tenge(Decimal("42.99") * USD_TO_KZT)
sensor_unit = tenge(Decimal("15.90") * USD_TO_KZT)
import_reserve_unit = tenge((controller_unit + sensor_unit) * Decimal("0.15"))
panel_unit = Decimal("16931")
battery_unit = Decimal("20900")
charge_controller_unit = Decimal("6000")
dcdc_unit = Decimal("6250")
enclosure_unit = Decimal("30140")
mount_kit_unit = Decimal("12000")

sensor_rows = [
    (
        "Телеметрический контроллер",
        "Waveshare ESP32-S3 A7670E 4G Development Board",
        10,
        controller_unit,
        "ESP32-S3 + LTE Cat-1/2G + GNSS, базовый узел передачи данных",
    ),
    (
        "Ультразвуковой датчик уровня",
        "DFRobot A02YYUW (IP67, UART, 3-450 см)",
        10,
        sensor_unit,
        "Контроль уровня воды в лотке/арыке",
    ),
    (
        "Логистика и импортный резерв",
        "15% к импортным электронным компонентам",
        10,
        import_reserve_unit,
        "Доставка, колебание курса, мелкая таможенная нагрузка",
    ),
    ("Солнечная панель", "SVC M-50, 50 Вт, 12 В", 10, panel_unit, "Автономное питание поста"),
    ("Аккумулятор", "SVC GL1218/S, 18Ah/12V", 10, battery_unit, "Ночной и аварийный резерв"),
    ("Контроллер заряда", "PWM/MPPT 10A 12/24V", 10, charge_controller_unit, "Заряд АКБ от панели"),
    ("Преобразователь питания", "DC-DC 12/24V -> 5V 12A", 10, dcdc_unit, "Питание контроллера и периферии"),
    ("Гермобокс", "IEK ЩМПп 400x300x220 мм IP65", 10, enclosure_unit, "Защита электроники на улице"),
    (
        "Монтажный комплект",
        "Крепеж, гермовводы, MC4, кабель, гофра, герметик",
        10,
        mount_kit_unit,
        "Расчетно по среднему retail-уровню",
    ),
    (
        "ЗИП: запасной контроллер",
        "Waveshare ESP32-S3 A7670E 4G Development Board",
        1,
        controller_unit,
        "Один резервный блок на бригаду",
    ),
    ("ЗИП: запасной датчик", "DFRobot A02YYUW", 1, sensor_unit, "Быстрая замена без простоя"),
    (
        "ЗИП: логистика импортного ЗИП",
        "15% к запасным импортным модулям",
        1,
        tenge((controller_unit + sensor_unit) * Decimal("0.15")),
        "Доставка/курс",
    ),
    ("ЗИП: запасной контроллер заряда", "PWM/MPPT 10A 12/24V", 1, charge_controller_unit, "Резерв"),
    ("ЗИП: запасной DC-DC", "DC-DC 12/24V -> 5V 12A", 1, dcdc_unit, "Резерв"),
]

brigade_rows = [
    (
        'Планшет бригадира',
        'Samsung Galaxy Tab A9 8.7" 8/128GB Wi-Fi+4G',
        1,
        Decimal("89890"),
        "Работа с веб-панелью, картой, фотофиксацией",
    ),
    ("Защитный чехол", "Ударопрочный чехол/бампер для планшета", 1, Decimal("10000"), "Расчетно"),
    ("Питание в машине", "Автомобильная зарядка + power bank", 1, Decimal("8000"), "Расчетно"),
]

software_rows = [
    ("Системная аналитика и ТЗ", "40 ч", Decimal("8000"), "Проработка сценариев, ролей, статусов, пилотной зоны"),
    ("Backend + Telegram bot", "160 ч", Decimal("8700"), "Доработка FastAPI, БД, уведомлений, прав доступа, API"),
    ("Frontend веб-панели", "120 ч", Decimal("7000"), "Карта, фильтры, карточки инцидентов, отчеты, UX"),
    ("Embedded / IoT firmware", "160 ч", Decimal("6500"), "Прошивка датчиков, телеметрия, пороги, watchdog, логика алертов"),
    ("QA / пилотное тестирование", "80 ч", Decimal("6000"), "Функциональные, полевые и регрессионные проверки"),
    ("DevOps / deployment", "40 ч", Decimal("13500"), "VPS, резервные копии, мониторинг, CI/CD, домен"),
    ("UI/UX refinement", "32 ч", Decimal("5500"), "Финальная полировка макета и интерфейсов"),
]

annual_rows = [
    ("VPS для приложения и БД", "PS.kz Basic-3", Decimal("13950"), 12, "Веб-панель, API, Telegram bot"),
    ("VPS для маршрутизации", "PS.kz Basic-4", Decimal("27750"), 12, "OSRM/геоданные, маршрутная логика"),
    ("Объектное хранилище", "PS Cloud Object Storage, 50 ГБ", Decimal("605"), 12, "Фотографии и резервные выгрузки"),
    ("Домен", ".kz на 1 год", Decimal("9590"), 1, "Публичный адрес платформы"),
    ("Связь для датчиков", "Beeline интернет-пакет 1 ГБ", tenge(Decimal("990") * VAT_2026) * 10, 12, "10 SIM-карт для 10 постов"),
    ("Связь для планшета", "Beeline интернет-пакет 5 ГБ", tenge(Decimal("1890") * VAT_2026), 12, "Мобильный доступ бригадира"),
    ("AI-резерв", "Gemini 2.5 Flash", Decimal("20000"), 1, "Годовой резерв на AI-анализ обращений"),
]

hardware_total = sum(Decimal(qty) * unit for _, _, qty, unit, _ in sensor_rows)
brigade_total = sum(Decimal(qty) * unit for _, _, qty, unit, _ in brigade_rows)
software_total = sum(Decimal(re.search(r"\d+", qty).group()) * rate for _, qty, rate, _ in software_rows)
launch_total = Decimal("730000")
pre_reserve_total = hardware_total + brigade_total + software_total + launch_total
contingency = tenge(pre_reserve_total * Decimal("0.10"))
one_time_total = pre_reserve_total + contingency
annual_total = sum(monthly * periods for _, _, monthly, periods, _ in annual_rows)
first_year_total = one_time_total + annual_total
monthly_opex = tenge(annual_total / Decimal("12"))

assumptions = [
    "Расчет сделан для пилотной эксплуатации на одну коммунальную бригаду и 10 стационарных точек мониторинга уровня воды.",
    "В смету не включены покупка автомобиля бригады, зарплата штатных коммунальных работников и капитальные строительные работы по реконструкции арыков.",
    "Кодовая база проекта уже существует как MVP; смета на разработку покрывает доведение текущего решения до рабочего пилота, а не создание с нуля.",
    f"Импортные позиции пересчитаны по рабочему курсу {USD_TO_KZT} ₸ за 1 USD; к ним добавлен 15% резерв на доставку и курсовые колебания.",
    "Для обязательных ежегодных расходов вынесены отдельно инфраструктура, связь и минимальный AI-бюджет.",
]

notes = [
    "Самая чувствительная статья расходов - не железо, а доведение MVP до стабильного пилота: права доступа, резервные копии, полевой мониторинг и тестирование.",
    "Если отказаться от собственного сервера маршрутизации и использовать внешний API, ежегодный OPEX можно снизить примерно на 333 000 ₸ в год.",
    "Если нужен не пилотный, а уже промышленный уличный датчик с повышенной устойчивостью, вместо A02YYUW стоит закладывать индустриальные ультразвуковые уровнемеры; это поднимет CAPEX примерно в 2-4 раза по датчиковому контуру.",
]

sources = [
    "Waveshare ESP32-S3 A7670E 4G Development Board, $42.99: https://www.waveshare.com/esp32-s3-a7670e-4g.htm",
    "DFRobot A02YYUW Waterproof Ultrasonic Sensor, $15.90: https://www.dfrobot.com/product-1935.html",
    "SVC M-50, 50 Вт, 16 931 ₸: https://svc.kz/catalog/polikristallicheskie_solnechnye_paneli/solnechnaya_panel_svc_m_50/",
    "SVC GL1218/S 18Ah/12V, 20 900 ₸: https://shop.kz/offer/akkumulyator-dlya-ibp-svc-gl1218-s-18ah-12v/",
    "IEK ЩМПп 400x300x220 IP65, 30 140 ₸: https://www.tok.kz/catalog/shkafy-i-shchity/shchity/shchity-s-montazhnoy-panelyu-shchmp/191966/",
    "DC-DC 24V/12V -> 5V 12A, 6 250 ₸: https://sales.alexel.kz/p89161614-modul-pitaniya-ponizhayuschij.html",
    "Samsung Galaxy Tab A9 Wi-Fi+4G 128GB, 89 890 ₸: https://shop.kz/offer/planshet-samsung-galaxy-tab-a9-8-7-128-gb-wi-fi-4g-graphite/",
    "PS.kz VPS tariffs: https://www.ps.kz/news/new-tariff-2025",
    "PS.kz legacy VPS resource examples: https://old.ps.kz/hosting/vps/",
    "PS.kz .kz domain price for 2026: https://www.ps.kz/news/nds-2026",
    "Beeline internet packages / pricing update from 01.01.2026: https://beeline.kz/ru/events/news/services-cost-some-changes",
    "Vertex AI / Gemini pricing: https://cloud.google.com/vertex-ai/generative-ai/pricing",
    "Taylor salary benchmarks: Python https://taylor.kz/salaries/python/almaty ; JavaScript https://taylor.kz/salaries/js/astana ; DevOps https://taylor.kz/salaries/devops ; C++ https://taylor.kz/salaries/cpp/almaty ; QA https://taylor.kz/salaries/qa/almaty",
]


def cell(text: str, width: int | None = None, align: str = "left", bold: bool = False) -> str:
    width_xml = f'<w:tcW w:w="{width}" w:type="dxa"/>' if width else ""
    rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return (
        f'<w:tc><w:tcPr>{width_xml}</w:tcPr><w:p><w:pPr><w:jc w:val="{align}"/>'
        f'</w:pPr><w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p></w:tc>'
    )


def table(headers: list[str], rows: list[list[str]], widths: list[int]) -> str:
    parts = [
        "<w:tbl>",
        (
            '<w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>'
            '<w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            '<w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            '<w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            "</w:tblBorders></w:tblPr>"
        ),
    ]
    parts.append("<w:tr>" + "".join(cell(h, widths[i], "center", True) for i, h in enumerate(headers)) + "</w:tr>")
    for row in rows:
        rendered = []
        for i, value in enumerate(row):
            align = "center" if i in (0, 2, 3, 4) else "left"
            rendered.append(cell(str(value), widths[i], align, False))
        parts.append("<w:tr>" + "".join(rendered) + "</w:tr>")
    parts.append("</w:tbl>")
    return "".join(parts)


def paragraph(text: str = "", bold: bool = False, size: int | None = None, center: bool = False, spacing_after: int = 120) -> str:
    rpr_parts: list[str] = []
    if bold:
        rpr_parts.append("<w:b/>")
    if size:
        rpr_parts.append(f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
    rpr = f"<w:rPr>{''.join(rpr_parts)}</w:rPr>" if rpr_parts else ""
    jc = '<w:jc w:val="center"/>' if center else ""
    return (
        f'<w:p><w:pPr>{jc}<w:spacing w:after="{spacing_after}"/></w:pPr>'
        f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
    )


def bullets(items: list[str]) -> str:
    return "".join(paragraph(f"• {item}", spacing_after=80) for item in items)


def build_rows() -> tuple[list[list[str]], list[list[str]], list[list[str]], list[list[str]], list[list[str]]]:
    sensor_table_rows = []
    for index, (name, model, qty, unit, comment) in enumerate(sensor_rows, start=1):
        sensor_table_rows.append([str(index), name, model, str(qty), money(unit), money(Decimal(qty) * unit), comment])

    brigade_table_rows = []
    for index, (name, model, qty, unit, comment) in enumerate(brigade_rows, start=1):
        brigade_table_rows.append([str(index), name, model, str(qty), money(unit), money(Decimal(qty) * unit), comment])

    software_table_rows = []
    for index, (name, qty, rate, comment) in enumerate(software_rows, start=1):
        hours = Decimal(re.search(r"\d+", qty).group())
        software_table_rows.append([str(index), name, qty, money(rate), money(hours * rate), comment])

    launch_table_rows = [
        ["1", "Сборка 10 постов", "10 шт", money(Decimal("15000")), money(Decimal("150000")), "Монтаж узлов в шкаф, маркировка, первичный bench-test"],
        ["2", "Полевой монтаж и калибровка", "10 точек", money(Decimal("25000")), money(Decimal("250000")), "Установка, настройка порогов, контроль связи"],
        ["3", "Выездные расходы", "1 комплект", money(Decimal("180000")), money(Decimal("180000")), "Транспорт, топливо, расходники, мелкие крепежные работы"],
        ["4", "Обучение бригады и диспетчера", "1 сессия", money(Decimal("90000")), money(Decimal("90000")), "Инструктаж по сайту, боту и процедурам"],
        ["5", "Приемо-сдаточные испытания", "1 этап", money(Decimal("60000")), money(Decimal("60000")), "Акты, чек-листы, финальная проверка сценариев"],
    ]

    annual_table_rows = []
    for index, (name, model, monthly, periods, comment) in enumerate(annual_rows, start=1):
        payment = f"{money(monthly)} / мес" if periods == 12 else money(monthly)
        annual_table_rows.append([str(index), name, model, payment, money(monthly * periods), comment])

    return sensor_table_rows, brigade_table_rows, software_table_rows, launch_table_rows, annual_table_rows


def build_document_xml() -> str:
    sensor_table_rows, brigade_table_rows, software_table_rows, launch_table_rows, annual_table_rows = build_rows()

    body = [
        paragraph("Смета проекта ARYK.AI для одной коммунальной бригады", bold=True, size=30, center=True, spacing_after=180),
        paragraph("Дата расчета: 07.04.2026", center=True, spacing_after=240),
        paragraph("1. Исходные допущения", bold=True, size=24),
        bullets(assumptions),
        paragraph("2. Что именно заложено в расчет", bold=True, size=24),
        bullets(
            [
                "10 автономных постов мониторинга уровня воды на критических участках арычной сети.",
                "Telegram-бот для заявок жителей, веб-панель для диспетчера/мастера и маршрутизация выездов.",
                "Один планшет для бригадира и комплект ЗИП для быстрой замены отказавших компонентов.",
                "Развертывание как рабочего пилота на существующей кодовой базе проекта.",
            ]
        ),
        paragraph("3. Оборудование постов мониторинга", bold=True, size=24),
        table(
            ["№", "Позиция", "Модель / товар", "Кол-во", "Цена за ед.", "Сумма", "Комментарий"],
            sensor_table_rows,
            [500, 2200, 3300, 900, 1200, 1200, 2800],
        ),
        paragraph(f"Итого по оборудованию и ЗИП: {money(hardware_total)}", bold=True),
        paragraph("4. Оснащение бригады", bold=True, size=24),
        table(
            ["№", "Позиция", "Модель / товар", "Кол-во", "Цена за ед.", "Сумма", "Комментарий"],
            brigade_table_rows,
            [500, 2200, 3300, 900, 1200, 1200, 2800],
        ),
        paragraph(f"Итого по оснащению бригады: {money(brigade_total)}", bold=True),
        paragraph("5. Разработка и доведение MVP до пилота", bold=True, size=24),
        table(
            ["№", "Работы", "Объем", "Ставка", "Сумма", "Комментарий"],
            software_table_rows,
            [500, 3200, 1200, 1200, 1200, 4300],
        ),
        paragraph(f"Итого по разработке: {money(software_total)}", bold=True),
        paragraph("6. Монтаж, запуск и обучение", bold=True, size=24),
        table(
            ["№", "Работы", "Объем", "Ставка", "Сумма", "Комментарий"],
            launch_table_rows,
            [500, 3200, 1200, 1200, 1200, 4300],
        ),
        paragraph(f"Итого по монтажу и запуску: {money(launch_total)}", bold=True),
        paragraph("7. Ежегодные обязательные расходы (OPEX)", bold=True, size=24),
        table(
            ["№", "Статья", "Тариф / модель", "Платеж", "Итого за год", "Комментарий"],
            annual_table_rows,
            [500, 2200, 3200, 1400, 1400, 3200],
        ),
        paragraph(f"Итого обязательный ежегодный OPEX: {money(annual_total)}", bold=True),
        paragraph("8. Сводный итог", bold=True, size=24),
        bullets(
            [
                f"Разовый бюджет запуска без резерва: {money(pre_reserve_total)}.",
                f"Резерв на непредвиденные расходы (10%): {money(contingency)}.",
                f"Итого разовый бюджет запуска: {money(one_time_total)}.",
                f"Средний обязательный ежемесячный OPEX: {money(monthly_opex)}.",
                f"Обязательный бюджет первого года (запуск + 12 месяцев эксплуатации): {money(first_year_total)}.",
            ]
        ),
        paragraph("9. Комментарии к смете", bold=True, size=24),
        bullets(notes),
        paragraph("10. Источники", bold=True, size=24),
        bullets(sources),
        paragraph(
            "Примечание: часть мелких монтажных расходников, защитных аксессуаров и выездных работ оценена расчетно по среднему retail-уровню рынка Казахстана, потому что по ним нет стабильной единой публичной цены на 07.04.2026.",
            spacing_after=0,
        ),
    ]

    section = (
        '<w:sectPr>'
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="850" w:bottom="1134" w:left="850" w:header="708" w:footer="708" w:gutter="0"/>'
        '</w:sectPr>'
    )

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:wpc="http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:o="urn:schemas-microsoft-com:office:office" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
        'xmlns:v="urn:schemas-microsoft-com:vml" '
        'xmlns:wp14="http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'xmlns:w10="urn:schemas-microsoft-com:office:word" '
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" '
        'xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup" '
        'xmlns:wpi="http://schemas.microsoft.com/office/word/2010/wordprocessingInk" '
        'xmlns:wne="http://schemas.microsoft.com/office/2006/wordml" '
        'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" mc:Ignorable="w14 wp14">'
        '<w:body>' + "".join(body) + section + '</w:body></w:document>'
    )


def write_docx(target: Path) -> None:
    content_types_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>"""

    rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>"""

    document_rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>"""

    styles_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault>
      <w:rPr>
        <w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/>
        <w:sz w:val="22"/>
        <w:szCs w:val="22"/>
        <w:lang w:val="ru-RU"/>
      </w:rPr>
    </w:rPrDefault>
    <w:pPrDefault>
      <w:pPr>
        <w:spacing w:after="120"/>
      </w:pPr>
    </w:pPrDefault>
  </w:docDefaults>
</w:styles>"""

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    core_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>Смета ARYK.AI для одной бригады</dc:title>
  <dc:creator>OpenAI Codex</dc:creator>
  <cp:lastModifiedBy>OpenAI Codex</cp:lastModifiedBy>
  <dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified>
</cp:coreProperties>"""

    app_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <Application>Microsoft Office Word</Application>
</Properties>"""

    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types_xml.encode("utf-8"))
        archive.writestr("_rels/.rels", rels_xml.encode("utf-8"))
        archive.writestr("docProps/core.xml", core_xml.encode("utf-8"))
        archive.writestr("docProps/app.xml", app_xml.encode("utf-8"))
        archive.writestr("word/document.xml", build_document_xml().encode("utf-8"))
        archive.writestr("word/styles.xml", styles_xml.encode("utf-8"))
        archive.writestr("word/_rels/document.xml.rels", document_rels_xml.encode("utf-8"))


def verify_utf8(target: Path) -> tuple[bool, bool]:
    expected = "Смета проекта ARYK.AI для одной коммунальной бригады".encode("utf-8")
    with ZipFile(target) as archive:
        document_bytes = archive.read("word/document.xml")
    return expected in document_bytes, b"????" in document_bytes


def main() -> None:
    write_docx(OUT_ASCII)
    write_docx(OUT_RU)

    ascii_ok, ascii_has_questions = verify_utf8(OUT_ASCII)
    ru_ok, ru_has_questions = verify_utf8(OUT_RU)

    print(f"ASCII file: {OUT_ASCII}")
    print(f"RU file: {OUT_RU}")
    print(f"ascii_utf8_ok={ascii_ok}; ascii_has_????={ascii_has_questions}")
    print(f"ru_utf8_ok={ru_ok}; ru_has_????={ru_has_questions}")
    print(f"one_time_total={one_time_total}")
    print(f"annual_total={annual_total}")
    print(f"first_year_total={first_year_total}")


if __name__ == "__main__":
    main()
