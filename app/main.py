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
    """Returns (root_page, col_names) for all tables from sqlite_schema on page 1."""
    page = read_page(f, 1)
    # Page 1: 100-byte file header, then btree header at offset 100
    cell_count = struct.unpack(">H", page[103:105])[0]
    tables = {}
    for i in range(cell_count):
        ptr = struct.unpack(">H", page[108 + i*2:110 + i*2])[0]
        payload_size, n1 = parse_varint(page, ptr)
        rowid, n2   = parse_varint(page, ptr + n1)
        payload_start = ptr + n1 + n2
        payload = page[payload_start:payload_start + payload_size]
        row = parse_record(payload)
        # row: [type, name, tbl_name, rootpage, sql]
        if len(row) >= 5 and row[0] == 'table' and row[4]:
            tbl  = row[2]
            root = row[3]
            sql  = row[4]
            cols = parse_cols(sql)
            tables[tbl] = (root, cols)
    return tables

def parse_cols(sql):
    """Extract column names in order from CREATE TABLE sql."""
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
        name = part.split()[0].strip('`"[]')
        cols.append(name)
    return cols

def traverse(f, page_num, col_idx, where_value, name_idx, rowid_is_id):
    page = read_page(f, page_num)
    # Offset 0 for all pages (page 1's 100-byte header is already skipped
    # because sqlite_schema lives on page 1 but superheroes lives on page 2+)
    offset = 0
    page_type = page[offset]
    cell_count = struct.unpack(">H", page[offset+3:offset+5])[0]

    if page_type == 13:  # leaf
        cell_ptr_array = offset + 8
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[cell_ptr_array + i*2:cell_ptr_array + i*2 + 2])[0]
            payload_size, n1 = parse_varint(page, ptr)
            rowid,        n2 = parse_varint(page, ptr + n1)
            payload_start    = ptr + n1 + n2
            payload = page[payload_start:payload_start + payload_size]
            row = parse_record(payload)

            if col_idx < len(row) and row[col_idx] == where_value:
                id_val   = rowid if rowid_is_id else (row[0] if row else rowid)
                name_val = row[name_idx] if name_idx < len(row) else ""
                print(f"{id_val}|{name_val}")

    elif page_type == 5:  # interior
        cell_ptr_array = offset + 12
        for i in range(cell_count):
            ptr   = struct.unpack(">H", page[cell_ptr_array + i*2:cell_ptr_array + i*2 + 2])[0]
            child = struct.unpack(">I", page[ptr:ptr+4])[0]
            traverse(f, child, col_idx, where_value, name_idx, rowid_is_id)
        right_most = struct.unpack(">I", page[offset+8:offset+12])[0]
        traverse(f, right_most, col_idx, where_value, name_idx, rowid_is_id)

def main():
    db_file  = sys.argv[1]
    query    = sys.argv[2]

    sel, rest       = query.split("FROM", 1)
    select_cols     = [c.strip() for c in sel.replace("SELECT","").strip().split(",")]
    tbl_part, where = rest.split("WHERE", 1)
    table_name      = tbl_part.strip()
    lhs, rhs        = where.strip().split("=", 1)
    where_column    = lhs.strip()
    where_value     = rhs.strip().strip("'")

    with open(db_file, "rb") as f:
        tables = get_schema(f)
        root, cols = tables[table_name]

        # Detect rowid alias: INTEGER PRIMARY KEY col is not stored in record
        # cols[0] = 'id', record[0] = 'name', record[1] = 'eye_color', etc.
        rowid_is_id = cols[0].lower() == 'id'

        def to_rec(col_name):
            idx = cols.index(col_name)
            return idx - 1 if rowid_is_id else idx

        col_idx  = to_rec(where_column)
        name_idx = to_rec(select_cols[1]) if len(select_cols) > 1 else 0

        traverse(f, root, col_idx, where_value, name_idx, rowid_is_id)

if __name__ == "__main__":
    main()