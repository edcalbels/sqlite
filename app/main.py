import sys
import struct
import re

PAGE_SIZE = 4096

def read_page(f, page_num):
    f.seek((page_num - 1) * PAGE_SIZE)
    return f.read(PAGE_SIZE)

def parse_varint(data, offset):
    val = 0
    for i in range(9):
        byte = data[offset + i]
        val = (val << 7) | (byte & 0x7F)
        if byte < 128:
            return val, i + 1
    return val, 9

def parse_record(payload):
    header_size, n = parse_varint(payload, 0)
    offset = n
    serial_types = []
    read = n
    while read < header_size:
        t, sz = parse_varint(payload, offset)
        serial_types.append(t)
        offset += sz
        read += sz
    values = []
    body_offset = header_size
    for t in serial_types:
        if t == 0:
            values.append(None)
        elif t == 1:
            values.append(struct.unpack(">b", payload[body_offset:body_offset+1])[0]); body_offset += 1
        elif t == 2:
            values.append(struct.unpack(">h", payload[body_offset:body_offset+2])[0]); body_offset += 2
        elif t == 3:
            values.append(int.from_bytes(payload[body_offset:body_offset+3], "big", signed=True)); body_offset += 3
        elif t == 4:
            values.append(struct.unpack(">i", payload[body_offset:body_offset+4])[0]); body_offset += 4
        elif t == 5:
            values.append(int.from_bytes(payload[body_offset:body_offset+6], "big", signed=True)); body_offset += 6
        elif t == 6:
            values.append(struct.unpack(">q", payload[body_offset:body_offset+8])[0]); body_offset += 8
        elif t == 7:
            values.append(struct.unpack(">d", payload[body_offset:body_offset+8])[0]); body_offset += 8
        elif t == 8:
            values.append(0)
        elif t == 9:
            values.append(1)
        elif t >= 13 and t % 2 == 1:
            length = (t - 13) // 2
            values.append(payload[body_offset:body_offset+length].decode("utf-8", errors="replace")); body_offset += length
        elif t >= 12 and t % 2 == 0:
            length = (t - 12) // 2
            values.append(payload[body_offset:body_offset+length]); body_offset += length
        else:
            values.append(None)
    return values

def get_schema(f):
    page = read_page(f, 1)
    cell_count = struct.unpack(">H", page[103:105])[0]
    tables = {}
    for i in range(cell_count):
        ptr = struct.unpack(">H", page[108 + i*2:110 + i*2])[0]
        payload_size, n1 = parse_varint(page, ptr)
        rowid, n2 = parse_varint(page, ptr + n1)
        payload_start = ptr + n1 + n2
        payload = page[payload_start:payload_start + payload_size]
        row = parse_record(payload)
        if len(row) >= 5 and row[0] == 'table' and row[4]:
            tables[row[2]] = (row[3], parse_cols(row[4]))
    return tables

def parse_cols(sql):
    start = sql.index('(') + 1
    end   = sql.rindex(')')
    cols  = []
    for part in sql[start:end].split(','):
        part = part.strip()
        if not part:
            continue
        upper = part.upper()
        if any(upper.startswith(k) for k in ('PRIMARY KEY', 'UNIQUE', 'CHECK', 'FOREIGN')):
            continue
        cols.append(part.split()[0].strip('`"[]'))
    return cols

def count_rows(f, page_num):
    page = read_page(f, page_num)
    page_type = page[0]
    cell_count = struct.unpack(">H", page[3:5])[0]

    if page_type == 13:
        return cell_count
    elif page_type == 5:
        total = 0
        for i in range(cell_count):
            ptr   = struct.unpack(">H", page[12 + i*2:14 + i*2])[0]
            child = struct.unpack(">I", page[ptr:ptr+4])[0]
            total += count_rows(f, child)
        right_most = struct.unpack(">I", page[8:12])[0]
        total += count_rows(f, right_most)
        return total
    return 0

def traverse(f, page_num, col_idx, where_value, selected_indices):
    page = read_page(f, page_num)
    page_type = page[0]
    cell_count = struct.unpack(">H", page[3:5])[0]

    if page_type == 13:
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[8 + i*2:10 + i*2])[0]
            payload_size, n1 = parse_varint(page, ptr)
            rowid,        n2 = parse_varint(page, ptr + n1)
            payload_start    = ptr + n1 + n2
            payload = page[payload_start:payload_start + payload_size]
            row = parse_record(payload)

            match = (col_idx == -1) or (col_idx < len(row) and row[col_idx] == where_value)

            if match:
                out = []
                for idx in selected_indices:
                    if idx < 0 or idx >= len(row):
                        out.append("")
                    elif row[idx] is None:
                        out.append(str(rowid))
                    else:
                        out.append(str(row[idx]))
                print("|".join(out))

    elif page_type == 5:
        for i in range(cell_count):
            ptr   = struct.unpack(">H", page[12 + i*2:14 + i*2])[0]
            child = struct.unpack(">I", page[ptr:ptr+4])[0]
            traverse(f, child, col_idx, where_value, selected_indices)
        right_most = struct.unpack(">I", page[8:12])[0]
        traverse(f, right_most, col_idx, where_value, selected_indices)

def main():







    if query == ".dbinfo":
        with open(db_file, "rb") as f:
            header = f.read(100)

        page_size = struct.unpack(">H", header[16:18])[0]

        if page_size == 1:
            page_size = 65536

        file_size = f.seek(0, 2)
        page_count = file_size // page_size

        print(f"database page size: {page_size}")
        print(f"number of pages: {page_count}")

    return
    db_file = sys.argv[1]
    query   = sys.argv[2]

    # Handle .tables command
    if query.strip() == ".tables":
        with open(db_file, "rb") as f:
            tables = get_schema(f)
        print(" ".join(sorted(tables.keys())))
        return

    parts       = re.split(r'\bFROM\b', query, flags=re.IGNORECASE, maxsplit=1)
    sel         = re.sub(r'(?i)^select\s+', '', parts[0]).strip()
    select_cols = [c.strip() for c in sel.split(",")]

    rest        = parts[1].strip()
    where_parts = re.split(r'\bWHERE\b', rest, flags=re.IGNORECASE, maxsplit=1)
    table_name  = where_parts[0].strip()

    where_column = None
    where_value  = None
    if len(where_parts) > 1:
        lhs, rhs     = where_parts[1].strip().split("=", 1)
        where_column = lhs.strip()
        where_value  = rhs.strip().strip("'")

    with open(db_file, "rb") as f:
        tables = get_schema(f)
        root, cols = tables[table_name]

        # Handle COUNT(*)
        if len(select_cols) == 1 and re.match(r'(?i)count\(\*\)', select_cols[0]):
            print(count_rows(f, root))
            return

        col_idx          = cols.index(where_column) if where_column else -1
        selected_indices = [cols.index(c) if c in cols else -1 for c in select_cols]

        traverse(f, root, col_idx, where_value, selected_indices)

if __name__ == "__main__":
    main()