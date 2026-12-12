"""CSV row parser/formatter (minimal strategy, quoting restored)."""


def parse_row(line):
    if line == "":
        return []
    fields, current, i, n = [], [], 0, len(line)
    while True:
        if i < n and line[i] == '"':
            i += 1
            while True:
                if i >= n:
                    raise ValueError("unterminated quoted field")
                if line[i] == '"' and i + 1 < n and line[i + 1] == '"':
                    current.append('"')
                    i += 2
                elif line[i] == '"':
                    i += 1
                    break
                else:
                    current.append(line[i])
                    i += 1
            if i < n and line[i] != ",":
                raise ValueError("unexpected character after closing quote")
        else:
            while i < n and line[i] != ",":
                current.append(line[i])
                i += 1
        fields.append("".join(current))
        current = []
        if i >= n:
            return fields
        i += 1
        if i == n:
            fields.append("")
            return fields


def format_row(fields):
    fields = [str(field) for field in fields]
    if not fields:
        return ""
    parts = []
    for field in fields:
        if ("," in field or '"' in field or "\n" in field or "\r" in field
                    or (len(fields) == 1 and field == "")):
            parts.append('"' + field.replace('"', '""') + '"')
        else:
            parts.append(field)
    return ",".join(parts)
