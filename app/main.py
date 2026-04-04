import sys
import struct

PAGE_SIZE = 4096


def read_page(f, page_num):
    f.seek((page_num - 1) * PAGE_SIZE)
    return f.read(PAGE_SIZE)


def traverse(f, page_num, where_value):
    page = read_page(f, page_num)
    page_type = page[0]

    cell_count = struct.unpack(">H", page[3:5])[0]

    # ✅ LEAF TABLE (главное что тебе не хватало)
    if page_type == 13:
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[8 + i*2:10 + i*2])[0]

            # читаем payload size и rowid (упрощенно)
            payload_size = page[ptr]
            rowid = page[ptr + 1]

            payload = page[ptr + 2:ptr + 2 + payload_size]

            try:
                text = payload.decode(errors="ignore")

                if where_value in text:
                    parts = text.split("\x00")

                    if len(parts) >= 2:
                        print(f"{rowid}|{parts[1]}")

            except:
                pass

    # ✅ INTERIOR TABLE
    elif page_type == 5:
        for i in range(cell_count):
            ptr = struct.unpack(">H", page[12 + i*2:14 + i*2])[0]
            child = struct.unpack(">I", page[ptr:ptr+4])[0]
            traverse(f, child, where_value)

        right_most = struct.unpack(">I", page[8:12])[0]
        traverse(f, right_most, where_value)


def main():
    db_file = sys.argv[1]
    query = sys.argv[2]

    # VERY SIMPLE parser (под тест)
    where_value = query.split("=")[1].strip().strip("'")

    with open(db_file, "rb") as f:
        traverse(f, 1, where_value)


if __name__ == "__main__":
    main()