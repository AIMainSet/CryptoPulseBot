"""
Скрипт миграции с SQLite на PostgreSQL
Работает даже без доступа к SSH - генерирует SQL файл
"""
import sqlite3
import os
from datetime import datetime


def migrate_sqlite_to_postgres():
    """Создает SQL файл для миграции с SQLite на PostgreSQL"""

    sqlite_db = "database.db"
    if not os.path.exists(sqlite_db):
        print(f"❌ Файл {sqlite_db} не найден")
        return

    print(f"🔍 Начинаю миграцию из {sqlite_db} в PostgreSQL...")

    # Подключаемся к SQLite
    sqlite_conn = sqlite3.connect(sqlite_db)
    sqlite_conn.row_factory = sqlite3.Row
    cursor = sqlite_conn.cursor()

    # Создаем SQL файл для миграции
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    sql_file = f"migration_{timestamp}.sql"

    with open(sql_file, 'w', encoding='utf-8') as f:
        f.write("-- Миграция с SQLite на PostgreSQL\n")
        f.write(f"-- Создано: {datetime.now()}\n")
        f.write("\n-- Отключаем проверку внешних ключей на время миграции\n")
        f.write("SET session_replication_role = 'replica';\n\n")

        # Получаем список таблиц
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [row['name'] for row in cursor.fetchall()]

        print(f"📊 Найдено таблиц: {len(tables)}")

        for table in tables:
            print(f"  🔄 Обрабатываю таблицу: {table}")

            # Получаем структуру таблицы
            cursor.execute(f"PRAGMA table_info({table})")
            columns = cursor.fetchall()

            # Создаем CREATE TABLE для PostgreSQL
            f.write(f"\n-- Таблица: {table}\n")
            f.write(f"DROP TABLE IF EXISTS {table} CASCADE;\n")
            f.write(f"CREATE TABLE {table} (\n")

            column_defs = []
            for col in columns:
                col_name = col['name']
                col_type = col['type'].upper()

                # Конвертируем типы SQLite в PostgreSQL
                if 'INT' in col_type:
                    pg_type = 'BIGINT'
                elif 'TEXT' in col_type or 'CHAR' in col_type:
                    pg_type = 'TEXT'
                elif 'REAL' in col_type or 'FLOAT' in col_type or 'DOUBLE' in col_type:
                    pg_type = 'DOUBLE PRECISION'
                elif 'BOOL' in col_type:
                    pg_type = 'BOOLEAN'
                elif 'DATETIME' in col_type or 'TIMESTAMP' in col_type:
                    pg_type = 'TIMESTAMP WITH TIME ZONE'
                elif 'JSON' in col_type:
                    pg_type = 'JSONB'
                else:
                    pg_type = 'TEXT'

                nullable = "NOT NULL" if col['notnull'] else "NULL"
                pk = "PRIMARY KEY" if col['pk'] else ""

                column_def = f"    {col_name} {pg_type} {nullable}"
                if pk:
                    column_def += f" {pk}"
                column_defs.append(column_def)

            f.write(",\n".join(column_defs))
            f.write("\n);\n\n")

            # Копируем данные
            cursor.execute(f"SELECT * FROM {table}")
            rows = cursor.fetchall()

            if rows:
                f.write(f"-- Данные для таблицы {table}\n")
                f.write(f"INSERT INTO {table} VALUES\n")

                insert_values = []
                for row in rows:
                    values = []
                    for i, value in enumerate(row):
                        if value is None:
                            values.append("NULL")
                        elif isinstance(value, str):
                            # Экранируем кавычки
                            escaped = value.replace("'", "''")
                            values.append(f"'{escaped}'")
                        elif isinstance(value, bool):
                            values.append(str(value).upper())
                        elif isinstance(value, (int, float)):
                            values.append(str(value))
                        else:
                            values.append(f"'{str(value)}'")

                    insert_values.append(f"({', '.join(values)})")

                f.write(",\n".join(insert_values))
                f.write(";\n\n")

        f.write("\n-- Включаем проверку внешних ключей\n")
        f.write("SET session_replication_role = 'origin';\n")

        # Создаем индексы
        f.write("\n-- Создаем индексы\n")
        for table in tables:
            cursor.execute(f"SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name='{table}'")
            indexes = cursor.fetchall()

            for idx in indexes:
                if idx['sql']:
                    # Конвертируем SQLite индекс в PostgreSQL
                    idx_sql = idx['sql'].replace('"', '')
                    idx_sql = idx_sql.replace('CREATE INDEX', 'CREATE INDEX IF NOT EXISTS')
                    f.write(f"{idx_sql};\n")

    sqlite_conn.close()

    print(f"✅ Миграция завершена!")
    print(f"📄 SQL файл создан: {sql_file}")
    print("\n📋 Инструкция для применения:")
    print("1. Создайте базу данных PostgreSQL")
    print("2. Установите psql (клиент PostgreSQL)")
    print("3. Выполните команду:")
    print(f"   psql -U ваш_пользователь -d ваша_база -f {sql_file}")
    print("\n⚠️  Не забудьте обновить DB_URL в .env файле!")
    print("   Пример: postgresql+asyncpg://пользователь:пароль@хост:порт/база")


if __name__ == "__main__":
    migrate_sqlite_to_postgres()
