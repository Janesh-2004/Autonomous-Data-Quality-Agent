import sqlite3
import pandas as pd
import os


def upload_to_sqlite(file_path, sqlite_db_path="my_database.db", original_filename=None):
	"""
	Upload CSV, Excel, or DB file into a SQLite database and return a list of messages.
	- CSV → stored as a table (table name = file name)
	- Excel → each sheet stored as a separate table
	- DB file → merged into main SQLite DB

	Args:
		file_path: Path to the file to upload
		sqlite_db_path: Path to SQLite database
		original_filename: Original filename (if file_path is a temp file)

	Returns: dict with keys: success (bool), messages (list of str)
	"""

	messages = []
	# Ensure DB directory exists
	db_dir = os.path.dirname(os.path.abspath(sqlite_db_path))
	if db_dir and not os.path.exists(db_dir):
		os.makedirs(db_dir, exist_ok=True)

	# Ensure DB exists (sqlite will create it on connect)
	conn = sqlite3.connect(sqlite_db_path)

	# Use original filename if provided, otherwise use the file path
	file_name = original_filename if original_filename else os.path.basename(file_path)
	table_name = os.path.splitext(file_name)[0]

	extension = file_path.split(".")[-1].lower()

	try:
		# -----------------------------
		# 1. CSV FILE
		# -----------------------------
		if extension == "csv":
			df = pd.read_csv(file_path)
			df.to_sql(table_name, conn, if_exists="replace", index=False)
			messages.append(f"CSV uploaded → Table created: {table_name}")

		# -----------------------------
		# 2. EXCEL FILE (.xlsx/.xls)
		# -----------------------------
		elif extension in ["xlsx", "xls"]:
			excel_data = pd.ExcelFile(file_path)

			for sheet in excel_data.sheet_names:
				df = excel_data.parse(sheet)
				# sanitize sheet name for table
				safe_sheet = sheet.replace(" ", "_")
				sheet_table = f"{table_name}_{safe_sheet}"
				df.to_sql(sheet_table, conn, if_exists="replace", index=False)
				messages.append(f"Excel uploaded → Sheet '{sheet}' → Table: {sheet_table}")

		# -----------------------------
		# 3. SQLite DB file (.db)
		# -----------------------------
		elif extension == "db":
			temp_conn = sqlite3.connect(file_path)

			# Fetch tables
			temp_cursor = temp_conn.cursor()
			temp_cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
			tables = temp_cursor.fetchall()

			for (tbl,) in tables:
				# Read table into pandas and write into destination DB
				df = pd.read_sql_query(f'SELECT * FROM "{tbl}"', temp_conn)
				df.to_sql(tbl, conn, if_exists="replace", index=False)
				messages.append(f"Merged table from DB → {tbl}")

			temp_conn.close()

		else:
			return {"success": False, "messages": ["Unsupported file format"]}

	except Exception as e:
		return {"success": False, "messages": [f"Error: {e}"]}
	finally:
		conn.close()

	messages.append("Upload complete")
	return {"success": True, "messages": messages}
