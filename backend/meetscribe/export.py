"""Export du compte-rendu structuré en PDF (reportlab) et Word (python-docx)."""
from __future__ import annotations

import io
from datetime import datetime


def hms(t: float) -> str:
    t = int(round(t))
    h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _names(res: dict) -> dict[int, str]:
    return {s["label"]: s["name"] for s in res["speakers"]}


def _summary_lines(res: dict) -> list[tuple[str, str]]:
    st = res["stats"]
    date = datetime.fromtimestamp(res["created"]).strftime("%d/%m/%Y à %H:%M")
    lines = [
        ("Date", date),
        ("Durée", hms(res["duration"])),
        ("Participants", ", ".join(s["name"] for s in res["speakers"]) or "—"),
        ("Temps de parole", f"{hms(st['speech_time'])} ({st['speech_ratio']} %)"),
        ("Changements de locuteur", str(st["speaker_changes"])),
        ("Interruptions", str(len(st["interruptions"]))),
        ("Silences > 2 s", str(len(st["long_silences"]))),
    ]
    if res.get("keywords"):
        lines.append(("Mots-clés", ", ".join(k["word"] for k in res["keywords"][:10])))
    return lines


def _speaker_rows(res: dict) -> list[list[str]]:
    names = _names(res)
    rows = [["Participant", "Temps de parole", "Part", "Interventions", "Mots/min", "Interruptions faites / subies"]]
    for p in res["stats"]["per_speaker"]:
        rows.append([names.get(p["label"], "?"), hms(p["talk_time"]), f"{p['share']} %", str(p["turns"]),
                     str(int(p["wpm"])), f"{p['interruptions_made']} / {p['interruptions_received']}"])
    return rows


# ---------------------------------------------------------------- PDF
def to_pdf(res: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)
    from xml.sax.saxutils import escape

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                            title=f"Compte-rendu — {res['title']}", author="MeetScribe")
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("H1", parent=ss["Title"], fontSize=20, spaceAfter=4, alignment=TA_LEFT)
    H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=13, spaceBefore=12, spaceAfter=6,
                        textColor=colors.HexColor("#1e293b"))
    P = ParagraphStyle("P", parent=ss["BodyText"], fontSize=9.5, leading=13)
    SMALL = ParagraphStyle("S", parent=P, fontSize=8, textColor=colors.HexColor("#64748b"))
    colors_by = {s["label"]: s.get("color", "#334155") for s in res["speakers"]}
    names = _names(res)

    story = [Paragraph("Compte-rendu de réunion", SMALL), Paragraph(escape(res["title"]), H1), Spacer(1, 6)]

    t = Table([[Paragraph(f"<b>{k}</b>", P), Paragraph(escape(v), P)] for k, v in _summary_lines(res)],
              colWidths=[4.5 * cm, 12.5 * cm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story += [t, Paragraph("Répartition de la parole", H2)]

    rows = _speaker_rows(res)
    tbl = Table([[Paragraph(f"<b>{c}</b>", SMALL) for c in rows[0]]] +
                [[Paragraph(escape(c), P) for c in r] for r in rows[1:]],
                colWidths=[4 * cm, 2.6 * cm, 1.6 * cm, 2.4 * cm, 2 * cm, 4.4 * cm], repeatRows=1)
    tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                             ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
                             ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story.append(tbl)

    items = res.get("items", {})
    for key, title in (("decisions", "Décisions"), ("actions", "Actions à mener"), ("questions", "Questions ouvertes")):
        lst = items.get(key) or []
        if not lst:
            continue
        story.append(Paragraph(title, H2))
        for it in lst:
            story.append(Paragraph(f"• <b>{escape(it['speaker'])}</b> "
                                   f"<font color='#94a3b8'>[{hms(it['time'])}]</font> — {escape(it['text'])}", P))

    story.append(Paragraph("Transcription", H2))
    for u in res["utterances"]:
        c = colors_by.get(u["speaker"], "#334155")
        mood = " <font color='#dc2626'>(animé)</font>" if u.get("mood") == "animé" else ""
        story.append(KeepTogether([
            Paragraph(f"<font color='{c}'><b>{escape(names.get(u['speaker'], '?'))}</b></font> "
                      f"<font color='#94a3b8'>{hms(u['start'])}</font>{mood}", P),
            Paragraph(escape(u["text"]), P), Spacer(1, 4)]))

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#94a3b8"))
        canvas.drawString(2 * cm, 1.1 * cm, "Généré par MeetScribe — transcription automatique, à relire.")
        canvas.drawRightString(A4[0] - 2 * cm, 1.1 * cm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


# ---------------------------------------------------------------- Word
def to_docx(res: dict) -> bytes:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.shared import Pt, RGBColor

    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10.5)
    names = _names(res)

    doc.add_paragraph("Compte-rendu de réunion").runs[0].font.color.rgb = RGBColor(0x64, 0x74, 0x8b)
    doc.add_heading(res["title"], level=0)

    t = doc.add_table(rows=0, cols=2)
    t.style = "Light List"
    for k, v in _summary_lines(res):
        cells = t.add_row().cells
        cells[0].text, cells[1].text = k, v
        cells[0].paragraphs[0].runs[0].bold = True

    doc.add_heading("Répartition de la parole", level=1)
    rows = _speaker_rows(res)
    tbl = doc.add_table(rows=1, cols=len(rows[0]))
    tbl.style = "Light Grid Accent 1"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, c in enumerate(rows[0]):
        tbl.rows[0].cells[i].text = c
    for r in rows[1:]:
        cells = tbl.add_row().cells
        for i, c in enumerate(r):
            cells[i].text = c

    items = res.get("items", {})
    for key, title in (("decisions", "Décisions"), ("actions", "Actions à mener"), ("questions", "Questions ouvertes")):
        lst = items.get(key) or []
        if not lst:
            continue
        doc.add_heading(title, level=1)
        for it in lst:
            p = doc.add_paragraph(style="List Bullet")
            p.add_run(it["speaker"]).bold = True
            p.add_run(f" [{hms(it['time'])}] — {it['text']}")

    doc.add_heading("Transcription", level=1)
    colors_by = {s["label"]: s.get("color", "#334155") for s in res["speakers"]}
    for u in res["utterances"]:
        p = doc.add_paragraph()
        r = p.add_run(names.get(u["speaker"], "?"))
        r.bold = True
        hexc = colors_by.get(u["speaker"], "#334155").lstrip("#")
        r.font.color.rgb = RGBColor.from_string(hexc.upper())
        r2 = p.add_run(f"  {hms(u['start'])}")
        r2.font.color.rgb = RGBColor(0x94, 0xa3, 0xb8)
        r2.font.size = Pt(9)
        if u.get("mood") == "animé":
            r3 = p.add_run("  (animé)")
            r3.font.color.rgb = RGBColor(0xdc, 0x26, 0x26)
            r3.font.size = Pt(9)
        doc.add_paragraph(u["text"])

    foot = doc.sections[0].footer.paragraphs[0]
    foot.text = "Généré par MeetScribe — transcription automatique, à relire."
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def to_txt(res: dict) -> str:
    names = _names(res)
    lines = [f"# {res['title']}", ""]
    for k, v in _summary_lines(res):
        lines.append(f"{k} : {v}")
    lines.append("")
    for u in res["utterances"]:
        lines.append(f"[{hms(u['start'])}] {names.get(u['speaker'], '?')} : {u['text']}")
    return "\n".join(lines)
