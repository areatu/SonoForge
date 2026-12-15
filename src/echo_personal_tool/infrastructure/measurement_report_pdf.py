"""Export the structured measurement report to PDF.

The report dialog preview and the exported PDF share :func:`render_report`:
the A4 sheet on screen is exactly the document that gets saved, and the
recorded page rectangles power the "where did this value come from" hover.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from functools import wraps
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, Concatenate, ParamSpec, Protocol, TypeVar, cast
from xml.sax.saxutils import escape as _xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BalancedColumns,
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from echo_personal_tool.domain.models.report_signature import SignatureStamp
from echo_personal_tool.domain.services.reference_topics import grade_fill_hex
from echo_personal_tool.domain.services.report_builder import ReportDocument, ReportGroup, format_sex
from echo_personal_tool.domain.services.report_template import (
    FIELD_AGE,
    FIELD_BIRTH_DATE,
    FIELD_BSA,
    FIELD_EQUIPMENT,
    FIELD_HEIGHT,
    FIELD_INDICATION,
    FIELD_INSTITUTION,
    FIELD_LABEL_KEYS,
    FIELD_NAME,
    FIELD_PATIENT_ID,
    FIELD_PHYSICIAN,
    FIELD_SEX,
    FIELD_STUDY_DATE,
    FIELD_WEIGHT,
    HEADER_FIELDS,
)
from echo_personal_tool.infrastructure.i18n import tr

if TYPE_CHECKING:
    from echo_personal_tool.domain.services.report_template import ReportTemplate
from echo_personal_tool.resources.bundled_fonts import report_cyrillic_font_path

#: Values outside the reference range are printed in this colour.
PATHOLOGY_COLOR = colors.HexColor("#C0392B")
_GROUP_COLOR = colors.HexColor("#34495E")
_GRID_COLOR = colors.HexColor("#B9C2CB")


class PdfExportError(RuntimeError):
    """Safe public failure: never contains report content or filesystem paths."""

    code = "pdf_export_failed"


#: Identity of one report row for the preview hover ("where did this value
#: come from"): ``(group index, value index)`` in the source :class:`ReportDocument`.
#: Positional on purpose — :class:`~echo_personal_tool.domain.services.report_builder.ReportValue`
#: has no stable id yet; when QH-1b provenance ids reach the report builder the
#: preview maps them through the document it was rendered from.
ValueId = tuple[int, int]


@dataclass(frozen=True)
class PageRect:
    """Rectangle on one PDF page.

    Coordinates are PDF points with the origin at the **top-left** corner of
    the page (y grows downward) — the same space as page rasterisation, so a
    preview widget can map a hover to a cell without flipping the axis.
    """

    page: int
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class RenderedReport:
    """PDF bytes of the report plus the page rectangles of its value cells."""

    pdf: bytes
    anchors: dict[ValueId, list[PageRect]]


_PayloadT = TypeVar("_PayloadT")
_ExportParams = ParamSpec("_ExportParams")


def _atomic_pdf_export(
    exporter: Callable[Concatenate[_PayloadT, Path, _ExportParams], Path],
) -> Callable[Concatenate[_PayloadT, Path, _ExportParams], Path]:
    """Publish only complete PDFs; keep an existing destination on failure.

    Annotated with ``ParamSpec`` so the decorated function keeps its own
    signature for callers: the wrapper used to be untyped, which under
    ``disallow_untyped_decorators`` made every export function it wrapped
    untyped too (issue 325).
    """

    @wraps(exporter)
    def export(
        payload: _PayloadT,
        output_path: Path,
        *args: _ExportParams.args,
        **kwargs: _ExportParams.kwargs,
    ) -> Path:
        temporary = None
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix=".report-", suffix=".pdf", dir=output_path.parent)
            temporary = Path(name)
            os.close(fd)
            exporter(payload, temporary, *args, **kwargs)
            os.replace(temporary, output_path)
            return output_path
        except Exception:  # reportlab and filesystem boundary  # noqa: BLE001
            raise PdfExportError("pdf_export_failed") from None
        finally:
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)

    # ``functools.wraps`` hands back a ``_Wrapped[...]`` whose ``__call__`` mypy
    # cannot re-collapse into the declared ParamSpec; the cast restates what the
    # wrapper already does at runtime.
    return cast("Callable[Concatenate[_PayloadT, Path, _ExportParams], Path]", export)


def _report_story(
    document: ReportDocument,
    styles: dict[str, ParagraphStyle],
    size: int,
    anchors: dict[ValueId, list[PageRect]] | None = None,
    template: ReportTemplate | None = None,
    stamp: SignatureStamp | None = None,
    research_banner: bool = True,
) -> list:
    """Platypus flowables of the study protocol; value cells record their rects."""
    # Item 7 of the 2026-11-06 list: the title is part of the document, not of
    # the renderer — a generic ultrasound protocol must not be headed «Протокол
    # ЭхоКГ».  An empty title is the echocardiography default of older builds.
    story: list = [Paragraph(_xml_escape(document.title or tr("report.title")), styles["title"])]
    if research_banner:
        # #418: the tool has no clinical validation yet, so an exported sheet
        # carries the research-use notice under the title by default.  The
        # operator may turn it off per workstation (a settings decision, not a
        # per-document one); the signed document hashes whatever was shown.
        story.append(_research_banner_block(styles))
        story.append(Spacer(1, 3 * mm))
    # The draft/incomplete statement lives on the status panel of the report
    # mode (the notice banner above the sheet), never on the sheet itself
    # (2026-11-16 list, item 5): protocols may legitimately be focused and
    # partial, and a signed sheet is the printed protocol — not a status log.
    # The JSON/CSV exports keep the status block for the machine reader.
    story.append(Spacer(1, 4 * mm))
    # An empty field list is a real choice: no header table at all, rather than
    # a table that prints the «Patient» placeholder the empty fallback uses.
    if template is None or template.header_fields:
        story.append(_patient_header(document, styles, size, template))
    story.append(Spacer(1, 5 * mm))

    if not document.has_measurements:
        story.append(Paragraph(_xml_escape(tr("report.no_measurements")), styles["note"]))
    show_notes = template is None or template.show_notes
    if template is not None and template.normalized_columns == 2 and len(document.groups) > 1:
        # Item 12: two columns of the same group tables.  The anchored value
        # cells keep working — they record their page position at draw time,
        # inside a column table exactly as inside a single one.
        story.append(_two_column_groups(document, styles, size, anchors=anchors, show_notes=show_notes))
    else:
        for group_index, group in enumerate(document.groups):
            story.extend(
                _group_flowables(
                    group,
                    styles,
                    size,
                    anchors=anchors,
                    group_index=group_index,
                    show_notes=show_notes,
                    gap_before=0.0 if group_index == 0 else _GROUP_GAP,
                )
            )

    conclusion = (document.patient.conclusion or "").strip()
    if conclusion and (template is None or template.show_conclusion):
        # Item 10 of the 2026-11-18 list: the «Заключение» heading used to hug
        # the last table.  A deliberate gap separates it from the measurements,
        # and the heading stays with the first lines of its text instead of
        # being stranded at the bottom of a page.
        story.append(Spacer(1, 8 * mm))
        story.append(
            KeepTogether(
                [
                    Paragraph(_xml_escape(tr("report.conclusion")), styles["group"]),
                    Paragraph(_xml_escape(conclusion).replace("\n", "<br/>"), styles["body"]),
                ]
            )
        )

    if template is None or template.show_signature:
        story.append(Spacer(1, 8 * mm))
        story.append(_signature_block(document, styles))
    if stamp is not None:
        # #624: a signed sheet carries the visual local-EP stamp right under
        # the physician line — honestly labelled as a local app EP, not УКЭП.
        story.append(Spacer(1, 4 * mm))
        story.append(_ep_stamp_block(stamp, styles))
    return story


class _GroupBlock(Flowable):  # type: ignore[misc]  # reportlab ships no type stubs, so its base class is Any
    """The group heading and its table, moved as one block (2026-11-18, п. 2).

    Пункт 2 списка: «Названия таблиц и сами таблицы должны переноситься одним
    блоком при 1–2 колонках».  As separate flowables the heading could land in
    one two-column column (or at the foot of a page) while the table travelled
    on alone.  The block measures and paints the pair as a unit; it only splits
    in the degenerate case of a table taller than a whole column/page, and even
    then the heading stays glued to the first part of the table.
    """

    def __init__(self, title: Paragraph, table: Table, *, gap_before: float = 0.0) -> None:
        super().__init__()
        self._title = title
        self._table = table
        self._gap_before = gap_before
        # Kept as a sequence so generic text extraction can walk the children.
        self._content = (title, table)

    def getSpaceBefore(self) -> float:
        # The inter-group gap hangs off the block, not off a loose spacer after
        # it: a trailing spacer could be split off and open the next column
        # lower than its partner (2026-11-18, item 11).  At the top of a frame
        # (a column or a page) reportlab suppresses spaceBefore, so the first
        # block of every column starts flush and the headings line up.
        return float(self._title.getSpaceBefore()) + self._gap_before

    def getSpaceAfter(self) -> float:
        return float(self._table.getSpaceAfter())

    def wrap(self, aW: float, aH: float) -> tuple[float, float]:
        _title_width, title_height = self._title.wrapOn(self.canv, aW, aH)
        table_width, table_height = self._table.wrapOn(self.canv, aW, aH)
        self._title_height = title_height
        self._table_height = table_height
        self.width = table_width
        self.height = title_height + table_height
        return self.width, self.height

    def draw(self) -> None:
        # ``Flowable.drawOn`` puts (0, 0) at the bottom-left of the block: the
        # table sits there, the heading right above it.
        self._title.drawOn(self.canv, 0, self._table_height)
        self._table.drawOn(self.canv, 0, 0)

    def split(self, aW: float, aH: float) -> list:
        title_height = self._title.wrapOn(self.canv, aW, aH)[1]
        parts = self._table.split(aW, max(aH - title_height, 0.0))
        if not parts:
            return []
        return [_GroupBlock(self._title, parts[0], gap_before=self._gap_before), *parts[1:]]


#: Breathing room between two group blocks of the report body.
_GROUP_GAP = 4 * mm


def _group_flowables(
    group: ReportGroup,
    styles: dict[str, ParagraphStyle],
    size: int,
    *,
    anchors: dict[ValueId, list[PageRect]] | None,
    group_index: int,
    show_notes: bool,
    table_width: float | None = None,
    gap_before: float = 0.0,
) -> list:
    """Title, table and footnotes of one group.

    The heading and the table are one :class:`_GroupBlock` — a column or page
    break falls before or after them, never between (item 2 of the list).  The
    footnotes stay loose flowables after the block: they may wrap to the next
    column, the heading/table may not.  No trailing spacer: the gap between
    groups is the next block's ``spaceBefore`` (item 11), so a column can never
    begin with a leftover gap instead of content.
    """
    title = Paragraph(_xml_escape(group.title), styles["group"])
    table = _group_table(group, styles, size, anchors=anchors, group_index=group_index, width=table_width)
    flowables: list = [_GroupBlock(title, table, gap_before=gap_before)]
    if show_notes:
        for note in group.notes:
            flowables.append(Paragraph(_xml_escape(note), styles["note"]))
    return flowables


def _two_columns_content_width() -> float:
    """Width the two-column layout may use: the page minus its margins.

    ``SimpleDocTemplate`` builds its frame with a 6 pt padding on both sides,
    so a column table that is laid out for the bare content width is ~12 pt
    wider than the frame and the right column runs off the sheet.  The
    balanced-column band adds the padding itself; the number here is the
    frame's inner width.
    """
    return cast(float, A4[0] - 36 * mm - 2 * _FRAME_PADDING)


#: ``reportlab`` pad-каждого frame'а (``BaseDocTemplate`` default ``leftPadding``).
_FRAME_PADDING = 6.0

#: Space between the two columns of the two-column template.
_COLUMN_GAP = 4 * mm


def _two_column_groups(
    document: ReportDocument,
    styles: dict[str, ParagraphStyle],
    size: int,
    *,
    anchors: dict[ValueId, list[PageRect]] | None,
    show_notes: bool,
) -> Flowable:
    """Groups laid out in two height-balanced columns (item 12 of the list).

    The owner's complaint was about the gaps: the historical implementation
    put group 0 next to group 1, group 2 next to group 3 and so on, so a short
    group left a white band under itself while its column partner ran on — and
    a long protocol kept that band on every page.  Here the groups are one
    continuous stream that ``BalancedColumns`` fills column by column, breaking
    to the next column (and the next band) only when the current one is full;
    the first band is balanced so both columns end at roughly the same height.

    ``BalancedColumns`` re-wraps and deep-copies its flowables, so the value
    anchors must survive that: :class:`_AnchorSink` is shared, not copied.
    """
    width = _two_columns_content_width()
    # The group tables are built for one column, not for the page.
    table_width = (width - _COLUMN_GAP) * 0.5
    flowables: list = []
    for group_index, group in enumerate(document.groups):
        flowables.extend(
            _group_flowables(
                group,
                styles,
                size,
                anchors=anchors,
                group_index=group_index,
                show_notes=show_notes,
                table_width=table_width,
                gap_before=0.0 if group_index == 0 else _GROUP_GAP,
            )
        )
    return BalancedColumns(
        flowables,
        nCols=2,
        # A group is kept whole where it fits: the band only starts on the
        # page when this much room is left for it.
        needed=width * 0.25,
        leftPadding=0,
        innerPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        name="report-groups",
        # No overrun of the last column: reportlab's default lets the tail
        # column be up to 10 % taller than its frame, and a band that reaches
        # into the bottom margin is exactly what the owner reported as an
        # empty-looking area.
        endSlack=0,
    )


class _AnchorSink(dict):
    """Value-cell rectangles, keyed by :data:`ValueId`.

    ``BalancedColumns`` deep-copies the flowables it balances, and a copy of the
    sink would swallow the anchors of a copied cell: the caller would lose the
    rectangles of every group after the copy and the «where did this value come
    from» hover of the two-column sheet would be half empty.  Copying the sink
    returns the sink itself — one collector for the whole render.
    """

    def __deepcopy__(self, memo: dict[int, Any]) -> _AnchorSink:
        memo[id(self)] = self
        return self


class _AnchoredParagraph(Paragraph):  # type: ignore[misc]  # reportlab ships no type stubs, so its base class is Any
    """Value cell that records where it was painted (UI-4.0, spec §8.4).

    :class:`Table` draws cell flowables through ``drawOn``, at which point the
    canvas transform is positioned on the cell, so the absolute page position is
    known exactly — no second layout pass and no way for the recorded rectangle
    to drift from what the PDF shows.
    """

    def __init__(
        self,
        text: str,
        style: ParagraphStyle,
        *,
        value_id: ValueId,
        sink: dict[ValueId, list[PageRect]],
    ) -> None:
        super().__init__(text, style)
        self._value_id = value_id
        self._sink = sink

    def drawOn(self, canv: Any, x: float, y: float, _sW: float = 0, **kwargs: Any) -> Any:
        result = super().drawOn(canv, x, y, _sW, **kwargs)
        width = getattr(self, "width", 0.0) or 0.0
        height = getattr(self, "height", 0.0) or 0.0
        _page_width, page_height = getattr(canv, "_pagesize", A4)
        left, bottom = canv.absolutePosition(x, y)
        self._sink.setdefault(self._value_id, []).append(
            PageRect(
                page=canv.getPageNumber() - 1,
                x=left,
                y=page_height - bottom - height,
                w=width,
                h=height,
            )
        )
        return result


def render_report(
    document: ReportDocument,
    *,
    font_size: int = 10,
    template: ReportTemplate | None = None,
    stamp: SignatureStamp | None = None,
    research_banner: bool = True,
) -> RenderedReport:
    """Build the PDF preview and the value-cell anchors in one pass.

    Preview contract for the report mode (UI-4.0, spec §8.4): the returned
    bytes are exactly what :func:`export_report_document_pdf` writes, so the A4
    sheet on screen cannot diverge from the exported document. ``anchors``
    locates every value cell on its page for the "where did this value come
    from" hover; markers that must not print are a separate screen layer and
    are never drawn into the PDF.  ``stamp`` (#624) draws the visual local-EP
    block of a signed sheet.  ``research_banner`` (#418) prints the
    research-use notice under the title; the flag must be the same for the
    preview, the export and the signed render, because the receipt hashes
    exactly the bytes this function produced.

    Failures raise :class:`PdfExportError`, the same safe error as the export.
    """
    try:
        font_name = _register_cyrillic_font(pdfmetrics, TTFont)
        size = max(8, min(16, int(font_size)))
        styles = _report_styles(font_name, size)
        anchors = _AnchorSink()
        story = _report_story(document, styles, size, anchors, template, stamp, research_banner)
        buffer = BytesIO()
        pdf = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
            title=tr("report.title"),
        )
        pdf.build(story)
        return RenderedReport(pdf=buffer.getvalue(), anchors=dict(anchors))
    except Exception:  # reportlab and in-memory buffer boundary  # noqa: BLE001
        raise PdfExportError("pdf_export_failed") from None


@_atomic_pdf_export
def export_report_document_pdf(
    document: ReportDocument,
    output_path: Path,
    *,
    font_size: int = 10,
    template: ReportTemplate | None = None,
    stamp: SignatureStamp | None = None,
    research_banner: bool = True,
) -> Path:
    """Write the structured study protocol to a PDF file and return the path.

    Layout: patient header block, one table per anatomical group, values outside
    the reference range in red, then the conclusion. Everything reflows onto new
    pages through platypus flowables, so a long study still prints correctly.
    The bytes come from :func:`render_report` — the same render the preview
    shows — and the file is published atomically (UI-4 PR-5): a failed export
    leaves an existing report untouched instead of truncating it.  ``stamp``
    (#624) prints the local-EP block into the exported signed sheet;
    ``research_banner`` (#418) prints the research-use notice.
    """
    rendered = render_report(
        document, font_size=font_size, template=template, stamp=stamp, research_banner=research_banner
    )
    output_path.write_bytes(rendered.pdf)
    return output_path


def write_report_pdf(pdf: bytes, output_path: Path) -> Path:
    """Publish already rendered PDF bytes atomically (S3-04, #313).

    Split from :func:`export_report_document_pdf` so a background worker can
    render (the slow part) on its own thread, honour a cancellation request, and
    only then publish — the same all-or-nothing rule, with the same safe error.
    """
    temporary: Path | None = None
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".report-", suffix=".pdf", dir=output_path.parent)
        temporary = Path(name)
        os.close(fd)
        temporary.write_bytes(pdf)
        os.replace(temporary, output_path)
        temporary = None
        return output_path
    except OSError:
        raise PdfExportError("pdf_export_failed") from None
    finally:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)


def _report_styles(font_name: str, font_size: int) -> dict[str, ParagraphStyle]:
    body = ParagraphStyle(
        "ReportBody",
        fontName=font_name,
        fontSize=font_size,
        leading=font_size * 1.35,
    )
    return {
        "title": ParagraphStyle(
            "ReportTitle",
            parent=body,
            fontSize=font_size + 6,
            leading=(font_size + 6) * 1.3,
            alignment=1,
        ),
        "group": ParagraphStyle(
            "ReportGroup",
            parent=body,
            fontSize=font_size + 1,
            leading=(font_size + 1) * 1.4,
            textColor=_GROUP_COLOR,
            spaceBefore=2,
        ),
        "body": body,
        "note": ParagraphStyle("ReportNote", parent=body, textColor=_GROUP_COLOR),
        "small": ParagraphStyle(
            "ReportSmall",
            parent=body,
            fontSize=font_size - 1,
            leading=(font_size - 1) * 1.3,
        ),
    }


def _patient_rows(document: ReportDocument, template: ReportTemplate | None = None) -> list[tuple[str, str]]:
    """Filled-in ``(label, value)`` pairs of the header, in print order.

    Item 12 of the 2026-11-06 list: the template decides which fields take a
    line of the sheet and in what order; a field it does not print is skipped
    even when the study has a value for it.
    """
    patient = document.patient
    rows: list[tuple[str, str]] = []
    order = tuple(template.header_fields) if template is not None else HEADER_FIELDS
    printed = set(order)

    def _add(label_key: str, value: str, field_id: str = "") -> None:
        if field_id and field_id not in printed:
            return
        if (value or "").strip():
            rows.append((tr(label_key), value.strip()))

    _add("report.patient_name", patient.name, FIELD_NAME)
    _add("report.patient_id", patient.patient_id, FIELD_PATIENT_ID)
    _add("report.sex", format_sex(patient.sex) if patient.sex else "", FIELD_SEX)
    _add("report.birth_date", patient.birth_date, FIELD_BIRTH_DATE)
    _add("report.age", patient.age, FIELD_AGE)
    _add("report.study_date", patient.study_date, FIELD_STUDY_DATE)
    if patient.height_cm is not None:
        _add("report.height", f"{patient.height_cm:.0f}", FIELD_HEIGHT)
    if patient.weight_kg is not None:
        _add("report.weight", f"{patient.weight_kg:.0f}", FIELD_WEIGHT)
    if patient.bsa_m2 is not None:
        _add("report.bsa", f"{patient.bsa_m2:.2f}", FIELD_BSA)
    _add("report.institution", patient.institution, FIELD_INSTITUTION)
    _add("report.equipment", patient.equipment, FIELD_EQUIPMENT)
    _add("report.physician", patient.physician, FIELD_PHYSICIAN)
    _add("report.indication", patient.indication, FIELD_INDICATION)
    if template is not None:
        rows = _ordered_rows(rows, order, template)
    return rows


def _ordered_rows(
    rows: list[tuple[str, str]], order: tuple[str, ...], template: ReportTemplate
) -> list[tuple[str, str]]:
    """Sort the printed pairs into the template's field order (item 12)."""
    position = {field_id: index for index, field_id in enumerate(order) if field_id in FIELD_LABEL_KEYS}
    label_of = {tr(FIELD_LABEL_KEYS[field_id]): field_id for field_id in FIELD_LABEL_KEYS}
    return sorted(rows, key=lambda row: position.get(label_of.get(row[0], ""), len(position)))


def _patient_header(
    document: ReportDocument,
    styles: dict[str, ParagraphStyle],
    size: int,
    template: ReportTemplate | None = None,
) -> Table:
    rows = _patient_rows(document, template)
    data: list[list] = []
    # Two label/value pairs per row keeps the header compact on A4.
    for index in range(0, len(rows), 2):
        pair = rows[index : index + 2]
        row: list = []
        for label, value in pair:
            row.append(Paragraph(f"<b>{_xml_escape(label)}:</b> {_xml_escape(value)}", styles["small"]))
        while len(row) < 2:
            row.append(Paragraph("", styles["small"]))
        data.append(row)
    if not data:
        data = [[Paragraph(_xml_escape(tr("report.patient")), styles["small"]), Paragraph("", styles["small"])]]

    width = A4[0] - 36 * mm
    table = Table(data, colWidths=[width * 0.5, width * 0.5])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), styles["small"].fontName),
                ("FONTSIZE", (0, 0), (-1, -1), max(6, size - 1)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                ("LINEBELOW", (0, -1), (-1, -1), 0.5, _GRID_COLOR),
            ]
        )
    )
    return table


def _group_table(
    group: ReportGroup,
    styles: dict[str, ParagraphStyle],
    size: int,
    *,
    anchors: dict[ValueId, list[PageRect]] | None = None,
    group_index: int = 0,
    width: float | None = None,
) -> Table:
    header = [
        Paragraph(f"<b>{_xml_escape(tr('report.col_parameter'))}</b>", styles["small"]),
        Paragraph(f"<b>{_xml_escape(tr('report.col_value'))}</b>", styles["small"]),
        Paragraph(f"<b>{_xml_escape(tr('report.col_norm'))}</b>", styles["small"]),
    ]
    data: list[list] = [header]
    pathology_rows: list[int] = []
    for index, value in enumerate(group.values, start=1):
        text = _xml_escape(value.display_value)
        if value.unit:
            text = f"{text} {_xml_escape(value.unit)}"
        if value.norm_grade:
            # The norm dot of the value, coloured by its gradation (issue 277, §4.7):
            # the same scale the panel rows and the S2 card show.
            fill = grade_fill_hex(value.norm_grade)
            if fill:
                text = f"<font color='{fill}'>●</font> {text}"
        if value.pathological:
            text = f"<font color='#C0392B'><b>{text}</b></font>"
            pathology_rows.append(index)
        value_cell: Paragraph
        if anchors is None:
            value_cell = Paragraph(text, styles["small"])
        else:
            value_cell = _AnchoredParagraph(
                text,
                styles["small"],
                value_id=(group_index, index - 1),
                sink=anchors,
            )
        data.append(
            [
                Paragraph(_xml_escape(value.label), styles["small"]),
                value_cell,
                Paragraph(_xml_escape(value.norm), styles["small"]),
            ]
        )

    if width is None:
        width = A4[0] - 36 * mm
    table = Table(data, colWidths=[width * 0.52, width * 0.26, width * 0.22], repeatRows=1)
    style = [
        ("FONTNAME", (0, 0), (-1, -1), styles["small"].fontName),
        ("FONTSIZE", (0, 0), (-1, -1), max(6, size - 1)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LINEBELOW", (0, 0), (-1, 0), 0.75, _GROUP_COLOR),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, _GRID_COLOR),
    ]
    for row in pathology_rows:
        style.append(("TEXTCOLOR", (0, row), (-1, row), PATHOLOGY_COLOR))
    table.setStyle(TableStyle(style))
    return table


def _signature_block(document: ReportDocument, styles: dict[str, ParagraphStyle]) -> Table:
    physician = (document.patient.physician or "").strip()
    row = [
        Paragraph(f"{_xml_escape(tr('report.physician'))}: {_xml_escape(physician)}", styles["small"]),
        Paragraph(
            f"{_xml_escape(tr('report.study_date'))}: {_xml_escape(document.patient.study_date)}", styles["small"]
        ),
    ]
    width = A4[0] - 36 * mm
    table = Table([row], colWidths=[width * 0.6, width * 0.4])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), styles["small"].fontName),
                ("FONTSIZE", (0, 0), (-1, -1), max(6, styles["small"].fontSize)),
                ("LINEABOVE", (0, 0), (-1, 0), 0.5, _GRID_COLOR),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


def _research_banner_block(styles: dict[str, ParagraphStyle]) -> Table:
    """Research-use notice printed on exported sheets (#418).

    One bordered line under the title: the study has no clinical validation
    yet, so a sheet that leaves the workstation is honestly labelled.  Styled
    like the local-EP stamp block — a quiet, unmissable frame.
    """
    small = styles["small"]
    width = A4[0] - 36 * mm
    table = Table([[Paragraph(_xml_escape(tr("report.research_banner")), small)]], colWidths=[width])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), small.fontName),
                ("FONTSIZE", (0, 0), (-1, -1), max(6, small.fontSize)),
                ("BOX", (0, 0), (-1, -1), 0.8, _GROUP_COLOR),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    return table


def _ep_stamp_block(stamp: SignatureStamp, styles: dict[str, ParagraphStyle]) -> Table:
    """Visual local-EP stamp of a signed sheet (#624).

    Prints the signer (ФИО, должность), the UTC signing time, the Ed25519 key
    fingerprint and the SHA-256 of the signed canonical document — and says
    plainly that this is a local application EP, not a УКЭП.
    """
    small = styles["small"]
    rows = [
        [Paragraph(_xml_escape(tr("report.stamp.title")), styles["group"])],
        [Paragraph(_xml_escape(stamp.signer_label), small)],
        [Paragraph(f"{_xml_escape(tr('report.stamp.signed_at'))}: {_xml_escape(stamp.signed_at)} (UTC)", small)],
        [Paragraph(f"{_xml_escape(tr('report.stamp.key'))}: {_xml_escape(stamp.key_id)}", small)],
        [Paragraph(f"{_xml_escape(tr('report.stamp.document'))}: {_xml_escape(stamp.document_sha256)}", small)],
        [Paragraph(_xml_escape(tr("report.stamp.local_ep")), small)],
    ]
    width = A4[0] - 36 * mm
    table = Table(rows, colWidths=[width])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), small.fontName),
                ("FONTSIZE", (0, 0), (-1, -1), max(6, small.fontSize)),
                ("BOX", (0, 0), (-1, -1), 0.8, _GROUP_COLOR),
                ("LINEABOVE", (0, 0), (-1, 0), 0.8, _GROUP_COLOR),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    return table


class _FontRegistry(Protocol):
    def registerFont(self, font: object) -> None: ...


def _register_cyrillic_font(pdfmetrics: _FontRegistry, TTFont: Callable[..., object]) -> str:
    font_path = report_cyrillic_font_path()
    pdfmetrics.registerFont(TTFont("ReportCyrillic", str(font_path)))
    return "ReportCyrillic"
