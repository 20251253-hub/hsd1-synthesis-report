"""Export the report's paragraphs, tables and inline figures without Microsoft Word."""
from io import BytesIO
from itertools import groupby
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table as WordTable
from docx.text.paragraph import Paragraph as WordParagraph
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def export(docx_path):
    doc = Document(docx_path)
    fonts = Path(__file__).resolve().parents[1] / "assets/fonts"
    for name, weight in (("Nanum", "Regular"), ("NanumBold", "Bold")):
        pdfmetrics.registerFont(TTFont(name, str(fonts / f"NanumGothic-{weight}.ttf")))
    for name, filename in (("Science","DejaVuSans.ttf"),("ScienceBold","DejaVuSans-Bold.ttf")):
        pdfmetrics.registerFont(TTFont(name, str(fonts / filename)))

    def markup(text, style):
        coverage = pdfmetrics.getFont(style.fontName).face.charToGlyph
        alternative = "ScienceBold" if style.fontName == "NanumBold" else "Science"
        parts = []
        for missing, chars in groupby(text, key=lambda c: c != "\n" and not coverage.get(ord(c))):
            segment = "".join(chars)
            if missing:
                full = pdfmetrics.getFont(alternative).face.charToGlyph
                unsupported = [c for c in segment if not full.get(ord(c))]
                if unsupported:
                    raise ValueError(f"Missing PDF glyph: {unsupported[0]!r}")
                parts.append(f'<font name="{alternative}">{escape(segment)}</font>')
            else:
                parts.append(escape(segment).replace("\n","<br/>"))
        return "".join(parts)

    body = ParagraphStyle("Body", fontName="Nanum", fontSize=10, leading=16,
                          spaceAfter=7, textColor=colors.HexColor("#213241"), wordWrap="CJK")
    styles = {"Normal": body}
    for name, size, leading in (("Title", 21, 28), ("Heading 1", 16, 22), ("Heading 2", 12, 16)):
        styles[name] = ParagraphStyle(name, parent=body, fontName="NanumBold", fontSize=size,
                                     leading=leading, spaceAfter=9, keepWithNext=True)
    cell = ParagraphStyle("Cell", parent=body, fontSize=9, leading=13, spaceAfter=0)
    head = ParagraphStyle("Head", parent=cell, fontName="NanumBold", textColor=colors.white)
    pdf = SimpleDocTemplate(str(docx_path.with_suffix(".pdf")), pagesize=A4, invariant=1,
                            title=doc.paragraphs[0].text, author="AI 유기합성학",
                            leftMargin=19*mm, rightMargin=19*mm, topMargin=22*mm, bottomMargin=21*mm)
    story = []
    for node in doc.element.body.iterchildren():
        if node.tag == qn("w:tbl"):
            table = WordTable(node, doc)
            data = [[Paragraph(markup(c.text, head if i == 0 else cell), head if i == 0 else cell) for c in row.cells]
                    for i, row in enumerate(table.rows)]
            # The component and temperature columns need different amounts of space.
            columns = [c.text for c in table.rows[0].cells]
            widths = {"용매와 시약": (.10,.20,.49,.21), "공통 성분": (.10,.19,.19,.52),
                      "이 보고서에서 사용한 결과": (.24,.25,.51), "2단계 · Boc 제거": (.18,.41,.41)}
            fractions = widths.get(columns[-1], widths.get(columns[-2], [1/len(columns)]*len(columns)))
            view = Table(data, colWidths=[(pdf.width-12)*f for f in fractions], repeatRows=1, hAlign="LEFT")
            view.setStyle(TableStyle([
                ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#274862")),
                ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#f1f5f7"),colors.white]),
                ("VALIGN",(0,0),(-1,-1),"MIDDLE"), ("TOPPADDING",(0,0),(-1,-1),5),
                ("BOTTOMPADDING",(0,0),(-1,-1),5),
            ]))
            story.extend((view, Spacer(1, 9)))
        elif node.tag == qn("w:p"):
            para = WordParagraph(node, doc)
            if para.paragraph_format.page_break_before:
                story.append(PageBreak())
            if node.xpath('.//w:br[@w:type="page"]'):
                story.append(PageBreak())
                continue
            for blip in node.xpath(".//a:blip"):
                part = doc.part.related_parts[blip.get(qn("r:embed"))]
                image = Image(BytesIO(part.blob))
                scale = min((pdf.width-12)/image.imageWidth, (92*mm)/image.imageHeight)
                image.drawWidth, image.drawHeight = image.imageWidth*scale, image.imageHeight*scale
                story.append(image)
            if para.text.strip():
                style = styles.get(para.style.name,body)
                story.append(Paragraph(markup(para.text,style), style))

    def page(canvas, document):
        canvas.saveState()
        canvas.setFont("Nanum", 8)
        canvas.setFillColor(colors.HexColor("#536575"))
        running = ParagraphStyle("Running",parent=body,fontSize=8,leading=10,textColor=colors.HexColor("#536575"))
        title = Paragraph(markup("AI 유기합성학   /   11β-HSD1", running), running)
        title.wrapOn(canvas, pdf.width, 12)
        title.drawOn(canvas, 19*mm, A4[1]-14*mm)
        canvas.drawRightString(A4[0]-19*mm, 12*mm, f"{document.page}")
        canvas.restoreState()

    pdf.build(story, onFirstPage=page, onLaterPages=page)
