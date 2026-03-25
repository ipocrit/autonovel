from __future__ import annotations

from pathlib import Path
from typing import Iterable, List

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from autonovel.models import ChapterDraft, NovelRequest, Outline
from autonovel.utils import chapter_heading


def export_novel_docx(
    output_path: Path,
    _request: NovelRequest,
    outline: Outline,
    chapters: List[ChapterDraft],
) -> Path:
    document = Document()
    _configure_document(document)
    _enable_update_fields_on_open(document)

    _add_title_page(document, outline)
    document.add_section(WD_SECTION.NEW_PAGE)
    _add_table_of_contents(document)
    document.add_section(WD_SECTION.NEW_PAGE)
    _add_novel_body(document, chapters)

    document.save(output_path)
    return output_path


def _configure_document(document: Document) -> None:
    section = document.sections[0]
    section.top_margin = Pt(72)
    section.bottom_margin = Pt(72)
    section.left_margin = Pt(72)
    section.right_margin = Pt(72)

    normal_style = document.styles["Normal"]
    normal_style.font.name = "Songti SC"
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal_style.font.size = Pt(12)

    heading1 = document.styles["Heading 1"]
    heading1.font.name = "Avenir Next"
    heading1._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
    heading1.font.size = Pt(18)

    heading2 = document.styles["Heading 2"]
    heading2.font.name = "Avenir Next"
    heading2._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
    heading2.font.size = Pt(14)


def _enable_update_fields_on_open(document: Document) -> None:
    settings = document.settings.element
    update_fields = OxmlElement("w:updateFields")
    update_fields.set(qn("w:val"), "true")
    settings.append(update_fields)


def _add_title_page(
    document: Document,
    outline: Outline,
) -> None:
    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title.add_run(outline.title)
    title_run.bold = True
    title_run.font.size = Pt(24)
    title_run.font.name = "Avenir Next"
    title_run._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")


def _add_table_of_contents(document: Document) -> None:
    heading = document.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = heading.add_run("目录")
    run.bold = True
    run.font.size = Pt(18)
    run.font.name = "Avenir Next"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")

    paragraph = document.add_paragraph()
    _append_toc_field(paragraph, 'TOC \\o "1-1" \\h \\z \\u')


def _append_toc_field(paragraph, instruction: str) -> None:
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")

    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction

    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")

    placeholder = OxmlElement("w:r")
    placeholder_text = OxmlElement("w:t")
    placeholder_text.text = "目录将在打开文档后自动更新。"
    placeholder.append(placeholder_text)

    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")

    paragraph._p.append(begin)
    paragraph._p.append(instr)
    paragraph._p.append(separate)
    paragraph._p.append(placeholder)
    paragraph._p.append(end)


def _add_novel_body(document: Document, chapters: Iterable[ChapterDraft]) -> None:
    for index, chapter in enumerate(chapters):
        if index > 0:
            document.add_page_break()
        chapter_paragraph = document.add_paragraph(style="Heading 1")
        chapter_paragraph.add_run(chapter_heading(chapter.chapter_number, chapter.title))

        for paragraph_text in _split_markdown_paragraphs(chapter.body_markdown):
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.first_line_indent = Pt(24)
            paragraph.paragraph_format.line_spacing = 1.5
            paragraph.add_run(paragraph_text)


def _split_markdown_paragraphs(markdown_text: str) -> List[str]:
    paragraphs = []
    for block in markdown_text.split("\n\n"):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        cleaned = " ".join(line.lstrip("> ").strip() for line in lines)
        paragraphs.append(cleaned)
    return paragraphs
