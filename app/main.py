import sys
import struct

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
            values.append(struct.unpack(">b", payload[body_offset:body_offset+1])[0])
            body_offset += 1
        elif t == 2:
            values.append(struct.unpack(">h", payload[body_offset:body_offset+2])[0])
            body_offset += 2
        elif t == 3:
            values.append(int.from_bytes(payload[body_offset:body_offset+3], "big", signed=True))
            body_offset += 3
        elif t == 4:
            values.append(struct.unpack(">i", payload[body_offset:body_offset+4])[0])
            body_offset += 4
        elif t == 5:
            values.append(int.from_bytes(payload[body_offset:body_offset+6], "big", signed=True))
            body_offset += 6
        elif t == 6:
            values.append(struct.unpack(">q", payload[body_offset:body_offset+8])[0])
            body_offset += 8
        elif t == 7:
            values.append(struct.unpack(">d", payload[body_offset:body_offset+8])[0])
            body_offset += 8
        elif t == 8:
            values.append(0)
        elif t == 9:
            values.append(1)
        elif t >= 13 and t % 2 == 1:
            length = (t - 13) // 2
            values.append(payload[body_offset:body_offset+length].decode("utf-8", errors="replace"))
            body_offset += length
        elif t >= 12 and t % 2 == 0:
            length = (t - 12) // 2
            values.append(payload[body_offset:body_offset+length])
            body_offset += length
        else:
            values.append(None)

    return values


def read_schema(f):
    """Read sqlite_schema from page 1 and return {table_name: [col_names]}"""
    page = read_page(f, 1)
    # Page 1 has a 100-byte file header, so the page header starts at offset 100
    page_type = page[100]
    cell_count = struct.unpack(">H", page[103:105])[0]

    schemas = {}

    for i in range(cell_count):
        ptr = struct.unpack(">H", page[108 + i*2:110 + i*2])[0]

        payload_size, n1 = parse_varint(page, ptr)
        rowid, n2 = parse_varint(page, ptr + n1)
        payload_start = ptr + n1 + n2
        payload = page[payload_start:payload_start + payload_size]

        row = parse_record(payload)
        # sqlite_schema: type, name, tbl_name, rootpage, sql
        if len(row) >= 5 and row[0] == 'table':
            tbl_name = row[2]
            sql = row[4]
            if sql:
                cols = parse_columns_from_sql(sql)
                schemas[tbl_name] = cols

    return schemas


def parse_columns_from_sql(sql):
    """Extract ordered column names from CREATE TABLE sql."""
    # Find content between first ( and last )
    start = sql.index('(') + 1
    end = sql.rindex(')')
    body = sql[start:end]

    cols = []
    for part in body.split(','):
        part = part.strip()
        if not part:
            continue
        # Skip table constraints
        upper = part.upper()
        if upper.startswith('PRIMARY KEY') or upper.startswith('UNIQUE') or upper.startswith('CHECK') or upper.startswith('FOREIGN'):
            continue
        # First token is the column name (may be quoted)
        token = part.split()[0].strip('`"[]')
        cols.append(token)

    return cols


def traverse(f, page_num, col_idx, where_value, name_idx, id_col, page1_offset=0):
    page = read_page(f, page_num)
    base = page1_offset  # 100 for page 1, 0 for others
    page_type = page[base]
    cell_count = struct.unpack(">H", page[base+3:base+5])[0]

    if page_type == 13:  # leaf
        cell_ptr_start = base + 8
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[cell_ptr_start + i*2:cell_ptr_start + i*2 + 2])[0]
            payload_size, n1 = parse_varint(page, ptr)
            rowid, n2 = parse_varint(page, ptr + n1)
            payload_start = ptr + n1 + n2
            payload = page[payload_start:payload_start + payload_size]
            row = parse_record(payload)

            if col_idx < len(row) and row[col_idx] == where_value:
                # id: use rowid if id col is INTEGER PRIMARY KEY alias, else row[id_col]
                id_val = rowid if id_col == -1 else (row[id_col] if id_col < len(row) else rowid)
                name_val = row[name_idx] if name_idx < len(row) else ""
                print(f"{id_val}|{name_val}")

    elif page_type == 5:  # interior
        cell_ptr_start = base + 12
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[cell_ptr_start + i*2:cell_ptr_start + i*2 + 2])[0]
            child = struct.unpack(">I", page[ptr:ptr+4])[0]
            traverse(f, child, col_idx, where_value, name_idx, id_col)

        right_most = struct.unpack(">I", page[base+8:base+12])[0]
        traverse(f, right_most, col_idx, where_value, name_idx, id_col)


def find_root_page(f, table_name):
    """Find root page number for a table from sqlite_schema."""
    page = read_page(f, 1)
    cell_count = struct.unpack(">H", page[103:105])[0]

    for i in range(cell_count):
        ptr = struct.unpack(">H", page[108 + i*2:110 + i*2])[0]
        payload_size, n1 = parse_varint(page, ptr)
        rowid, n2 = parse_varint(page, ptr + n1)
        payload_start = ptr + n1 + n2
        payload = page[payload_start:payload_start + payload_size]
        row = parse_record(payload)

        if len(row) >= 4 and row[0] == 'table' and row[2] == table_name:
            return row[3]  # rootpage

    return 1


def main():
    db_file = sys.argv[1]
    query = sys.argv[2]

    # Parse: SELECT col1, col2 FROM table WHERE col = 'val'
    select_part, rest = query.split("FROM", 1)
    select_cols = [c.strip() for c in select_part.replace("SELECT", "").strip().split(",")]

    from_part, where_raw = rest.split("WHERE", 1)
    table_name = from_part.strip()

    lhs, rhs = where_raw.strip().split("=", 1)
    where_column = lhs.strip()
    where_value = rhs.strip().strip("'")

    with open(db_file, "rb") as f:
        schemas = read_schema(f)
        cols = schemas.get(table_name, [])

        # Check if 'id' is INTEGER PRIMARY KEY (rowid alias) — not stored in record
        # In that case record cols start from index 1 of schema, mapped to record index 0
        # Simplest: try col index in record = schema_index (works if no rowid alias)
        # For rowid alias: schema has 'id' at 0, but record doesn't store it
        # So record[0] = schema[1], record[1] = schema[2], etc.

        # Detect rowid alias: if first col is 'id' and table has INTEGER PRIMARY KEY
        is_rowid_alias = cols[0].lower() == 'id' if cols else False

        def schema_to_record_idx(col_name):
            if col_name not in cols:
                return -1
            si = cols.index(col_name)
            if is_rowid_alias:
                if si == 0:
                    return -1  # it's the rowid
                return si - 1
            return si

        col_idx = schema_to_record_idx(where_column)
        name_idx = schema_to_record_idx(select_cols[1]) if len(select_cols) > 1 else 0
        id_col = -1 if (is_rowid_alias and select_cols[0].lower() == 'id') else schema_to_record_idx(select_cols[0])

        root_page = find_root_page(f, table_name)
        traverse(f, root_page, col_idx, where_value, name_idx, id_col)


if __name__ == "__main__":
    main()