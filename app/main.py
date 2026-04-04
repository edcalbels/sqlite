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
        t, n = parse_varint(payload, offset)
        serial_types.append(t)
        offset += n
        read += n

    values = []
    body_offset = header_size

    for t in serial_types:
        if t == 0:
            values.append(None)

        elif t == 1:
            values.append(payload[body_offset])
            body_offset += 1

        elif t == 2:
            values.append(struct.unpack(">h", payload[body_offset:body_offset+2])[0])
            body_offset += 2

        elif t == 3:
            values.append(int.from_bytes(payload[body_offset:body_offset+3], "big"))
            body_offset += 3

        elif t == 4:
            values.append(struct.unpack(">i", payload[body_offset:body_offset+4])[0])
            body_offset += 4

        elif t >= 13 and t % 2 == 1:
            length = (t - 13) // 2
            text = payload[body_offset:body_offset+length].decode("utf-8", errors="ignore")
            values.append(text)
            body_offset += length

        else:
            values.append(None)

    return values


def traverse(f, page_num, where_column, where_value):
    page = read_page(f, page_num)
    page_type = page[0]

    cell_count = struct.unpack(">H", page[3:5])[0]

    # LEAF TABLE
    if page_type == 13:
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[8 + i*2:10 + i*2])[0]

            payload_size, n1 = parse_varint(page, ptr)
            rowid, n2 = parse_varint(page, ptr + n1)

            payload_start = ptr + n1 + n2
            payload = page[payload_start:payload_start + payload_size]

            row = parse_record(payload)

            if len(row) >= 2:
                id_val = row[0] if len(row) > 0 else None
                name = row[1] if len(row) > 1 else None
                eye_color = row[2] if len(row) > 2 else None
                hair_color = row[3] if len(row) > 3 else None

                match = False

                if where_column == "eye_color":
                    match = (eye_color == where_value)

                elif where_column == "hair_color":
                    match = (hair_color == where_value)

                if match and id_val is not None and name is not None:
                    print(f"{id_val}|{name}")

    # INTERIOR TABLE
    elif page_type == 5:
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[12 + i*2:14 + i*2])[0]
            child = struct.unpack(">I", page[ptr:ptr+4])[0]
            traverse(f, child, where_column, where_value)

        right_most = struct.unpack(">I", page[8:12])[0]
        traverse(f, right_most, where_column, where_value)


def main():
    db_file = sys.argv[1]
    query = sys.argv[2]

    # парсим WHERE
    where_part = query.split("WHERE")[1].strip()
    column, value = where_part.split("=")

    where_column = column.strip()
    where_value = value.strip().strip("'")

    with open(db_file, "rb") as f:
        traverse(f, 1, where_column, where_value)


if __name__ == "__main__":
    main()