import os
import pymysql
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

# โหลดตัวแปรสภาพแวดล้อมจากไฟล์ .env
load_dotenv()

def get_mysql_connection():
    """เชื่อมต่อกับระบบฐานข้อมูล MySQL (HOSxP)"""
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        port=int(os.getenv("MYSQL_PORT", 3306)),
        user=os.getenv("MYSQL_USER", "sa"),
        password=os.getenv("MYSQL_PASSWORD", "password"),
        database=os.getenv("MYSQL_DB", "hos"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor
    )

def get_pg_connection():
    """เชื่อมต่อกับระบบฐานข้อมูล PostgreSQL (Data Warehouse)"""
    return psycopg2.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=int(os.getenv("PG_PORT", 5432)),
        user=os.getenv("PG_USER", "postgres"),
        password=os.getenv("PG_PASSWORD", "password"),
        database=os.getenv("PG_DB", "hospital_dw")
    )

def test_connections():
    """ทดสอบเชื่อมต่อฐานข้อมูลทั้งสองระบบ"""
    status = {"mysql": False, "postgres": False, "mysql_err": None, "postgres_err": None}
    
    # ทดสอบ MySQL
    try:
        conn = get_mysql_connection()
        conn.close()
        status["mysql"] = True
    except Exception as e:
        status["mysql_err"] = str(e)
        
    # ทดสอบ PostgreSQL
    try:
        conn = get_pg_connection()
        conn.close()
        status["postgres"] = True
    except Exception as e:
        status["postgres_err"] = str(e)
        
    return status
