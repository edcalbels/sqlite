import sys

database_file_path = sys.argv[1]
command = sys.argv[2]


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


def parse_record(f, serial_types):
    values = []
    for t in serial_types:
        size = serial_type_size(t)

        if size == 0:
            values.append(None)
        else:
            data = f.read(size)

            if t in [1, 2, 3, 4, 5, 6]:
                values.append(int.from_bytes(data, "big"))
            else:
                try:
                    values.append(data.decode("utf-8"))
                except:
                    values.append(data)
    return values


def parse_create_table(sql):
    inside = sql[sql.find("(")+1:sql.rfind(")")]
    cols = []
    for col in inside.split(","):
        cols.append(col.strip().split()[0])
    return cols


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
        cell_pointers = [int.from_bytes(f.read(2), "big") for _ in range(num_cells)]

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

            values = parse_record(f, serial_types)

            if len(values) >= 3:
                table_names.append(values[2])

        print(" ".join(table_names))


elif command.lower().startswith("select"):
    with open(database_file_path, "rb") as f:

        f.seek(16)
        page_size = int.from_bytes(f.read(2), "big")
        if page_size == 1:
            page_size = 65536

        tokens = command.split()
        table_name = tokens[-1]

        # 🔹 получаем список колонок
        raw_cols = command.lower().split("from")[0].replace("select", "").strip()
        columns_requested = [c.strip() for c in raw_cols.split(",")]

        # sqlite_schema
        f.seek(100 + 3)
        num_cells = int.from_bytes(f.read(2), "big")

        f.seek(100 + 8)
        cell_pointers = [int.from_bytes(f.read(2), "big") for _ in range(num_cells)]

        rootpage = None
        create_sql = None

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

            values = parse_record(f, serial_types)

            if len(values) >= 5 and values[2] == table_name:
                rootpage = values[3]
                create_sql = values[4]
                break

        if rootpage is None:
            print("Table not found")
            sys.exit(0)

        page_offset = (rootpage - 1) * page_size

        f.seek(page_offset + 3)
        num_cells = int.from_bytes(f.read(2), "big")

        # count(*)
        if "count(*)" in command.lower():
            print(num_cells)
            sys.exit(0)

        columns = parse_create_table(create_sql)

        # 🔹 индексы нужных колонок
        col_indexes = [columns.index(col) for col in columns_requested]

        f.seek(page_offset + 8)
        cell_pointers = [int.from_bytes(f.read(2), "big") for _ in range(num_cells)]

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

            row = parse_record(f, serial_types)

            selected = [str(row[i]) for i in col_indexes]
            print("|".join(selected))


else:
    print(f"Invalid command: {command}")