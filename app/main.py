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
            # serial type 0 = NULL, no bytes consumed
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
            text = payload[body_offset:body_offset+length].decode("utf-8", errors="replace")
            values.append(text)
            body_offset += length
        elif t >= 12 and t % 2 == 0:
            length = (t - 12) // 2
            values.append(payload[body_offset:body_offset+length])
            body_offset += length
        else:
            values.append(None)

    return values


def get_column_index(where_column):
    # Schema: id (rowid alias - NOT in record), name, eye_color, hair_color, ...
    # So record columns are: [name=0, eye_color=1, hair_color=2, ...]
    column_map = {
        "name": 0,
        "eye_color": 1,
        "hair_color": 2,
    }
    return column_map.get(where_column, -1)


def traverse(f, page_num, where_column, where_value, col_idx):
    page = read_page(f, page_num)
    page_type = page[0]
    cell_count = struct.unpack(">H", page[3:5])[0]

    # Leaf table page
    if page_type == 13:
        cell_ptr_start = 8
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[cell_ptr_start + i*2:cell_ptr_start + i*2 + 2])[0]

            payload_size, n1 = parse_varint(page, ptr)
            rowid, n2 = parse_varint(page, ptr + n1)

            payload_start = ptr + n1 + n2
            # Only read what's on this page (ignore overflow for now)
            payload = page[payload_start:payload_start + payload_size]

            row = parse_record(payload)

            if col_idx >= 0 and col_idx < len(row):
                if row[col_idx] == where_value:
                    # id is the rowid, name is row[0]
                    name = row[0] if len(row) > 0 else ""
                    print(f"{rowid}|{name}")

    # Interior table page
    elif page_type == 5:
        cell_ptr_start = 12
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[cell_ptr_start + i*2:cell_ptr_start + i*2 + 2])[0]
            child = struct.unpack(">I", page[ptr:ptr+4])[0]
            traverse(f, child, where_column, where_value, col_idx)

        right_most = struct.unpack(">I", page[8:12])[0]
        traverse(f, right_most, where_column, where_value, col_idx)


def main():
    db_file = sys.argv[1]
    query = sys.argv[2]

    where_part = query.split("WHERE")[1].strip()
    lhs, rhs = where_part.split("=", 1)
    where_column = lhs.strip()
    where_value = rhs.strip().strip("'")

    col_idx = get_column_index(where_column)

    with open(db_file, "rb") as f:
        traverse(f, 1, where_column, where_value, col_idx)


if __name__ == "__main__":
    main()