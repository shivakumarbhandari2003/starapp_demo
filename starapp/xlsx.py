"""A minimal .xlsx writer on the standard library (no extra dependency, works in the offline bundle too).

Text goes in as inline strings, so a cell can never be read as a formula; numbers stay numbers so they can be summed. Every sheet gets a styled,
frozen header row with filters and columns sized to their content."""
import io
import re
import zipfile
from typing import Any, List, Sequence, Tuple
from xml.sax.saxutils import escape, quoteattr

Sheet = Tuple[str, Sequence[str], Sequence[Sequence[Any]]]          # (name, column headings, rows)

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")             # not allowed in XML
_MAX_WIDTH = 60
_HEADER_STYLE, _BODY_STYLE = 1, 2
_NS = "http://schemas.openxmlformats.org"

_STYLES = f"""<styleSheet xmlns="{_NS}/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF17345C"/></patternFill></fill></fills>
<borders count="2"><border/><border><left style="thin"><color rgb="FF9DB7D5"/></left><right style="thin"><color rgb="FF9DB7D5"/></right>
<top style="thin"><color rgb="FF9DB7D5"/></top><bottom style="thin"><color rgb="FF9DB7D5"/></bottom></border></borders>
<cellStyleXfs count="1"><xf/></cellStyleXfs>
<cellXfs count="3"><xf/>
<xf fontId="1" fillId="2" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center"/></xf>
<xf borderId="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf></cellXfs>
</styleSheet>"""


def _column(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def _cell(ref: str, value: Any, style: int) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    text = escape(_CONTROL.sub("", "" if value is None else str(value)))
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def _sheet_xml(headings: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    table: List[Sequence[Any]] = [headings, *rows]
    widths = [min(_MAX_WIDTH, max(len(str(r[i] if r[i] is not None else "")) for r in table) + 4) for i in range(len(headings))]
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
    data = "".join(f'<row r="{n}">' + "".join(_cell(f"{_column(i)}{n}", v, _HEADER_STYLE if n == 1 else _BODY_STYLE) for i, v in enumerate(row)) + "</row>"
                   for n, row in enumerate(table, 1))
    return (f'<worksheet xmlns="{_NS}/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0">'
            f'<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
            f'<cols>{cols}</cols><sheetData>{data}</sheetData><autoFilter ref="A1:{_column(len(headings) - 1)}{len(table)}"/></worksheet>')


def workbook(sheets: Sequence[Sheet]) -> bytes:
    """The .xlsx file holding `sheets`, in order."""
    numbers = range(1, len(sheets) + 1)
    main = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    types = (f'<Types xmlns="{_NS}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             f'<Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="{main}.sheet.main+xml"/>'
             f'<Override PartName="/xl/styles.xml" ContentType="{main}.styles+xml"/>'
             + "".join(f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="{main}.worksheet+xml"/>' for n in numbers) + "</Types>")
    rel = f"{_NS}/officeDocument/2006/relationships"
    root_rels = f'<Relationships xmlns="{_NS}/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
    book = (f'<workbook xmlns="{_NS}/spreadsheetml/2006/main" xmlns:r="{rel}"><sheets>'
            + "".join(f'<sheet name={quoteattr(name[:31])} sheetId="{n}" r:id="rId{n}"/>' for n, (name, _h, _r) in zip(numbers, sheets)) + "</sheets></workbook>")
    book_rels = (f'<Relationships xmlns="{_NS}/package/2006/relationships">'
                 + "".join(f'<Relationship Id="rId{n}" Type="{rel}/worksheet" Target="worksheets/sheet{n}.xml"/>' for n in numbers)
                 + f'<Relationship Id="rId{len(sheets) + 1}" Type="{rel}/styles" Target="styles.xml"/></Relationships>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path, text in (("[Content_Types].xml", types), ("_rels/.rels", root_rels), ("xl/workbook.xml", book), ("xl/_rels/workbook.xml.rels", book_rels),
                           ("xl/styles.xml", _STYLES)):
            z.writestr(path, text)
        for n, (_name, headings, rows) in zip(numbers, sheets):
            z.writestr(f"xl/worksheets/sheet{n}.xml", _sheet_xml(headings, rows))
    return out.getvalue()
