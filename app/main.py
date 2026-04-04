import sys
import struct

PAGE_SIZE = 4096


def read_varint(data, offset):
    value = 0
    for i in range(9):
        byte = data[offset + i]
        value = (value << 7) | (byte & 0x7F)
        if not (byte & 0x80):
            return value, i + 1
    return value, 9


def get_page(f, page_num):
    f.seek((page_num - 1) * PAGE_SIZE)
    return f.read(PAGE_SIZE)


def parse_record(data, offset):
    header_size, n1 = read_varint(data, offset)
    idx = offset + n1

    types = []
    read_bytes = n1
    while read_bytes < header_size:
        t, n = read_varint(data, idx)
        types.append(t)
        idx += n
        read_bytes += n

    values = []
    ptr = offset + header_size

    for t in types:
        if t == 1:
            values.append(data[ptr])
            ptr += 1
        elif t == 13:  # text
            size = (t - 13) // 2
            values.append(data[ptr:ptr+size].decode())
            ptr += size
        elif t >= 13 and t % 2 == 1:
            size = (t - 13) // 2
            values.append(data[ptr:ptr+size].decode())
            ptr += size
        else:
            values.append(None)

    return values


def traverse(f, page_num):
    page = get_page(f, page_num)
    page_type = page[0]

    cell_count = struct.unpack(">H", page[3:5])[0]

    if page_type == 13:  # leaf
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[8 + i*2:10 + i*2])[0]

            payload_size, n1 = read_varint(page, ptr)
            rowid, n2 = read_varint(page, ptr + n1)

            record_offset = ptr + n1 + n2
            record = parse_record(page, record_offset)

            # assuming columns: id, name, ..., eye_color
            try:
                id_ = record[0]
                name = record[1]
                eye_color = record[3]

                if eye_color == "Pink Eyes":
                    print(f"{id_}|{name}")
            except:
                pass

    elif page_type == 5:  # interior
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[12 + i*2:14 + i*2])[0]
            child_page = struct.unpack(">I", page[ptr:ptr+4])[0]
            traverse(f, child_page)

        right_most = struct.unpack(">I", page[8:12])[0]
        traverse(f, right_most)


def main():
    db_file = sys.argv[1]

    with open(db_file, "rb") as f:
        # root page is usually 1
        traverse(f, 1)


if __name__ == "__main__":
    main()