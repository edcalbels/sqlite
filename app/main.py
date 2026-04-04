import sys
import os

database_file_path = sys.argv[1]
command = sys.argv[2]

if command == ".dbinfo":
    with open(database_file_path, "rb") as database_file:

        # 🔹 1. Page size (offset 16, 2 bytes, big-endian)
        database_file.seek(16)
        page_size = int.from_bytes(database_file.read(2), "big")

        # ⚠️ Special case: 1 means 65536
        if page_size == 1:
            page_size = 65536

        # 🔹 2. Number of tables (page 1, offset 100 + 3)
        database_file.seek(100 + 3)
        num_tables = int.from_bytes(database_file.read(2), "big")

        # 🔹 Output
        print(f"database page size: {page_size}")
        print(f"number of tables: {num_tables}")

else:
    print(f"Invalid command: {command}")