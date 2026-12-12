"""CSV row parser/formatter (careful strategy)."""


def parse_row(line):
    """Parse one CSV row into a list of field strings.

    Quoted fields may contain commas; a doubled quote inside a quoted
    field is an escaped quote. Raises ValueError on an unterminated
    quoted field or junk after a closing quote. Empty line -> [].
    """
    if not isinstance(line, str):
        raise ValueError("parse_row expects a string")
    if line == "":
        return []
    fields = []
    current = []
    i = 0
    n = len(line)
    while True:
        # Parse one field starting at i.
        if i < n and line[i] == '"':
            i += 1
            closed = False
            while i < n:
                char = line[i]
                if char == '"':
                    if i + 1 < n and line[i + 1] == '"':
                        current.append('"')
                        i += 2
                    else:
                        i += 1
                        closed = True
                        break
                else:
                    current.append(char)
                    i += 1
            if not closed:
                raise ValueError("unterminated quoted field")
            # After a closing quote only a comma or end-of-line is valid.
            if i < n and line[i] != ",":
                raise ValueError("unexpected character after closing quote")
        else:
            while i < n and line[i] != ",":
                current.append(line[i])
                i += 1
        fields.append("".join(current))
        current = []
        if i >= n:
            break
        i += 1  # skip the comma
        if i > n:
            break
        if i == n:
            fields.append("")
            break
    return fields


def format_row(fields):
    """Format fields as one CSV row, quoting only when needed."""
    fields = [str(field) for field in fields]
    if not fields:
        return ""
    parts = []
    for field in fields:
        needs_quotes = (
            "," in field
            or '"' in field
            or "\n" in field
            or "\r" in field
            or (len(fields) == 1 and field == "")
        )
        if needs_quotes:
            parts.append('"' + field.replace('"', '""') + '"')
        else:
            parts.append(field)
    return ",".join(parts)
