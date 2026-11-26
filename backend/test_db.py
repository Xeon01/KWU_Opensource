
from database import get_db_connection

try:
    connection = get_db_connection()

    if connection.is_connected():
        print("MySQL 연결 성공!")

        cursor = connection.cursor()
        cursor.execute("SELECT DATABASE(), VERSION()")

        result = cursor.fetchone()
        print("데이터베이스:", result[0])
        print("MySQL 버전:", result[1])

        cursor.close()
        connection.close()

except Exception as e:
    print("MySQL 연결 실패:", e)
