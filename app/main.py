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
    return [col.strip().split()[0] for col in inside.split(",")]


if command.lower().startswith("select"):
    with open(database_file_path, "rb") as f:

        # page size
        f.seek(16)
        page_size = int.from_bytes(f.read(2), "big")
        if page_size == 1:
            page_size = 65536

        lower = command.lower()

        # --- SELECT PART ---
        select_part = lower.split("from")[0].replace("select", "").strip()
        columns_requested = [c.strip() for c in select_part.split(",")]

        table_name = lower.split("from")[1].split()[0]

        # --- WHERE ---
        where_column = None
        where_value = None

        if "where" in lower:
            where_raw = command.split("WHERE")[-1] if "WHERE" in command else command.split("where")[-1]

            where_column = where_raw.split("=")[0].strip()
            where_value = where_raw.split("=")[1].strip().strip("'")

        # --- sqlite_schema ---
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

        # 🔥 COUNT(*) FIX
        if columns_requested == ["count(*)"]:
            f.seek(page_offset + 3)
            num_cells = int.from_bytes(f.read(2), "big")
            print(num_cells)
            sys.exit(0)

        columns = parse_create_table(create_sql)

        col_indexes = [columns.index(col) for col in columns_requested]

        where_index = None
        if where_column:
            where_index = columns.index(where_column)

        f.seek(page_offset + 3)
        num_cells = int.from_bytes(f.read(2), "big")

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

            # WHERE
            if where_index is not None:
                if str(row[where_index]) != where_value:
                    continue

            selected = [str(row[i]) for i in col_indexes]
            print("|".join(selected))

else:
    print(f"Invalid command: {command}")