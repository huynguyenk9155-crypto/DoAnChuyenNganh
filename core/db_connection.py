"""
Module Quản lý Kết nối Cơ sở Dữ liệu SQL Server (Clean Architecture Core)
"""

import os
import pyodbc
from dotenv import load_dotenv

load_dotenv()

_DB_SERVER = os.getenv("DB_SERVER", "localhost")
_DB_NAME   = os.getenv("DB_NAME",   "QuanLyAIAgent")
_DB_TRUSTED = os.getenv("DB_TRUSTED_CONNECTION", "yes")

CONN_STR = (
    f"Driver={{SQL Server}};"
    f"Server={_DB_SERVER};"
    f"Database={_DB_NAME};"
    f"Trusted_Connection={_DB_TRUSTED};"
)

def get_connection():
    """Tạo và trả về đối tượng kết nối pyodbc đến SQL Server."""
    return pyodbc.connect(CONN_STR)

