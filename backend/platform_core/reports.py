from __future__ import annotations

"""HTML and one-page PDF used by demonstration executors. Values are escaped."""

import html


def render_html(*, title: str, banner: bool, sections: list[tuple[str, list[str]]]) -> bytes:
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f"<title>{html.escape(title)}</title>",
        "<style>",
        "body{font-family:Georgia,serif;color:#1e2430;margin:2rem;line-height:1.45}",
        "h1{font-size:1.4rem} h2{font-size:1.05rem;margin-top:1.4rem}",
        ".banner{border:1px solid #8a3b12;color:#8a3b12;padding:0.75rem 1rem}",
        "li{margin:0.2rem 0}",
        "</style></head><body>",
        f"<h1>{html.escape(title)}</h1>",
    ]
    if banner:
        parts.append('<p class="banner">Not for clinical use.</p>')
    for heading, lines in sections:
        parts.append(f"<h2>{html.escape(heading)}</h2><ul>")
        for line in lines:
            parts.append(f"<li>{html.escape(line)}</li>")
        parts.append("</ul>")
    parts.append("</body></html>")
    return "\n".join(parts).encode("utf-8")


def render_pdf(*, title: str, banner: bool, sections: list[tuple[str, list[str]]]) -> bytes:
    lines = [title, ""]
    if banner:
        lines.append("Not for clinical use.")
        lines.append("")
    for heading, body in sections:
        lines.append(heading)
        lines.extend(f"- {item}" for item in body)
        lines.append("")
    lines = lines[:42]
    if len(lines) == 42:
        lines.append("Open the HTML report for the full demonstration text.")
    return _one_page_pdf(lines)


def _one_page_pdf(lines: list[str]) -> bytes:
    commands = ["BT", "/F1 11 Tf", "50 780 Td", "14 TL"]
    first = True
    for line in lines:
        safe = (
            line.replace("\\", "\\\\")
            .replace("(", "\\(")
            .replace(")", "\\)")
            .encode("latin-1", errors="replace")
            .decode("latin-1")
        )
        if first:
            commands.append(f"({safe}) Tj")
            first = False
        else:
            commands.append("T*")
            commands.append(f"({safe}) Tj")
    commands.append("ET")
    stream = "\n".join(commands).encode("latin-1")
    objects: list[bytes] = []

    def add(body: str | bytes) -> None:
        payload = body if isinstance(body, bytes) else body.encode("latin-1")
        objects.append(payload)

    add("1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n")
    add("2 0 obj<< /Type /Pages /Count 1 /Kids [3 0 R] >>endobj\n")
    add("3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj\n")
    add(b"4 0 obj<< /Length " + str(len(stream)).encode("ascii") + b" >>stream\n" + stream + b"\nendstream\nendobj\n")
    add("5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\n")

    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj".encode("ascii"))
        output.extend(body if body.startswith(b"<<") or body.startswith(b"4") else body)
        # bodies already contain their object header. Rewrite cleanly instead.
    return _build_pdf(stream)


def _build_pdf(stream: bytes) -> bytes:
    chunks: list[bytes] = [b"%PDF-1.4\n"]
    offsets = [0]

    def add(obj: bytes) -> None:
        offsets.append(sum(len(part) for part in chunks))
        chunks.append(obj)

    add(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    add(b"2 0 obj\n<< /Type /Pages /Count 1 /Kids [3 0 R] >>\nendobj\n")
    add(
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
    )
    add(b"4 0 obj\n<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream\nendobj\n")
    add(b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    xref_at = sum(len(part) for part in chunks)
    xref = [f"xref\n0 {len(offsets)}\n", "0000000000 65535 f \n"]
    for offset in offsets[1:]:
        xref.append(f"{offset:010d} 00000 n \n")
    trailer = (
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
    )
    return b"".join(chunks) + "".join(xref).encode("ascii") + trailer.encode("ascii")
