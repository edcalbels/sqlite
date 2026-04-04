import sys

database_file_path = sys.argv[1]
command = sys.argv[2]


# 🔹 read varint
def read_varint(f):
    value = 0
    for _ in range(9):
        byte = f.read(1)[0]
        value = (value << 7) | (byte & 0x7F)
        if byte < 0x80:
            return value
    return value


def serial_type_size(t):
    if t >= 13 and t % 2 == 1:
        return (t - 13) // 2
    elif t >= 12 and t % 2 == 0:
        return (t - 12) // 2
    elif t == 1:
        return 1
    elif t == 2:
        return 2
    elif t == 3:
        return 3
    elif t == 4:
        return 4
    elif t == 5:
        return 6
    elif t == 6:
        return 8
    else:
        return 0


if command == ".dbinfo":
    with open(database_file_path, "rb") as f:
        f.seek(16)
        page_size = int.from_bytes(f.read(2), "big")

        if page_size == 1:
            page_size = 65536

        f.seek(100 + 3)
        num_tables = int.from_bytes(f.read(2), "big")

        print(f"database page size: {page_size}")
        print(f"number of tables: {num_tables}")


elif command == ".tables":
    with open(database_file_path, "rb") as f:

        f.seek(100 + 3)
        num_cells = int.from_bytes(f.read(2), "big")

        f.seek(100 + 8)
        cell_pointers = [
            int.from_bytes(f.read(2), "big") for _ in range(num_cells)
        ]

        table_names = []

        for ptr in cell_pointers:
            f.seek(ptr)

            read_varint(f)
            read_varint(f)

            header_size = read_varint(f)
            header_start = f.tell()

            serial_types = []
            while f.tell() < header_start + header_size - 1:
                serial_types.append(read_varint(f))

            body_start = header_start + header_size - 1
            f.seek(body_start)

            values = []
            for t in serial_types:
                size = serial_type_size(t)
                if size == 0:
                    values.append(None)
                else:
                    data = f.read(size)
                    try:
                        values.append(data.decode("utf-8"))
                    except:
                        values.append(data)

            if len(values) >= 3:
                table_names.append(values[2])

        print(" ".join(table_names))


elif command.lower().startswith("select"):
    with open(database_file_path, "rb") as f:

        # 🔹 page size
        f.seek(16)
        page_size = int.from_bytes(f.read(2), "big")
        if page_size == 1:
            page_size = 65536

        table_name = command.split()[-1]

        # 🔹 найти rootpage
        f.seek(100 + 3)
        num_cells = int.from_bytes(f.read(2), "big")

        f.seek(100 + 8)
        cell_pointers = [
            int.from_bytes(f.read(2), "big") for _ in range(num_cells)
        ]

        rootpage = None

        for ptr in cell_pointers:
            f.seek(ptr)

            read_varint(f)
            read_varint(f)

            header_size = read_varint(f)
            header_start = f.tell()

            serial_types = []
            while f.tell() < header_start + header_size - 1:
                serial_types.append(read_varint(f))

            body_start = header_start + header_size - 1
            f.seek(body_start)

            values = []
            for t in serial_types:
                size = serial_type_size(t)
                if size == 0:
                    values.append(None)
                else:
                    data = f.read(size)
                    try:
                        values.append(data.decode("utf-8"))
                    except:
                        values.append(data)

            if len(values) >= 4 and values[2] == table_name:
                rootpage = values[3]
                break

        if rootpage is None:
            print("Table not found")
            sys.exit(0)

        # 🔹 перейти на страницу таблицы
        page_offset = (rootpage - 1) * page_size

        f.seek(page_offset + 3)
        num_cells = int.from_bytes(f.read(2), "big")

        f.seek(page_offset + 8)
        cell_pointers = [
            int.from_bytes(f.read(2), "big") for _ in range(num_cells)
        ]

        # 🔹 читать строки
        for ptr in cell_pointers:
            f.seek(page_offset + ptr)

            read_varint(f)
            read_varint(f)

            header_size = read_varint(f)
            header_start = f.tell()

            serial_types = []
            while f.tell() < header_start + header_size - 1:
                serial_types.append(read_varint(f))

            body_start = header_start + header_size - 1
            f.seek(body_start)

            row = []
            for t in serial_types:
                size = serial_type_size(t)
                if size == 0:
                    row.append("NULL")
                else:
                    data = f.read(size)

# если это INTEGER (serial type 1–6)
                    if t in [1, 2, 3, 4, 5, 6]:
                        row.append(int.from_bytes(data, "big"))
                    else:
                        try:
                            row.append(data.decode("utf-8"))
                        except:
                            values.append(data)
                    

            print(" ".join(map(str, row)))


else:
    print(f"Invalid command: {command}")