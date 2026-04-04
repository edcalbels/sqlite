import sys

db_path = sys.argv[1]
command = sys.argv[2]


def read_varint(f):
    v = 0
    while True:
        b = f.read(1)[0]
        v = (v << 7) | (b & 0x7F)
        if b < 0x80:
            return v


def size_of(t):
    if t >= 13:
        return (t - 13) // 2
    if t == 1: return 1
    if t == 2: return 2
    if t == 3: return 3
    if t == 4: return 4
    if t == 5: return 6
    if t == 6: return 8
    return 0


def parse_row(f, types):
    row = []
    for t in types:
        s = size_of(t)
        if s == 0:
            row.append(None)
        else:
            data = f.read(s)
            if t <= 6:
                row.append(int.from_bytes(data, "big"))
            else:
                row.append(data.decode("utf-8"))
    return row


def get_schema_rows(f):
    f.seek(100 + 3)
    n = int.from_bytes(f.read(2), "big")

    f.seek(100 + 8)
    ptrs = [int.from_bytes(f.read(2), "big") for _ in range(n)]

    rows = []
    for p in ptrs:
        f.seek(p)
        read_varint(f)
        read_varint(f)

        hsize = read_varint(f)
        hstart = f.tell()

        types = []
        while f.tell() < hstart + hsize - 1:
            types.append(read_varint(f))

        f.seek(hstart + hsize - 1)
        rows.append(parse_row(f, types))

    return rows


# ========================
# .dbinfo
# ========================
if command == ".dbinfo":
    with open(db_path, "rb") as f:
        f.seek(16)
        page_size = int.from_bytes(f.read(2), "big")
        if page_size == 1:
            page_size = 65536

        f.seek(100 + 3)
        num_tables = int.from_bytes(f.read(2), "big")

        print(f"database page size: {page_size}")
        print(f"number of tables: {num_tables}")


# ========================
# .tables
# ========================
elif command == ".tables":
    with open(db_path, "rb") as f:
        rows = get_schema_rows(f)
        print(" ".join(r[2] for r in rows))


# ========================
# SELECT
# ========================
elif command.lower().startswith("select"):
    with open(db_path, "rb") as f:

        f.seek(16)
        page_size = int.from_bytes(f.read(2), "big")
        if page_size == 1:
            page_size = 65536

        rows = get_schema_rows(f)

        cmd = command.lower()
        table = cmd.split("from")[1].split()[0]

        where_col = None
        where_val = None

        if "where" in cmd:
            raw = command.split("WHERE")[-1] if "WHERE" in command else command.split("where")[-1]
            where_col = raw.split("=")[0].strip()
            where_val = raw.split("=")[1].strip().strip("'")

        root = None
        schema_sql = None

        for r in rows:
            if r[2] == table:
                root = r[3]
                schema_sql = r[4]
                break

        cols = [c.strip().split()[0] for c in schema_sql[schema_sql.find("(")+1:schema_sql.rfind(")")].split(",")]

        select_part = cmd.split("from")[0].replace("select", "").strip()
        requested = [c.strip() for c in select_part.split(",")]

        offset = (root - 1) * page_size

        # COUNT(*)
        f.seek(offset + 3)
        count = int.from_bytes(f.read(2), "big")

        if requested == ["count(*)"]:
            print(count)
            exit()

        idxs = [cols.index(c) for c in requested]
        where_idx = cols.index(where_col) if where_col else None

        f.seek(offset + 8)
        ptrs = [int.from_bytes(f.read(2), "big") for _ in range(count)]

        for p in ptrs:
            f.seek(offset + p)

            read_varint(f)
            read_varint(f)

            hsize = read_varint(f)
            hstart = f.tell()

            types = []
            while f.tell() < hstart + hsize - 1:
                types.append(read_varint(f))

            f.seek(hstart + hsize - 1)
            row = parse_row(f, types)

            if where_idx is not None:
                if str(row[where_idx]) != where_val:
                    continue

            print("|".join(str(row[i]) for i in idxs))


# ========================
# fallback
# ========================
else:
    print(f"Invalid command: {command}")