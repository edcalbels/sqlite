import sys
import struct
import re

def get_page_size(f):
    f.seek(16)
    raw = struct.unpack(">H", f.read(2))[0]
    return 65536 if raw == 1 else raw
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

def get_schema_full(f):
    page = read_page(f, 1)
    cell_count = struct.unpack(">H", page[103:105])[0]
    objects = {}
    for i in range(cell_count):
        ptr = struct.unpack(">H", page[108 + i*2:110 + i*2])[0]
        if ptr == 0 or ptr >= PAGE_SIZE:
            continue
        try:
            payload_size, n1 = parse_varint(page, ptr)
            if ptr + n1 >= PAGE_SIZE:
                continue
            rowid, n2 = parse_varint(page, ptr + n1)
            payload_start = ptr + n1 + n2
            if payload_start >= PAGE_SIZE:
                continue
            payload = page[payload_start:payload_start + payload_size]
            row = parse_record(payload)
            if len(row) >= 4:
                obj_type = row[0]
                obj_name = row[1]
                rootpage = row[3]
                sql      = row[4] if len(row) > 4 else None
                cols = parse_cols(sql) if sql and obj_type == 'table' else []
                objects[obj_name] = (obj_type, rootpage, cols)
        except Exception:
            continue
    return objects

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

def index_scan(f, index_root, search_value):
    """Use index B-tree to find rowids. Prunes branches using sort order."""
    rowids = []
    _index_traverse(f, index_root, search_value, rowids)
    return rowids

def _index_traverse(f, page_num, search_value, rowids):
    page = read_page(f, page_num)
    page_type = page[0]
    cell_count = struct.unpack(">H", page[3:5])[0]

    if page_type == 10:  # index leaf
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[8 + i*2:10 + i*2])[0]
            payload_size, n1 = parse_varint(page, ptr)
            payload = page[ptr + n1:ptr + n1 + payload_size]
            row = parse_record(payload)
            if row and row[0] == search_value:
                rowids.append(row[1])

    elif page_type == 2:  # index interior
        for i in range(cell_count):
            ptr   = struct.unpack(">H", page[12 + i*2:14 + i*2])[0]
            child = struct.unpack(">I", page[ptr:ptr+4])[0]
            payload_size, n1 = parse_varint(page, ptr + 4)
            payload = page[ptr + 4 + n1:ptr + 4 + n1 + payload_size]
            row = parse_record(payload)
            cell_val = row[0] if row else None

            # Prune: only descend left of cell if search <= cell_val
            if cell_val is None or search_value <= cell_val:
                _index_traverse(f, child, search_value, rowids)

            # Collect this cell's rowid if it matches
            if cell_val == search_value and len(row) >= 2:
                rowids.append(row[1])

            # Stop descending right siblings if we've passed search_value
            if cell_val is not None and search_value < cell_val:
                return

        # Descend rightmost child only if we haven't pruned
        right_most = struct.unpack(">I", page[8:12])[0]
        _index_traverse(f, right_most, search_value, rowids)

def fetch_row_by_rowid(f, table_root, target_rowid):
    """O(log n) rowid lookup via table B-tree."""
    page_num = table_root
    while True:
        page = read_page(f, page_num)
        page_type = page[0]
        cell_count = struct.unpack(">H", page[3:5])[0]

        if page_type == 13:  # leaf
            for i in range(cell_count):
                ptr = struct.unpack(">H", page[8 + i*2:10 + i*2])[0]
                payload_size, n1 = parse_varint(page, ptr)
                rowid,        n2 = parse_varint(page, ptr + n1)
                if rowid == target_rowid:
                    payload_start = ptr + n1 + n2
                    payload = page[payload_start:payload_start + payload_size]
                    return rowid, parse_record(payload)
            return None, None

        elif page_type == 5:  # interior
            # Find correct child using rowid keys
            next_page = struct.unpack(">I", page[8:12])[0]  # rightmost default
            for i in range(cell_count):
                ptr   = struct.unpack(">H", page[12 + i*2:14 + i*2])[0]
                child = struct.unpack(">I", page[ptr:ptr+4])[0]
                key, _ = parse_varint(page, ptr + 4)
                if target_rowid <= key:
                    next_page = child
                    break
            page_num = next_page
        else:
            return None, None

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
    global PAGE_SIZE
    db_file = sys.argv[1]
    query   = sys.argv[2]

    with open(db_file, "rb") as f:
        PAGE_SIZE = get_page_size(f)

    if query.strip() == ".tables":
        with open(db_file, "rb") as f:
            objects = get_schema_full(f)
        tables = [n for n, (t, _, _) in objects.items() if t == 'table' and not n.startswith('sqlite_')]
        print(" ".join(sorted(tables)))
        return

    if query.strip() == ".dbinfo":
        with open(db_file, "rb") as f:
            data = f.read(100)
            objects = get_schema_full(f)
        raw = struct.unpack(">H", data[16:18])[0]
        page_size = 65536 if raw == 1 else raw
        tables = [n for n, (t, _, _) in objects.items() if t == 'table']
        print(f"database page size: {page_size}")
        print(f"number of tables: {len(tables)}")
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
        objects = get_schema_full(f)
        _, table_root, cols = objects[table_name]

        if len(select_cols) == 1 and re.match(r'(?i)count\(\*\)', select_cols[0]):
            print(count_rows(f, table_root))
            return

        selected_indices = [cols.index(c) if c in cols else -1 for c in select_cols]

        # Find index for where_column
        index_root = None
        if where_column:
            for obj_name, (obj_type, rootpage, _) in objects.items():
                if obj_type == 'index' and table_name in obj_name and where_column in obj_name:
                    index_root = rootpage
                    break

        if where_column and index_root:
            rowids = index_scan(f, index_root, where_value)
            for rowid in rowids:
                actual_rowid, row = fetch_row_by_rowid(f, table_root, rowid)
                if row is not None:
                    out = []
                    for idx in selected_indices:
                        if idx < 0 or idx >= len(row):
                            out.append("")
                        elif row[idx] is None:
                            out.append(str(actual_rowid))
                        else:
                            out.append(str(row[idx]))
                    print("|".join(out))
        else:
            col_idx = cols.index(where_column) if where_column else -1
            traverse(f, table_root, col_idx, where_value, selected_indices)

if __name__ == "__main__":
    main()